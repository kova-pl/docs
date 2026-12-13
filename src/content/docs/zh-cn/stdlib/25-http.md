---
title: "std.http：HTTP/1.1 服务端、客户端、路由、SSE、WebSocket 与 HPACK"
description: "Kova v0.5.0 实验性标准库 std.http 参考手册：HttpServer/HttpsServer、优雅停机、HttpClientConn、HttpRouter 路由与中间件、SSE 流、WebSocket 帧编解码与 HPACK。"
sidebar:
  order: 26
---

`std.http` 是 Kova v0.5.0 面向有界内存与高可靠网络服务的 HTTP/1.1 全栈实验包，内置保活服务器、并发优雅停机、客户端连接、流式/分块体读写、路由器与中间件链、Server-Sent Events（SSE）、WebSocket 帧编解码器，以及子包 `std.http.hpack`（RFC 7541）。

> **稳定性提示（`W0113`）**：`std.http`（含 `std.http.hpack`、`std.http.middleware`）属于**实验性标准库（`STD_EXPERIMENTAL`）**。导入时会产生 `W0113` 提示，可通过 `@allow(experimental, reason: "...")` 显式确认。

## 模块定位与导入方式

```kova
@allow(experimental, reason: "std.http service and client")
import std.http.{
    HttpServer,
    HttpsServer,
    ServerShutdown,
    HttpKeepAliveConn,
    HttpClientConn,
    HttpClient,
    HttpRouter,
    HttpRequest,
    HttpResponse,
    HttpLimits,
    HttpTimeouts,
    HttpErr,
}
import std.http.{SseEvent, SseStream, SseReader, WsFrame, WsOpcode, WsErr, ws_decode_frame, ws_encode_frame}
import std.http.hpack.{HpackEncoder, HpackDecoder, HeaderField, HpackErr}
```

> 使用 `kova query std.http --json` 或 `kova query std.http.hpack --json` 获取完整类型定义与底层 `wire`/`parse` 接口细节。

---

## 核心类型、Trait 与错误枚举

### 1. 服务端、客户端与连接管理

| 类型 / 枚举 | 定位 | 关键字段 / 变体 | 生命周期与所有权 |
| --- | --- | --- | --- |
| `HttpServer` / `HttpsServer` | HTTP / HTTPS 监听服务 | `limits: HttpLimits` 等 | `bind`/`bind_loopback`/`bind_tls` 构造；`close(mut self)` 释放或交由 `serve_with_shutdown` 托管 |
| `ServerShutdown` | 并发服务停机协调句柄 | `handle: OpaqueHandle[ServerShutdownTag]` | `ServerShutdown.create()` 创建；`signal(limit)` 触发停机，`wait_drained()` 等待在途请求排空，`close()` 释放 |
| `HttpKeepAliveConn` | HTTP/1.1 保活连接 | 内部 `HttpSocket` | 实现 `Reader` 与 `Writer`；负责循环读取 `next_request()` 与回写 `respond()`，结束时 `close()` |
| `HttpClientConn` | HTTP/1.1 客户端连接 | `port: i64` | 支持长连接复用、自定义限额、流式响应与分块上传，使用后 `close()` |
| `HttpBodyReader` / `HttpBodyWriter` | 流式 HTTP 请求/响应体 | 实现 `Reader` / `Writer` Trait | 支持 `read_block` 与 `write_chunk` / `finish` 分块传输 |
| `HttpRequest` / `HttpResponse` | 缓冲式请求与响应对象 | `method`, `path`, `query`, `headers`, `status`, `content_type`, `body: Bytes` | 持有 `body: Bytes` 缓冲区；按需读取或转手给响应发送函数 |
| `HttpLimits` / `HttpTimeouts` | 资源上限与超时约束 | `body_bytes: i64`（默认 `8388608`）；`read_header_ns: u64`, `idle_ns: u64` | 值类型；用于防止慢速攻击或超大请求体耗尽内存 |
| `HttpErr` | HTTP 协议与 I/O 错误 | `Malformed`, `Incomplete`, `TrailingData`, `UnsupportedTransferEncoding`, `MessageTooLarge`, `OutOfMemory`, `InvalidPort`, `Network(NetErr)`, `Timeout`, `Canceled`, `Tls(TlsErr)` | 嵌套携带 `NetErr` 与 `TlsErr` |

### 2. 路由、中间件、SSE 与 WebSocket

| 类型 / 枚举 | 定位 | 说明 |
| --- | --- | --- |
| `HttpRouter`（别名 `Router`） | 路径参数路由器 | `HttpRouter.new()` / `.from_routes(...)` 构造，支持 `get`/`post`/`put`/`patch`/`delete`/`route`，使用后 `destroy(move self)` |
| `MiddlewareChain` / `HttpMiddleware` | 中间件链与错误恢复器 | `MiddlewareChain.create(hooks, recover)` 构造，使用后 `destroy(move self)` |
| `HttpTestClient` | 进程内无套接字路由测试客户端 | `HttpTestClient.simple(router)` 直接对路由执行 `get`/`post_json`/`put_json`/`delete` |
| `SseEvent` / `SseStream` / `SseReader` | Server-Sent Events 编解码 | `SseStream.open` 推送事件，`SseReader.create` 有界流式读取并 `destroy(move self)` |
| `WsFrame` / `WsDecoded` / `WsOpcode` / `WsErr` | WebSocket 帧与状态机 | 严格校验控制帧长度、分片、UTF-8 与保留位；`WsFrame` 使用后 `destroy(move self)` |
| `HpackEncoder` / `HpackDecoder` | `std.http.hpack` RFC 7541 编解码器 | 维护显式动态表，需在结束时调用 `destroy(move self)` |

---

## 常用函数与方法速查表

### 服务端与路由

| 签名 | 说明 |
| --- | --- |
| `HttpServer.bind(host: String, port: i64) -> Result[HttpServer, HttpErr]` | 绑定监听地址 |
| `HttpServer.bind_loopback() -> Result[HttpServer, HttpErr]` | 在 `127.0.0.1` 绑定随机端口 |
| `HttpServer.bind_tls(host: String, port: i64, config: TlsServerConfig) -> Result[HttpsServer, HttpErr]` | 绑定 TLS 服务端 |
| `HttpServer.with_limits(mut self, limits: HttpLimits) -> HttpServer` | 设置最大请求体限制 |
| `HttpServer.accept_request(self) -> Result[HttpConn, HttpErr]` | 接收单次请求封装 `HttpConn`，用 `conn.respond(resp)` 回复 |
| `HttpServer.serve_with_shutdown[Ctx](self, shutdown: ServerShutdown, manager: TaskMgr, timeouts: HttpTimeouts, handler: HttpServeHandler[Ctx], ctx: Ctx) -> Result[void, HttpErr]` | 启动结构化并发服务循环直到停机排空 |
| `ServerShutdown.create() -> Result[ServerShutdown, HttpErr]` | 创建停机信号控制器 |
| `ServerShutdown.signal(self, limit: Deadline) -> void` | 广播停机并限制排空期限 |
| `ServerShutdown.wait_drained(self) -> Result[void, HttpErr]` | 阻塞等待所有活跃连接退出 |
| `HttpRouter.new() -> HttpRouter` | 创建空路由器 |
| `HttpRouter.get(mut self, pattern: String, handler: HttpHandler) -> void` | 注册 GET 路由（同类含 `post`/`put`/`patch`/`delete`） |
| `HttpRouter.handle(self, move request: HttpRequest) -> RoutedResponse` | 分发请求并生成含 `Allow` 头的路由响应 |
| `header_value(headers: String, name: String) -> Option[String]` | 大小写无关提取单个请求/响应头 |
| `parse_query_param(query: String, key: String) -> Option[String]` | 提取查询参数值 |
| `parse_cookie(headers: String, name: String) -> Option[String]` | 从 `Cookie` 头提取指定 Cookie |

### 客户端、响应构造、SSE 与 WebSocket

| 签名 | 说明 |
| --- | --- |
| `HttpClientConn.connect(host: String, port: i64) -> Result[HttpClientConn, HttpErr]` | 建立 HTTP/1.1 明文客户端连接（HTTPS 用 `connect_tls`） |
| `HttpClientConn.get(self, path: String) -> Result[HttpResponse, HttpErr]` | 发送 GET 请求 |
| `HttpClientConn.post(self, path: String, content_type: String, body: String) -> Result[HttpResponse, HttpErr]` | 发送 POST 请求 |
| `HttpClientConn.request_stream(self, method: String, path: String, extra_headers: String, content_type: String, move body: Bytes) -> Result[HttpIncomingResponse, HttpErr]` | 发送请求并获取流式 `HttpIncomingResponse` |
| `HttpClient.get_url(url: String) -> Result[HttpResponse, HttpErr]` | 一次性解析 URL 并执行 GET |
| `HttpResponse.ok(body: String)` / `.json(body: String)` / `.created_json(body: String)` / `.not_found(msg: String)` / `.bad_request(msg: String)` / `.no_content()` | 常用状态码快捷响应构造器 |
| `HttpResponse.with_header(move self, name: String, value: String) -> HttpResponse` | 追加自定义响应头 |
| `SseStream.open(conn: HttpKeepAliveConn, keep_alive: bool) -> Result[SseStream, HttpErr]` | 打开 SSE 响应流，配合 `push(event)` / `finish()` |
| `ws_accept_key(sec_websocket_key: String) -> Result[String, HttpErr]` | 计算 WebSocket 握手 `Sec-WebSocket-Accept` |
| `ws_decode_frame(mut buf: Bytes, offset: i64) -> Result[WsDecoded, WsErr]` | 从字节缓冲解码单个 WebSocket 帧 |
| `ws_encode_frame(mut frame: WsFrame) -> Result[Bytes, WsErr]` | 编码 WebSocket 帧为线格式字节 |

---

## 实战代码范例

### 范例 1：路由注册与进程内 `HttpTestClient` / 回环服务

```kova
@allow(experimental, reason: "std.http router and loopback server")
import std.http.{
    HttpServer,
    HttpClient,
    HttpRouter,
    HttpRequest,
    HttpResponse,
    HttpErr,
    RouteParams,
}

fn handle_hello(_req: HttpRequest, params: RouteParams) -> Result[HttpResponse, HttpErr] {
    let name = params.param("name") ?? "world"
    return Ok(HttpResponse.ok_json(f"{{\"hello\":\"{name}\"}}"))
}

fn serve_one_loopback() -> Result[i64, HttpErr] {
    let mut router = HttpRouter.new()
    defer router.destroy()
    router.get("/hello/:name", handle_hello)

    let mut srv = HttpServer.bind_loopback()?
    defer srv.close()

    // 真实场景可在独立任务中循环 accept_request 或使用 serve_with_shutdown
    let port = srv.port()
    return Ok(port)
}
```

### 范例 2：WebSocket 文本帧编解码往返

```kova
@allow(experimental, reason: "std.http websocket framing")
import std.http.{WsFrame, WsErr, ws_encode_frame, ws_decode_frame}

fn ws_roundtrip() -> Result[String, WsErr] {
    let mut frame = WsFrame.text("kova-ws")?
    defer frame.destroy()

    let mut wire = ws_encode_frame(frame)?
    defer wire.destroy()

    let mut decoded = ws_decode_frame(wire, 0)?
    defer decoded.frame.destroy()

    return decoded.frame.payload_text()
}
```

---

## 工程注意事项与常见陷阱

1. **所有流式与路由持有资源均需显式销毁**：`HttpRouter`、`MiddlewareChain`、`SseReader`、`WsFrame`、`HpackEncoder`、`HpackDecoder` 均拥有内部堆缓冲区或动态表，离开作用域前务必使用 `defer x.destroy()`。
2. **`HttpServer.with_limits` 保护内存预算**：默认的 `HttpLimits.defaults()` 将单请求体上限设为 `8 MiB`（`8388608` 字节）。面向公网的服务应根据业务下调 `body_bytes`，同时配合 `HttpTimeouts` 防止慢速头攻击（Slowloris）。
3. **区分 `HttpClient.get_url` 与长连接复用**：`HttpClient.get_url` 每次调用建立新连接，适合低频一次性请求；高频请求应建立 `HttpClientConn` 复用保活连接。
4. **`serve_with_shutdown` 接管监听器所有权**：调用 `serve_with_shutdown` 时，`HttpServer` / `HttpsServer` 会在服务退出时自动关闭底层监听器，并要求传入独立的 `TaskMgr` 与存活长于所有工作协程的上下文 `Ctx`。
