---
title: "第 14 章：无染色结构化并发"
description: "理解 Kova 为什么拒绝 async/await 函数染色，掌握普通函数默认可挂起模型、std.task 结构化任务作用域、Channel[T]、select 多路复用，以及取消传播与单调 Deadline 超时。"
sidebar:
  label: "14　无染色结构化并发"
  order: 14
---

在主流系统与服务端语言中，并发往往意味着一道无法愈合的裂缝：要么像 Go 一样把调度器、堆逃逸和全局垃圾回收深度绑定，牺牲零成本与确定性内存管理；要么像 Rust、TypeScript、Python 一样引入 `async`/`await`，将整个标准库与生态撕裂成「同步函数（蓝函数）」与「异步函数（红函数）」两个互不兼容的世界。

Kova v0.5.0 选择了第三条路：**无染色结构化并发（Uncolored Structured Concurrency）**。语言里**没有 `async`/`await` 关键字，也没有 `gen`/`yield` 生成器语法**。普通函数默认允许挂起，高确定性热路径则通过 `@no_suspend` 反向声明「永不挂起」。所有并发任务都受限于词法作用域 `TaskScope` 与显式 `TaskMgr`，配合基于绝对单调时钟的 `Deadline` 与协作式取消传播，从根源上消灭孤儿协程与超时漂移。

---

## 14.1 为什么没有 `async`/`await`

「函数染色问题（What Color Is Your Function?）」在工程上的代价远不止多敲几个关键字：

1. **生态双倍维护**：同一个 `Reader`、同一个高阶函数（如 `map`、`retry`、事务包装器），在染色语言里必须维护同步与异步两套 trait 和两套实现。
2. **局部修改引发全局传染**：当一个深层辅助函数从读内存改为读网络或查缓存时，整条调用链的签名全部要加上 `async`，所有调用点都要补上 `.await`，高阶回调边界甚至要重构为 `Pin[Box[Future]]`。
3. **Agent 与重构的高摩擦**：无论是人类开发者还是 AI Agent，在跨数十个文件传播 `async` 标记、处理 `Send + 'static` 生命周期擦除时，都会消耗大量上下文预算在「机械染色」而非业务逻辑上。

Kova 的翻转设计非常直接：

- **默认态 = 可挂起（Suspendable）**：任何普通 `fn` 都可以在内部直接调用 I/O、等待 `Channel[T]` 或执行 `select`，无需特殊语法修饰。
- **反转约束 = `@no_suspend`**：只有当一段代码**绝不能**在运行中途交出控制权（例如持锁临界区、C ABI 回调、底层原子算法、CPU 密集型 offload 闭包或实时中断路径）时，才显式标注 `@no_suspend`。
- **双模式协程降低（`--coro-mode`）**：编译器在后端支持 `auto`、`stackful` 与 `stackless` 三种降低策略（通过 `--coro-mode=auto|stackful|stackless` 或环境变量 `KOVA_CORO_MODE` 控制），同时在语义分析与 KIR 验证阶段静态拦截「跨挂起点持有非法借用（`E0912`）」与「持同步锁期间挂起（`E0975`）」。

:::tip[为什么「反向约束」更好用？]
在真实的后端与工具链代码里，90% 的业务函数都可能触发 I/O 或等待协调；只有不到 10% 的底层内核与临界区需要「绝对不可挂起」。把绝大多数函数的默认态设为零语法开销，把少数强约束显式标注为 `@no_suspend`，符合 Kova 「常见路径最简、关键边界显式」的原则。
:::

---

## 14.2 `std.task`：`TaskMgr` 与结构化 `TaskScope`

Kova 的并发底座位于 Tier 1 标准库 `std.task`。与隐式全局运行时不同，Kova 坚持**显式执行能力**与**运行时独占调度策略**（用户不可注入 `pick_next` 调度钩子，调度公平性、进展性与局部性由运行时统一保障；应用程序通过有界容量、显式 `TaskMgr` 与许可令牌表达准入与背压）。

### `TaskMgr`：显式虚拟线程管理器

`TaskMgr` 负责托管工作线程与虚拟任务配额，提供三种构造方式：

- `TaskMgr.new(workers)`：等价于 `TaskMgr.isolated(workers, 0)`。`workers == 0` 时采用宿主默认核数，`max_tasks == 0` 表示不设上限。
- `TaskMgr.isolated(workers, max_tasks)`：创建独立的多线程工作池，并将同时活跃任务数限制在 `max_tasks` 以内（超出时 `spawn` 返回 `Err(SpawnErr.Overloaded)`）。
- `TaskMgr.local(max_tasks)`：创建单线程局部管理器，任务仅在创建线程调用 `join` 时被推进，非常适合确定性测试、单线程事件循环或无跨线程竞争的本地并发。

此外，`TaskMgr` 还提供几个关键操作：

- `mgr.spawn(move || { ... })`：直接派发一个无参闭包 `TaskEntry`（即 `fn() -> void`），返回 `Result[void, SpawnErr]`。
- `mgr.try_spawn_permit[Payload]()`：两阶段预留任务槽位，返回 `@unique` 线性令牌 `SpawnPermit[Payload]`；预留成功后通过 `permit.spawn_with_permit(move || { ... })` 提交，绝不会在移动 `@unique` 资源后因过载而丢失所有权。
- `mgr.offload_cpu[T](body: @no_suspend fn() -> T)`：把纯 CPU 密集型计算卸载到独立的 OS 线程池，避免阻塞协作式任务调度器；调用方等待结果，回调签名强制 `@no_suspend`。
- `mgr.join_until(limit: Deadline) -> Result[void, TaskErr]`：以绝对单调截止时间等待管理器任务完成，清晰区分 `TaskErr.Timeout` 与 `TaskErr.Canceled`。
- `mgr.destroy()`：销毁管理器（必须在所有依附于它的 `TaskScope` 销毁之后调用一次）。

### `TaskScope`：词法绑定的结构化并发

孤儿任务（fire-and-forget）是资源泄漏、悬垂引用和难以关闭服务的头号元凶。在生产代码中，应当优先使用 `TaskScope` 而不是裸 `TaskMgr.spawn`：

```kova
package example.fanout

import std.collections.{Vec}
import std.sync.{Channel}
import std.task.{SpawnErr, TaskMgr, TaskScope}
import std.time.{Deadline, Duration}

pub fn fetch_all_scores(mgr: TaskMgr, ids: []i64) -> Result[Vec[i64], SpawnErr] {
    let out = Channel[i64].new(ids.len())
    defer out.destroy()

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

    // 关闭准入并等待全部子任务结束（或超时 / 取消）
    scope.join()?

    let mut scores = Vec[i64].try_with_capacity(ids.len()) catch {
        return Err(SpawnErr.Other)
    }
    while let Some(v) = out.try_recv() {
        scores.push(v)
    }
    return Ok(scores)
}
```

`TaskScope` 的三条铁律：

1. **截止时间自动取严**：`TaskScope.new(mgr, limit)` 会把显式 `limit` 与当前任务的继承截止时间合并，永远取**更早的非零截止时间**（即使传入 `Deadline.none()`，也不会突破父作用域的截止边界）。
2. **显式收口**：`scope.join()` 会先关闭新任务准入，再等待所有已派发子任务退出；若超时返回 `Err(SpawnErr.TimedOut)`，若被取消返回 `Err(SpawnErr.Canceled)`。
3. **自动取消传播**：调用 `scope.cancel()`（或在 `scope` 超时/退出时），作用域内所有子任务都会收到取消信号，任何正在挂起等待 `Channel`、`Completion` 或 `select` 的子任务都会被立即唤醒。

---

## 14.3 `Channel[T]`、`SendPermit[T]` 与 `Oneshot[T]`

`std.sync` 提供了面向无染色协程的协作式同步原语，其中最核心的是有界类型化通道 `Channel[T]`。

### 基础收发与关闭语义

```kova
import std.sync.{Channel, SyncErr}

fn pipeline_step(input: Channel[String], output: Channel[i64]) -> Result[void, SyncErr] {
    while true {
        let msg = input.recv() catch err {
            if err == SyncErr.Closed {
                return Ok(void)
            }
            return Err(err)
        }
        output.send(msg.len())?
    }
    return Ok(void)
}
```

需要注意 `Channel[T]` 的所有权与关闭模型：

- `Channel[T].new(capacity)` 创建一个带所有权标记（`owned: true`）的通道；值拷贝后传给子任务的副本共享底层句柄，但**只有创建者可以调用 `destroy()`**。
- `close()` 拒绝后续所有发送与预留，并允许队列中已有元素以及已签发的 `SendPermit[T]` 完成投递，之后接收方 `recv()` 会观测到 `Err(SyncErr.Closed)`。
- `try_recv()` 是非阻塞尝试，返回 `Option[T]`。
- `SyncErr` 严格区分 `Closed`、`Timeout`、`Canceled`、`Empty` 与 `Other`，不会把取消和超时混为一谈。

### 零丢失两阶段背压：`SendPermit[T]`

当你试图通过通道发送一个 `@unique` 线性资源（如文件句柄、拥有堆内存的缓冲或不可复制的票据）时，如果直接 `ch.send(move item)` 却因通道关闭或超时失败，谁来回收或重试 `item`？

`Channel[T].reserve()` / `reserve_deadline(limit)` 给出了最干净的答案：

```kova
import std.sync.{Channel, SendPermit, SyncErr}
import std.time.{Deadline, Duration}

@unique
pub struct JobPacket {
    pub id: i64,
}

impl JobPacket {
    pub fn destroy(move self) -> void {
        let JobPacket { id: _ } = move self
    }
}

pub fn submit_packet(ch: Channel[JobPacket], move pkt: JobPacket) -> Result[void, (SyncErr, JobPacket)] {
    let limit = Deadline.after(Duration.from_ms(100))
    let permit: SendPermit[JobPacket] = ch.reserve_deadline(limit) catch err {
        // 预留失败时，pkt 从未被移动，完整归还给调用方
        return Err((err, move pkt))
    }
    // permit.send 是 @no_suspend + @no_alloc 且不可失败的
    permit.send(move pkt)
    return Ok(void)
}
```

`SendPermit[T]` 同时标注了 `@unique` 与 `@must_use("send or abort the permit")`。它的 `send(move self, value: T)` 与 `abort(move self)` 都是 `@no_suspend` 且 `@no_alloc` 的确定性操作——背压等待完全发生在持有资源转移之前，从而实现真正的「取消安全（Cancel-Safe）」发送。

### 一次性通道与协作同步件

除 `Channel[T]` 之外，`std.sync` 还提供：

- **`Oneshot[T]`**：单槽位一次性通道（`Oneshot[T].new()`），确保至多一次成功发送，常用于请求-响应回传。
- **`Semaphore`**：协作式信号量（`Semaphore.new(permits)`、`acquire()`、`release()`），用于限制并发度。
- **`Completion`**：一次性完成事件（`Completion.new()`、`complete()`、`wait()`、`wait_deadline(limit)`）。
- **协作式互斥与读写锁**：用于跨挂起保护共享状态；若是短临界区同步锁守卫，则受第 15 章介绍的局部 `@no_suspend` 编译器护栏保护。

---

## 14.4 `select` 多路复用与公平性

当一个任务需要同时监听多个通道、定时器以及取消事件时，Kova 提供原生语言级表达式 `select`：

```kova
import std.sync.{Channel, SyncErr}
import std.task.{is_canceled}

pub enum PollOutcome {
    FromLeft(i64),
    FromRight(i64),
    Ticked,
    Stopped,
}

pub fn multiplex_once(left: Channel[i64], right: Channel[i64]) -> PollOutcome {
    return select {
        res = recv(left) => {
            match res {
                Ok(v) => PollOutcome.FromLeft(v),
                Err(_) => PollOutcome.Stopped,
            }
        },
        res = recv(right) => {
            match res {
                Ok(v) => PollOutcome.FromRight(v),
                Err(_) => PollOutcome.Stopped,
            }
        },
        tick_ns(50_000_000) => PollOutcome.Ticked,
        canceled => PollOutcome.Stopped,
    }
}
```

### `select` 的编译期与运行期契约

1. **静态类型与结构检查**：
   - `select` 至少包含一个分支（否则报 `E0850`）。
   - `recv(ch)` / `send(ch, val)` 的操作数必须是 `std.sync.Channel[T]`（否则报 `E0851`），发送载荷必须匹配通道元素类型（否则报 `E0852`）。
   - `tick_ns(ns)` 的时长参数必须是整数类型（否则报 `E0853`）。
   - 所有分支必须产出兼容的结果类型（否则报 `E0854`）。
2. **就绪分支独立轮转（防饥饿）**：当多个分支同时就绪时，每个 `select` 站点维护独立的轮转游标，不会永远偏向第一个分支导致后续分支饥饿。
3. **反忙等与取消 Lint（`W1004`）**：如果在循环中的 `select` 既没有 `canceled` 分支又存在可能造成忙等的模式，`kova lint` 会触发 `W1004`（`select_missing_cancel_or_busy_spin`）提醒你补全取消处理。

:::caution[识别无意的串行挂起（`W1212`）]
在无染色语法下，由于调用点没有 `.await` 视觉标记，开发者有时会在循环或相邻语句中写出本可以并发执行却被串行阻塞的挂起调用。Kova 编译器专门提供了 `kova check --warn-serial-suspend`（以及 lint 规则 `W1212` / `accidental_serial_suspend`），用于静态识别彼此独立却顺序挂起的调用对，提示改用 `TaskScope` 扇出并发。
:::

---

## 14.5 取消传播与单调 `Deadline`

在分布式与系统服务中，最隐蔽的故障之一是**超时漂移**：上游请求给了 200ms 预算，内部重试 3 次，每次重试都重新按「相对 200ms」计算，结果单次请求实际卡住 600ms，最终雪崩。

Kova 标准库设计宪章为此定下了一条硬性契约：**全链路统一传递绝对单调截止时间 `std.time.Deadline`**。

### `Deadline` 与 `Instant`

`std.time.Deadline` 是一个 `@repr(.transparent)` 包装的单调纳秒时间戳（`0` 保留给 `Deadline.none()`，表示无显式上限）：

```kova
import std.time.{Deadline, Duration, Instant}

pub fn deadline_demo() -> bool {
    // 在 API 入口计算一次绝对截止时间
    let start = Instant.now()
    let limit = Deadline.after(Duration.from_ms(250))

    // 之后在所有重试、子作用域与 I/O 中原样透传 limit，绝不重置
    if limit.expired() {
        return false
    }

    let _elapsed = start.elapsed_ns()
    return true
}
```

### 取消检查与 I/O 边界

- **查询取消状态**：在纯计算循环或阶段切换点，调用 `std.task.is_canceled()` 检查当前任务是否已被父 `TaskScope` 或上游取消。
- **单调错误分层**：无论在 `std.task`、`std.sync` 还是 `std.io` / `std.net` 中，**超时（`Timeout`）**与**取消（`Canceled`）**永远与**流结束（`EOF`）**、**底层 I/O 错误（`IoFailed`）**及**内存耗尽（`OutOfMemory`）**保持独立枚举变体，绝不折叠成模糊的 `-1` 或通用错误字符串。
- **部分进展不重置 Deadline**：像 `io.read_exact(reader, dst)` 与 `io.write_all(writer, src)` 这类循环推进函数，在面对短读（short read）或短写（short write）继续读取剩余后缀时，会始终沿用同一个绝对 `Deadline`，绝不会在每次收到 1 字节后偷偷刷新超时计时器。

---

## 本章小结

- Kova 彻底移除了 `async`/`await` 与 `gen`/`yield`：普通函数默认可挂起，只有明确禁止挂起的热路径与临界区才使用 `@no_suspend`。
- 所有并发任务通过显式 `TaskMgr` 与词法绑定的 `TaskScope` 管理，取消与 `Deadline` 沿作用域树向下自动收紧。
- `Channel[T]` 搭配 `@unique` 线性 `SendPermit[T]` 实现了取消安全的两阶段背压发送；原生 `select` 表达式内置公平轮转和编译期类型检查。
- 在下一章，我们将深入 Kova 的静态效应系统与 18/18 冻结公开注解，看看编译器如何在零运行时开销下静态验证 `@pure`、`@no_alloc`、`@no_suspend` 以及持锁禁挂起护栏。
