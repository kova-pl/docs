---
title: "内存、字节与集合"
description: "详解 std.mem、std.alloc、std.bytes、std.collections、std.iter、std.math、std.decimal 与 std.cache 的核心类型与内存契约。"
sidebar:
  order: 22
  label: "内存、字节与集合"
---

本章覆盖数据表示、内存管理、容器与数值计算相关的 8 个标准库模块。所有动态容器都显式暴露所有权与清理契约，避免隐藏的堆分配或悬垂引用。

## `std.mem`：Arena、内存块与字节序

`std.mem`（`stable`）提供了 Kova 区域内存管理与底层字节视图的核心原语：

- **`ArenaMgr`**：带预算上限的区域分配管理器。
  - 构造：`ArenaMgr.new(budget: ByteSize) -> ArenaMgr`、`ArenaMgr.named(budget: ByteSize, label: String) -> ArenaMgr`、`ArenaMgr.default() -> ArenaMgr`。
  - 查询：`live(self) -> i64`、`limit_bytes(self) -> i64`、`island_budget(self) -> i64`。
  - 清理：`defer arena.destroy()`（不可使用 `using let`）。
- **块与共享缓冲**：`Block`、`BufferBuilder`、`SharedBuffer`（用于不可变跨任务共享缓冲），以及用于安全位模式转换的 `AnyBitPattern` trait 与 `AnyBitPatternProof`。
- **显式字节序类型**：`Le16` 等定长端序包装类型，避免在网络协议与二进制格式解析中出现未定义的大小端假设。

关于 `ArenaMgr` 与 `with (mem: ...)` 的作用域联动模式，参见 [清理与分配器](../../memory/10-cleanup-allocators/)。

## `std.alloc`：可插拔分配器契约

`std.alloc`（`experimental`）定义了标准化的底层分配器接口，适用于需要精确控制内存来源或进行故障注入测试的场景：

- **`Allocator` trait**：核心方法 `alloc(mut self, layout: Layout) -> Result[i64, AllocErr]`。
- **`Layout` 与 `AllocErr`**：`AllocErr` 包含 `BudgetExceeded`、`InvalidLayout`、`OutOfMemory` 三个变体。
- **内置实现**：
  - `FixedBufferAllocator`：基于固定大小栈/静态缓冲区的零系统调用分配器。
  - `SystemAllocator`：委托给系统堆的通用分配器。
  - `FaultInjectAllocator`：用于在测试中按规则注入 OOM 或预算超限错误，验证错误恢复路径。

## `std.bytes`：不可变/可变字节与线缆容量

`std.bytes`（`stable`）将字节序列、容量单位与底层线缆切片解耦：

- **`Bytes` 与 `ByteBuffer`**：提供安全的字节切片、拼接与边界检查；失败时返回 `BytesErr`。
- **`std.bytes.bytesize.ByteSize`**：类型安全的容量表示（如 KiB、MiB），避免将字节数与元素个数混用；解析或溢出错误通过 `ByteSizeErr` 返回。
- **`std.bytes.wire`**：面向协议编解码的零拷贝线缆字节操作原语，以及 `shared_buffer_from_bytes` 桥接函数。

## `std.collections`：容器与特化数据结构

`std.collections`（`stable`）提供覆盖通用与系统特化场景的容器家族：

### 核心通用容器

- **`Vec[T]`**：连续动态数组。
  - 构造：`Vec.new() -> Vec[T]`
  - 清理：`defer v.drop()`
  - 常用方法：`push(mut self, move value: T)`、`index_get(self, index: i64) -> T`、`len(self) -> i64`、`as_slice(self) -> []T`、`as_mut_slice(mut self) -> []mut T`。
- **`HashMap[K, V]`**：键值哈希映射（配合 `defer map.drop()` 释放）。

### 子包中的特化容器

| 子包 | 核心类型 | 适用场景 |
| :--- | :--- | :--- |
| `std.collections.btree` | `BTreeMap`、`BTreeKey`、`StableOrdKey` | 需要确定性有序遍历与范围查询的映射 |
| `std.collections.inline_vec` | 内联小容量向量 | 小元素数量下避免堆分配的热路径 |
| `std.collections.ring_buf` | 环形缓冲区 | 定长 FIFO 队列与无额外分配的流式缓冲 |
| `std.collections.lru` | LRU 淘汰缓存 | 有界容量的最近最少使用缓存 |
| `deque_heap` | 双端队列与二叉堆 | 优先级调度与 BFS/滑动窗口算法 |

```kova
import std.collections.{Vec}

fn sum_items() -> i64 {
    let mut nums = Vec.new()
    defer nums.drop()
    nums.push(10)
    nums.push(20)
    nums.push(12)
    return nums.index_get(0) + nums.index_get(1) + nums.index_get(2)
}
```

## `std.iter`：惰性迭代与并行归约

`std.iter`（`stable`）提供无额外中间集合分配的组合子与范围类型：

- **基础类型**：`IntRange`、`IntIter`、`IterErr`。
- **组合子**：`MapIter`（`map`）、`FilterIter`（`filter`）、`FilterMapIter`（`filter_map`）。
- **子包**：`std.iter.generic` 提供泛型迭代适配器；`std.iter.par` 提供面向数据并行的分片迭代支持。

## `std.math` 与 `std.decimal`：数值与高精度计算

- **`std.math`（`stable`）**：
  - 数学常量：`PI`、`TAU`、`FRAC_PI_2`、`E` 等。
  - 特征与分类：`BitOps`、`FloatMath`、`FpCategory`。
  - 任意精度整数：`BigUint`、`BigInt` 与 `BigIntErr`，适用于密码学、大数算术等不允许溢出的场景。
- **`std.decimal`**：
  - 提供十进制精确小数 `Decimal`、`DecimalText`、`RoundingMode` 与 `DecimalErr`，专用于金融金额、计费与不允许 IEEE 754 二进制浮点舍入误差的业务计算。

## `std.cache`：S3-FIFO 策略缓存

`std.cache`（含子包 `std.cache.s3fifo.contract`）提供面向高并发与抗扫描污染的现代缓存结构：

- 核心类型：`Cache`、`CacheWordStorage`、`S3FifoCacheContract`、`S3FifoUsage`。
- 错误枚举：`CacheLoadErr`、`S3FifoLoadErr`。
- 相比传统 LRU，S3-FIFO 在突发一次性扫描流量下能更好地保护热点条目并降低锁竞争。
