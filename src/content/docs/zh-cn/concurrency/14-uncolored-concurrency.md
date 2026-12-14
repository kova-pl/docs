---
title: "第 14 章：无染色结构化并发"
description: "通过实例学会 Kova 的无染色并发：为什么不需要 async/await、如何用 TaskScope 与 Channel 并发执行任务，以及 Deadline 超时与 @no_suspend。"
sidebar:
  label: "14　无染色并发"
  order: 14
---

写并发程序时，很多语言会强迫你做一道选择题：要么像 Go 一样把全部内存交给垃圾回收器，要么像 Rust / TypeScript 那样把函数分成“普通函数”和 `async` 函数两个世界，稍微加一个网络调用，整条调用链都要跟着改成 `async` 和 `.await`。

Kova 选择了一种更直觉的做法：**没有 `async`/`await` 关键字，函数写起来和普通同步代码一模一样；并发任务全部限定在清晰的 `TaskScope` 作用域里，不会留下无人管理的“孤儿后台线程”。**

## 14.1 一个简单的并发例子

先看一段能跑的并发代码：我们同时启动几个任务计算结果，用 `Channel` 把结果收回来，最后由 `TaskScope` 等待它们全部结束。

```kova
package example.fanout

import std.collections.{Vec}
import std.sync.{Channel}
import std.task.{SpawnErr, TaskMgr, TaskScope}
import std.time.{Deadline, Duration}

pub fn fetch_all_scores(mgr: TaskMgr, ids: []i64) -> Result[Vec[i64], SpawnErr] {
    let out = Channel[i64].new(ids.len())
    defer out.destroy()

    // 为整组并发任务设定 500ms 超时上限
    let limit = Deadline.after(Duration.from_ms(500))
    let scope = TaskScope.new(mgr, limit)
    defer scope.destroy()

    for id in ids {
        let ch = out
        let item_id = id
        scope.spawn(move || {
            let score = item_id * 10 + 1
            let _ = ch.send(score)
        })?
    }

    // 等待所有子任务结束（或超时 / 取消）
    scope.join()?

    let mut scores = Vec[i64].try_with_capacity(ids.len()) catch {
        return Err(SpawnErr.Other)
    }
    while let Some(v) = out.try_recv() {
        scores.push(v)
    }
    return Ok(move scores)
}
```

读完这段代码，你会发现两件很有意思的事：

1. **函数签名上没有任何 `async`，调用 `ch.send` 也没有 `.await`**。在 Kova 里，普通函数默认就允许在等待通道或 I/O 时挂起让出 CPU。
2. **所有子任务都被关在 `scope` 里**。在 `scope.join()` 返回之前，没有子任务能偷偷跑出这个函数的生命周期；就算中途出错提前退出，`defer scope.destroy()` 也会先取消并等待它们安全收尾。这就是**结构化并发（Structured Concurrency）**。

## 14.2 为什么没有 `async`/`await`？

在有 `async`/`await` 的语言里，函数被染成了“红蓝两种颜色”：同步代码不能直接调用异步函数，标准库里的 `Reader`、`map` 往往都要写同步和异步两套版本。

Kova 把这个默认开关反了过来：

- **90% 的普通代码**：本来就可能做 I/O 或等锁，直接写成普通 `fn` 即可，零语法负担；
- **10% 的关键路径**：如果你写的是**绝对不允许挂起让出**的代码（比如持有互斥锁的临界区、C 回调函数或底层原子循环），给函数加上 **`@no_suspend`**。编译器会在编译期检查它以及它调用的所有子函数，一旦里面可能触发等待或挂起就直接报错。

## 14.3 创建运行环境：`TaskMgr`

并发任务需要交给 `TaskMgr`（任务管理器）调度，它通常在程序入口创建一次并往下传递：

- **`TaskMgr.new(workers)`**：创建工作线程池。传 `0` 表示自动使用 CPU 核数。
- **`TaskMgr.isolated(workers, max_tasks)`**：额外限制同时活跃的任务数量；超出配额时 `spawn` 会返回 `Err(SpawnErr.Overloaded)`，方便做背压保护。
- **`TaskMgr.local(max_tasks)`**：单线程局部管理器，只在 `join` 时顺序推进，适合写确定性的本地测试。

如果待派发的任务手里拿着 `@unique` 资源，可以用两阶段预留 **`try_spawn_permit`**，确保就算系统过载派发失败，资源也不会丢失。

对于纯 CPU 密集型计算（不想堵住负责 I/O 调度的工作线程），可以交给 `mgr.offload_cpu` 放到专用线程池执行：

```kova
let digest = mgr.offload_cpu(move || {
    compute_heavy_hash(bytes)
})?
```

因为 `offload_cpu` 要求回调不能挂起调度器，它的参数类型直接写了 `@no_suspend fn() -> T`。

## 14.4 任务间通信：`Channel` 与 `Mutex`

多个并发任务之间优先通过消息传递（`std.sync.Channel`）协作，而不是到处共享可变状态：

- **`Channel[T].new(capacity)`**：创建有界通道。当队列满了，发送方会挂起等待直到有空位，天然自带背压。
- **`Oneshot[T]`**：一次性通道，适合只回传一次结果的请求-响应场景。
- **`select` 多路等待**：当一个任务需要同时监听多个通道或超时定时器时，使用 `select` 谁先就绪就处理谁。

如果确实需要多个任务共享一块可变状态，使用 `Mutex[T]` 或 `RwLock[T]`。**一条重要安全守则**：不要在持有 `Mutex` 锁期间调用可能挂起或阻塞 I/O 的操作，编译器会自动在持锁区间帮你守住这条底线（触发挂起检查报错）。

## 14.5 用 `Deadline` 控制超时与取消

并发代码最怕“超时逻辑一层套一层，最终等了十倍时间”。Kova 在标准库里统一使用**绝对单调截止时间 `Deadline`**，而不是每次重试都重新计时的相对超时：

```kova
let deadline = Deadline.after(Duration.from_ms(500))
let scope = TaskScope.new(mgr, deadline)
```

把同一个 `deadline` 传给 `TaskScope` 或网络读取接口，无论内部经过多少次重试或子任务切换，到点就会统一返回 `TimedOut` 并将取消信号传播给所有未完成的子任务，不会因为重试把超时越拖越长。
