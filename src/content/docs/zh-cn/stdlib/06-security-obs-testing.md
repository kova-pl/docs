---
title: "安全、可观测与测试"
description: "详解 std.crypto、std.hash、std.rand、std.uuid、std.err、std.obs、std.diag、std.testing 以及内部/契约模块边界。"
sidebar:
  order: 26
  label: "安全、可观测与测试"
---

本章覆盖密码学安全、非加密哈希、错误链路、结构化可观测性以及确定性仿真测试相关的标准库模块。

## 密码学、哈希、随机数与标识符

- **`std.crypto`（`experimental`）**：
  - `SecretBytes`：受保护的秘密字节容器，避免敏感密钥在普通调试输出或非预期拷贝中泄露；错误通过 `CryptoErr` 返回。
  - 摘要与签名：`sha256_hex`、`sha256_hex_bytes`、`hmac_sha256_hex`、`hmac_sha256_hex_bytes` 及对应的无分配 `_buf` 变体；子包 `std.crypto.ed25519` 提供 Ed25519 签名与验签。
- **`std.hash`（`stable`）**：
  - 校验和与高速非加密哈希：`crc32_ieee`、`crc32c`（及增量状态 `Crc32IeeeState`、`Crc32cState`）、`Xxh3Hash128` 与 `Xxh3State`。
- **`std.rand`（`stable`）**：
  - 区分密码学安全随机源 `Csprng`（面向密钥、令牌与盐值）与确定性可复现伪随机数生成器 `ChaCha8`（面向仿真、基准与随机测试），统一通过 `Rng` 与 `RandErr` 暴露。
- **`std.uuid`（`experimental`）**：
  - 提供标准 `Uuid`、按时间字典序可排序的 `Ulid` 以及解析错误 `UuidErr`。

## `std.err`：结构化错误链与冷路径诊断

`std.err`（`stable`）将错误码、人类可读消息、调用点栈帧与上下文包装统一为低热路径开销的接口：

- **`ErrorDisplay` trait**：`error_code(self) -> String`、`error_message(self) -> String`。
- **`AnyError`**：带 `@unique` 与 `Drop` 的类型擦除动态错误容器，离开作用域时自动释放。
  - 构造与包装：`AnyError.new(message: String) -> AnyError`、`context(move self, message: String) -> AnyError`、`aggregate(code: String, message: String, move children: []AnyError) -> AnyError`。
  - 查询：`code(self) -> String`、`message(self) -> String`、`cause_count(self) -> i64`。
- **栈帧与辅助**：`ErrorFrame`、`ErrorFrames`、`bail`、`err_ctx`。

关于冷路径记录与 `site_id` 敏感字段脱敏的设计模式，参见 [错误设计](../../memory/11-error-design/)。

## `std.obs` 与 `std.diag`：高基数防护与进度诊断

- **`std.obs`（`experimental`）**：
  - **高基数标签防护**：`BoundedCardinalityTable`（`BoundedCardinalityTable.new(max_unique: i64)`、`admit_label`、`fold_label`）在指标/日志入口处强制限制唯一标签基数，防止动态用户 ID 撑爆监控存储。
  - **结构化日志与追踪**：`EmitReceipt`、`LogContext`、`LogFields`、`LogFieldView`、`scoped_log_fields`、`with_log_fields` 与子包 `std.obs.trace`。
- **`std.diag`**：
  - 提供终端显示宽度计算（`DisplayCluster`、`next_display_cluster`）与长任务停滞检测（`ProgressSnapshot`、`ProgressIncident`、`ProgressIncidentReport`、`PROGRESS_INCIDENT_STALLED`）。

## `std.testing`：基准测量、快照与确定性仿真

`std.testing`（`experimental`）不仅支持常规单元测试与微基准，还内置面向并发与容错系统的确定性仿真引擎：

- **微基准**：`BenchMeasurement`（`ns_per_op(self) -> f64`、`mb_per_second(self) -> f64`）与 `BenchResult`（`format(self) -> String`），配合 `kova bench` 使用。
- **确定性仿真（`std.testing.sim`）**：`SimUniverse` 与 `ReplayFn`，通过固定种子注入调度抖动（`YIELD_JITTER`）、任务取消（`INJECT_CANCEL`）与配额陷阱（`INJECT_QUOTA_TRAP`），配合 `kova test --sim --seed=N` 实现并发 Bug 的 100% 可复现回归。
- **快照与属性测试（`std.testing.snapshot` / `std.testing.snapshot.prop`）**：支持结构化输出快照比对与失败用例自动收缩（`kova test --shrink`）。

## 内部与契约目录边界

在 `std/` 目录的 52 个条目中，以下目录属于编译器与运行时基础设施，不作为应用层公开 API：

- **`std.internal.*`**：编译器与标准库内部使用的底层原语（如 `OpaqueHandle`、`ManagedRef`、`share_for_task` 等）。
- **`std.sys.*`**：操作系统页分配、内存映射（`mmap`）、外部租约（`foreign_lease`）与工作区治理原语。
- **`std.contracts.*`**：面向字节切片、集合、数学与仿真容量的形式化前置/后置条件规约（如 `spec_bytes_slice_requires`）。
