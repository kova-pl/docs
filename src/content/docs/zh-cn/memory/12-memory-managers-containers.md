---
title: 第 12 章：内存管理器与标准容器
description: 学习如何在 Kova 中按场景选择栈内联容器、标准堆容器与 Arena 作用域内存管理器，以及为什么失败的插入绝不丢弃你的 @unique 数据。
sidebar:
  label: "12　内存管理器与容器"
  order: 12
---

前面两章我们讨论了单个 `@unique` 对象的所有权和释放。但在真实程序里，我们往往要面对两种不同的内存需求：

- **成批短生命周期对象**：比如处理一次 HTTP 请求时要创建几十个临时节点，逐个 `destroy()` 太繁琐，最好在请求结束时**一次性整块释放**；
- **不能任意分配的热路径**：比如嵌入式或高频循环里，根本不想触发全局堆分配，希望数据直接待在栈上或预先留好的容量里。

Kova 把内存组织成三层，并且让同一套容器代码能无缝切换底层策略：

1. **栈与定长存储**：`[N]T`、`ArrayVec[T, N]`、`SmallVec[T, N]`（零堆分配）
2. **作用域内存管理器（`std.mem`）**：`ArenaMgr`、`PoolMgr` 等（批量申请、统一回收）
3. **标准堆容器（`std.collections`）**：`Vec`、`HashMap`、`Bytes` 等（默认按需增长）

## 用 `ArenaMgr` 一次释放整批临时对象

在服务端请求处理或文本解析场景中，最顺手的模式是 **Arena（区域分配）**：请求开始时向操作系统要一块预算空间，中间产生的所有临时节点顺着指针往下分配，请求结束时 `defer arena.destroy()` 整块收回：

```kova
import std.mem.{ArenaMgr}

struct OrderNode {
    id: i64,
    amount: i64,
}

fn handle_request(fee: i64) -> i64 {
    // 创建一个最多使用 64 KiB 的临时内存区
    let req_arena = ArenaMgr.new(64 * 1024)
    defer req_arena.destroy()

    // 在 with 块内用 `new` 分配的对象，全部归属于 req_arena
    let total = with (mem: req_arena) {
        let node = new OrderNode { id: 1, amount: 150 }
        node.amount + fee
    }

    // 函数结束时，defer req_arena.destroy() 一次性回收整个 Arena
    return total
}
```

如果不仅自己创建对象，还希望 `Vec` 等容器也从这个 Arena 里拿内存，只需调用带 `_in` 后缀的构造器：

```kova
let mut scratch = Vec[i64].with_capacity_in(256, req_arena)
defer scratch.destroy()
```

因为 `req_arena` 先创建、`scratch` 后创建，`defer` 的后进先出顺序会自动保证先销毁 `scratch`，再销毁 `req_arena`。除了 `ArenaMgr`，`std.mem` 还提供限制硬配额的 `BudgetArenaMgr` 和固定大小对象池 `PoolMgr`。

如果你连堆分配都不想要，可以在热路径上改用栈上固定容量的 `ArrayVec[T, const N: usize]`，或者使用 `std.alloc`（`@experimental`）里的 `FixedBufferAllocator`。

## 为什么 `Arena` 里的指针不能偷跑出去？

因为 `req_arena` 在函数末尾会被整块销毁，如果你试图把分配在 `req_arena` 里的对象引用返回给函数外部，就会产生悬垂指针。编译器会静态检查分配来源，一旦发现借用或容器逃逸出所属 Arena 的作用域，就会在编译阶段直接报错拦住。

---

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
