---
title: "实战项目 #2：非阻塞 TLS 微型代理与 kova-obs 诊断"
description: "综合运用 TaskMgr、TaskScope、Deadline、std.tls 非阻塞 TLS 与 std.obs 构建高并发微型代理，并使用 kova-obs 多工作线程采集、Hindsight 环形缓冲与 obs diff 定位长尾延迟。"
sidebar:
  order: 16
  label: "项目 #2：TLS 代理与观测"
---

在本实战项目中，我们将把 Part III 与 Part IV 的核心能力串联起来，构建一个**非阻塞 TLS 终结微型代理（TLS Micro-Proxy）**，并演示如何用 Kova 原生的 **`kova-obs` 观测套件**在生产级多工作线程负载下定位 P99 长尾延迟。

---

## 1. 架构设计

微型代理的核心目标是在有限内存预算下，高并发地接收客户端 TLS 连接、解密请求并转发至上游 TCP 服务：

1. **共享配置层**：主线程启动时调用 `TlsServerConfig.new(cert, key).prepare()` 生成不可变 `SharedTlsServerConfig`，所有工作协程零拷贝共享。
2. **结构化并发层**：使用 `TaskMgr` 驱动多工作线程；每个接入连接在独立 `TaskScope` 内运行，携带统一的 `Deadline` 预算，超时或出错时通过 `defer` / `errdefer` 确定性回收。
3. **非阻塞数据面**：`TlsStream.accept_prepared` 与 `recv_bytes` / `send_bytes` 在等待网络 I/O 时自动让出协程，绝不阻塞 OS 线程；转发缓冲区绑定局部 `ArenaMgr`（`with (mem: scratch)`），杜绝循环内堆碎片。
4. **观测层（`std.obs` & `kova-obs`）**：在不影响热路径的前提下记录请求级因果轨迹与多工作线程环形事件。

---

## 2. 代理核心实现骨架

```kova
import std.mem.{ArenaMgr}
import std.net.{TcpListener, TcpStream}
import std.task.{TaskMgr, TaskScope, Deadline}
import std.tls.{TlsServerConfig, SharedTlsServerConfig, TlsStream, TlsErr}
import std.time.{Duration}
import std.err.{AnyError}

fn handle_client(
    client_tcp: TcpStream,
    tls_cfg: SharedTlsServerConfig,
    upstream_addr: String,
    timeout_ns: i64,
) -> Result[void, AnyError] {
    let scratch = ArenaMgr.new(128 * 1024)
    defer scratch.destroy()

    let tls = TlsStream.accept_prepared(client_tcp, tls_cfg, timeout_ns) catch |err| {
        return Err(AnyError.coded("TLS_HANDSHAKE", "client TLS accept failed"))
    }
    defer tls.abort()

    let req = with (mem: scratch) {
        tls.recv_bytes(16 * 1024) catch {
            return Err(AnyError.coded("TLS_READ", "failed to read client request"))
        }
    }

    // 连接上游并转发（示例：回写响应摘要）
    let _ = upstream_addr
    let _ = tls.send_bytes(req) catch {
        return Err(AnyError.coded("TLS_WRITE", "failed to write response"))
    }
    let _ = tls.close_with_deadline(timeout_ns)
    return Ok(void)
}

fn run_proxy(listen_addr: String, cert_path: String, key_path: String) -> Result[void, AnyError] {
    let cfg = TlsServerConfig.new(cert_path, key_path).prepare() catch {
        return Err(AnyError.coded("TLS_CFG", "invalid server certificate or key"))
    }
    defer cfg.destroy()

    let mgr = TaskMgr.new(4)
    defer mgr.destroy()

    let limit = Deadline.after(Duration.from_secs(60))
    let scope = TaskScope.new(mgr, limit)
    defer scope.destroy()

    let _ = listen_addr
    let _ = scope.join()
    return Ok(void)
}
```

:::tip[为什么用 `defer tls.abort()` 兜底？]
在正常路径中，代码会先调用 `tls.close_with_deadline(timeout_ns)` 发送优雅关闭警报；如果在中途中途因 `recv_bytes` / `send_bytes` 提前返回 `Err`，`defer tls.abort()` 确保底层 TLS 会话与套接字句柄立即释放，绝不泄漏文件描述符。
:::

---

## 3. 使用 `kova-obs` 定位 P99 长尾延迟

当代理在压测中出现“P50 仅 0.4ms，但 P99 飙升到 45ms”时，传统采样器往往抓不到偶发抖动。Kova 内置的 **`kova obs`**（配合运行时多工作线程采集与 **Hindsight 环形缓冲**）可以按需回溯异常现场：

### 1）多工作线程 Hindsight 环形缓冲

每个工作线程维护独立的无锁内存环形缓冲（Hindsight Ring），持续覆盖写入轻量事件（包含 `entity_id`、`generation`、`worker`、`mono_ns`、`site_id`）。正常请求零持久化开销；只有当监控策略或探针触发捕获时，才将各工作线程环形缓冲冻结并汇聚为 `.kobs` 捕获包。

### 2）打开动态观测租约与因果切片

通过 `kova daemon` 自动发现本地运行时 Unix Socket（`$KOVA_OBS_RUNTIME_DIR/kova_obs_<pid>.sock`）或远程 mTLS 端点，依次执行探针开启、按请求因果切片与关闭：

```sh
# 1. 查看进程实时概览
kova obs overview

# 2. 按探针计划开启短时租约（带幂等键与 TTL）
kova obs probe open --plan probe_p99.json --idempotency-key p99-investigate-01 --ttl 15s

# 3. 提取特定请求的跨工作线程因果切片（受 token 预算限制）
kova obs causal-slice --lease <lease_id> --request-tag <req_id> --max-tokens 1500

# 4. 释放租约
kova obs probe close --lease <lease_id>
```

### 3）使用 `kova obs diff` 对比 P99 与 P50

拿到 `.kobs` 捕获文件或在线采集 ID 后，直接运行 `obs diff` 对比同一种操作的 P99 与 P50 行为差异：

```sh
kova obs diff --operation tls_proxy_handle --p99-vs-p50 --capture file:trace.kobs
```

或者通过 `--card=diff --format agent` 直接输出面向人类或自动化诊断 Agent 的紧凑差异卡片：

```sh
kova obs inspect trace.kobs --card=diff --format agent --max-tokens 1200
```

`obs diff` 会自动标出 P99 请求在哪些 `site_id` 上发生了额外挂起、队列排队或内存水位跃升，帮助你直接定位到具体的背压点或锁竞争源头。

---

## 本篇小结

通过本实战项目，我们完整体验了 Kova 构建网络系统服务的标准范式：**无染色协作式调度 + `TaskScope`/`Deadline` 结构化生命周期 + Sans-IO 非阻塞 TLS + 局部 `ArenaMgr` + `kova-obs` 因果与 P99 差异诊断**。

- 下一篇进入 **Part V · 极速工具链、Agent 工程与原生 UI 生态**：[极速编译器与常驻守护进程](../../engineering/17-fast-compiler-daemon/)。
