---
title: "std.sync — 通道、互斥锁、读写锁与并发协调原语"
description: "Kova v0.5.0 std.sync 标准库参考：Channel/SendPermit/Oneshot、ByteBoundedChannel、Broadcast、Mutex/RwLock、PermitPool、Watch/SingleFlight，以及 @no_suspend 与 E0975 持锁禁挂起规则。"
sidebar:
  order: 22
---

`std.sync` 为 Kova 无染色协程与多线程调度器提供载体感知（carrier-aware）的同步原语：通道等待与锁竞争会自动在虚拟任务级别协作式挂起并响应结构化取消，而非死锁 OS 线程；同时编译器配合 `@sync_lock_guard` 与 `@no_suspend` 静态拦截持锁跨挂起错误（`E0975`）。

- **主包与子包**：
  - `std.sync`：`Channel[T]`、`SendPermit[T]`、`Oneshot[T]`、`ByteBoundedChannel[T]`、`PermitPool`、`Mutex[T]`、`RwLock` 底层守卫、`Semaphore`、`Completion`、`Once`、`WaitGroup`、`Watch[T]`、`SingleFlight[V]`
  - `std.sync.broadcast`：`Broadcast[T]`、`Receiver[T]`、`BroadcastErr`（有界多播）
  - `std.sync.rwlock`：`RwLock[T]`、`ReadGuard[T]`、`WriteGuard[T]`、`UpgradableReadGuard[T]`、`RwLockErr`、`RwLockSnapshot`（FIFO 公平可升级读写锁）
- **常用导入**：
  ```kova
  import std.sync.{
      SyncErr, Channel, SendPermit, Oneshot,
      ByteBoundedChannel, ByteReservation, ByteChanErr,
      PermitPool, PermitLease, PermitErr,
      Mutex, MutexGuard, Semaphore, Completion, Once, WaitGroup,
      Watch, WatchUpdate, SingleFlight, FlightResult,
  }
  import std.sync.rwlock.{RwLock, ReadGuard, WriteGuard, UpgradableReadGuard, RwLockErr}
  import std.sync.broadcast.{Broadcast, Receiver, BroadcastErr}
  ```
- **API 速查**：`kova query std.sync --json`、`kova query std.sync.rwlock --json`

---

## 核心原语总览

### 通道与配额背压

| 类型 | 特性 / 注解 | 释放与背压契约 |
| --- | --- | --- |
| `Channel[T]` | 有界类型化通道 | 拷贝共享句柄，最终调用 `destroy(self)`；支持 `reserve()` 返回 `@unique` `SendPermit[T]` 做两阶段无失败提交 |
| `SendPermit[T]` | `@unique` `@must_use` | `@no_alloc @no_suspend`；必须消费：`send(move self, value)`、`abort(move self)` 或 `close(move self)` |
| `Oneshot[T]` | 单次结果通道 | 用于一次性请求-响应，`destroy(self)` 释放 |
| `ByteBoundedChannel[T]` | 按**字节总配额**限流的通道 | 防止大包小数量撑爆内存；支持 `try_reserve_bytes` / `reserve` / `reserve_until` 返回 `@unique` `ByteReservation`，或 `send_sized` 一步发送；错误码 `ByteChanErr` 含 `OverByteQuota(HOLD_REASON_BYTE_QUOTA_FULL)` |
| `Broadcast[T]` / `Receiver[T]` | `std.sync.broadcast` 多播环形缓冲 | 慢消费者落队时收到 `Err(BroadcastErr.Lagged(skipped))`；需调用 `destroy(self)` 归还引用计数 |
| `PermitPool` / `PermitLease` | 全局并发配额池 | 限制同时在飞（in-flight）的许可数；`PermitLease` 为 `@unique`，释放需调用 `release(move self, now_mono_ns)` 或 `destroy(move self)` |

### 锁与协调器

| 类型 | 特性 / 注解 | 使用与释放语义 |
| --- | --- | --- |
| `Mutex[T]` / `MutexGuard[T]` | 互斥保护槽位（`MutexGuard` 为 `@unique`） | 优先用 `with_lock(move |mut v| { ... })` / `get()` / `set()` / `update()`；显式持有的 `MutexGuard` 必须用 `destroy(move self)` 释放 |
| `RwLock[T]` | `std.sync.rwlock` FIFO 公平读写锁 | 提供闭包快捷方法 `with_read` / `with_write`，以及可移动守卫 `ReadGuard[T]`、`WriteGuard[T]`、`UpgradableReadGuard[T]`（均为 `@unique`） |
| `SyncRwLockWriteGuard` | `@sync_lock_guard` | 标记持锁守卫在词法存活期内禁止挂起（`E0975`），支持 `@no_alloc @no_suspend` `unlock(mut self)` |
| `Once` | 单次初始化原语 | `call_once(self, f)` 保证 `f` 至多执行一次，其余调用方等待其完成 |
| `WaitGroup` | 任务计数屏障 | `add(delta)`、`done()`、`wait()`；需调用 `destroy(self)` |
| `Semaphore` / `Completion` | 信号量与单次完成事件 | `Completion` 支持 `wait_deadline(Deadline)` |
| `Watch[T]` / `SingleFlight[V]` | 状态广播与热点请求合并 | `Watch` 保存最新版本号与值；`SingleFlight.do_call(key, work)` 合并同 `key` 并发计算（`FlightResult.shared == true` 表示复用了在飞结果） |

---

## 常用方法速查与 `@no_suspend` / `E0975` 锁规则

### `Channel[T]` 与 `ByteBoundedChannel[T]`

| 方法 | 签名 | 说明 |
| --- | --- | --- |
| `Channel.new` | `pub fn new(capacity: i64) -> Channel[T]` | 创建容量为 `capacity` 的有界通道 |
| `Channel.reserve` / `reserve_deadline` | `pub fn reserve(self) -> Result[SendPermit[T], SyncErr]` | 预留发送槽位（适合搭配 `select` 或不可丢弃的 `@unique` 值） |
| `Channel.send` / `recv` / `try_recv` | `send(self, value: T)`、`recv(self) -> Result[T, SyncErr]`、`try_recv(self) -> Option[T]` | 阻塞挂起或非阻塞收发 |
| `ByteBoundedChannel.new` | `pub fn new(byte_limit: i64) -> ByteBoundedChannel[T]` | 按字节配额建通道 |
| `ByteBoundedChannel.reserve` / `reserve_until` | `pub fn reserve_until(self, payload_bytes: i64, limit: Deadline) -> Result[ByteReservation, ByteChanErr]` | 预留字节配额并在截止时间前等待 |
| `ByteBoundedChannel.send` / `send_sized` | `send(self, move reservation, value)` / `send_sized(self, payload_bytes, value)` | 凭配额零阻塞投递或直接按字节大小发送 |
| `ByteBoundedChannel.snapshot` | `pub fn snapshot(self) -> ByteChanSnapshot` | 读取 `used_bytes`、`reserved_bytes`、`high_water_bytes`、`live_reservations` 等背压指标 |

### `RwLock[T]` 与守卫（`std.sync.rwlock`）

| 方法 | 签名 | 说明 |
| --- | --- | --- |
| `RwLock.new` | `pub fn new(move initial: T) -> RwLock[T]` | 创建公平读写锁 |
| `with_read` / `with_write` | `pub fn with_read[R](self, f: fn(T) -> R) -> Result[R, RwLockErr]` 等 | **推荐模式**：在无挂起闭包内读取或修改受保护值，自动加锁与解锁 |
| `read` / `read_until` / `try_read` | `read(self) -> Result[ReadGuard[T], RwLockErr]` 等 | 获取共享读守卫 |
| `write` / `write_until` / `try_write` | `write(self) -> Result[WriteGuard[T], RwLockErr]` 等 | 获取独占写守卫（与读者及其他写者互斥） |
| `upgradable_read` / `try_upgradable_read` | `upgradable_read(self) -> Result[UpgradableReadGuard[T], RwLockErr]` | 获取可升级读守卫（全锁同时至多存在 1 个可升级读者） |
| `UpgradableReadGuard.upgrade` | `pub fn upgrade(move self) -> Result[WriteGuard[T], RwLockErr]` | 优先于后续排队者升级为写守卫（另有 `upgrade_until` / `try_upgrade`） |
| `WriteGuard.downgrade` | `pub fn downgrade(move self) -> ReadGuard[T]` | 原子降级为共享读守卫而不释放排他权 |
| `WriteGuard.poison` | `pub fn poison(move self) -> void` | 标记锁已中毒并释放写权（后续访问返回 `Err(RwLockErr.Poisoned)`） |

### 持锁不可挂起规则（`E0975` 与 `@no_suspend`）

在 Kova 编译器中，标注了 `@sync_lock_guard` 的守卫在词法作用域存活期间**严禁调用任何可挂起函数**（例如 `Channel.recv`、`TcpStream.read`、`TaskScope.join`），否则在静态分析阶段直接报错 **`E0975`**；此外，即便对于普通 `MutexGuard` / `RwLock` 守卫，也应把临界区限制在**纯内存、`@no_suspend` 的最小代码块 `{ ... }`** 中：
- 持锁期间挂起不仅会阻碍同一调度器上的其他虚拟任务，还极易与通道背压形成分布式/协程级死锁。
- 正确做法是：**先在窄作用域或 `with_lock` / `with_write` 中拷贝或提取所需状态并立即释放守卫，再执行 I/O 或通道通信**。

---

## 实战代码范例

### 范例 1：`Mutex.with_lock` 与 `RwLock` 窄临界区协作（绝不跨挂起点持锁）

```kova
package example.sync_locks

import std.sync.{Channel, Mutex, SyncErr}
import std.sync.rwlock.{RwLock, RwLockErr}

pub fn publish_if_changed(
    cache: RwLock[i64],
    counter: Mutex[i64],
    out: Channel[i64],
    candidate: i64,
) -> Result[bool, RwLockErr] {
    // 1. 在窄作用域持有 UpgradableReadGuard 检查并按需升级写入，不跨越通道 send 挂起
    let updated = {
        let up = cache.upgradable_read()?
        if up.get() == candidate {
            (move up).release()
            false
        } else {
            let wg = (move up).upgrade()?
            wg.set(candidate)
            (move wg).release()
            true
        }
    }

    if !updated {
        return Ok(false)
    }

    // 2. 通过 with_lock 快速更新计数器，闭包返回即解锁
    let seq = counter.with_lock(|mut n| -> i64 {
        n += 1
        return n
    })

    // 3. 所有锁均已释放，安全执行可能挂起的通道发送
    let _ = out.send(seq) catch { return Ok(true) }
    return Ok(true)
}
```

### 范例 2：`ByteBoundedChannel` 按字节配额做流控发送

```kova
package example.sync_byte_chan

import std.bytes.{Bytes}
import std.sync.{ByteBoundedChannel, ByteChanErr}
import std.time.{Deadline, Duration}

pub fn enqueue_payload(ch: ByteBoundedChannel[Bytes], payload: Bytes) -> Result[void, ByteChanErr] {
    let size = payload.len()
    let limit = Deadline.after(Duration.from_ms(200))

    // 先申请字节配额，避免在等待配额期间丢失所有权
    let reservation = ch.reserve_until(size, limit) catch err {
        payload.destroy()
        return Err(err)
    }

    ch.send(move reservation, payload) catch err {
        // send 若失败会内部处理配额释放；payload 视需要回收
        return Err(err)
    }
    return Ok(void)
}
```

---

## 工程注意事项与常见陷阱

1. **严禁持锁跨越挂起点（`E0975` / 死锁风险）**：任何 `@sync_lock_guard` 守卫在作用域内触发可挂起操作都会被编译器直接以 `E0975` 拒绝；对于 `MutexGuard` 和 `RwLock` 守卫，也必须坚持「拿锁 -> 纯内存读写 -> 立即 `release`/`destroy` -> 再做 I/O」的规范。
2. **两阶段预留配合 `select` / `@unique` 值**：直接调用 `Channel.send` 若在超时或取消时失败，调用方可能难以在复杂控制流中追踪所有权；先 `reserve()` 得到 `@unique SendPermit[T]`，成功后再用 `@no_alloc @no_suspend` 的 `permit.send(move value)` 提交，或调用 `permit.abort()` 退回槽位。
3. **`Broadcast[T]` 的 `Lagged` 错误不是通道关闭**：当生产者写入速度超过慢速接收者时，`Receiver.recv()` 会返回 `Err(BroadcastErr.Lagged(missed_count))`，同时游标自动跳到最新可用数据；接收循环应匹配 `Lagged` 记录监控后继续读取，仅在 `BroadcastErr.Closed` 时退出。
4. **销毁共享句柄的时机**：`Channel`、`Mutex`、`RwLock`、`Watch`、`WaitGroup`、`PermitPool` 的值拷贝共享同一份底层状态，只应在确保所有生产者和消费者任务都已经 join 退出的最外层调用一次 `destroy()`。
