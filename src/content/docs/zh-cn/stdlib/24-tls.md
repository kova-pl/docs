---
title: "std.tls：TLS 加密传输与证书配置"
description: "Kova v0.5.0 实验性标准库 std.tls 参考手册：TlsClientConfig、TlsServerConfig、预备共享配置 SharedTlsClientConfig/ServerConfig、ALPN 协商与 TlsStream 收发。"
sidebar:
  order: 25
---

`std.tls` 为 `TcpStream` 提供基于系统安全后端的 TLS 客户端与服务端加密传输封装，支持证书校验、预备共享配置复用及 ALPN 协议协商。

> **稳定性提示（`W0113`）**：`std.tls` 在 v0.5.0 中属于**实验性标准库（`STD_EXPERIMENTAL`）**。导入该包会触发 `W0113` 编译期提示；确认接受接口演进风险后，可在包头或使用处添加 `@allow(experimental, reason: "...")`。

## 模块定位与导入方式

```kova
@allow(experimental, reason: "use std.tls for encrypted transport")
import std.tls.{
    TlsClientConfig,
    TlsServerConfig,
    SharedTlsClientConfig,
    SharedTlsServerConfig,
    TlsStream,
    TlsErr,
    backend_available,
}
import std.net.{TcpStream}
```

> 使用 `kova query std.tls --json` 可查阅各结构体的最新字段与后端行为说明。

---

## 核心类型与错误枚举

| 类型 / 枚举 | 定位 | 关键字段 / 变体 | 所有权与释放语义 |
| --- | --- | --- | --- |
| `TlsClientConfig` | 客户端配置构建器 | `pub hostname: String`, `pub ca_file: String`, `pub deadline_ns: i64` | 值类型；可调用 `.prepare()` 预编译为共享配置 |
| `TlsServerConfig` | 服务端配置构建器 | `pub cert_file: String`, `pub key_file: String`, `pub deadline_ns: i64` | 值类型；可调用 `.prepare()` 预编译为共享配置 |
| `SharedTlsClientConfig` | 已预备的可共享客户端上下文 | `handle: OpaqueHandle[TlsClientConfigTag]` | 内部引用句柄；跨任务共享调用 `.share()`，不再使用时调用 `.destroy()` |
| `SharedTlsServerConfig` | 已预备的可共享服务端上下文 | `handle: OpaqueHandle[TlsServerConfigTag]` | 内部引用句柄；跨任务共享调用 `.share()`，不再使用时调用 `.destroy()` |
| `TlsStream` | 已建立握手的 TLS 加密流 | `handle: OpaqueHandle[TlsStreamTag]` | 接管底层 `TcpStream`；正常收尾调用 `close()` / `close_with_deadline()`，异常中断调用 `abort()` |
| `TlsErr` | TLS 错误枚举 | `BackendUnavailable`, `BadConfig`, `VerificationFailed`, `HandshakeFailed`, `IoFailed`, `Canceled`, `TimedOut`, `OutOfMemory` | 按值返回于 `Result[T, TlsErr]` |

---

## 常用函数与方法速查表

### 后端检测与配置预备

| 签名 | 说明 |
| --- | --- |
| `backend_available() -> bool` | 运行期检测当前平台 TLS 后端是否可用 |
| `TlsClientConfig.new(hostname: String) -> TlsClientConfig` | 创建面向目标主机名的客户端配置（用于 SNI 与证书校验） |
| `TlsClientConfig.with_ca(self, ca_file: String) -> TlsClientConfig` | 指定自定义 CA 根证书 PEM 文件路径 |
| `TlsClientConfig.prepare(self) -> Result[SharedTlsClientConfig, TlsErr]` | 预解析证书与密码学上下文，生成可复用的共享配置 |
| `TlsClientConfig.prepare_with_alpn(self, protocols: Bytes) -> Result[SharedTlsClientConfig, TlsErr]` | 预备客户端配置并设置 ALPN 协议列表（如 HTTP/2 / HTTP/1.1） |
| `TlsServerConfig.new(cert_file: String, key_file: String) -> TlsServerConfig` | 创建服务端配置，指定服务端证书与私钥文件路径 |
| `TlsServerConfig.prepare(self) -> Result[SharedTlsServerConfig, TlsErr]` | 预加载私钥与证书链，避免每次 `accept` 重复解析文件 |
| `TlsServerConfig.prepare_with_alpn(self, protocols: Bytes) -> Result[SharedTlsServerConfig, TlsErr]` | 预备服务端配置并启用 ALPN 协商 |
| `SharedTlsClientConfig.share(self) -> SharedTlsClientConfig` | 增加共享计数，分发给并发连接任务 |
| `SharedTlsClientConfig.destroy(self) -> void` | 释放客户端共享配置句柄 |
| `SharedTlsServerConfig.share(self) -> SharedTlsServerConfig` | 增加共享计数，分发给并发接入任务 |
| `SharedTlsServerConfig.destroy(self) -> void` | 释放服务端共享配置句柄 |

### TLS 握手、收发与关闭

| 签名 | 说明 |
| --- | --- |
| `TlsStream.new(stream: TcpStream, config: TlsClientConfig) -> Result[TlsStream, TlsErr]` | 基于配置与既有 TCP 连接执行客户端握手（等价 `TlsStream.connect`） |
| `TlsStream.connect_prepared(stream: TcpStream, config: SharedTlsClientConfig, deadline_ns: i64) -> Result[TlsStream, TlsErr]` | 使用预编译共享配置与超时截止时间执行客户端握手 |
| `TlsStream.accept(stream: TcpStream, config: TlsServerConfig) -> Result[TlsStream, TlsErr]` | 执行服务端 TLS 握手 |
| `TlsStream.accept_prepared(stream: TcpStream, config: SharedTlsServerConfig, deadline_ns: i64) -> Result[TlsStream, TlsErr]` | 使用预编译共享配置与截止时间执行服务端握手 |
| `TlsStream.selected_alpn(self) -> Result[Option[Bytes], TlsErr]` | 获取握手协商选中的 ALPN 协议标识 |
| `TlsStream.send(self, text: String) -> Result[i64, TlsErr]` | 加密发送文本数据 |
| `TlsStream.send_bytes(self, mut data: Bytes) -> Result[i64, TlsErr]` | 加密发送 `Bytes` 缓冲区 |
| `TlsStream.recv_bytes(self, max_bytes: i64) -> Result[Bytes, TlsErr]` | 有界解密接收至新 `Bytes` |
| `TlsStream.recv_bytes_in[M: BufferManager](self, max_bytes: i64, mgr: M) -> Result[Bytes, TlsErr]` | 使用指定内存管理器接收解密字节（`mgr` 须长于返回值） |
| `TlsStream.close(self) -> Result[void, TlsErr]` | 发送 TLS `close_notify` 警报并优雅关闭连接 |
| `TlsStream.close_with_deadline(self, deadline_ns: i64) -> Result[void, TlsErr]` | 带截止时间的优雅 TLS 关闭 |
| `TlsStream.abort(self) -> void` | 立即强制销毁 TLS 句柄（用于错误或超时后的兜底清理） |

---

## 实战代码范例

### 范例 1：预备 `SharedTlsClientConfig` 并发起安全请求

```kova
@allow(experimental, reason: "std.tls client example")
import std.tls.{TlsClientConfig, TlsStream, TlsErr, backend_available}
import std.net.{TcpStream}
import std.bytes.{Bytes}

fn tls_fetch(host: String, port: i64, ca_path: String) -> Result[Bytes, TlsErr] {
    if !backend_available() {
        return Err(TlsErr.BackendUnavailable)
    }

    let cfg = TlsClientConfig.new(host).with_ca(ca_path)
    let shared_cfg = cfg.prepare()?
    defer shared_cfg.destroy()

    let tcp = TcpStream.connect(host, port) catch {
        return Err(TlsErr.IoFailed)
    }

    let tls = TlsStream.connect_prepared(tcp, shared_cfg.share(), 5_000_000_000)?
    let req = f"GET /health HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n"
    let sent = tls.send(req) catch err {
        tls.abort()
        return Err(err)
    }
    let _ = sent

    let resp = tls.recv_bytes(65536) catch err {
        tls.abort()
        return Err(err)
    }
    tls.close() catch {
        tls.abort()
    }
    return Ok(resp)
}
```

---

## 工程注意事项与常见陷阱

1. **高并发场景务必使用 `prepare()` + `*_prepared()`**：每次调用 `TlsStream.connect` 或 `accept` 直接传入未预备配置都会重新读取并解析磁盘上的 CA/证书/私钥文件；在服务端或连接池中应先 `prepare()` 一次，再通过 `.share()` 分发并记得 `defer shared_cfg.destroy()`。
2. **区分 `close()` 与 `abort()`**：正常结束应调用 `close()` 发送 TLS `close_notify` 以防止截断攻击；一旦收发已经出错或进入清理兜底分支，请调用 `abort()` 防止在已损坏的套接字上再次阻塞等待对端确认。
3. **跨后端可用性检查**：在最小化静态容器镜像或未启用 TLS 后端的构建目标上，首先调用 `backend_available()` 检查，避免在核心链路中意外遇到 `TlsErr.BackendUnavailable`。
4. **切勿忽略主机名验证**：`TlsClientConfig.new(hostname)` 传入的 `hostname` 同时用于 SNI 扩展与证书 SAN/CN 校验，请传入真实逻辑域名而非裸 IP。
