---
title: "第 15 章：无染色结构化并发"
description: "掌握 Kova 无染色结构化并发模型：告别 async/await 染色、使用 TaskMgr 与 TaskScope 管理任务树、Channel 与 select 多路复用、Mutex 持锁禁挂起检查与 Deadline 绝对超时传播。"
sidebar:
  label: "15　无染色结构化并发"
  order: 15
---

## 15.1 契约导言

Kova 采用**无染色结构化并发（Uncolored Structured Concurrency）**模型：语言里刻意不存在 `async`、`await`、`yield` 关键字，所有普通函数默认都能在通道或 I/O 上协作式挂起；与此同时，每一个并发子任务都必须归属于词法受限的 `TaskScope`，在作用域退出或取消前强制排干（drain）所有后台分支，杜绝无人监管的孤儿任务与超时漂移。

---

## 15.2 痛点现场：函数染色、孤儿协程与超时漂移

传统系统与服务端并发代码常在三个陷阱里反复踩坑：

1. **红蓝函数染色传染**：引入 `async/await` 后，函数被劈成“同步”和“异步”两个互不兼容的世界；底层多了一次网络读，整条调用链、回调签名和 Trait 接口都要被迫重写一遍。
2. **Fire-and-forget 孤儿任务**：随手 `go` 或 `spawn` 一个后台任务，父请求提前返回或报错时，子任务仍在后台引用已销毁的缓冲或句柄。
3. **相对超时越重试越长**：每层函数各写一个 `timeout_ms: 500`，重试 3 次加上下游扇出，实际等待时间变成不可控的数秒甚至十几秒。

---

## 15.3 最小可运行真相：`TaskMgr` + `TaskScope` + `Channel` + `select` + `Deadline`

下面的完整程序启动工作池，并在一个受绝对截止时间保护的结构化作用域中扇出任务、通过 `Channel` 与 `select` 多路收集结果：

```kova
package example.structured_concurrency

import std.collections.{Vec}
import std.fmt.{println}
import std.sync.{Channel, Mutex, SyncErr}
import std.task.{SpawnErr, TaskMgr, TaskScope}
import std.time.{Deadline, Duration}

pub fn run_fanout(mgr: TaskMgr, ids: []i64) -> Result[Vec[i64], SpawnErr] {
    let ch = Channel[i64].new(ids.len())
    defer ch.destroy()

    let processed = Mutex[i64].new(0)
    defer processed.destroy()

    // 在边界一次性计算绝对单调截止时间（500ms），绝不在子任务里重置
    let deadline = Deadline.after(Duration.from_ms(500))
    let scope = TaskScope.new(mgr, deadline)
    defer scope.destroy()

    for id in ids {
        let out = ch
        let counter = processed
        let item = id
        scope.spawn(move || {
            let val = item * 10 + 1
            // 在窄闭包内完成纯内存状态更新，立即解锁，不跨越挂起点
            counter.with_lock(|mut n| -> void {
                n += 1
            })
            let _ = out.send(val)
        })?
    }

    let mut results = Vec[i64].try_with_capacity(ids.len()) catch {
        return Err(SpawnErr.Other)
    }
    errdefer results.destroy()

    // 使用 select 多路等待：通道接收、周期心跳与结构化取消信号
    let mut received: usize = 0
    while received < ids.len() {
        select {
            msg = recv(ch) => {
                match msg {
                    Ok(v) => {
                        results.push(v)
                        received += 1
                    },
                    Err(_) => break,
                }
            },
            tick_ns(50_000_000) => {
                // 50ms 周期唤醒：可做轻量观测，绝不忙等自旋
            },
            canceled => {
                return Err(SpawnErr.Canceled)
            },
        }
    }

    scope.join()?
    return Ok(move results)
}

@io
pub fn main() -> i64 {
    let mgr = TaskMgr.isolated(2, 64)
    defer mgr.destroy()

    let ids: [3]i64 = [1, 2, 3]
    let out = run_fanout(mgr, ids[0..3]) catch err {
        println(f"fanout failed: {err:?}")
        return 1
    }
    defer out.destroy()

    println(f"collected={out.len()}")
    return 0
}
```

请留意销毁顺序：先写 `defer mgr.destroy()`，再写 `defer scope.destroy()`。由于 `defer` 按后进先出（LIFO）执行，作用域会先取消并排干全部子任务，然后管理器才释放线程池。

---

## 15.4 故意触发编译器拒绝：`E0975` 与 `kova explain`

无染色并不等于可以无约束地挂起。Kova 有一条铁律：**持有同步锁守卫期间严禁调用任何可能挂起的函数**（否则极易制造协程级死锁）。当我们持有带 `@sync_lock_guard` 语义的锁守卫时直接调用 `Channel.send` 或 `Channel.recv`：

```kova
package example.lock_suspend_reject

import std.sync.{Channel}
import std.sync.rwlock.{RwLock, RwLockErr}

pub fn bad_hold_lock(lock: RwLock[i64], ch: Channel[i64]) -> Result[void, RwLockErr] {
    let wg = lock.write()?
    // 错误：在写守卫 wg 存活的词法区间内调用了可挂起函数 ch.send
    let _ = ch.send(wg.get())
    (move wg).release()
    return Ok(void)
}
```

编译器在静态分析阶段立即阻断编译，报告 **`E0975`**：

```text
error[E0975]: cannot call suspending function while holding a lock guard
 --> src/main.kova:9:13
  |
7 |     let wg = lock.write()?
  |              ------------- lock guard acquired here
9 |     let _ = ch.send(wg.get())
  |             ^^^^^^^^^^^^^^^^^ suspending call crosses active lock guard lifetime
```

如果持有的不是锁守卫，而是一条跨越挂起点的引用借用，则会触发 **`E0912`**（跨挂起非法借用）。命令行排查：

```sh
kova explain E0975
kova explain E0912
```

修复原则统一且简单：**先用窄 `{ ... }` 代码块或 `Mutex.with_lock` 读取并复制出纯值后立即释放锁，再在锁外执行 `ch.send` 或网络 I/O**。

---

## 15.5 心智模型与边界：调度原语、多路选择与取消

### 1. 为什么反过来用 `@no_suspend` 而不是 `async`

```text
主流语言: 默认同步 ──(污染调用链)──▶ async fn（需额外一套异步 Trait 与运行时）
Kova:     默认可挂起 fn ──(局部收紧)──▶ @no_suspend fn（仅用于锁内、原子循环、C 回调）
```

在真实系统里，绝大多数业务协调函数都有可能等待通道、锁或 I/O；真正不能挂起的是少数关键区（持锁段、信号处理、纯计算核）。把 `@no_suspend` 设为收紧修饰符，既消除了红蓝双色分裂，又由编译器静态守住关键区的零挂起底线。

### 2. 核心原语职责边界

| 原语 | 构造与特性 | 职责与硬性边界 |
| --- | --- | --- |
| **`TaskMgr`** | `new(workers)` / `isolated(w, max)` / `local(max)` | 显式任务调度器；`offload_cpu` 接收 `@no_suspend fn() -> T` 卸载重 CPU 计算，不阻塞调度线程 |
| **`TaskScope`** | `TaskScope.new(mgr, deadline)` / `scope(...)` | 结构化父子边界；子截止时间自动取父级与传入 `limit` 的较早者；退出前必须排干 |
| **`Channel[T]`** | 有界 `Channel[T].new(cap)` / `reserve()` | 有界背压；传递 `@unique` 值时先 `reserve()` 取 `SendPermit[T]` 再 `@no_suspend` 提交 |
| **`select`** | 监听 `recv(ch)` / `send(ch, v)` / `tick_ns(ns)` / `canceled` | 空 `select` 报 `E0850`；非通道报 `E0851`；分支结果不兼容报 `E0854`；缺 `canceled` 告警 `W1004` |
| **`Mutex[T]` / `RwLock[T]`** | `with_lock` / `with_read` / `with_write` | 仅用于短临界区纯内存共享；严禁跨挂起持锁（`E0975`） |
| **`Deadline`** | `Deadline.after(Duration)` / `Deadline.none()` | 单调绝对截止时刻；在边界算一次后透传到底，过期统一触发取消与 `TimedOut` |

---

## 15.6 权衡：Do vs Avoid

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **超时控制** | 在请求/任务边界创建一次 `Deadline.after(...)` 并向下透传 | 在重试循环或子函数中反复构造新的相对超时导致超时漂移 |
| **任务生命周期** | 一律通过 `TaskScope` 或 `scope` / `par` 派发并等待收口 | 在任意业务函数里直接对全局管理器发射无作用域后台任务 |
| **锁与通信** | 用 `with_lock` 提取状态并立即解锁，锁外再读写 `Channel` | 在 `MutexGuard` / `RwLock` 守卫存活期调用通道或网络 I/O（`E0975`） |
| **多路复用** | 在 `select` 中始终包含 `canceled => ...` 与有界 `tick_ns` | 写出没有 `canceled` 分支的死等 `select` 或忙轮询循环（`W1004`） |
| **重 CPU 计算** | 用 `mgr.offload_cpu`（`@no_suspend` 回调）移交专用 OS 线程池 | 在协作调度工作线程里跑长达数十毫秒的同步纯计算阻塞其他任务 |

---

## 15.7 极简小结与微验证题

- Kova 用无染色普通函数 + `@no_suspend` 反向约束消除 `async/await` 分裂，用 `TaskScope` 保证子任务生命周期严格闭合。
- `Channel` 提供有界背压，`select` 提供结构化多路复用，`Mutex`/`RwLock` 受 `E0975` 静态保护，`Deadline` 消除跨层超时漂移。

**微验证题**

1. 为什么 `defer mgr.destroy()` 必须写在 `defer scope.destroy()` 之前？如果顺序写反会发生什么？
2. 为什么在单元测试里使用 `TaskMgr.local(max_tasks)` 时，不能从外部线程直接调用阻塞等待子任务完成的 `scope(local_mgr, ...)`？

<details>
<summary>参考解答要点</summary>

1. `defer` 按后进先出（LIFO）顺序执行。先注册 `mgr.destroy()`、后注册 `scope.destroy()`，能保证函数退出时先销毁 `TaskScope`（触发取消并排干所有子任务），再销毁 `TaskMgr`；若写反，则会先销毁调度器导致子任务仍在引用已释放的调度上下文。
2. `TaskMgr.local` 是单线程局部管理器，只在显式调用 `mgr.join(...)` 时于当前线程推进任务队列。外部阻塞式 `scope` 等待子任务推进的同时自己占住了当前线程，会导致任务永远没有推进机会而死锁。

</details>
