---
title: "并发、网络与 Web"
description: "详解 std.task、std.sync、std.net、std.tls、std.http、std.url、std.resilience 以及 std.wasm / std.web。"
sidebar:
  order: 25
  label: "并发、网络与 Web"
---

Kova 采用**无染色结构化并发（Uncolored Concurrency）**与显式背压原语。任务调度、通道通信与非阻塞网络 I/O 均通过普通函数调用表达，无需在函数签名中区分 `async` 与同步世界。

## `std.task`：结构化并发与任务局部存储

`std.task`（`stable`）确保子任务的生命周期严格受限于父级作用域，杜绝后台孤儿任务泄漏：

- **`TaskScope`**：
  - 构造：`TaskScope.new(mgr: TaskMgr, limit: Deadline) -> TaskScope`
  - 清理：`TaskScope` 是 `@unique` 类型并实现 `Drop`，离开作用域时自动完成清理。需要显式提前销毁时调用消费式 `scope.destroy()`。
  - 核心方法：
    - `spawn(self, move body: once fn() -> void) -> Result[void, SpawnErr]`
    - `try_spawn_permit[Payload](self) -> Result[SpawnPermit[Payload], SpawnErr]`（预留额度后再派生任务）
    - `join(self) -> Result[void, SpawnErr]`、`poll(self) -> bool`、`cancel(self) -> void`
- **排空状态**：`CleanupDrain`（`Drained`、`Pending`）与 `DrainErr`。
- **任务局部上下文**：`Local`、`LocalValue` trait，以及内置访问器 `request_id`、`locale`、`deadline`。

关于无染色并发模型与 Sans-IO TLS 代理的实战设计，参见 [无染色并发](../../systems/13-uncolored-concurrency/)。

## `std.sync`：通道、字节背压与同步原语

`std.sync`（`stable`）提供多维度同步与背压控制：

- **`Channel[T]`**：标准无染色消息通道，配合 `select` 多路复用（`recv(ch)`、`send(ch, val)`、`tick(ms)`）。
- **`ByteBoundedChannel[T]`**：按**字节预算**而非仅按消息条数实施背压的有界通道，防止大载荷消息导致内存飙升。
  - 构造：`ByteBoundedChannel.new(byte_limit: i64) -> ByteBoundedChannel[T]`
  - 清理：`Channel` 与 `ByteBoundedChannel` 都需要由拥有者通过 `defer channel.destroy()` 显式释放。`close()` 会关闭通道，`ByteBoundedChannel` 仍会保留队列中的值供排空。
  - RAII：`ByteReservation` 实现 `Drop`，离开作用域时会自动释放尚未提交的字节预留。
  - 预留-释放协议：`@must_use reserve(self, payload_bytes: ByteSize) -> Result[ByteReservation, ByteChanErr]`、`reserve_until(...)`、`recv(self)`、`recv_until(self, limit: Deadline)`、`release_reservation(self, move reservation: ByteReservation)`。
- **子包**：
  - `std.sync.broadcast`：一对多广播通道（`BroadcastChannel`、`BroadcastReceiver`、`BroadcastErr`）。
  - `std.sync.rwlock`：读写锁（配合 `@sync_lock_guard` 与静态效应检查，严禁跨潜在挂起调用持锁，`E0975`）。

## `std.net`、`std.tls`、`std.http` 与 `std.url`：网络栈

| 模块 | 稳定性 | 核心类型与能力 |
| :--- | :--- | :--- |
| **`std.net`** | `stable` | `TcpListener`、`TcpStream`、`IpAddr`（`Ipv4Addr`/`Ipv6Addr`）、`AddrPort`、`IpPrefix`、`DnsRecordType`（`A`/`Aaaa`/`Caa`/`Cname`/`Any`）、`NetErr` |
| **`std.tls`** | `experimental` | 非阻塞 Sans-IO TLS：`TlsClientConfig`、`TlsServerConfig`、`SharedTlsClientConfig`、`SharedTlsServerConfig`（均需 `defer .destroy()`）、`backend_available()`、`TlsErr` |
| **`std.http`** | `experimental` | `HttpClient`（`get_url`、`post_url`、`post_url_with_timeout`、`get_loopback`、`post_loopback`）、`HttpResponse`、`HttpIncomingResponse`、`HttpClientConn`、`HttpTestClient`、`std.http.hpack`（HPACK 头部压缩）、`std.http.middleware` |
| **`std.url`** | `stable` | `Url`、`QueryParams`、`UrlErr`、`percent_encode`/`percent_decode`、`query_escape`/`query_unescape` |

## `std.resilience`：失败归因与熔断韧性

`std.resilience` 提供结构化的故障传播与熔断归因模型，用于在重试、超时与熔断链路中保留根因上下文：

- 核心类型与常量：`FailureCause`、`CAUSE_CIRCUIT_TRIPPED`、`CAUSE_CIRCUIT_OPEN`、`CAUSE_ATTEMPT_FAILED`。
- 上下文查询：`current_failure_cause()`、`current_failure_related_occurrence_id()`。

## `std.wasm` 与 `std.web`：Wasm 与浏览器宿主运行时

当使用 `kova build --target=wasm32-...` 构建前端或边缘计算产物时，这两个目录提供配套的宿主桥接层（非 Kova 源码导入包）：

- **`std.wasm`（`loader/`）**：包含单块与分层 Wasm 模块加载器、按需预取调度器、ABI 桥接器与跟踪录制器，配合 `kova wasm pack-base` 与 `--wasm-chunks=layered` 使用。
- **`std.web`**：提供 ESM 模块运行时（`esm_runtime.mjs`）、宿主异步运行时桥接（`host_async_runtime.mjs`）以及诊断侧车（`diag_runtime_sidecar.mjs`）。
