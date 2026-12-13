---
title: 第 7 章：定长数组、切片与泛型
description: 掌握 Kova v0.5.0 的 [N]T 定长数组、[]T 与 []mut T 切片视图、方括号泛型语法以及 const N 常量泛型。
sidebar:
  label: "07　数组、切片与泛型"
  order: 7
---

在系统编程中，连续内存布局（contiguous memory）是高性能的基石。Kova 用一套高度统一的方括号语法来表达**定长数组 `[N]T`**、**动态长度切片 `[]T` / `[]mut T`** 与**参数化泛型 `Container[T, const N: usize]`**。

## 定长数组：`[N]T`

Kova 的定长数组类型写作 **`[N]T`**——长度 `N` 位于方括号内且写在元素类型 `T` 之前（例如 `[4]i64`、`[512]u8`、`[3][3]f64`）。

> **来自 Rust 的读者请注意**：Kova 定长数组的类型语法是 `[N]T`，**绝对不是** `[T; N]`。这样书写与切片 `[]T`、可变切片 `[]mut T` 保持完全一致的前缀修饰风格：
> - `[512]u8`：512 个 `u8` 组成的定长数组（编译期已知大小，直接内联分配在栈或外层结构体中）
> - `[]u8`：长度在运行期已知的只读 `u8` 切片视图
> - `[]mut u8`：长度在运行期已知的可变 `u8` 切片视图

### 初始化与访问

定长数组支持逐元素列举，也支持重复值初始化：

```kova
// 逐元素初始化
let primes: [5]i64 = [2, 3, 5, 7, 11]

// 重复值初始化（512 个 0 字节）
let mut scratch: [512]u8 = [builtin.truncate[u8](0); 512]

// 嵌套二维定长数组：2 行 3 列
let matrix: [2][3]f64 = [
    [1.0, 0.0, 0.0],
    [0.0, 1.0, 0.0],
]
```

数组支持通过下标 `arr[i]` 访问，所有下标访问默认执行边界检查，防止静默越界读写。使用 `.len()` 可获取长度：

```kova
let n = primes.len()   // 5
let first = primes[0]  // 2
scratch[0] = builtin.truncate[u8](0xFF)
```

## 切片：`[]T` 与 `[]mut T`

切片（Slice）是指向一段连续内存的**胖指针视图（指针 + 长度）**。它本身**不拥有**底层内存，也不产生堆分配，只是在当前调用期间借用一段数组、容器或缓冲区的连续区域。

### 创建切片

你可以从定长数组、另一个切片或动态容器取得切片：

```kova
let data: [6]i64 = [10, 20, 30, 40, 50, 60]
let head: []i64 = data[0..3]     // [10, 20, 30]
let tail: []i64 = data[3..6]     // [40, 50, 60]
let all: []i64 = data[0..data.len()]
```

标准库中所有连续存储容器（如 `Vec[T]`、`ArrayVec[T, N]`、`SmallVec[T, N]`、`Bytes`）都遵循同一视图契约：

- `.as_slice()` 返回只读切片 `[]T`（`@no_alloc`，零拷贝）；
- `.as_mut_slice()` 返回独占可变切片 `[]mut T`（`@no_alloc`，零拷贝）。

```kova
import std.collections.{Vec}

@no_alloc
fn zero_fill(dst: []mut u8) -> void {
    let mut i: i64 = 0
    while i < dst.len() {
        dst[i] = builtin.truncate[u8](0)
        i += 1
    }
}

fn demo() -> void {
    let mut buf = Vec[u8].with_capacity(16)
    defer buf.destroy()
    // ... 填充元素后原地清零 ...
    zero_fill(buf.as_mut_slice())
}
```

### 切片借用规则

由于切片借用了容器的底层连续内存，**在切片存活期间不能对原容器执行结构性修改（如 `push`、`reserve`、`clear`）或 `destroy()`**——否则容器扩容搬迁内存会使切片指针悬空。请始终在修改容器前结束切片借用。

在 I/O 边界上，这种借用契约非常清晰。例如 `std.io.Reader` 与 `std.io.Writer` 直接以切片为参数：

```kova
pub trait Reader {
    fn read(mut self, dst: []mut u8) -> Result[usize, IoErr]
}

pub trait Writer {
    fn write(mut self, src: []u8) -> Result[usize, IoErr]
    fn flush(mut self) -> Result[void, IoErr]
}
```

`read` 借用 `dst: []mut u8` 仅限本次调用，绝不扩容也不保留调用方缓冲区。

## 泛型：方括号参数化

Kova 的泛型参数一律写在方括号 `[...]` 内，彻底告别尖括号 `<...>` 与小于号/大于号之间的词法歧义。

### 泛型函数

```kova
@pure
@no_alloc
pub fn identity[T](x: T) -> T {
    return x
}

fn call_examples() -> void {
    // 大多数情况下由实参自动推导类型参数
    let s = identity("kova")
    // 也可随时显式指定类型参数，无需特殊 turbofish 语法
    let n = identity[i64](42)
}
```

### 泛型结构体、枚举与 `impl` 块

```kova
pub struct Pair[A, B] {
    pub first: A,
    pub second: B,
}

impl[A, B] Pair[A, B] {
    @pure
    @no_alloc
    pub fn new(first: A, second: B) -> Pair[A, B] {
        return Pair[A, B] { first: first, second: second }
    }

    @pure
    @no_alloc
    pub fn swap(self) -> Pair[B, A] {
        return Pair[B, A] { first: self.second, second: self.first }
    }
}
```

注意在 `impl[A, B] Pair[A, B]` 中，声明的新类型参数写在 `impl` 后的方括号里，然后在目标类型位置使用它们。

同样，标准库中最常用的两个代数类型就是泛型枚举：

- `Option[T]`：`Some(T)` | `None`
- `Result[T, E]`：`Ok(T)` | `Err(E)`

### Trait 约束（Bounds）

当泛型代码需要调用类型参数上的特定能力时，在方括号中以 `T: TraitName` 声明约束：

```kova
pub trait Scoreable {
    fn score(self) -> i64
}

pub fn score_of[T: Scoreable](item: T) -> i64 {
    return item.score()
}

pub fn new_in_buffer[T, M: BufferManager](mgr: M) -> Vec[T] {
    return Vec[T].new_in(mgr)
}
```

多个类型参数和约束用逗号分隔。有关 Trait 约束、静态单态化与 `dyn Trait` 动态派发的深入对比，我们将在第 8 章详细展开。

## 常量泛型：`const N: usize`

除了抽象类型，Kova 还支持将编译期整数常量作为泛型参数，语法为 `const N: usize`（或其他编译期整数类型）：

```kova
@pure
@no_alloc
pub fn fixed_len[T, const N: usize](values: [N]T) -> usize {
    return N
}
```

常量泛型是构建**零堆分配、定长内联数据结构**的利器。标准库中的 `ArrayVec[T, const N: usize]` 与 `SmallVec[T, const N: usize]` 正是典型范例：

```kova
import std.collections.inline_vec.{ArrayVec}

@no_alloc
fn collect_top_four() -> ArrayVec[i64, 4] {
    let mut top = ArrayVec[i64, 4].new()
    let _ = top.push(100)
    let _ = top.push(95)
    let _ = top.push(88)
    return move top
}
```

在 `ArrayVec[T, const N: usize]` 内部，元素存放在 `[N]MaybeUninit[T]` 栈槽数组中，只有前 `length` 个槽位处于已初始化并拥有所有权的状态。因此它既不需要任何堆分配器（可安全用于 `@no_alloc` 函数），又能在编译期严格限制容量上限，超出容量时返回 `Err(CapacityRejected[T])` 把元素完整还给调用方。

## 单态化与代码体积心智模型

Kova 对泛型函数和泛型类型执行**编译期单态化（Monomorphization）**：

- 调用 `identity[i64]` 和 `identity[String]` 会在编译期生成两份特化机器码，因此静态泛型调用具有**零虚表开销**，可被内联和常量折叠。
- 相应地，过多无谓的泛型实例化（尤其是大型函数套多层泛型参数）会增加编译时间与最终二进制体积。
- 当你在热路径之外需要把多种不同具体类型放进同一个异构集合，或者希望降低编译期代码膨胀时，可以改用第 8 章介绍的 `dyn Trait` 动态派发。

下一章，我们将完整剖析 Kova 的 Trait 系统、穷尽实现铁律与静态/动态派发权衡。
