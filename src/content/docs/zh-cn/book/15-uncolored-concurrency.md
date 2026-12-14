---
title: "第 15 章：无染色结构化并发"
description: "掌握 Kova 无染色结构化并发模型：告别 async/await 染色、使用 TaskMgr 与 TaskScope 管理任务树、Channel 与 select 多路复用、Mutex 持锁禁挂起检查与 Deadline 绝对超时传播。"
sidebar:
  label: "15　无染色结构化并发"
  order: 15
---

Kova 采用**无染色结构化并发（Uncolored Structured Concurrency）**模型：语言里刻意不存在 `async`、`await`、`yield` 关键字，所有普通函数默认都能在通道或 I/O 上协作式挂起；与此同时，每一个并发子任务都必须归属于词法受限的 `TaskScope`，在作用域退出或取消前强制排干（drain）所有后台分支，杜绝无人监管的孤儿任务与超时漂移。

## 问题背景：函数染色、孤儿任务与超时漂移

传统系统与服务端并发代码常在三个陷阱里反复踩坑：

1. **红蓝函数染色传染**：引入 `async/await` 后，函数被劈成“同步”和“异步”两个互不兼容的世界；底层多了一次网络读，整条调用链、回调签名和 Trait 接口都要被迫重写一遍。
2. **Fire-and-forget 孤儿任务**：随手 `go` 或 `spawn` 一个后台任务，父请求提前返回或报错时，子任务仍在后台引用已销毁的缓冲或句柄。
3. **相对超时越重试越长**：每层函数各写一个 `timeout_ms: 500`，重试 3 次加上下游扇出，实际等待时间变成不可控的数秒甚至十几秒。

---

## 结构化并发：`TaskScope`、`Channel`、`select` 与 `Deadline`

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

fn main() {
    let mgr = TaskMgr.isolated(2, 64)
    defer mgr.destroy()

    let ids: [3]i64 = [1, 2, 3]
    let out = run_fanout(mgr, ids[0..3]) catch err {
        println(f"fanout failed: {err:?}")
        return
    }
    defer out.destroy()

    println(f"collected={out.len()}")
}
```

请留意销毁顺序：先写 `defer mgr.destroy()`，再写 `defer scope.destroy()`。由于 `defer` 按后进先出（LIFO）执行，作用域会先取消并排干全部子任务，然后管理器才释放线程池。

---

## 常见编译错误：`E0975` 持锁跨挂起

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

## 工作原理：无染色调度与并发原语边界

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

## 跨任务只读共享：`ref frozen` 冻结借用

当多个并发任务只需要**高频只读**同一份较大数据结构（例如路由表、权限快照、规则树）时，如果套上 `Mutex[T]` 或 `RwLock[T]`，每次查询都要加锁解锁，不仅拖慢热点读取，还会把持锁禁挂起约束（`E0975`）带进调用链。如果按值拷贝给每个 Worker，又会带来不必要的内存复制开销。

Kova 提供 **`ref frozen T`**（深度不可变冻结借用）解决无锁只读共享问题：

- **深度不可变**：与普通只读借用 `ref T` 相同，`ref frozen T` 零拷贝、不转移所有权；更进一步，它从类型层面保证**整棵可达对象图（包含所有嵌套字段）在借用期间完全只读**，编译期静态禁止与任何 `ref mut` 写借用共存。
- **无锁跨任务共享**：冻结后的视图可直接传给纯计算查询函数，或在 `TaskMgr` / `TaskScope` 内配合不可变隔离岛 `FrozenIsland[T]`（通过 `retain()` 零拷贝共享句柄，并在每个任务内用 `with_ref(|root: ref frozen T| { ... })` 借出只读视图）并发读取，全程零锁争用。
- **生命周期边界**：与 `ref T` 一样，`ref frozen T` 属于词法作用域内的临时视图，不能存入结构体字段带出当前作用域（`E0901`），也不得跨越挂起点形成悬垂借用（`E0912`）。

```kova
package example.frozen_read

import std.collections.{Vec}
import std.mem.{FrozenIsland}
import std.sync.{Channel}
import std.task.{SpawnErr, TaskMgr, TaskScope}
import std.time.{Deadline, Duration}

pub struct RouteRule {
    pub path_hash: u64,
    pub weight: i64,
}

pub struct RouteConfig {
    pub version: i64,
    pub fallback_weight: i64,
    pub primary: RouteRule,
}

// 接收 ref frozen RouteConfig：深度只读、零拷贝、无需加锁即可在并发任务间查询
@pure
@no_alloc
@no_suspend
fn match_weight(cfg: ref frozen RouteConfig, target_hash: u64) -> i64 {
    if cfg.primary.path_hash == target_hash {
        return cfg.primary.weight + cfg.version
    }
    return cfg.fallback_weight
}

pub fn parallel_route_lookup(
    mgr: TaskMgr,
    snapshot: FrozenIsland[RouteConfig],
    hashes: []u64,
) -> Result[Vec[i64], SpawnErr] {
    let ch = Channel[i64].new(hashes.len())
    defer ch.destroy()

    let scope = TaskScope.new(mgr, Deadline.after(Duration.from_ms(200)))
    defer scope.destroy()

    for h in hashes {
        let out = ch
        let snap = snapshot.retain()
        let hash_val = h
        scope.spawn(move || {
            defer snap.destroy()
            // with_ref 在词法闭包内借出 ref frozen RouteConfig，全程零拷贝、无 Mutex 锁开销
            let w = snap.with_ref(|cfg: ref frozen RouteConfig| -> i64 {
                return match_weight(cfg, hash_val)
            })
            let _ = out.send(w)
        })?
    }

    scope.join()?

    let mut weights = Vec[i64].try_with_capacity(hashes.len()) catch {
        return Err(SpawnErr.Other)
    }
    while let Some(w) = ch.try_recv() {
        weights.push(w)
    }
    return Ok(move weights)
}
```

如果数据在单线程构建阶段需要逐步组装，可先在 `std.mem.MutIsland[T]` 中构造并修改，完成初始化后调用 `.freeze()` 转为可跨任务 `retain()` 共享的 `FrozenIsland[T]`。

---

## 实践建议

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **超时控制** | 在请求/任务边界创建一次 `Deadline.after(...)` 并向下透传 | 在重试循环或子函数中反复构造新的相对超时导致超时漂移 |
| **任务生命周期** | 一律通过 `TaskScope` 或 `scope` / `par` 派发并等待收口 | 在任意业务函数里直接对全局管理器发射无作用域后台任务 |
| **锁与通信** | 用 `with_lock` 提取状态并立即解锁，锁外再读写 `Channel` | 在 `MutexGuard` / `RwLock` 守卫存活期调用通道或网络 I/O（`E0975`） |
| **多路复用** | 在 `select` 中始终包含 `canceled => ...` 与有界 `tick_ns` | 写出没有 `canceled` 分支的死等 `select` 或忙轮询循环（`W1004`） |
| **重 CPU 计算** | 用 `mgr.offload_cpu`（`@no_suspend` 回调）移交专用 OS 线程池 | 在协作调度工作线程里跑长达数十毫秒的同步纯计算阻塞其他任务 |
