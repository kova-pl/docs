---
title: "无染色并发与结构化任务"
description: "掌握 Kova 无染色（Uncolored）并发模型：TaskMgr、TaskScope 结构化并发、Channel 与 SendPermit 背压、select 多路复用、Deadline 以及非阻塞 Sans-IO TLS。"
sidebar:
  order: 13
  label: "无染色并发"
---

传统异步语言往往将函数分裂为“同步”和“异步”两种颜色（`async` / `await`），导致库代码被迫复制两套接口。Kova 采用**无染色并发（Uncolored Concurrency）**：普通函数在运行时调度器上天然支持协作式挂起，无需在调用链每一层传播 `async` 关键字；只有需要硬性禁止挂起的热路径或临界区才通过静态效应（如 `@no_suspend`）加以约束。

---

## 1. 结构化并发：`TaskMgr`、`TaskScope` 与 `Deadline`

在 Kova 中，并发任务不允许脱离父作用域“野蛮逃逸”。所有子任务都必须归属于某个 `TaskMgr` 或带有边界的 `TaskScope`：

- **`TaskMgr`**：管理底层工作线程池与任务调度器（`TaskMgr.new(workers)` 或 `TaskMgr.isolated(workers, max_tasks)`），使用 `defer tasks.destroy()` 回收。
- **`TaskScope`**：绑定 `TaskMgr` 与截止时间 `Deadline`，确保离开作用域前所有子任务要么完成、要么被取消并排空（`join()` / `cancel()` / `destroy()`）。

```kova
import std.task.{TaskMgr, TaskScope, Deadline}
import std.time.{Duration}

fn run_workers() -> i64 {
    let mgr = TaskMgr.new(2)
    defer mgr.destroy()

    let limit = Deadline.after(Duration.from_millis(500))
    let scope = TaskScope.new(mgr, limit)
    defer scope.destroy()

    let _ = scope.spawn(|| -> void {
        // 子任务逻辑
    })

    let _ = scope.join()
    return 0
}
```

### `Deadline`：传播超时预算

`Deadline` 将绝对或相对时间预算沿调用链向下传递。当上游设定了 `Deadline.after(...)` 后，下游的通道接收（`recv_until`）、网络读写和 TLS 握手都共享同一个超时边界，避免局部重试叠加出雪崩延迟。

---

## 2. 通道与背压：`Channel`、`ByteBoundedChannel` 与 `SendPermit`

Kova 标准库 `std.sync` 提供两类核心有界通道：

1. **`Channel[T]`**：按元素容量限制的有界通道（`Channel[T].new(capacity)`），支持阻塞/挂起收发（`send` / `recv`）和非阻塞尝试（`try_recv`）。
2. **`ByteBoundedChannel[T]`**：按**字节预算**限制的有界通道（`ByteBoundedChannel.new(byte_limit)`），专用于大小不均的网络帧或日志块，防止大消息绕过条数限制耗尽内存。

### 两阶段零拷贝背压：`SendPermit`

对于高吞吐流水线，如果先在堆上构造完大对象再发现通道已满，会白白浪费分配与序列化开销。`Channel` 和 `ByteBoundedChannel` 支持**先申请许可（`reserve`），拿到 `@unique` 线性令牌后再发送**：

```kova
import std.sync.{Channel, SendPermit}

fn send_with_permit(ch: Channel[i64], val: i64) -> void {
    // 1. 预先预留槽位，获取 @unique SendPermit
    if let Ok(permit) = ch.try_reserve() {
        // 2. 槽位已锁定，此时 send 不会阻塞或失败
        permit.send(val)
    }
}
```

同样，`ByteBoundedChannel.reserve(payload_bytes)` 返回 `@must_use Result[ByteReservation, ByteChanErr]`，确保发送方在构造负载之前就先拿到字节配额；若决定放弃发送，可通过 `release_reservation(move reservation)` 归还配额。

---

## 3. 多路复用：`select`

当任务需要同时等待多个通道事件、定时器或取消信号时，Kova 提供一等语法 `select { ... }`：

```kova
import std.sync.{Channel, SyncErr}

fn poll_next(ch: Channel[i64]) -> i64 {
    return select {
        val = recv(ch) => {
            val catch {
                return -1
            }
        },
        tick_ns(5_000_000) => 0,
        canceled => -2,
    }
}
```

`select` 支持的分支包括：
- `val = recv(ch) => { ... }`：等待通道接收就绪；
- `send(ch, expr) => { ... }`：等待通道发送就绪；
- `tick_ns(ns) => { ... }`：纳秒级超时分支（例如 `tick_ns(0)` 可实现立即轮询）；
- `canceled => { ... }`：响应当前 `TaskScope` 或父任务的取消信号。

:::tip[为什么使用 `tick_ns`？]
Kova 统一使用显式纳秒时间单位（`tick_ns`），避免毫秒/微秒单位混淆造成的定时偏差。
:::

---

## 4. 非阻塞 Sans-IO TLS（`std.tls`）

在异步或事件驱动网络编程中，传统的阻塞式 TLS 库会霸占 OS 线程，或要求把整个 Socket 生命周期完全移交给第三方黑盒。Kova 的 `std.tls` 采用**非阻塞 Sans-IO 状态机与预备配置分离**的设计：

1. **配置预备与共享**：`TlsClientConfig.new(hostname).with_ca(ca).prepare()` 或 `TlsServerConfig.new(cert, key).prepare()` 将证书解析、ALPN 协议列表编译为不可变共享配置（`SharedTlsClientConfig` / `SharedTlsServerConfig`），多个连接通过 `.share()` 零拷贝复用，退出时 `defer cfg.destroy()`。
2. **受控握手与截止时间**：`TlsStream.connect_prepared(stream, cfg.share(), deadline_ns)` 与 `TlsStream.accept_prepared(...)` 直接接入 Kova 的非阻塞调度器与 `Deadline`，在等待网络 I/O 时自动让出执行权（协作式挂起）而**不阻塞 OS 线程**。
3. **显式收发与优雅关闭**：通过 `send_bytes` / `recv_bytes` 与 `close_with_deadline(deadline_ns)` 完成加密数据流控制。

这种设计使 Kova 的 TLS 代理与高并发服务器既能保持直线型的同步代码可读性，又具备异步非阻塞 I/O 的高吞吐与低内存占用。

---

## 下一步

- 下一章：[静态效应与实时约束](../14-static-effects/) —— 学习 `@pure`、`@no_alloc`、`@no_suspend`、`@io` 与持锁挂起检测（`E0975`）。
