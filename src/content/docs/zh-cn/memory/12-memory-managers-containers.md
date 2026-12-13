---
title: 第 12 章：内存管理器与标准容器契约
description: "深入理解 Kova 的分层内存模型、ArenaMgr 与 with (mem: ...) 作用域分配、std.alloc 底层分配器，以及 v0.5.0 统一的容器容量、零分配构造与 CapacityRejected[T] 所有权归还契约。"
sidebar:
  label: "12　内存管理器与容器"
  order: 12
---

性能高度可预测的系统软件，通常不会把所有对象都塞进同一个全局堆分配器里。HTTP 请求生命周期的临时 AST、游戏引擎单帧的粒子缓冲、高频撮合引擎的订单池、严格禁止动态分配的嵌入式热路径——它们对内存分配的延迟、碎片和上限有着完全不同的要求。

Kova 将内存管理拆分为清晰的三层，并用一套全标准库统一的容器契约把它们无缝粘合在一起。

## Kova 的三层内存模型

```text
┌──────────────────────────────────────────────────────────┐
│ 第 1 层：栈与内联定长存储（零堆分配，@no_alloc 友好）        │
│   [N]T, ArrayVec[T, const N: usize], SmallVec[T, N]      │
├──────────────────────────────────────────────────────────┤
│ 第 2 层：作用域内存管理器（std.mem，Tier 1 / 部分实验）      │
│   ArenaMgr, BudgetArenaMgr, QuotaArenaMgr, PoolMgr,      │
│   GenPool64Mgr, PolicyMgr, LocalGcMgr (@experimental)    │
├──────────────────────────────────────────────────────────┤
│ 第 3 层：底层字节分配器（std.alloc，@experimental）         │
│   Allocator trait, Layout, FixedBufferAllocator,         │
│   SystemAllocator, FaultInjectAllocator                  │
└──────────────────────────────────────────────────────────┘
```

默认情况下，普通容器（如 `Vec[T].new()`）按需向全局堆增长；但你可以随时将它们切换到显式内存管理器或纯栈内联存储，而无需重写核心业务逻辑。

## 作用域内存管理器：`std.mem` 与 `with (mem: ...)`

在服务端请求处理、编译器 Pass 或批量解析任务中，最常见且最高效的模式是**区域分配（Arena Allocation）**：请求进来时创建一个 `ArenaMgr`，请求期间的所有临时分配通过指针递增（Bump Allocation）以 $O(1)$ 完成，请求结束时通过 `defer arena.destroy()` 一次性释放整块内存。

### 使用 `ArenaMgr` 与 `with (mem: arena)`

```kova
import std.mem.{ArenaMgr}

struct OrderNode {
    id: i64,
    amount: i64,
}

fn handle_request(fee: i64) -> i64 {
    // 创建一个预算为 64 KiB 的作用域 Arena
    let req_arena = ArenaMgr.new(64 * 1024)
    defer req_arena.destroy()

    // 在词法作用域内绑定当前内存上下文
    let total = with (mem: req_arena) {
        let node = new OrderNode { id: 1, amount: 150 }
        assert_eq(req_arena.live(), 1)
        node.amount + fee
    }

    // 离开 with 块且函数返回时，defer req_arena.destroy() 一次性回收全部 Arena 内存
    return total
}
```

几个需要牢记的关键点：

- **`ArenaMgr.new(budget)`**：按字节预算创建 Arena 管理器（若希望在创建失败时捕获而非中止，使用 `ArenaMgr.try_create(budget) -> Option[ArenaMgr]`）。
- **`new T { ... }`**：在当前 `with (mem: ...)` 绑定的内存管理器中分配托管对象。
- **可观测指标**：`req_arena.used()` 返回已用字节数，`req_arena.live()` 返回活跃对象数，`req_arena.limit_bytes()` 返回预算上限。
- **逃逸安全检查**：编译器静态跟踪 Arena 分配的来源；如果试图把依赖该 Arena 底层缓冲区的对象或容器不当逃逸出 `ArenaMgr` 的生命周期，编译器会拒绝（例如 Arena 逃逸检查 `E0905`）。

### 为容器显式注入管理器：`*_in(mgr)`

对于需要绑定到特定内存管理器的动态容器，标准库提供 `new_in(mgr)` 和 `with_capacity_in(cap, mgr)` 构造器：

```kova
let mut scratch = Vec[i64].with_capacity_in(256, req_arena)
defer scratch.destroy()
```

调用方只需确保 `mgr` 的生命周期严格覆盖 `scratch`（通常按顺序写 `let mgr = ...; defer mgr.destroy(); let mut scratch = Vec.new_in(mgr); defer scratch.destroy()`——LIFO 顺序会自动保证先销毁容器再销毁管理器）。

### `std.mem` 中的其他管理器一览

| 管理器 | 适用场景 |
| --- | --- |
| `ArenaMgr` | 请求级/帧级临时数据，极速顺序分配，结束时整块释放 |
| `BudgetArenaMgr` / `QuotaArenaMgr` | 带严格硬预算/配额约束的多租户或反 DoS 解析场景 |
| `PoolMgr` / `GenPool64Mgr` | 固定大小高频复用对象池（`GenPool64Mgr` 带 64 位代际校验防悬垂引用） |
| `PolicyMgr` | 按策略统一路由或审计分配行为 |
| `LocalGcMgr`（`@experimental`） | 单所有者隔离岛（Island）内的图结构局部回收，只在岛静默时局部触发，无全局 STW |

## 底层字节分配器：`std.alloc`（`@experimental`）

如果你正在实现自定义数据结构，或在严格的 `@no_alloc` 环境中需要一块受控的栈上原始字节池，`std.alloc` 提供了三个正交的底层 `Allocator` 实现（使用前须在 `mod.kova` 中加入 `allow_experimental = ["std.alloc"]`）：

- **`FixedBufferAllocator`**：内置固定大小字节缓冲区（`[512]u8`），所有方法均标注 `@no_alloc`，支持 `reset()` 一键复原，适合严禁触碰堆的热路径。
- **`SystemAllocator`**：直接封装宿主系统分配器并记录 `live_bytes()`，兼容 ASan/TSan 检测。
- **`FaultInjectAllocator`**：在指定分配次数后确定性地返回 `Err(AllocErr.OutOfMemory)`，专门用于在单元测试中验证你的 OOM 恢复路径是否真正做到了零泄漏。

```kova
import std.alloc.{FixedBufferAllocator, Layout}

@no_alloc
fn scratch_demo() -> i64 {
    let mut alloc = FixedBufferAllocator.new()
    let layout = Layout.new(64, 8)
    let offset = alloc.alloc(layout) catch { return -1 }
    alloc.reset()
    return offset
}
```

## v0.5.0 统一容器容量与所有权契约

Kova v0.5.0 对全部标准库容器进行了彻底的契约统一。掌握这一套规律，就等于同时掌握了 `Vec`、`Bytes`、`HashMap`、`IndexMap`、`Deque`、`SlotMap`、`PriorityQueue`、`ArrayVec`、`SmallVec`、`RingBuf` 等所有容器。

### 1. 零分配构造与四组容量原语

| 方法 | 行为与 postcondition 保证 | 失败语义 |
| --- | --- | --- |
| `new()` | 创建空容器，**绝对 0 次分配**，默认关联全局堆 | 永不失败（Infallible） |
| `with_capacity(cap)` | 创建空容器，预留至少 `cap` 个逻辑元素空间 | 失败即快速中止（Fail-fast） |
| `try_with_capacity(cap)` | 同上，返回 `Result[Self, CollectionErrorKind]` | 返回类型化错误 |
| `reserve(additional)` | 保证容量 `>= checked(len + additional)` | 失败即快速中止 |
| `try_reserve(additional)` | 同上，增量预留，返回 `Result[void, CollectionErrorKind]` | 保持原内容与所有权不变 |
| `reserve_total(capacity)` | 保证容量 `>= max(len, capacity)` | 失败即快速中止 |
| `try_reserve_total(capacity)` | 同上，绝对目标容量预留 | 保持原内容与所有权不变 |

**务必区分增量 `reserve` 与总量 `reserve_total`**：
假设一个 `Vec` 当前 `len == 3`、`capacity == 4`：
- 调用 `reserve(4)` 保证最终容量至少为 `3 + 4 = 7`（需要扩容）；
- 调用 `reserve_total(4)` 保证最终容量至少为 `max(3, 4) = 4`（无需扩容）。

所有容量计数一律以**逻辑元素个数**为单位（`Bytes` 为字节数，`HashMap` 为条目数），绝不暴露底层哈希桶数量；且 `reserve*` 永远不会改变当前长度、元素顺序或主动缩容。

### 2. 零静默丢失：`Result[void, CapacityRejected[T]]`

在许多语言中，向有界队列或可失败容器执行 `try_push(move item)` 时，如果只返回 `bool` 或一个空错误码，那么失败时调用方已经 `move` 进去的 `@unique` 资源就会被容器偷偷丢弃或销毁——调用方失去了重试或记录现场的机会！

Kova v0.5.0 确立了一条核心所有权归还铁律：**任何接管了 `move value: T` 且可能失败的插入操作，失败时必须将错误原因与完整未消费的 `value: T` 一并打包返回给调用方！**

```kova
pub struct CapacityRejected[T] {
    pub kind: CollectionErrorKind,
    pub value: T,
}
```

调用方可以优雅地重试、降级转移到备选队列，或者明确销毁它：

```kova
import std.collections.{Vec, CapacityRejected}

fn push_or_fallback[T](mut primary: Vec[T], mut backup: Vec[T], move item: T) -> void {
    primary.try_push(move item) catch rejected {
        // `rejected.value` 完整归还了未被消费的 `item` 所有权！
        let CapacityRejected { kind: _, value } = move rejected
        backup.push(move value)
    }
}
```

除了 `CapacityRejected[T]`，标准库对其他细分场景也采用完全一致的归还结构：

- **`InsertRejected[T]`**：带下标插入（如 `insert_reserved`）在越界或满容时归还 `value`；
- **`ReplaceRejected[T]`**：原地替换在下标/键/代际句柄无效时归还 `value`；
- **`UpsertReplaced[K, V]`**：向映射插入已存在的键时，容器保留原有键，并同时返回 `old_value` 与未被采纳的新键 `unadopted_key`。

### 3. 热路径最佳实践：预检 + 零分配写入

当你需要把一批 `@unique` 对象塞进容器，并且希望核心循环满足 `@no_alloc`（绝不触发重分配）时，使用标准两阶段模式：

```kova
fn append_batch[T](mut dst: Vec[T], count: usize, producer: fn(usize) -> T) -> Result[void, CollectionErrorKind] {
    // 阶段 1：在移入任何 @unique 元素之前统一预留空间
    dst.try_reserve(count)?

    // 阶段 2：在已预留额度内写入，`push_reserved` 带有 @no_alloc 保证
    let mut i: usize = 0
    while i < count {
        let item = producer(i)
        dst.push_reserved(move item) catch rejected {
            return Err(rejected.kind)
        }
        i += 1
    }
    return Ok(void)
}
```

### 4. 标准库容器速查矩阵

所有标准库容器均遵循 `new()` 零分配、`destroy(move self)` 规范析构以及统一容量契约：

| 容器 | 所在包 | 特点与典型用途 |
| --- | --- | --- |
| `Vec[T]` | `std.collections` | 默认动态连续数组；支持 `.as_slice()` / `.as_mut_slice()` / `push_reserved` |
| `Bytes` | `std.bytes` | 可变字节缓冲；协议编解码与 I/O 载荷首选 |
| `ArrayVec[T, const N: usize]` | `std.collections.inline_vec` | 纯栈定长容量上限容器，`@no_alloc` 零堆分配，满时返回 `CapacityRejected[T]` |
| `SmallVec[T, const N: usize]` | `std.collections.inline_vec` | 小于等于 `N` 时内联在栈上，超出后透明溢出到堆 |
| `HashMap[K, V]` | `std.collections` | 哈希映射，支持 `try_reserve` 与 `UpsertReplaced[K, V]` |
| `IndexMap[K, V]` | `std.collections.inline_vec` | 保持插入顺序的哈希映射 |
| `BTreeMap[K, V]` | `std.collections.btree` | 有序 B 树映射，支持范围查询 |
| `Deque[T]` | `std.collections` | 双端队列，支持头尾 `push_front_reserved` / `push_back_reserved` 与 `as_slice_ranges` |
| `RingBuf[T]` | `std.collections.ring_buf` | 固定容量环形缓冲，支持满容拒绝或显式 `push_overwrite` 返回被逐出元素 |
| `SlotMap[T]` | `std.collections` | 带代际校验 `SlotKey` 的稳定槽位表，安全替代裸指针图索引 |
| `PriorityQueue[T]` | `std.collections` | 二叉堆优先队列 |
| `BitSet` | `std.collections` | 定长位集合，零静默增长且保证尾部填充位清零 |

---

至此，我们已经看清了对象在内存中的诞生、借用、迁移与消亡。接下来是第三部分的压轴章节：**Kova 完整、统一、零隐藏展开的错误处理与传播体系**。
