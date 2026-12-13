---
title: "std.net：TCP、UDP、IP 地址与慢路径诊断"
description: "Kova v0.5.0 标准库 std.net 与 std.net.address 参考手册：TcpListener、TcpStream、UdpSocket、ConnPool、DNS 编解码、纯值 IPv4/IPv6/CIDR 地址及慢路径诊断。"
sidebar:
  order: 24
---

`std.net` 属于 Kova v0.5.0 **Tier 1 冻结核心标准库**，提供 TCP/UDP 传输原语、连接池、基础 DNS 报文编解码、TCP 慢路径诊断以及独立子包 `std.net.address` 中的纯值 IPv4/IPv6/CIDR 地址模型。

## 模块定位与导入方式

```kova
import std.net.{TcpListener, TcpStream, UdpSocket, NetErr}
import std.net.{tcp_send_line, tcp_recv_line, dns_resolve}
import std.net.address.{IpAddr, Ipv4Addr, Ipv6Addr, AddrPort, IpPrefix, AddrErr}
```

> 使用 `kova query std.net --json` 或 `kova query std.net.address --json` 可随时查询完整符号签名与文档注释。

---

## 核心类型与错误枚举

### 1. 网络传输与连接池（`std.net`）

| 类型 / 枚举 | 定位 | 关键字段 / 变体 | 所有权与释放语义 |
| --- | --- | --- | --- |
| `TcpListener` | TCP 监听套接字 | `pub fd: i64`, `pub port: i64` | 持有内核监听句柄；使用后必须调用 `close(mut self)` |
| `TcpStream` | TCP 字节流连接 | 内部 `fd: i64` | 持有连接句柄；使用后必须调用 `close(mut self)`（或移交 `ConnPool`） |
| `UdpSocket` | `@unique` UDP 数据报套接字 | `pub fd: i64`, `pub port: i64` | `@unique` 线性所有权；调用 `close(move self)` 消耗并销毁句柄 |
| `ConnPool` | `@experimental` TCP 空闲连接池 | `max_idle: i64`, `gate: CoMutex` | 内部持锁管理复用连接；退出时调用 `close(self)` 或 `teardown(self)` |
| `DnsQuestion` / `DnsARecord` / `DnsResponse` | `@experimental` DNS 解析结果视图 | `name`, `ttl`, `address`, `rcode` 等 | 值/视图结构；从 `DnsResponse` 按索引读取 |
| `TcpSlowpathInfo` | `@repr(.c)` TCP 慢路径诊断快照 | `trigger_kind`, `os_errno`, `rtt_us`, `total_retrans`, `classification` | 纯 C 布局值类型，用于故障归因 |
| `NetErr` | 网络层错误枚举 | `BindFailed`, `ConnectFailed`, `AcceptFailed`, `IoFailed`, `Timeout`, `Canceled`, `BadDns`, `BadFrame`, `FrameTooLarge`, `OutOfMemory` | 按值返回于 `Result[T, NetErr]` |

### 2. 纯值地址与前缀（`std.net.address`）

| 类型 / 枚举 | 定位 | 关键字段 / 变体 | 语义特性 |
| --- | --- | --- | --- |
| `Ipv4Addr` | 4 字节 IPv4 地址 | `pub octets: [4]u8` | 纯值类型，构造与判断方法均带 `@pure @no_alloc` |
| `Ipv6Addr` | 16 字节 IPv6 地址（可选 zone） | `pub segments: [8]u16`, 私有 `zone_id` | 纯值类型，支持压缩格式解析与 IPv4 映射识别 |
| `IpAddr` | IPv4 / IPv6 联合枚举 | `V4(Ipv4Addr)`, `V6(Ipv6Addr)` | 统一地址抽象 |
| `AddrPort` | IP + 端口套接字地址 | 私有 `addr: IpAddr`, `port: i64` | 校验端口范围，区分 `[v6]:port` 与 `v4:port` |
| `IpPrefix` | CIDR 网段前缀 | 私有 `addr: IpAddr`, `prefix_len: i64` | 支持 `canonical`、`network`、`mask` 与 `contains` 匹配 |
| `AddrErr` | 地址解析错误 | `Empty`, `InvalidIpv4`, `InvalidIpv6`, `InvalidPort`, `InvalidPrefix`, `InvalidZone` | 纯值错误枚举 |

---

## 常用函数与方法速查表

### TCP 与帧/行协议

| 签名 | 注解 | 说明 |
| --- | --- | --- |
| `TcpListener.new(host: String, port: i64) -> Result[TcpListener, NetErr]` | — | 创建并绑定监听套接字（等价 `TcpListener.bind`） |
| `TcpListener.accept(self) -> Result[TcpStream, NetErr]` | — | 接收一个入站 TCP 连接 |
| `TcpListener.close(mut self) -> void` | — | 关闭监听套接字 |
| `TcpStream.new(host: String, port: i64) -> Result[TcpStream, NetErr]` | — | 连接远端主机（等价 `TcpStream.connect`） |
| `TcpStream.send(self, data: String) -> Result[i64, NetErr]` | — | 发送文本数据，返回已发送字节数 |
| `TcpStream.send_bytes(self, mut data: Bytes) -> Result[i64, NetErr]` | — | 发送 `Bytes` 缓冲区 |
| `TcpStream.recv_bounded(self, max_bytes: i64) -> Result[String, NetErr]` | — | 有界接收字符串，超出或失败返回 `NetErr` |
| `TcpStream.recv_bytes(self, max_bytes: i64) -> Result[Bytes, NetErr]` | — | 有界接收字节到新 `Bytes` |
| `TcpStream.recv_bytes_in[M: BufferManager](self, max_bytes: i64, mgr: M) -> Result[Bytes, NetErr]` | — | 使用指定内存管理器接收（`mgr` 须长于返回对象） |
| `TcpStream.send_frame(self, payload: []u8, max_bytes: i64) -> Result[void, NetErr]` | — | 发送带长度前缀的二进制帧 |
| `TcpStream.recv_frame(self, max_bytes: i64) -> Result[Bytes, NetErr]` | — | 接收长度受限的二进制帧 |
| `TcpStream.close(mut self) -> void` | — | 关闭连接 |
| `tcp_listen_loopback() -> Result[TcpListener, NetErr]` | — | 在 `127.0.0.1` 随机端口建立回环监听 |
| `tcp_connect_loopback(port: i64) -> Result[TcpStream, NetErr]` | — | 连接本地回环指定端口 |
| `tcp_send_line(stream: TcpStream, line: String, max_line_bytes: i64) -> Result[void, NetErr]` | — | 发送受长度限制的单行文本 |
| `tcp_recv_line(stream: TcpStream, max_line_bytes: i64) -> Result[String, NetErr]` | — | 读取受长度限制的单行文本 |

### UDP、DNS 与地址操作

| 签名 | 注解 | 说明 |
| --- | --- | --- |
| `UdpSocket.new(host: String, port: i64) -> Result[UdpSocket, NetErr]` | — | 绑定 UDP 套接字（等价 `UdpSocket.bind`） |
| `UdpSocket.send_to(self, host: String, port: i64, data: []u8) -> Result[i64, NetErr]` | — | 向目标地址发送数据报切片 |
| `UdpSocket.recv_from(self, max_bytes: i64) -> Result[Bytes, NetErr]` | — | 有界接收 UDP 数据报 |
| `UdpSocket.close(move self) -> void` | — | 消费并关闭 `@unique UdpSocket` |
| `dns_resolve(host: String) -> Result[String, NetErr]` | — | 解析主机名为单个 IP 字符串 |
| `dns_resolve_all(host: String) -> Result[String, NetErr]` | — | 解析主机全部记录文本 |
| `IpAddr.parse(text: String) -> Result[IpAddr, AddrErr]` | — | 解析 IPv4 或 IPv6 字符串 |
| `AddrPort.parse(text: String) -> Result[AddrPort, AddrErr]` | — | 解析 `host:port` 或 `[v6]:port` |
| `IpPrefix.parse(text: String) -> Result[IpPrefix, AddrErr]` | — | 解析 CIDR 前缀并支持 `.contains(ip)` |
| `capture_tcp_slowpath_diag(fd: i64, trigger_kind: u32, os_errno: i32, conn_idle_ms: u64, reuse_count: u64) -> TcpSlowpathInfo` | `@cold @no_alloc @no_suspend` | 仅在慢路径错误发生时采集内核级诊断信息并自动分类 |
| `classify_tcp_slowpath_evidence(info: TcpSlowpathInfo) -> u32` | `@no_alloc @no_suspend` | 根据快照归因为 `NET_DIAG_CLASS_*` 常量 |

---

## 实战代码范例

### 范例 1：回环 TCP 行协议服务与地址校验

```kova
import std.net.{TcpListener, TcpStream, NetErr, tcp_listen_loopback, tcp_connect_loopback, tcp_send_line, tcp_recv_line}
import std.net.address.{AddrPort, IpPrefix, IpAddr}

fn check_client_subnet(raw_addr: String) -> Result[bool, NetErr] {
    let ap = AddrPort.parse(raw_addr) catch {
        return Err(NetErr.BindFailed)
    }
    let subnet = IpPrefix.parse("127.0.0.0/8") catch {
        return Err(NetErr.BindFailed)
    }
    return Ok(subnet.contains(ap.addr()))
}

fn echo_once() -> Result[String, NetErr] {
    let mut listener = tcp_listen_loopback()?
    defer listener.close()

    let mut client = tcp_connect_loopback(listener.port)?
    defer client.close()

    let mut server_conn = listener.accept()?
    defer server_conn.close()

    tcp_send_line(client, "ping", 1024)?
    let req = tcp_recv_line(server_conn, 1024)?
    tcp_send_line(server_conn, f"pong:{req}", 1024)?
    return tcp_recv_line(client, 1024)
}
```

### 范例 2：使用 `@unique UdpSocket` 进行有界数据报收发

```kova
import std.net.{UdpSocket, NetErr}

fn udp_roundtrip() -> Result[i64, NetErr] {
    let rx = UdpSocket.bind_loopback(0)?
    let tx = UdpSocket.bind_loopback(0)?
    defer rx.close()
    defer tx.close()

    let msg = "hello-udp"
    let sent = tx.send_to_loopback(rx.local_port(), msg.as_bytes())?
    let mut pkt = rx.recv_from(512)?
    defer pkt.destroy()
    return Ok(sent)
}
```

---

## 工程注意事项与常见陷阱

1. **所有有界接收都必须显式传入 `max_bytes`**：`recv_bytes`、`recv_bounded`、`recv_frame`、`tcp_recv_line` 均要求上限参数，避免对端发送恶意超长帧造成 OOM（超出返回 `NetErr.FrameTooLarge` 或 `NetErr.BadFrame`）。
2. **`UdpSocket` 是 `@unique` 线性类型**：必须确保在每条路径（含提前返回）通过 `defer sock.close()` 消费，或显式移交所有权；不能隐式复制。
3. **`recv_bytes_in` 的缓冲区管理器生命周期**：传入的 `BufferManager` 实例必须比返回的 `Bytes` 活得更久；若分配被拒绝，待读取数据仍保留在内核缓冲区中以供下次接收。
4. **实验性连接池与慢路径诊断**：`ConnPool` 和 `DnsQuestion`/`DnsARecord`/`DnsResponse` 当前带 `@experimental`，接口在后续小版本可能演进；`capture_tcp_slowpath_diag` 为 `@cold @no_alloc @no_suspend`，只应在错误分支调用，切勿放在成功路径热循环中。
