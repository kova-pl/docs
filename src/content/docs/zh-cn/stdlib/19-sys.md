---
title: "std.sys — 底层内存状态、页租约、外部租借账本与验证帧"
description: "Kova v0.5.0 std.sys 内部系统包参考：allocation、foreign_lease、mmap（PageLease/SuspendFrameCancelLedger）、verified_frame（ValidatedFrame/ExternalBufferCapsule）与 workspace。"
sidebar:
  order: 20
---

`std.sys` 是 Kova 编译器、运行时（runtime）与底层标准库实现所依赖的系统原语集合，涵盖无挂起堆状态分配、跨 FFI 外部内存租借记账、只读内存映射与挂起帧回收授权状态机、列式帧边界校验，以及 `mod.kova` / `keel.work` 工作区清单解析。

> [!CAUTION]
> **应用代码禁止直接导入 `std.sys`（`E0925`）**：在普通应用程序或第三方库中导入 `std.sys.*` 会直接触发硬编译错误 **`E0925`**（应用代码不得导入 `std.sys`、`std.contracts`、`std.internal`、`std.recipes`）。本页作为官方参考，用于阐明 Kova 底层安全契约及供标准库/编译器维护者查阅。

- **子包布局**：
  - `std.sys.allocation`：主机堆状态分配/释放原语
  - `std.sys.foreign_lease`：FFI 外部内存子桶（sub-bucket）租借账本
  - `std.sys.mmap`：只读页映射撤销授权（`PageLease`）与挂起帧取消账本（`SuspendFrameCancelLedger`）
  - `std.sys.verified_frame`：帧布局校验（`ValidatedFrame`）、短字符串视图（`StringView16`）与外部缓冲胶囊（`ExternalBufferCapsule`）
  - `std.sys.workspace` & `std.sys.workspace.governance`：包/工作区清单解析与路径治理规则

---

## 核心类型与线性授权模型

### `std.sys.allocation`

| 符号 | 签名 | 效应注解 | 说明 |
| --- | --- | --- | --- |
| `allocate_state` | `pub fn allocate_state(bytes: i64) -> i64` | `@no_suspend` | 分配底层运行时状态块；失败返回 `0`，非零地址归调用方所有 |
| `free_state` | `pub fn free_state(address: i64) -> void` | `@no_suspend` | 释放由 `allocate_state` 返回的地址（接受 `0`） |

### `std.sys.mmap`

| 类型 / 常量 | 注解 / 变体 | 线性状态机契约 |
| --- | --- | --- |
| `PageLeaseErr` | `MisalignedPage`、`WritableMappingRejected`、`InFlightExternalAccess`、`AlreadyFinalized` | 页租约校验与撤销错误 |
| `PAGE_STATE_*` | `ACTIVE = 1`、`CANCEL_REQUESTED = 2`、`EXTERNAL_ACCESS_ENDED = 3`、`FINALIZED_ONCE = 4` | `PageLease` 内部状态常量 |
| `PageLease` | `@unique` `@must_use` | **线性撤销授权令牌**（非 OS 映射本身）。`map_readonly_checked` 校验只读与 4 KiB 对齐；调用方须在 `finalize_unmap_once` 返回 `Ok(true)` 后才执行物理 `munmap`，并用 `destroy(move self)` 消费令牌 |
| `SuspendFrameCancelLedger` | `@unique` `@must_use` | **线性挂起帧回收账本**。追踪 FFI pin、晚到 I/O 完成（`on_late_io_completion`）与清理重挂起，仅当 `try_reclaim_frame` 返回 `true` 时才可物理释放帧内存 |

### `std.sys.verified_frame`

| 类型 | 注解 / 字段 | 说明 |
| --- | --- | --- |
| `FrameVerifyErr` | `TruncatedHeader`、`MisalignedPayload`、`OutOfBoundsColumn`、`MutableExternalMappingForbidden`、`CapsuleAlreadyReleased`、`InvalidExternalRange`、`ExternalBufferAllocationFailed` | 零拷贝列帧与外部缓冲胶囊校验错误 |
| `StringView16` | `pub length: u32`、`pub prefix4: u32`、`pub block_id_or_inline8: u64` | 16 字节内联/块引用字符串视图；提供 `@inline(always) @pure` 的 `is_inline()` 与 `fast_prefix_matches()` |
| `ValidatedFrame` | `alloc_id`, `byte_len`, `base_alignment`, `schema_version` | 经 `validate()` 校验过的列帧元数据，通过 `verify_column_window(...)` 检查列窗口越界与对齐 |
| `ExternalBufferCapsule` | `@unique` `@must_use` | 封装外部不可变字节缓冲与一次性释放回调。拒绝可写共享 mmap（防 `E0948` 数据竞争），支持 `release_once(move self)` 与 `into_shared_buffer(move self) -> Result[SharedBuffer[u8], FrameVerifyErr]` |

### `std.sys.foreign_lease`

| 类型 / 常量 | 说明 |
| --- | --- |
| `SUB_BUCKET_*`（共 16 槽位） | `SUB_BUCKET_DATA(0)`、`INDEX(1)`、`FILTER(2)`、`META(3)`、`WAL(4)`、`NET_RX(5)`、`NET_TX(6)`、`TLS(7)`、`FFI_ARROW(8)`、`FFI_COMPRESS(9)`、`SCRATCH(10)`，汇总于 `@repr(.c)` 的 `SubBucketBytes16` |
| `ForeignMemoryLedger` / `ForeignLedgerValue` | 分别以引用句柄与纯值（`@no_alloc @no_suspend`）方式追踪外部 FFI 内存租借与未归因堆外 RSS 缺口（`unattributed_offheap_gap_bytes`） |
| `ForeignMemLease` / `ForeignLedgerEntry` | 每次外部注册返回的租约凭证（`ForeignMemLease` 标注 `@must_use("release the foreign memory registration")`），必须通过 `release_foreign` 归还后才能销毁账本 |

### `std.sys.workspace` 与 `governance`

提供 Kova/Keel 构建工具共享的清单与工作区解析器，核心类型包括 `BuildManifest`、`WorkspaceManifest`、`ModKovaManifest`、`ManifestDependency`、`ManifestLint`、`BuildOptionValue`，以及入口函数 `parse_mod_kova`、`parse_keel_mod`、`parse_keel_work`、`match_workspace_glob`、`workspace_relative_path` 等。

---

## 关键线性状态机方法速查

| 方法 | 签名 | 效应 / 说明 |
| --- | --- | --- |
| `PageLease.map_readonly_checked` | `pub fn map_readonly_checked(cookie: u64, byte_len: usize, page_align: usize, writable: bool) -> Result[PageLease, PageLeaseErr]` | 拒绝 `writable == true` 或 `< 4096` 非 2 的幂对齐 |
| `PageLease.request_cancel` | `pub fn request_cancel(move self) -> PageLease` | 将状态推进至 `CANCEL_REQUESTED` |
| `PageLease.mark_external_access_ended` | `pub fn mark_external_access_ended(move self) -> PageLease` | 外部访问静默后置为 `EXTERNAL_ACCESS_ENDED` |
| `PageLease.finalize_unmap_once` | `pub fn finalize_unmap_once(move self) -> (PageLease, Result[bool, PageLeaseErr])` | 原子授权仅一次 unmap；返回后仍须消费返回的 `PageLease` |
| `SuspendFrameCancelLedger.new` | `pub fn new(frame_gen: u64, pinned_for_ffi: bool) -> SuspendFrameCancelLedger` | `@no_alloc @no_suspend` |
| `SuspendFrameCancelLedger.on_late_io_completion` | `pub fn on_late_io_completion(move self, completion_gen: u64) -> (SuspendFrameCancelLedger, bool)` | `@no_alloc @no_suspend`；核对 generation 后解除 pin |
| `SuspendFrameCancelLedger.try_reclaim_frame` | `pub fn try_reclaim_frame(move self) -> (SuspendFrameCancelLedger, bool)` | `@no_alloc @no_suspend`；仅返回 `true` 时允许物理释放帧 |
| `ExternalBufferCapsule.from_owned` | `pub fn from_owned(base: *const u8, byte_len: usize, is_writable_shared_mmap: bool, release_cookie: u64, release_callback: fn(u64) -> void) -> Result[ExternalBufferCapsule, FrameVerifyErr]` | 入参失败时也会立即调用一次 `release_callback` 确保不泄漏外部内存 |
| `ExternalBufferCapsule.release_once` | `pub fn release_once(move self) -> Result[bool, FrameVerifyErr]` | 消费胶囊并至多执行一次释放回调 |

---

## 工程注意事项与安全不变量（内部参考）

1. **授权令牌不是 OS 资源拥有者**：`PageLease` 与 `SuspendFrameCancelLedger` 的 `destroy(move self)` 仅消费类型化跟踪令牌，**不会**自动调用 `munmap` 或 `free`。物理卸载必须由持有者在 `finalize_unmap_once` 返回 `Ok(true)` 或 `try_reclaim_frame` 返回 `true` 后执行；同时不要忘记对返回的后继令牌注册 `defer successor.destroy()`。
2. **禁止导入可写共享映射（`MutableExternalMappingForbidden`）**：`ExternalBufferCapsule.from_owned` 与 `import_immutable` 均强制拒绝 `is_writable_shared_mmap == true`，防止外部进程修改底层共享页而破坏 Kova 不可变视图的健全性。
3. **账本销毁前必须清零租约**：`ForeignMemoryLedger.destroy(self)` 会断言 `foreign_leases == 0`，未归还所有 `ForeignMemLease` 即销毁账本将触发运行时断言失败。
4. **应用级替代方案**：应用程序需要受控内存管理请使用 `std.mem.ArenaMgr` / `with (mem: arena)`；需要只读文件或零拷贝切片请使用 `std.fs` 与 `std.bytes`。
