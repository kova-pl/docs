---
title: "控制流与代数数据类型"
description: "掌握 Kova 的条件表达式、循环、结构体、枚举（ADT）以及穷尽式 match 模式匹配。"
sidebar:
  order: 5
  label: "05 · 控制流与代数数据类型"
---

Kova 的控制流与数据建模围绕两个原则设计：**表达式化**与**穷尽性检查**。大多数分支结构可以直接求值返回结果，而编译器会保证所有可能的状态分支都被显式处理。

## 条件表达式与循环

### `if` / `else`

`if` 既可以作为语句控制流程，也可以作为表达式直接赋值：

```kova
let status_label = if code >= 200 && code < 300 {
    "ok"
} else if code >= 500 {
    "server_error"
} else {
    "client_error"
}
```

条件表达式无需外层圆括号，但分支体必须使用花括号 `{ ... }`。

### `for` 与 `while`

Kova 支持区间迭代、集合迭代与条件循环：

```kova
// 半开区间 0..5（包含 0..4）与闭区间 1..=5（包含 1..5）
let mut sum: i64 = 0
for i in 1..=5 {
    sum += i
}

// 遍历数组字面量或集合
for path in ["health", "ready", "metrics"] {
    println(path)
}

// 条件循环与 break / continue
let mut n: i64 = 10
while n > 0 {
    n -= 1
    if n == 5 { continue }
    if n == 2 { break }
}
```

## 结构体（`struct`）与方法（`impl`）

结构体用于组合具名字段，方法则定义在独立的 `impl` 块中：

```kova
package demo.adt

pub struct Endpoint {
    pub host: String,
    pub port: u16,
    tls: bool,
}

impl Endpoint {
    pub fn https(host: String, port: u16) -> Endpoint {
        return Endpoint { host: host, port: port, tls: true }
    }

    pub fn scheme(self) -> String {
        return if self.tls { "https" } else { "http" }
    }
}
```

默认情况下结构体及其字段对包外私有，需要暴露给外部包时显式添加 `pub`。

## 代数数据类型（`enum`）

`enum` 用于建模互斥的多种状态，每个变体（Variant）都可以携带不同的关联数据：

```kova
enum ProbeOutcome {
    Healthy(i64),
    Degraded { status: i64, reason: String },
    Timeout,
}
```

标准库中最核心的两个泛型枚举是：

- `Option[T]`：表示值可能存在（`Some(T)`）或缺失（`None`）。
- `Result[T, E]`：表示操作可能成功（`Ok(T)`）或失败（`Err(E)`）。

## 穷尽式 `match` 模式匹配

`match` 是解构枚举、整数与元组的核心工具。编译器强制要求覆盖所有可能分支（穷尽性检查）：

```kova
fn describe(outcome: ProbeOutcome) -> String {
    return match outcome {
        ProbeOutcome.Healthy(ms) if ms < 50 => "fast (" + ms.to_string() + "ms)",
        ProbeOutcome.Healthy(ms) => "ok (" + ms.to_string() + "ms)",
        ProbeOutcome.Degraded { status, reason } => "degraded " + status.to_string() + ": " + reason,
        ProbeOutcome.Timeout => "timeout",
    }
}
```

注意上述例子中的几个特性：

1. **守卫条件（Match Guard）**：`ProbeOutcome.Healthy(ms) if ms < 50` 在模式匹配后附加布尔条件。
2. **字段解构**：`ProbeOutcome.Degraded { status, reason }` 直接将具名字段绑定为局部变量。
3. **通配分支 `_`**：当只需关注少数特定值时，可用 `_ => ...` 兜底。

:::tip[用枚举替代哨兵值]
不要用 `-1`、`""` 或 `0` 来隐晦地表示“未找到”或“超时”。定义一个清晰的 `enum` 或返回 `Option[T]` / `Result[T, E]`，让编译器帮你守住每一处分支遗漏。
:::
