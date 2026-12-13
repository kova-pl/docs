---
title: "std.iter · 串行与并行迭代器"
description: "std.iter 参考：Iterator trait 与 std.iter.generic 零开销组合子（map/filter/flat_map/zip/fold/collect）、std.iter 整数流与 kmerge_sorted，以及 @experimental std.iter.par 并行分块归约与映射。"
sidebar:
  order: 6
---

`std.iter` 由三个层次清晰的子模块构成：
- **`std.iter.generic`**：基于关联类型 `Iterator` trait 的通用零分配游标、适配器（`map`、`filter`、`filter_map`、`take`、`skip`、`take_while`、`skip_while`）、组合子（`enumerate`、`zip`、`chain`、`flat_map`、`peekable`）与消费者（`fold`、`reduce`、`collect`、`count`、`any`、`all`、`find`、`for_each`）。
- **`std.iter`**：面向整数流的可失败/有界算子（`IntRange`、`IntIter`、`chunk_sum`、`kmerge_sorted`、`try_collect`）。
- **`std.iter.par`**（`@experimental`）：显式指定工作线程、分块大小与临时 Arena 预算的并行迭代原语（`par_for_each_chunk`、`par_map_into`）。

> **导入方式**：
> ```kova
> import std.iter.{IntRange, IntIter, IterErr, chunk_sum, kmerge_sorted, try_collect}
> import std.iter.generic.{Iterator, from_slice, from_vec, range, map, filter, enumerate, fold, collect}
> import std.iter.par.{ParOptions, ParErr, par_for_each_chunk, par_map_into}
> ```
> 速查命令：`kova query std.iter --json` / `kova query std.iter.generic --json`

---

## 核心类型、枚举与 Trait

### 1. `std.iter.generic` 通用迭代抽象

| 名称 | 种类 | 核心字段 / 签名 | 说明与所有权 |
| --- | --- | --- | --- |
| `Iterator` | `trait` | `type Item`<br/>`fn next(mut self) -> Option[Self.Item]` | 所有通用迭代器的核心协议。 |
| `SliceIter[T]` | `struct` | `values: []T`、`index: i64` | `O(1)` 借用切片游标；遍历期间需保持源切片有效。 |
| `VecIntoIter[T]` | `@unique struct` | `values: Vec[T]` | 接管 `Vec[T]` 所有权并按源顺序消费排出，须调用 `destroy(move self)`。 |
| `RangeIter` | `struct` | `current: i64`、`end: i64`、`done: bool` | 半开整数区间 `[start, end)` 迭代器。 |
| `IndexedValue[T]` / `IterPair[A, B]` | `struct` | `index: i64, value: T` / `first: A, second: B` | `enumerate` 与 `zip` 产出的值容器。 |
| `MapIter` / `FilterIter` / `FilterMapIter` / `TakeIter` / `SkipIter` / `TakeWhileIter` / `SkipWhileIter` | `struct` | 包装 `input: I` 与 `@no_suspend fn(...)` 回调 | 惰性零分配适配器结构体，均实现 `Iterator`。 |
| `EnumerateIter` / `ZipIter` / `ChainIter` / `FlatMapIter` / `PeekableIter` | `struct` | 包装子迭代器与状态游标 | 惰性组合子；`PeekableIter` 额外提供 `peek(mut self) -> Option[T]`。 |

### 2. `std.iter` 整数流与 `std.iter.par` 并行原语

| 名称 | 所在包 | 种类 | 关键字段 / 变体与稳定性 |
| --- | --- | --- | --- |
| `IntRange` / `IntIter` | `std.iter` | `struct` | Tier 1；`IntIter` 支持有界整数源、可失败 `Result` 流及多路有序归并。 |
| `IterErr` | `std.iter` | `enum` | `InvalidChunkSize`、`Overflow`、`OutputFull`。 |
| `ParOptions` | `std.iter.par` | `struct` (`@experimental`) | `pub workers: i64`、`pub chunk_size: i64`、`pub scratch_bytes: i64`。 |
| `ParErr` | `std.iter.par` | `enum` (`@experimental`) | `InvalidOptions`、`LengthMismatch`、`Overlap`、`Spawn(SpawnErr)`。 |

---

## 常用函数与方法速查

### 1. 构造与适配器（`std.iter.generic`）

> 所有适配器回调参数均约束为 **`@no_suspend fn(...)`**，保证惰性流水线在任何持有状态或锁的上下文中可确定性执行。

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `from_slice[T](values: []T) -> SliceIter[T]` / `from_values[T](values: []T) -> SliceIter[T]` | `@no_alloc` `@no_suspend` | 从切片构造借用迭代器。 |
| `from_vec[T](move values: Vec[T]) -> VecIntoIter[T]` | — | 消费 `Vec[T]` 构造拥有所有权的迭代器。 |
| `range(start: i64, end: i64) -> RangeIter` | — | 构造 `[start, end)` 半开区间迭代器。 |
| `map[T, U, I: Iterator](move input: I, transform: @no_suspend fn(T) -> U) -> MapIter[T, U, I]` | — | 惰性映射每个元素。 |
| `filter[T, I: Iterator](move input: I, predicate: @no_suspend fn(T) -> bool) -> FilterIter[T, I]` | — | 按谓词过滤元素。 |
| `filter_map[T, U, I: Iterator](move input: I, transform: @no_suspend fn(T) -> Option[U]) -> FilterMapIter[T, U, I]` | — | 一步完成过滤与映射解包。 |
| `take[T, I: Iterator](move input: I, count: i64) -> TakeIter[T, I]` / `skip[T, I: Iterator](move input: I, count: i64) -> SkipIter[T, I]` | — | 截取前 `count` 个或跳过前 `count` 个元素。 |
| `take_while` / `skip_while` | — | 按 `@no_suspend fn(T) -> bool` 条件截取或跳过前缀。 |
| `enumerate` / `zip` / `chain` / `flat_map` / `peekable` | — | 添加下标、并行配对、串联、展开嵌套迭代器或支持单步前瞻 `peek()`。 |

### 2. 消费者（`std.iter.generic`）

| 签名 | 说明 |
| --- | --- |
| `fold[T, Acc, I: Iterator](move input: I, init: Acc, combine: @no_suspend fn(Acc, T) -> Acc) -> Acc` | 从初始值 `init` 左折叠汇总。 |
| `reduce[T, I: Iterator](move input: I, combine: @no_suspend fn(T, T) -> T) -> Option[T]` | 无初始值归约，空迭代器返回 `None`。 |
| `collect[T, I: Iterator](move input: I) -> Vec[T]` | 将全部元素收集为拥有的 `Vec[T]`（记得 `defer v.destroy()`）。 |
| `count[T, I: Iterator](move input: I) -> i64` | 消耗迭代器并计数。 |
| `any` / `all` / `find` | 短路存在性判定、全称判定与查找首个匹配元素。 |
| `for_each[T, I: Iterator](move input: I, action: @no_suspend fn(T) -> void) -> void` | 对每个元素执行动作。 |

### 3. 整数流与并行分块（`std.iter` & `std.iter.par`）

| 签名 | 说明与错误语义 |
| --- | --- |
| `IntIter.from_values(values: []i64) -> IntIter` / `from_results(values: []Result[i64, IterErr]) -> IntIter` | 构造可失败整数流；`next(self) -> Result[Option[i64], IterErr]`。 |
| `chunk_sum(source: IntIter, size: i64) -> Result[IntIter, IterErr]` | 按固定块大小 `size` 求和并做溢出检查（`InvalidChunkSize` / `Overflow`）。 |
| `kmerge_sorted(sources: []IntIter) -> IntIter` | 多路已排序整数流惰性归并。 |
| `try_collect(source: IntIter, output: []mut i64) -> Result[i64, IterErr]` | 零堆分配写入调用方缓冲区并返回写入数量；缓冲满返回 `IterErr.OutputFull`。 |
| `par_for_each_chunk[T](items: []mut T, options: ParOptions, visit: fn([]mut T) -> void) -> Result[void, ParErr]` | `@experimental`；将可变切片切分为互不相交的块并在独立 worker 上并行处理，每个块拥有独立 `scratch_bytes` 临时 Arena。 |
| `par_map_into[T, U](source: []T, output: []mut U, options: ParOptions, transform: fn(T) -> U) -> Result[void, ParErr]` | `@experimental`；要求 `source.len() == output.len()` 且底层内存不重叠（否则返回 `LengthMismatch` / `Overlap`），并将结果安全撤离到调用方 Arena。 |

---

## 实战代码范例

### 范例 1：零堆分配组合子流水线与收集

```kova
package demo.iter_pipeline

import std.collections.{Vec}
import std.iter.generic.{collect, filter, from_slice, map, take}

pub fn top_even_squares(nums: []i64, limit: i64) -> Vec[i64] {
    let it1 = from_slice(nums)
    let it2 = filter(move it1, |x| x % 2 == 0)
    let it3 = map(move it2, |x| x * x)
    let it4 = take(move it3, limit)
    return collect(move it4)
}
```

### 范例 2：带零分配 `try_collect` 的多路归并与 `par_map_into`

```kova
@allow(experimental, reason: "展示 std.iter.par 并行分块映射")
package demo.iter_merge_par

import std.iter.{IntIter, IterErr, kmerge_sorted, try_collect}
import std.iter.par.{ParErr, ParOptions, par_map_into}

pub fn merge_into_buf(a: []i64, b: []i64, out: []mut i64) -> Result[i64, IterErr] {
    let sources: [2]IntIter = [IntIter.from_values(a), IntIter.from_values(b)]
    let merged = kmerge_sorted(sources[0..2])
    return try_collect(merged, out)
}

pub fn parallel_scale(src: []i64, dst: []mut i64) -> Result[void, ParErr] {
    let opts = ParOptions {
        workers: 4,
        chunk_size: 256,
        scratch_bytes: 16 * 1024,
    }
    return par_map_into(src, dst, opts, |x| x * 3 + 1)
}
```

---

## 工程注意事项与常见陷阱

1. **适配器接管输入所有权（`move input`）**：`map`、`filter`、`take`、`fold`、`collect` 都会显式 `move` 消费前驱迭代器，避免游标被重复遍历。
2. **`VecIntoIter` 未消费完也必须销毁**：如果通过 `take(from_vec(move vec), 3)` 提前终止了消费，`VecIntoIter` 内部的 `Vec[T]` 仍持有剩余元素；而 `collect` / `for_each` 等全量消费者会在内部妥善处理，手工持有 `VecIntoIter` 时应配对 `defer it.destroy()`。
3. **`std.iter.par` 的实验性与内存重叠校验**：`par_map_into` 在启动并行任务前会自动检测 `source` 与 `output` 地址区间是否重叠（若重叠直接返回 `ParErr.Overlap`），且 `options.workers <= 0` 或 `chunk_size <= 0` 会返回 `ParErr.InvalidOptions`。
