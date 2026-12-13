---
title: "std.mem · 内存管理器、隔离岛与共享块"
description: "std.mem 参考：ArenaMgr/BudgetArenaMgr/PoolMgr 等作用域管理器、MutIsland/FrozenIsland 隔离岛、BufferBuilder/SharedBuffer 零拷贝块、FrozenVersionSlot 版本槽、Endian 类型与布局见证 Trait。"
sidebar:
  order: 3
---

`std.mem` 是 Kova 核心内存与跨任务共享基础设施，提供三大正交能力：
1. **作用域内存管理器**：通过 `ArenaMgr`、`BudgetArenaMgr`、`QuotaArenaMgr`、`PoolMgr`、`GenPool64Mgr`、`PolicyMgr` 及实验性 `LocalGcMgr` 控制分配预算与回收周期。
2. **隔离岛与无锁版本发布**：`MutIsland[Root]` / `FrozenIsland[Root]`、`BufferBuilder[T]` / `Block[T]` / `SharedBuffer[T]`、`FrozenVersionSlot[T]`、`AtomicFrozen[T]` 与 `SwapBox[T]`。
3. **跨平台字节序与布局见证**：`Le16`/`Le32`/`Le64`/`Be16`/`Be32`/`Be64`，以及 `BitwiseCopy`、`AnyBitPattern`、`NoPadding` 见证 trait。

> **导入方式**：
> ```kova
> import std.mem.{ArenaMgr, BudgetArenaMgr, PoolMgr, BufferBuilder, Block, SharedBuffer, BlockErr}
> ```
> 速查命令：`kova query std.mem --json`

---

## 核心类型、枚举与 Trait

### 1. 作用域内存管理器与隔离岛

| 名称 | 种类 | 所有权 / 析构 | 职责与核心特性 |
| --- | --- | --- | --- |
| `ArenaMgr` | `struct` | `destroy(self) -> void` | 区域分配器，支持 `with (mem: arena)` 与 `Vec.new_in(arena)`，结束时整块释放。实现 `IslandManager` 与 `BufferManager`。 |
| `ArenaRef[T]` | `struct` | 借用管理引用 | 绑定 `ArenaMgr` 内的受管对象引用，支持 `try_borrow_read` / `try_borrow_write` 借用检查。 |
| `BudgetArenaMgr` | `struct` | `destroy(self) -> void` | 带硬预算上限、内联 fast-path（`alloc_fast_64`）与 `try_reserve` 的高性能 Arena。 |
| `QuotaArenaMgr` | `struct` | `destroy(self) -> void` | 带字节配额计数与 `quota_exceeded_count()` 审计的 Arena。 |
| `PoolMgr` | `struct` | `destroy(self) -> void` | 固定槽位大小与数量的定长对象池（`alloc_slot` / `free_slot`）。 |
| `GenPool64Mgr` | `struct` | `destroy(self) -> void` | 带 64 位代际校验与 `alloc_slot_fast` 的防悬垂定长池。 |
| `PolicyMgr` | `struct` | 包装 `dyn MemManager` 与 `dyn MemPolicy` | 基于准入策略（`admit` / `record`）的策略代理管理器。 |
| `LocalGcMgr` | `@unique` `@experimental` | `destroy(move self) -> void` | 仅限单所有者隔离岛内部的局部图回收器，支持主动 `collect()`，无全局 STW。 |
| `MutIsland[Root]` | `@unique` | `destroy(self) -> void` | 单任务独占的可变对象隔离岛（`ArenaIsland[Root]` 为其别名），可 `freeze()` 冻结为只读岛或 `adopt` 子岛。 |
| `FrozenIsland[Root]` | `@unique` | `destroy(self) -> void` | 引用计数的不可变隔离岛，支持 `retain()` 跨任务共享及 `try_thaw()` 唯一解冻回 `MutIsland`。 |
| `IslandCreateErr` | `enum` | 值类型 | 变体：`BudgetExceeded`、`OutOfMemory`。 |
| `MemManager` / `MemPolicy` / `IslandManager` | `trait` | 接口约束 | 自定义内存后端、准入策略与隔离岛预算提供方抽象。 |

### 2. 有界缓冲块与无锁版本槽

| 名称 | 种类 | 所有权 / 析构 | 职责与核心特性 |
| --- | --- | --- | --- |
| `BufferBuilder[T]` | `@unique` | `destroy(move self) -> void` | 定长对齐缓冲区构造器，逐元素 `write_next` 写满后 `finish()` 转为 `Block[T]`。 |
| `Block[T]` | `@unique` | `destroy(move self) -> void` | 唯一拥有固定对齐内存块，可修改元素或 `freeze()` 冻结为 `SharedBuffer[T]`。 |
| `SharedBuffer[T]` | `@unique` | `destroy(move self)` / `release(move self) -> bool` | 不可变引用计数共享块，支持 O(1) `retain()`、`slice(offset, len)` 切片与 `try_thaw()` 解冻。 |
| `BlockErr` | `enum` | 值类型 | `BudgetExceeded`、`InvalidAlignment`、`SizeOverflow`、`LiveLeaseConflict`、`SharedThawForbidden`、`CapacityFull`、`IncompleteInit`、`OutOfBounds`。 |
| `FrozenVersionSlot[T]` | `@unique` | `destroy(move self)` / `release_slot_owner(move self)` | 多读者单写者热更新版本槽（约束 `T: VersionSlotValue`，内置支持 `i64`、`SharedBuffer[T]`、`FrozenIsland[T]`）。 |
| `FrozenVersionSlotRef[T]` / `FrozenLease[T]` | `@unique` | `destroy(move self)` / `release(move self)` | 计数槽位句柄与读者租约；活跃租约会阻止旧版本提前回收。 |
| `VersionSlotErr` | `enum` | 值类型 | `SlotClosed`、`AlreadyClosed`、`ConcurrentPublishRejected`、`BudgetBackpressure`、`InvalidCandidateBytes`、`OutOfMemory`、`Cancelled`。 |
| `AtomicFrozen[T]` / `SwapBox[T]` | `struct` | `destroy(self) -> void` | 基于 `CoMutex` 门控的原子冻结岛指针与无锁风格快照交换盒。 |

### 3. 字节序与布局见证（Layout Witnesses）

| 名称 | 种类 | 说明 |
| --- | --- | --- |
| `Le16` / `Le32` / `Le64` | `@repr(.c)` 值结构体 | 小端定宽整数封装（派生 `BitwiseCopy, AnyBitPattern, NoPadding`），提供 `.new(v)`、`.get()`、`.from_bytes(...)`、`.to_bytes()`。 |
| `Be16` / `Be32` / `Be64` | `@repr(.c)` 值结构体 | 大端定宽整数封装，方法同上。 |
| `BitwiseCopy` / `AnyBitPattern` / `NoPadding` | 标记 `trait` | 二进制布局安全契约（配合 `@derive(...)` 使用），可通过 `bitwise_copy_proof[T]()` 等取得零开销编译期见证。 |

---

## 常用函数与方法速查

### 内存管理器

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `ArenaMgr.new(budget: i64) -> ArenaMgr` | — | 按字节预算创建 Arena（可失败版为 `try_create(budget) -> Option[ArenaMgr]`）。 |
| `arena.used(self) -> i64` / `live(self) -> i64` / `limit_bytes(self) -> i64` | — | 查询已用字节、当前活跃对象数与预算上限。 |
| `BudgetArenaMgr.new(limit_bytes: i64) -> BudgetArenaMgr` | — | 创建带硬预算的 Arena；支持 `with_id(pool_id, limit_bytes)`。 |
| `ba.alloc_fast_64(self, size: i64, align: i64) -> i64` | `@inline(always)` `@no_suspend` | 64 位对齐快速分配路径。 |
| `QuotaArenaMgr.new(limit_bytes: i64) -> QuotaArenaMgr` | — | 创建配额 Arena；`quota_exceeded_count()` 记录超限次数。 |
| `PoolMgr.new(slot_size: i64, slot_count: i64) -> PoolMgr` | — | 创建定长池；`alloc_slot() -> i64` 与 `free_slot(pointer: i64) -> bool` 均标注 `@no_suspend`。 |
| `GenPool64Mgr.new(slot_size: i64, slot_count: i64) -> GenPool64Mgr` | — | 创建带 64 位代际防护的定长池。 |
| `alloc_typed_fast[T, Mgr: MemManager](mgr: Mgr) -> i64` | `@inline(always)` | 按类型 `T` 的尺寸与对齐从指定管理器快速分配。 |

### `BufferBuilder`、`Block` 与 `SharedBuffer`

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `is_valid_block_alignment(align: i64) -> bool` | `@pure` `@no_alloc` `@no_suspend` | 校验块对齐要求是否为合法的 2 的幂。 |
| `BufferBuilder[T].new(capacity: i64, alignment: i64) -> Result[BufferBuilder[T], BlockErr]` | — | 创建容量与对齐固定的构建器（另有 `with_ids(alloc_id, owner_pool_id, capacity, alignment)`）。 |
| `builder.write_next(mut self, move value: T) -> Result[void, BlockErr]` | — | 顺序写入下一个槽位，满容返回 `Err(BlockErr.CapacityFull)`。 |
| `builder.finish(move self) -> Result[Block[T], BlockErr]` | — | 若所有槽位均已初始化则提交为 `Block[T]`，否则返回 `Err(BlockErr.IncompleteInit)`。 |
| `block.freeze(move self) -> Result[SharedBuffer[T], BlockErr]` | — | 将唯一块冻结为可跨任务共享的只读 `SharedBuffer[T]`。 |
| `shared.retain(self) -> SharedBuffer[T]` | — | 增加引用计数并返回新的共享视图句柄。 |
| `shared.slice(self, offset: i64, length: i64) -> Result[SharedBuffer[T], BlockErr]` | — | 零拷贝子切片，共享底层控制块生命周期。 |
| `shared.try_thaw(move self) -> Result[Block[T], SharedBuffer[T]]` | — | 仅当唯一引用且未子切片时解冻回 `Block[T]`；否则把原 `SharedBuffer[T]` 完整归还给调用方。 |

---

## 实战代码范例

### 范例 1：`ArenaMgr` 作用域与绑定容器

```kova
package demo.mem_arena

import std.collections.{Vec}
import std.mem.{ArenaMgr}

pub fn sum_in_arena(limit: i64) -> i64 {
    let arena = ArenaMgr.new(64 * 1024)
    defer arena.destroy()

    let mut scratch = Vec[i64].with_capacity_in(limit, arena)
    defer scratch.destroy()

    let mut i: i64 = 0
    while i < limit {
        scratch.push(i * 2)
        i += 1
    }

    let mut total: i64 = 0
    for item in scratch.as_slice() {
        total += item
    }
    return total
}
```

### 范例 2：构造不可变共享块并安全子切片

```kova
package demo.mem_shared_block

import std.mem.{BlockErr, BufferBuilder, SharedBuffer}

pub fn build_shared_header() -> Result[SharedBuffer[u8], BlockErr] {
    let mut builder = BufferBuilder[u8].new(4, 16)?
    errdefer (move builder).destroy()

    builder.write_next(0x4B)?
    builder.write_next(0x4F)?
    builder.write_next(0x56)?
    builder.write_next(0x41)?

    let block = (move builder).finish()?
    let shared = (move block).freeze()?
    let slice = shared.slice(0, 2)?
    (move shared).destroy()
    return Ok(move slice)
}
```

---

## 工程注意事项与常见陷阱

1. **严格遵守 LIFO 销毁顺序**：使用 `Vec.new_in(arena)` 时，必须先声明 `let arena = ...; defer arena.destroy()`，再声明容器并 `defer container.destroy()`，确保容器先于底层管理器销毁。
2. **`BufferBuilder.finish` 要求写满全部容量**：`finish(move self)` 会检查 `initialized_len == capacity`，未写满将返回 `BlockErr.IncompleteInit`；若写入中途失败，请确保对未消费的 `builder` 调用 `destroy()`。
3. **`SharedBuffer.try_thaw` 不会丢弃句柄**：解冻失败（例如存在其他引用或它是一个子切片）时，`Err(shared)` 会把原 `SharedBuffer[T]` 退回给你，切勿忘记在 `Err` 分支里释放它。
4. **`FrozenVersionSlot` 与并发发布**：`FrozenVersionSlot.publish` 不允许未串行化的并发发布冲突（返回 `ConcurrentPublishRejected`），且在旧租约全部 `release()` 前新发布需受 `budget_limit_bytes` 约束（超限时返回 `BudgetBackpressure`）。
