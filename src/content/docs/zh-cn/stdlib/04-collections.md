---
title: "std.collections · 标准容器与所有权契约"
description: "std.collections 完整参考：Vec、BoundedVec、ArrayVec、SmallVec、HashMap、HashSet、IndexMap、BTreeMap、Deque、RingBuf、SlotMap、EntityStore、PriorityQueue、ConcurrentMap、LruCache、BitSet、Slice 原语、Key/StableKey、CollectionObserver 与 CapacityRejected 契约。"
sidebar:
  order: 5
---

`std.collections` 是 Kova v0.5.0 最核心的容器体系，覆盖动态数组、栈内联数组、哈希/有序映射与集合、双端与环形队列、代际槽位表、实体租约存储、优先队列、并发分片映射与 LRU 缓存。全系列容器统一遵守 **COL-00 / COL-01 契约**：零分配 `.new()`、区分增量与总量的 `reserve*` 双动词、统一 `destroy(move self)` 析构，以及**失败绝不丢弃 `@unique` 输入所有权**。

> **导入方式**：
> ```kova
> // 核心容器、错误与 Key/Resource/Slice 原语
> import std.collections.{
>     Vec, BoundedVec, HashMap, HashSet, Deque, SlotMap, TaggedSlotMap, SlotKey, Handle,
>     EntityStore, EntityId, LeaseErr, PriorityQueue, PriorityItem, ConcurrentMap, ComputeError,
>     BitSet, CollectionErrorKind, CapacityRejected, InsertRejected, ReplaceRejected, UpsertReplaced,
>     CollectionObserver, CollectionResourceStats, HashKey, StableHashKey, StableKey, HashSeed, ByteKey, PairKey,
> }
> // 子包：有序 B 树、内联向量与有序映射、环形缓冲、LRU 缓存
> import std.collections.btree.{BTreeMap, BTreeSet, BTreeKey, StableOrdKey, BTreeEntryView, BTreeStats}
> import std.collections.inline_vec.{ArrayVec, SmallVec, IndexMap, IndexSet}
> import std.collections.ring_buf.{RingBuf, RingBuffer}
> import std.collections.lru.{LruCache, LruEntry, Evacuable}
> ```
> 速查命令：`kova query std.collections --json` / `kova query Vec.try_push --json --schema=3`

---

## 统一契约与核心类型总览

### 1. 统一构造、容量与错误归还模型

| 类型 / 枚举 | 关键字段 / 变体 | 核心职责 |
| --- | --- | --- |
| `CollectionErrorKind` | `IndexOutOfRange`、`CapacityExceeded`、`BudgetExceeded`、`AllocationFailed`、`InvalidHandle`、`RangeMismatch`、`SequenceExhausted`、`UnsupportedCapability` | 全容器统一错误分类；绝不将缺失（`Option`）、容量失败（`Result`）与 Trap 混为裸 `bool`。 |
| `CapacityRejected[T]` | `pub kind: CollectionErrorKind`、`pub value: T` | 写入或预留空间不足时，把失败原因与**未消费的输入值 `T`** 原样归还给调用方。 |
| `InsertRejected[T]` | `pub kind: CollectionErrorKind`、`pub value: T` | 按下标插入（`insert` / `insert_reserved`）越界或满容时归还输入 `value`。 |
| `ReplaceRejected[T]` | `pub kind: CollectionErrorKind`、`pub value: T` | 原地替换（`replace`）下标、键或代际句柄无效时归还输入 `value`。 |
| `UpsertReplaced[K, V]` | `pub unadopted_key: K`、`pub old_value: V` | `HashMap` / `IndexMap` / `BTreeMap` 更新已有键时保留原键，同时归还旧值与未被采纳的新键。 |
| `DequeSliceRanges` | `pub first_start: i64`、`pub first_len: i64`、`pub second_start: i64`、`pub second_len: i64` | 描述环形缓冲区最多两段逻辑连续区间；`circular_slice_ranges(head, len, cap)` 标注 `@no_alloc @no_suspend`。 |

**容量预留双动词规律**：
- `reserve(additional: usize)` / `try_reserve(additional: usize)`：保证最终逻辑容量 `>= checked(len + additional)`。
- `reserve_total(capacity: usize)` / `try_reserve_total(capacity: usize)`：保证最终逻辑容量 `>= max(len, capacity)`。
- 一律以**逻辑元素数**为单位，且不会改变 `len`、元素顺序或隐式缩容。

---

## 核心容器详表

### 1. 连续线性容器：`Vec[T]`、`BoundedVec[T]`、`ArrayVec[T, N]`、`SmallVec[T, N]`

| 容器 | 所在包 | `@unique` / 析构 | 存储策略与核心特点 |
| --- | --- | --- | --- |
| `Vec[T]` | `std.collections` | `@unique` / `destroy(move self)` | 默认动态数组；支持 `new()`（0 分配）、`new_in[M: BufferManager](mgr)`、`with_capacity` / `try_with_capacity`、`push` / `try_push` / `push_reserved`（`@no_alloc`）、`insert` / `insert_reserved`、`replace`、`pop`、`remove`（保序）/`swap_remove`（`O(1)`）、`shrink_to_fit`、`clear_with` / `destroy_with`、`sort_by` / `sort_by_no_suspend`、`as_slice` / `as_mut_slice`。 |
| `BoundedVec[T]` | `std.collections` | 值句柄 / `destroy(self)` | 运行期固定最大容量 `max_len` 的有界向量；`push` 与 `replace` 均带形式化合约且绝不隐式扩容。 |
| `ArrayVec[T, const N: usize]` | `std.collections.inline_vec` | `@unique` / `destroy(move self)` | 纯栈定长容量 `N` 容器，全部操作标注 `@no_alloc`，满容时返回 `CapacityRejected[T]`。 |
| `SmallVec[T, const N: usize]` | `std.collections.inline_vec` | `@unique` / `destroy(move self)` | `len <= N` 时内联存储在栈上（`spilled() == false`），超过 `N` 时透明溢出到堆；支持 `shrink_to_inline()`。 |

### 2. 哈希映射与有序映射：`HashMap`、`IndexMap`、`BTreeMap` 与集合

| 容器 | 所在包 | 键约束 | 核心特点与常用方法 |
| --- | --- | --- | --- |
| `HashMap[K, V]` | `std.collections` | `K: HashKey` | `@unique`，开放寻址索引 + 稠密有序条目数组（默认保序删除）；支持 `with_capacity_and_seed(cap, seed)`、`rehash`、`upsert` / `insert` / `insert_reserved` / `replace`、`get` / `get_mut`（返回 `Option[[]V]` / `Option[[]mut V]`）、`index_of` / `get_index`、`remove` / `remove_entry` / `swap_remove`、`clear_with` / `destroy_with`。 |
| `HashSet[T]` | `std.collections` | `T: HashKey` | `@unique`，基于 `HashMap[T, bool]`；提供 `insert_or_return`、`insert_reserved`、`remove_value`、`swap_remove_value`，以及无副作用确定性 `union`、`intersection`、`difference`。 |
| `IndexMap[K, V]` | `std.collections.inline_vec` | `K: HashKey` | `@unique`，显式保序哈希映射；额外提供 `shift_remove`（严格保序）、`swap_remove`、`sort_by`（稳定原地排序且即时修复桶索引）与 `get_index(index)`。配套 `IndexSet[K]`。 |
| `BTreeMap[K, V]` | `std.collections.btree` | `K: BTreeKey` | `@unique`，有序 B 树映射（内置支持 `i64`/`i32`/`u32`/`u64`/`usize`/`isize`/`bool`/`String`/`ByteKey`/`PairKey`/`StableKey`）；提供 `first`/`last`/`min`/`max`、`lower_bound`/`upper_bound`/`first_ge`/`first_gt`/`last_le`/`last_lt`、`range(start, end)`/`range_inclusive`、`stats()`、`validate()` 及无分配字节探针 `btree_get_bytes`。配套 `BTreeSet[T]`。 |

### 3. 双端队列、环形缓冲与缓存：`Deque`、`RingBuf`、`LruCache`

| 容器 | 所在包 | `@unique` / 析构 | 核心特点与常用方法 |
| --- | --- | --- | --- |
| `Deque[T]` | `std.collections` | `@unique` / `destroy(move self)` | 基于环形数组的双端队列；支持 `push_front` / `push_back`、`push_front_reserved` / `push_back_reserved`（不扩容，满返回 `CapacityRejected[T]`）、`pop_front` / `pop_back`、`as_slice_ranges()`、`make_contiguous()`。 |
| `RingBuf[T]`（别名 `RingBuffer[T]`） | `std.collections.ring_buf` | `@unique` / `destroy(move self)` | 有界环形缓冲区；`push`（`@no_alloc @no_suspend`）满容返回 `CapacityRejected[T]`，而 `push_overwrite` / `push_overwrite_back` / `push_overwrite_front` 显式逐出并返回被覆盖的旧元素 `Option[T]`；支持 `remaining()`、`is_full()`、`drain()`。 |
| `LruCache[K, V]` | `std.collections.lru` | `@unique` / `destroy(move self)` | 定容 LRU 缓存（`K: HashKey`）；`put` 返回被替换的旧项或被逐出的最久未用项 `Option[LruEntry[K, V]]`；`get` 刷新热度而 `peek` 不刷新；若 `V: Evacuable`，支持 `put_evacuated` 将 Arena 值安全撤离入缓存。 |

### 4. 稳定句柄、实体租约、优先队列、并发分片表与位集

| 容器 | 所在包 | 关键句柄 / 错误类型 | 核心特点与常用方法 |
| --- | --- | --- | --- |
| `SlotMap[T]` | `std.collections` | `SlotKey { index: i64, generation: u64 }` | `@unique`，带实例 provenance 标签 + 32 位防 ABA 代际号的稳定槽位表（句柄耗尽不回绕而是退休槽位）；提供 `insert` / `insert_reserved`、`get` / `get_mut`、`replace`、`remove`、`contains`、`key_at`；支持强类型变体 `TaggedSlotMap[Tag, T]` 与 `Handle[Tag]`。 |
| `EntityStore[T]` | `std.collections` | `EntityId` / `LeaseErr` | `@unique`，基于 `SlotMap[T]` 封装的实体租约仓库，防重入读写与成对修改冲突（`LeaseErr`：`StaleOrInvalidEntity`、`ReentrancyLeaseConflict`、`SameEntityPairForbidden`）；提供 `validate_id`、`read`、`modify`、`modify_pair`。 |
| `PriorityQueue[T]` | `std.collections` | `PriorityItem[T] { priority: i64, value: T }` | `@unique`，默认最小堆（`create_max()` 为最大堆），同优先级按单调 `u64` 序号严格 FIFO 稳定出队；`pop` 保留容量并在队空时重置序号；`drain_sorted()` 按序全部取出；`push_reserved` 失败返回 `CapacityRejected[PriorityItem[T]]`。 |
| `ConcurrentMap[K, V]` | `std.collections` | `ComputeError[E]`（`Conflict` / `Callback(E)`） | 分片并发哈希映射（默认或 `with_shards(count)`，2 的幂分片）；提供 `get_cloned`、`insert`、`remove`、`compute`（乐观快照比较提交，同分片写冲突返回 `Conflict`）、`upsert_with`、`retain`。 |
| `BitSet` | `std.collections` | `CollectionErrorKind` | 定长整数域 `[0, num_bits)` 位集合；越界 `insert`/`remove`/`toggle` 返回错误且绝不静默扩张，尾部填充位始终清零；支持 `resize`、`union`、`intersection`、`difference`、`to_vec()`。 |

---

## 切片原语、键抽象与资源观测

### 1. 切片安全原语（`std.collections`）

全部基础下标原语均为 `@no_alloc @no_suspend`：
- `slice_get[T](values: []T, index: i64) -> Option[T]`
- `subslice[T](values: []T, start: i64, end: i64) -> Option[[]T]` / `subslice_mut[T](values: []mut T, start: i64, end: i64) -> Option[[]mut T]`
- `split_at[T](values: []T, mid: i64) -> Option[([]T, []T)]` / `split_at_mut[T](values: []mut T, mid: i64) -> Option[([]mut T, []mut T)]`
- `slice_replace[T](values: []mut T, index: i64, value: T) -> Result[T, ReplaceRejected[T]]`
- `slice_swap[T](values: []mut T, first: i64, second: i64) -> bool`
- `slice_for_each` / `slice_for_each_mut` / `slice_map_range`（校验不相交半开区间后原地映射）

### 2. 键 Trait 与稳定键封装（`std.collections`）

- **`HashKey`**（`hash(self) -> i64`、`equal(self, other: Self) -> bool`）与 **`BTreeKey`**（`compare(self, other: Self) -> i64`）：内置实现覆盖整数、布尔与 `String`。
- **`StableKey[T]`**：配合 `StableHashKey` / `StableOrdKey` 与 `KeyDependencies`（`ImmutableValue`、`MutableStorage`、`ExternalState`），确保自定义键的哈希与比较只依赖不可变值并满足静态效应检查；`StableKey.new(item, KeyDependencies.ImmutableValue)` 返回 `Result[StableKey[T], CollectionErrorKind]`。
- **零分配辅助键**：`ByteKey { bytes: []u8 }`、`PairKey[A, B]`、`HashSeed`，以及免拷贝字符串表探针 `hash_get_bytes` / `btree_get_bytes`（支持直接用 `[]u8` 查询 `String` 键映射，零分配）。
- **代数律自检**：`hash_key_laws` 与 `ordered_key_laws` 可在测试中抽样检验自反性、对称性、传递性与哈希-相等一致性。

### 3. 确定性资源观测与配额控制（`CollectionObserver`）

- **`CollectionResourceStats`**：纯快照结构（`live_len`、`reserved_capacity`、`backing_units`、`reclaimable_slots`、`arena_backed`），可通过 `resource_stats(self)` 零分配查询。
- **`CollectionObserver`**：绑定 `dyn CollectionResourceSink` 与字节上限 `backing_limit: u64`；配合 `*_observed` 方法（如 `Vec.try_push_observed`、`HashMap.upsert_observed`、`SlotMap.insert_observed`），实时审计 `Grow` / `Spill` / `Rehash` / `Compact` 与各类拒绝事件（`CollectionResourceOp`），并在超出 `backing_limit` 时主动拒绝扩容并返回输入所有权。
- **水位线判断**：`resource_within_watermark_permille(live_len, reserved_cap, limit_permille)` 与 `resource_utilization_permille(live_len, reserved_cap)` 以整数千分比避免浮点舍入误差。

---

## 实战代码范例

### 范例 1：两阶段预留 + `@no_alloc` 写入 + 满容所有权恢复

```kova
package demo.collections_reserved

import std.collections.{CapacityRejected, CollectionErrorKind, Vec}

pub fn push_batch_no_drop(
    mut dst: Vec[i64],
    items: []i64,
) -> Result[void, CollectionErrorKind] {
    // 阶段 1：一次性检查溢出并预留目标增量容量
    dst.try_reserve(builtin.to[usize](items.len()))?

    // 阶段 2：在已预留容量内写入，push_reserved 保证 0 次堆分配
    for val in items {
        dst.push_reserved(val) catch rejected {
            return Err(rejected.kind)
        }
    }
    return Ok(void)
}
```

### 范例 2：`SlotMap` 与 `EntityStore` 安全实体借用及防重入

```kova
package demo.collections_entity

import std.collections.{EntityId, EntityStore, LeaseErr}

struct Account {
    balance: i64,
}

pub fn transfer(
    mut store: EntityStore[Account],
    from: EntityId,
    to: EntityId,
    amount: i64,
) -> Result[void, LeaseErr] {
    // modify_pair 自动检查两句柄有效性、非同一实体（防双重可变借用）与防重入
    store.modify_pair(from, to, |mut src, mut dst| {
        src.balance -= amount
        dst.balance += amount
    })?
    return Ok(void)
}
```

---

## 工程注意事项与常见陷阱

1. **存放 `@unique` 元素的容器清理**：对于存储 `@unique` 元素的容器，使用 `clear_with` / `destroy_with` 显式清理元素，避免在回调内部再次修改或销毁同一容器。
2. **`ConcurrentMap.compute` 冲突边界**：任何在同一分片（即便不是同一个键）上发生的并发写入都会使 `compute` 返回 `ComputeError.Conflict`，调用方应按业务需求做有界重试。
3. **`PriorityQueue` 序号耗尽**：`PriorityQueue` 使用单调 `u64` 维持同优先级 FIFO 顺序；虽然 64 位计数极难耗尽，但 `push_reserved` 仍对极值情况定义并返回 `CollectionErrorKind.SequenceExhausted`。当队列 `pop()` 至空时，内部序号会自动归零。
4. **`Vec.get` / `HashMap.get` 返回借用视图切片**：`get` 返回 `Option[[]T]`（或 `[]V`），`get_mut` 返回 `Option[[]mut T]`，在触发容器扩容、重哈希或销毁前必须结束该借用。
