---
title: "标准库四层架构与容器容量/效应契约规范"
description: "Kova v0.5.0 标准库四层包边界（Tier 1 冻结核心 23 包、实验性 12 包、x.* 13 扩展包、内部隔离包）以及容器统一容量双动词、失败归还所有权与 I/O Deadline 契约。"
sidebar:
  label: "04　标准库分层与容器契约"
  order: 4
---

本规范定义 Kova v0.5.0 标准库四层包边界、清单配置 `mod.kova` 校验规则，以及全系列标准容器、内存管理器与借用式 I/O 边界的统一契约（核对自 `docs/std-design-charter-v050.md`）。

---

## 1. 标准库四层包边界（v0.5.0）

Kova v0.5.0 将随工具链分发的全部标准与扩展包划分为 4 个严格边界层（共 37 个公开 `std.*` 包、13 个 `x.*` 扩展包及内部隔离包）：

| 层级 | 标识符 / 数量 | 包含包清单 | 稳定性承诺与编译器检查规则 |
| --- | --- | --- | --- |
| **Layer 1: 冻结核心标准库** | `TIER1_FREEZE`（23 包） | `std.bytes`、`std.collections`、`std.encoding`、`std.err`、`std.fmt`、`std.fs`、`std.hash`、`std.io`、`std.iter`、`std.json`、`std.math`、`std.mem`、`std.net`、`std.os`、`std.path`、`std.process`、`std.rand`、`std.regex`、`std.sync`、`std.task`、`std.text`、`std.time`、`std.url` | 整个 `0.5.x` 周期保持公开契约向后兼容；直接导入无警告。 |
| **Layer 2: 实验性标准库** | `STD_EXPERIMENTAL`（12 包） | `std.alloc`、`std.cli`、`std.compress`、`std.crypto`、`std.http`、`std.meta`、`std.obs`、`std.signal`、`std.testing`、`std.tls`、`std.unicode`、`std.uuid` | 带包级 `@experimental`；未在 `mod.kova` 列入 `allow_experimental` 且无 `@allow(experimental, reason: "...")` 时导入触发 **`W0113`**。 |
| **Layer 3: 官方离线扩展包** | `x.*`（13 包） | `x.archive`、`x.cache`、`x.config`、`x.csv`、`x.decimal`、`x.diag`、`x.dotenv`、`x.resilience`、`x.schema`、`x.semver`、`x.toml`、`x.validate`、`x.yaml` | 随主仓离线分发，聚焦应用级数据格式、配置与韧性组件，独立演进。 |
| **Layer 4: 受限底层与内部隔离包** | `INTERNAL_ONLY`（4 包） | `std.sys`、`std.contracts`、`std.internal`、`std.recipes` | 仅供编译器、形式化验证及 `kova query --recipe` 使用；**外部应用代码导入直接报硬错误 `E0925`**。 |

### 1.1 `v0.4.7 → v0.5.0` 包路径收敛与移除项

- `std.wasm`、`std.web`：已移除。
- `std.config`：已合并入 `x.config`。
- `std.extract` 中的 `BitpackReader`：移入实验性子模块 `std.bytes.bitpack`。
- 原 `std.{archive,cache,csv,decimal,diag,dotenv,resilience,schema,semver,toml,validate,yaml}`：全部迁出至 `x.*`。

---

## 2. `mod.kova` 清单契约

```kova
Mod { name: "order_service", edition: "0.5" }
kova_version = "0.5.0"
allow_experimental = ["std.http", "std.testing"]

[capabilities]
net = true
fs = ["config", "data"]
```

| 字段 | 必需 | 精确 Schema 与校验语义 |
| --- | :-: | --- |
| `Mod { name, edition }` | **是** | `edition` 仅接受 `"0.5"` 或 `"0.5.0"` |
| `kova_version` | 否 | 最低编译器版本要求（`major.minor.patch`） |
| `allow_experimental` | 否 | 精确且不重复的 `@experimental` 包名字符串数组（禁止通配符） |
| `[capabilities]` | 否 | 末尾能力声明表，仅允许唯一键 `fs`、`net`、`env`、`proc`、`ffi`、`unsafe`；取值为 `bool` 或非空作用域字符串数组（v0.5.0 执行静态模式审计，不作为运行期沙箱拦截） |

---

## 3. 容器构造、容量双动词与析构契约（COL-00 / COL-01）

### 3.1 构造与析构统一规范

| 操作类别 | 规范签名 | 行为与失败语义 |
| --- | --- | --- |
| **零分配空构造** | `T.new()` | 创建空容器，**绝对 0 次堆分配**（`@no_alloc`），关联全局默认堆；永不失败 |
| **Fail-fast 预分配** | `T.with_capacity(cap)` | 预留至少 `cap` 个逻辑元素空间；OOM 时快速中止（Trap） |
| **可失败预分配** | `T.try_with_capacity(cap)` | 返回 `Result[Self, CollectionErrorKind]`（`Bytes` 返回 `BytesErr`） |
| **显式管理器注入** | `T.new_in[M: BufferManager](mgr)` / `with_capacity_in(cap, mgr)` | 绑定作用域管理器；必须先创建管理器并注册 `defer mgr.destroy()`，再创建容器并 `defer c.destroy()`（LIFO 顺序） |
| **唯一规范析构器** | `destroy(move self) -> void` | 线性 `@unique` 容器唯一析构动词（极少数值句柄如 `ArenaMgr`、`MutIsland`、`BoundedVec` 为 `destroy(self)`；`BoundedWriter` 为 `close(self)`；`BigInt` 为 `release(self)`） |

> 已废止历史动词：`.create()`、`.release()`（容器析构语境）、`.dispose()`、按值 `destroy(self)`（对 `@unique` 容器）。

### 3.2 容量预留双动词矩阵

所有容量计数一律以**逻辑元素个数**为单位（`Bytes` 为字节数，`HashMap` 为条目数），绝不暴露底层哈希桶数量；`reserve*` 系列**永不改变 `len`、元素顺序或主动缩容**。

| 方法 | 成功后保证的最小容量 | 失败语义 |
| --- | --- | --- |
| `reserve(additional: usize)` | `>= checked(len + additional)` | 快速中止 |
| `try_reserve(additional: usize)` | `>= checked(len + additional)` | 返回 `Result[void, CollectionErrorKind]`；保持原内容与所有权不变 |
| `reserve_total(capacity: usize)` | `>= max(len, capacity)` | 快速中止 |
| `try_reserve_total(capacity: usize)` | `>= max(len, capacity)` | 返回 `Result[void, CollectionErrorKind]`；保持原内容与所有权不变 |

---

## 4. 失败不丢 `@unique` 所有权归还契约

任何接管了 `move value: T` 且可能失败的写入/插入/替换操作，失败时**禁止**返回裸 `bool` 或静默丢弃 `value`，必须将失败原因与完整未消费的值一并归还给调用方。

### 4.1 统一错误分类与拒绝载荷结构

| 类型 | 关键成员 / 变体 | 适用操作与语义 |
| --- | --- | --- |
| `CollectionErrorKind` | `IndexOutOfRange`、`CapacityExceeded`、`BudgetExceeded`、`AllocationFailed`、`InvalidHandle`、`RangeMismatch`、`SequenceExhausted`、`UnsupportedCapability` | 统一容器错误分类枚举 |
| `CapacityRejected[T]` | `pub kind: CollectionErrorKind`、`pub value: T` | `try_push` / `push_reserved` / `push_front_reserved` / `push_back_reserved` 满容或失败时归还 `value` |
| `InsertRejected[T]` | `pub kind: CollectionErrorKind`、`pub value: T` | `insert` / `insert_reserved` 下标越界或满容时归还 `value` |
| `ReplaceRejected[T]` | `pub kind: CollectionErrorKind`、`pub value: T` | `replace` 下标、键或代际句柄失效时归还 `value` |
| `UpsertReplaced[K, V]` | `pub unadopted_key: K`、`pub old_value: V` | `HashMap` / `IndexMap` / `BTreeMap` 更新已有键时保留原键，同时归还旧值与未被采纳的新键 |

### 4.2 热路径两阶段 `@no_alloc` 写入模式

1. **阶段 1（预留）**：`dst.try_reserve(count)?` —— 一次性完成溢出检查与扩容，失败不涉及元素所有权。
2. **阶段 2（零分配写入）**：在已预留容量内调用 `dst.push_reserved(move item)`（标注 `@no_alloc`），失败时通过 `catch rejected` 取回 `rejected.value`。

### 4.3 资源观测与配额控制

- `CollectionResourceStats`：`live_len`、`reserved_capacity`、`backing_units`、`reclaimable_slots`、`arena_backed`（零分配查询 `resource_stats(self)`）。
- `CollectionObserver`：绑定 `dyn CollectionResourceSink` 与 `backing_limit: u64`；配合 `*_observed` 方法拦截超限扩容（返回 `BudgetExceeded` 并归还原值）。
- 千分比水位线计算：`resource_within_watermark_permille` / `resource_utilization_permille`（纯整数运算避免浮点误差）。

---

## 5. 标准库容器规格矩阵

| 容器 | 所在包 | `@unique` / 析构 | 存储与核心契约特点 |
| --- | --- | --- | --- |
| `Vec[T]` | `std.collections` | `@unique` / `destroy(move self)` | 动态连续数组；支持 `push_reserved`（`@no_alloc`）、`as_slice` / `as_mut_slice`、`clear_with` / `destroy_with` |
| `BoundedVec[T]` | `std.collections` | 值句柄 / `destroy(self)` | 运行期固定 `max_len` 有界向量，绝不隐式扩容 |
| `ArrayVec[T, const N: usize]` | `std.collections.inline_vec` | `@unique` / `destroy(move self)` | 纯栈定长容器；全操作 `@no_alloc`；满容返回 `CapacityRejected[T]` |
| `SmallVec[T, const N: usize]` | `std.collections.inline_vec` | `@unique` / `destroy(move self)` | `len <= N` 内联在栈上（`spilled() == false`），超出后透明溢出到堆 |
| `Bytes` | `std.bytes` | `@unique` / `destroy(move self)` | 仿射可变字节缓冲；遵循 `try_with_capacity` / `reserve*`；OOM 返回 `BytesErr` |
| `HashMap[K, V]` | `std.collections` | `@unique` / `destroy(move self)` | `K: HashKey`；开放寻址 + 稠密有序条目；`upsert` 归还 `UpsertReplaced[K, V]` |
| `HashSet[T]` | `std.collections` | `@unique` / `destroy(move self)` | `T: HashKey`；支持 `insert_or_return`、`insert_reserved`、确定性集合运算 |
| `IndexMap[K, V]` / `IndexSet[K]` | `std.collections.inline_vec` | `@unique` / `destroy(move self)` | 严格保留插入顺序的哈希映射/集合；支持 `shift_remove`、`swap_remove`、`sort_by` |
| `BTreeMap[K, V]` / `BTreeSet[T]` | `std.collections.btree` | `@unique` / `destroy(move self)` | `K: BTreeKey`；支持 `lower_bound` / `upper_bound` / `range` / `btree_get_bytes`（零分配字节探针） |
| `Deque[T]` | `std.collections` | `@unique` / `destroy(move self)` | 环形数组双端队列；支持 `push_front_reserved` / `push_back_reserved` 与 `as_slice_ranges`（`@no_alloc @no_suspend`） |
| `RingBuf[T]`（`RingBuffer[T]`） | `std.collections.ring_buf` | `@unique` / `destroy(move self)` | 定容环形缓冲；`push`（`@no_alloc @no_suspend`）满返回 `CapacityRejected[T]`；`push_overwrite` 返回被逐出 `Option[T]` |
| `LruCache[K, V]` | `std.collections.lru` | `@unique` / `destroy(move self)` | 定容 LRU；`put` 返回被替换或逐出 `Option[LruEntry[K, V]]`；支持 `put_evacuated`（`V: Evacuable`） |
| `SlotMap[T]` / `TaggedSlotMap[Tag, T]` | `std.collections` | `@unique` / `destroy(move self)` | 带实例 provenance + 32 位防 ABA 代际号（耗尽即退休槽位，不回绕）；`insert_reserved` 返回 `SlotKey` |
| `EntityStore[T]` | `std.collections` | `@unique` / `destroy(move self)` | 基于 `SlotMap` 的实体租约仓库，防重入与同实体成对修改（`LeaseErr`） |
| `PriorityQueue[T]` | `std.collections` | `@unique` / `destroy(move self)` | 最小堆（`create_max()` 最大堆）；同优先级按单调 `u64` 严格 FIFO（`pop` 至空重置序号）；`push_reserved` 失败归还 `CapacityRejected[PriorityItem[T]]` |
| `ConcurrentMap[K, V]` | `std.collections` | 分片并发哈希映射 | 2 的幂分片；`compute` 乐观快照比较，同分片写冲突返回 `ComputeError.Conflict` |
| `BitSet` | `std.collections` | 定长位集合 | 越界 `insert`/`remove`/`toggle` 报错且绝不静默扩张；尾部填充位保证清零 |

---

## 6. I/O 借用、单调 `Deadline` 与内存/任务效应边界

### 6.1 `Reader` / `Writer` 与 `Deadline` 契约

- **`Reader.read(mut self, dst: []mut u8) -> Result[usize, IoErr]`**：仅在单次调用期间借用 `dst`，仅保证前 `n` 个返回值字节已初始化；对非空 `dst` 返回 `Ok(0)` 表示正常 EOF。
- **`Writer.write(mut self, src: []u8) -> Result[usize, IoErr]`**：允许短写，绝不保留 `src` 切片借用。
- **`io.read_exact` / `io.write_all`**：在多次短读写重试中全程共享**同一个绝对单调 `Deadline`**（禁止内部重置超时），空切片直接成功，遇提前 EOF 返回 `IoErr.UnexpectedEof`，遇零写入返回 `IoErr.WriteZero`。
- **`TcpStream` / `TlsStream` 的 `recv_bytes`**：在内存不足时于读取数据前直接返回 `OutOfMemory`，与 `IoFailed`、`EOF`、`Timeout`、`Canceled` 严格分离。
- **跨挂起切片规则（`E0912`）**：可挂起 I/O 重试中裸切片不可跨挂起点存活，改用拥有堆存储的 `read_append` / `write_buffer`（传递 `Bytes`）。

### 6.2 作用域内存与结构化并发边界

- **`ArenaMgr` / `BudgetArenaMgr` / `QuotaArenaMgr`**：必须设置有限字节预算（传入 `i64.MAX` 触发 `W1210`）；循环内临时分配必须将 `ArenaMgr` 下沉至单次迭代内（否则触发 `W1211`）。
- **`TaskMgr` / `TaskScope`**：所有并发子任务必须归属于 `TaskScope`，退出作用域时自动取消并等待回收（`defer scope.destroy()`）；支持 `try_spawn_permit` 两阶段预留防止过载时丢失 `@unique` 资源；纯 CPU 任务通过 `mgr.offload_cpu(@no_suspend fn() -> T)` 卸载。
- **`std.contracts` 形式化规约注解**：标准库在检查阶段提取 `@requires`、`@ensures`、`@loop_invariant`、`@decreases`、`@model_invariant`、`@proves`、`@assumes`、`@observes`、`@complexity`、`@trusted` 验证义务（应用源码禁止直接 `import std.contracts`，否则报 `E0925`）。
