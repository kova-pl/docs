---
title: 第 10 章：所有权与借用
description: 从零理解 Kova 的所有权心智模型：值传递与 @unique 线性资源的区别、显式 move、以及 ref / ref mut / ref frozen 借用规则。
sidebar:
  label: "10　所有权与借用"
  order: 10
---

**所有权（Ownership）**是 Kova 最核心的设计。它让 Kova 在**没有垃圾回收器（GC）**的前提下保证内存安全，同时又**不需要你手写生命周期参数 `'a`**。

这一章我们从最基本的直觉讲起，看看为什么需要所有权、它怎么工作，以及日常写代码时如何用“借用”来避免来回转移数据。

## 为什么需要所有权？

所有程序在运行时都要管理内存。不同语言采取了三种主流方案：

- **C / C++**：由程序员手动申请和释放，一不小心就会忘记释放（内存泄漏）或释放两次（Double Free）。
- **Go / Java / Python**：运行期由垃圾回收器自动扫描回收，省心，但会带来额外内存开销和不可预测的停顿。
- **Kova**：把数据分成两类，在编译期确定谁负责释放。

### 两类数据：普通值 vs `@unique` 资源

在 Kova 中，日常遇到的绝大多数结构体（坐标、配置、价格、统计结果）只是**纯数据**：

```kova
struct Point {
    x: i64,
    y: i64,
}

let p1 = Point { x: 10, y: 20 }
let p2 = p1   // 按值复制一份，p1 和 p2 各自独立，互不影响
println(f"{p1.x}, {p2.x}")
```

`Point` 里面只有两个整数，复制一份既便宜又安全，函数结束时随着栈帧自动消失。

但有些东西**不能随便复制两份**——比如一段刚从堆上申请的动态数组 `Vec[u8]`，或者一个打开的操作系统文件描述符。如果允许随意复制变量，两个变量在离开函数时各释放一次同一块堆内存，程序就会立刻崩溃。

对于这类“拥有外部资源、必须且只能释放一次”的类型，Kova 要求在定义时加上 **`@unique`** 注解：

```kova
@unique
pub struct FileHandle {
    fd: i32,
}
```

标记了 `@unique` 的类型（标准库里的 `Vec`、`HashMap`、`Bytes` 都是如此）遵守一条简单规则：**任意时刻，每个资源只能有一个所有者。**

## 所有权转移：`move`

当把一个 `@unique` 变量交给另一个变量或函数时，所有权发生转移（`move`），原来的变量随即失效：

```kova
import std.collections.{Vec}

fn take_ownership(move v: Vec[i64]) -> void {
    println(f"长度是: {v.len()}")
    v.destroy()
}

@io
pub fn main() -> i64 {
    let mut nums = Vec[i64].new()
    nums.push(1)
    nums.push(2)

    // 把 nums 的所有权转移给 take_ownership
    take_ownership(move nums)

    // 下面这行如果取消注释，编译器会直接报错：
    // println(f"{nums.len()}")  // 错误：nums 已经在上面被 move 走了！
    return 0
}
```

看，这就是 Kova 防住“悬垂指针”和“重复释放”的方式：

1. 一旦 `nums` 被 `move` 走，编译器立刻把 `nums` 标记为已失效，之后再读它直接编译不通过；
2. 接手所有权的 `take_ownership` 必须负责消费它（比如调用 `v.destroy()` 释放，或者通过 `return move v` 再交出去）。如果一个 `@unique` 变量既没被 `move` 走、也没调用 `destroy()` 就走到了函数结尾，编译器同样会报错提醒你，不让你偷偷漏掉清理。

如果一个 `let mut` 变量被 `move` 走了，你之后还可以给它赋一个新值让它重新生效：

```kova
let mut buf = Vec[u8].new()
take_ownership(move buf)

buf = Vec[u8].new()   // 重新赋值后，buf 又是一个全新的有效对象
defer buf.destroy()
```

## 引用与借用：`ref` 和 `ref mut`

如果每次只是想**看一眼**或者**改一下**一个 `@unique` 容器，都要把它 `move` 进函数再 `return move` 出来，代码写起来会非常啰嗦：

```kova
// 太麻烦了：只为了查一下长度，还得把所有权接进来再还回去
fn get_len(move v: Vec[i64]) -> (i64, Vec[i64]) {
    let n = v.len()
    return (n, move v)
}
```

就像现实中把书**借**给朋友看，而不是把书**送**给朋友一样，Kova 提供了**借用视图（Borrowing）**，让你在函数调用期间临时借用对象，而不交出所有权：

- **`ref T`**：只读借用——只能读取，不能修改，也不能销毁。
- **`ref mut T`**：可变借用——可以在函数里直接修改原对象，但不能把它整个替换或销毁。

用借用改写上面的例子，代码一下子清爽了：

```kova
fn print_len(v: ref Vec[i64]) -> void {
    println(f"长度是: {v.len()}")
}

fn append_zero(v: ref mut Vec[i64]) -> void {
    v.push(0)
}

@io
pub fn main() -> i64 {
    let mut nums = Vec[i64].new()
    defer nums.destroy()

    append_zero(mut nums)  // 临时借出修改权
    print_len(nums)        // 临时借出只读权
    // nums 依然属于 main，最后由 defer nums.destroy() 统一释放
    return 0
}
```

### 借用的黄金法则：多读或单写

为了在编译期消灭数据竞争和迭代器失效问题，Kova 对借用强制执行一条很容易记住的规则（和 Rust 完全一致）：

> **同一时间，对同一个对象，要么可以有任意多个只读借用（`ref`），要么只能有一个独占可变借用（`ref mut`）——两者不能同时存在。**

举个最常见的例子：当你正在拿着一个集合的只读切片（借用）遍历它时，不能同时调用 `nums.push(...)` 去修改和扩容这个集合——因为扩容可能会重新分配底层内存，让手里的切片指向失效的地址。编译器会在编译阶段直接拦住这种写法。

## 跨任务只读共享：`ref frozen`

当你把一份数据并发交给多个任务同时读取时，仅仅顶层只读还不够，我们希望确保里面的所有嵌套字段也绝对不会被任何地方修改。这时可以使用 **`ref frozen T`**（深度不可变冻结视图）。它和 `std.mem` 中的冻结岛配合，适合高并发读取配置表、路由表等场景，我们会在第 12 章与第 14 章进一步看到它的用法。

## 小结

- 普通类型默认按值复制；拥有外部资源（堆内存、句柄等）的类型用 `@unique` 标记，任意时刻只有一个所有者。
- 使用 `move` 显式转移 `@unique` 所有权；转移后原变量不可再使用。
- 只需要读取或原地修改时，使用 `ref` 和 `ref mut` 借用，遵守“多读或单写”规则。
- 没有手写生命周期参数 `'a`——借用只在当前调用作用域内有效，需要长期共享的数据交给所有权转移或下一章要介绍的作用域内存管理器。
