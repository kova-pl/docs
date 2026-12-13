---
title: 第 5 章：控制流与模式匹配
description: 掌握 Kova 的条件表达式、穷尽 match 模式匹配、let ... else 守卫、for/while 循环以及与可选值/错误配合的控制流惯用法。
sidebar:
  label: "05　控制流与模式匹配"
  order: 5
---

Kova 的控制流设计遵循两个目标：**表达式优先（减少悬空可变变量）**与**穷尽检查（把遗漏分支消灭在编译期）**。本章系统介绍分支、匹配、循环以及守卫式早返回。

## `if` 与 `else`

Kova 的 `if` 条件**不需要**加圆括号，但分支体**必须**使用花括号 `{ ... }`——这杜绝了 C 家族中臭名昭著的悬空 `else` 与单行缩进误导：

```kova
fn classify_load(cpu_pct: i64) -> String {
    if cpu_pct >= 90 {
        return "critical"
    } else if cpu_pct >= 70 {
        return "elevated"
    } else {
        return "normal"
    }
}
```

条件表达式的类型必须严格为 `bool`，不存在真值（truthy）隐式转换。

### `if` 作为表达式

当 `if` 与 `else` 两个分支都产出同类型的值时，它可以直接作为表达式参与绑定或返回（替代三元运算符 `?:`）：

```kova
let next_cap = if cap <= limit / 2 && needed < cap * 2 { cap * 2 } else { needed }
let status_code = if ok { 200 } else { 500 }
```

使用 `if` 表达式的好处是可以保持变量不可变（`let` 而非 `let mut`），减少跨行状态追踪。

## 穷尽模式匹配：`match`

`match` 是 Kova 最强大的分支工具。它既可以作为语句，也可以作为求值表达式，并且编译器会静态检查**穷尽性（exhaustiveness）**：遗漏任意枚举变体或未覆盖边界情况都会导致编译错误。

### 匹配字面量与通配符

```kova
fn http_reason(code: i64) -> String {
    return match code {
        200 => "OK",
        201 => "Created",
        400 => "Bad Request",
        404 => "Not Found",
        500 => "Internal Server Error",
        _ => "Other",
    }
}
```

每个分支使用 `=>` 分隔模式与结果表达式；多条语句的分支使用 `{ ... }` 包裹。通配符 `_` 匹配其余任意情况。

### 解构枚举载荷与联合错误

`match` 与代数数据类型（`enum`）以及错误联合（`ErrA | ErrB`）天然契合：

```kova
pub enum Command {
    Quit,
    Echo(String),
    Resize { width: u32, height: u32 },
}

fn describe(cmd: Command) -> String {
    return match cmd {
        Command.Quit => "退出会话",
        Command.Echo(text) => f"回显: {text}",
        Command.Resize { width, height } => f"调整窗口为 {width}x{height}",
    }
}
```

注意枚举变体的书写规范：统一使用点号限定 `Command.Quit`（而非 `::`）。

### 匹配 `Option[T]` 与 `Result[T, E]`

内置标准代数类型 `Option[T]`（`Some(v)` / `None`）与 `Result[T, E]`（`Ok(v)` / `Err(e)`）的构造器在全局作用域可直接书写：

```kova
fn unwrap_or_log(res: Result[i64, String]) -> i64 {
    return match res {
        Ok(value) => value,
        Err(reason) => {
            println(f"操作失败: {reason}")
            -1
        },
    }
}
```

### 嵌套解构与不可反驳解构

除了在 `match` 中解构，结构体和枚举也可以在 `let` 绑定中直接解构（尤其是解构 `@unique` 资源句柄时，详见第 10 章）：

```kova
struct Point {
    x: i64,
    y: i64,
}

let p = Point { x: 3, y: 4 }
let Point { x, y } = p
```

## 守卫解包：`let ... else`

在实际工程代码中，最常见的一种模式是“如果某个 `Option` 是 `Some(x)` 就继续往下走，否则立即 `return` / `break` / `continue`”。如果全用 `match` 来写，代码会不断向右缩进。

Kova 提供 `let <pattern> = <expr> else { <diverging_block> }` 来保持主路径平直：

```kova
@pure
@no_alloc
fn align_up(value: i64, align: i64) -> i64 {
    let Some(sum) = value.checked_add(align - 1) else { return -1 }
    if sum < 0 { return -1 }
    return (sum / align) * align
}
```

`else` 块**必须发散**（即以 `return`、`break`、`continue` 或发散函数调用结束），因此编译器可以静态保证 `else` 之后的整个作用域中 `sum` 已被合法绑定。如果需要绑定的变量后续还要修改，直接写作 `let Some(mut x) = maybe else { break }`。

对于简单的缺省值回退（不需要提前退出），则使用空值合并运算符 `??` 或可选链 `?.`：

```kova
let port = config?.port ?? 8080
```

关于 `?`、`?.`、`??`、`orelse` 和 `catch` 的完整规则与差异，将在第 13 章专门展开。

## 循环结构

### `while` 循环

当循环终止条件依赖运行期状态变化时，使用 `while`：

```kova
let mut cursor: i64 = 0
while cursor < text.len() && text.byte_at(cursor) == 32 {
    cursor += 1
}
```

无限循环写作 `while true { ... }`，在循环体内通过 `break` 或 `return` 显式退出。

### `for ... in` 区间迭代

区间语法支持两种形式：

- **半开区间 `start..end`**：包含 `start`，不包含 `end`（即 `[start, end)`）。
- **闭区间 `start..=end`**：同时包含 `start` 和 `end`（即 `[start, end]`）。

```kova
let mut sum: i64 = 0
for i in 1..=10 {
    if i == 5 {
        continue
    }
    if i == 9 {
        break
    }
    sum += i
}
```

### `for ... in` 遍历切片与容器视图

`for` 可以直接遍历定长数组或切片 `[]T`（无需手动维护下标）：

```kova
fn sum_slice(values: []i64) -> i64 {
    let mut total: i64 = 0
    for v in values {
        total += v
    }
    return total
}
```

遍历动态容器（如 `Vec[T]`）时，推荐先通过零拷贝的 `.as_slice()` 取得只读借用视图：

```kova
for item in vec.as_slice() {
    process(item)
}
```

这样做既明确表达了“循环期间只读借用，不发生结构变更”，又避免了任何隐藏分配或元素拷贝。

## 多路等待预览：`select`

在并发场景下，Kova 还提供 `select` 语句，用于在多个通道收发或截止时间事件之间进行结构化多路复用，类似于事件驱动版的 `match`：

```kova
select {
    msg = inbox.recv() => handle(msg),
    _ = deadline.expired() => return Err(IoErr.TimedOut),
}
```

第 14 章将详细讲解无染色结构化并发中 `select` 的取消语义与公平性保证。

## 块表达式与分号规则

Kova 以换行作为语句的自然分隔符，行尾通常**不需要写分号**；仅当你希望在同一行书写多条语句时才使用 `;` 分隔。

花括号块 `{ ... }` 本身也是一个表达式，其值为块内最后一条不带分号的表达式的值：

```kova
let fee = {
    let base = amount * 2 / 100
    if base < 10 { 10 } else { base }
}
```

> **风格提示**：在函数体内，Kova 惯例使用显式的 `return expr` 返回函数结果，而在 `match` 分支、`if` 表达式和 `with (mem: ...)` 作用域块中使用尾表达式求值。这让“提前返回函数”和“求值一个局部块”在视觉上一目了然。

下一章，我们将学习如何用函数、结构体、方法块和代数枚举构建清晰的领域模型。
