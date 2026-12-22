---
title: "函数、闭包与泛型"
description: "理解 Kova 的函数签名、参数传递模式、闭包与 once fn、以及零开销单态化泛型。"
sidebar:
  order: 6
  label: "06 · 函数、闭包与泛型"
---

函数与泛型是 Kova 构建可复用抽象的核心。Kova 在编译期对泛型进行单态化（Monomorphization），因此抽象不会带来虚函数表或装箱开销。

## 函数声明与参数语义

函数使用 `fn` 声明，跨包导出时添加 `pub`。返回值类型位于 `->` 之后，无返回值时可省略或写为 `-> void`：

```kova
package demo.fns

pub fn clamp(val: i64, lo: i64, hi: i64) -> i64 {
    if val < lo { return lo }
    if val > hi { return hi }
    return val
}
```

对于结构体方法，接收者参数 `self` 决定调用权与可变性：

- `self`：只读访问或按值传递。
- `mut self`：需要原地修改接收者状态（如 `Vec.push(mut self, move value: T)`）。
- `move self`：消耗接收者所有权（如资源销毁 `destroy(move self)` 或状态机消费转换 `AnyError.context(move self, ...)`）。

关于 `move`、`ref` 与 `ref mut` 的完整所有权规则，将在[第 9 章 · 所有权与 `@unique`](../../memory/09-ownership-unique/)详细展开。

## 闭包与 `once fn`

Kova 支持轻量闭包语法 `|参数| 表达式` 或 `|参数| { 语句块 }`：

```kova
let add_offset = |x: i64| x + 10
```

在并发任务与资源移交场景中，你经常会看到 `move || { ... }` 与 `once fn() -> void` 类型：

- `move || { ... }`：闭包按值捕获或转移外层变量的所有权。
- `once fn() -> T`：只能被调用一次的线性函数类型（例如 `TaskScope.spawn(self, move body: once fn() -> void)`），允许安全地消费捕获的 `@unique` 资源而无需担心被重复执行。

```kova
// TaskScope.spawn 接收 once fn() -> void，确保任务体只执行一次
let _res = scope.spawn(move || {
    println("running inside task scope")
})
```

## 泛型函数与泛型结构体

Kova 使用方括号 `[T]` 声明类型参数，避免与比较运算符 `<`、`>` 产生词法歧义：

```kova
package demo.generics

pub fn identity[T](x: T) -> T {
    return x
}

pub struct Pair[A, B] {
    pub first: A,
    pub second: B,
}

impl[A, B] Pair[A, B] {
    pub fn new(first: A, second: B) -> Pair[A, B] {
        return Pair { first: first, second: second }
    }
}
```

调用泛型函数或构造泛型类型时，编译器通常能自动推导类型参数；必要时也可显式指定，例如 `Vec[String].new()` 或 `Channel[i64].new(16)`。

## 泛型约束（Trait Bounds）

当泛型函数需要调用类型参数上的特定能力时，使用 `T: TraitName` 进行约束：

```kova
import std.err.{ErrorDisplay}

fn format_err[E: ErrorDisplay](err: E) -> String {
    return "[" + err.error_code() + "] " + err.error_message()
}
```

编译器在编译期为每种具体类型生成特化机器码（单态化），既保留了静态类型检查，又确保热路径零额外分发开销。
