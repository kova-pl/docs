---
title: "第 3 章：函数与控制流"
description: "掌握 Kova 的函数签名与显式返回、if/else 表达式、while 与 for 区间循环、break/continue 控制流转移，以及基础标量与区间的穷尽 match。"
---

## 契约导言

- **工程矛盾**：控制流写得松散时，两类故障反复出现——一是分支遗漏返回值或依赖三元运算符嵌套导致逻辑失真，二是手写下标循环越界或 `switch` 忘记写 `break` 造成穿透。
- **前置依赖**：第 1–2 章（`let`/`mut`、定宽标量、`bool`、块表达式、`@pure`、`@test`）。
- **本章不变量**：所有函数边界都有显式类型签名；所有分支条件严格为 `bool`；所有 `match` 必须覆盖全部可能输入。

---

## 痛点现场

一段常见的状态码分派代码在 C 风格语言里暗藏两处风险：

```text
if (status == 200)
    return "ok";
    log_metric();      // 缩进误导：这行其实在 if 外面
switch (code) {
    case 400: msg = "bad";   // 忘记 break，意外穿透到 500
    case 500: msg = "err";
}
```

Kova 的做法是直接从语法层移除陷阱：`if` 条件不加圆括号但分支体**强制**花括号；没有 `switch` 穿透，只提供穷尽的 `match`；没有三元运算符 `?:`，用 `if/else` 表达式直接求值。

---

## 最小可运行真相

```kova
package control_flow_demo

@pure
fn classify_status(code: i64) -> String {
    return match code {
        200 => "ok",
        201 => "created",
        400..=499 => "client_error",
        500..=599 => "server_error",
        _ => "other",
    }
}

@pure
fn sum_even_up_to(limit: i64) -> i64 {
    let mut total: i64 = 0
    for n in 0..=limit {
        if n % 2 != 0 {
            continue
        }
        total += n
    }
    return total
}

@pure
fn first_power_of_two_at_least(target: i64) -> i64 {
    if target <= 1 {
        return 1
    }
    let mut cur: i64 = 1
    while true {
        if cur >= target {
            break
        }
        cur *= 2
    }
    return cur
}

@test("functions, if expression, loops and scalar match")
fn test_control_flow() -> void {
    let tag = if 200 < 300 { "pass" } else { "fail" }
    assert_eq(tag, "pass")

    assert_eq(classify_status(200), "ok")
    assert_eq(classify_status(404), "client_error")
    assert_eq(classify_status(503), "server_error")
    assert_eq(classify_status(100), "other")

    assert_eq(sum_even_up_to(6), 12)
    assert_eq(first_power_of_two_at_least(19), 32)
}
```

运行 `kova test`，四个场景全部通过。

---

## 故意触发一次编译器拒绝

故意漏掉一条返回路径，看看编译器如何拦住悬空控制流：

```kova
@pure
fn sign_label(n: i64) -> String {
    if n > 0 {
        return "positive"
    } else if n < 0 {
        return "negative"
    }
}
```

执行 `kova check`，编译器立刻报错 **`E0205`**（缺少返回或控制流不合法）：当 `n == 0` 时函数走不到任何 `return`，无法产出声明的 `String`。

运行：

```bash
kova explain --diagnostic E0205
```

诊断信息明确指出：所有可达路径都必须以匹配返回类型的值结束（或者通过发散表达式提前退出）。补上 `else { return "zero" }` 即可修复。

同样，如果你在循环外部误写 `break` 或 `continue`，编译器会抛出 **`E0206`**；如果在 `match` 整数时漏掉兜底通配符 `_`，编译器也会因非穷尽而拒绝通过。

---

## 心智模型与机制边界

### 1. 函数声明与显式签名

```kova
@pure
pub fn clamp(value: i64, low: i64, high: i64) -> i64 {
    if value < low { return low }
    if value > high { return high }
    return value
}
```

- 每个参数和返回值都必须写明类型，不做跨函数边界的类型推导——签名本身就是模块间最稳定的契约。
- 返回空值时写 `-> void`（私有函数可省略，公开函数推荐显式写出）。
- 习惯约定：函数返回使用显式 `return expr`；`if` 表达式、块表达式与 `match` 分支使用尾表达式求值。

### 2. `if` / `else`：严格布尔与表达式求值

- 条件表达式必须严格为 `bool`，不存在“非零即真”的隐式转换。
- 当 `if` 与 `else` 两个分支都产出相同类型时，可以直接作为表达式参与 `let` 初始化：
  ```kova
  let step = if fast_mode { 8 } else { 1 }
  ```
- 仅写 `if` 没有 `else` 时，该结构只能作为语句执行，不能用于产出非 `void` 值。

### 3. 三种循环形态：`while`、`while true` 与 `for ... in`

Kova 刻意收敛循环关键字，不单独引入 `loop` 关键字：

- **条件循环**：`while cond { ... }`，每次迭代前检查 `bool` 条件。
- **无限循环**：`while true { ... }`，在循环体内通过 `break` 或 `return` 显式退出。
- **区间循环**：`for i in start..end`（半开区间 `[start, end)`）与 `for i in start..=end`（闭区间 `[start, end]`）。
- `continue` 跳过本次剩余语句进入下一轮，`break` 立即跳出当前最内层循环。

### 4. 基础标量与区间 `match`

```kova
@pure
fn grade(score: i64) -> String {
    return match score {
        90..=100 => "A",
        80..=89 => "B",
        n if n >= 60 && n < 80 => "C",
        0..=59 => "D",
        _ => "invalid",
    }
}
```

- 分支按从上到下顺序匹配，**绝不穿透**，命中后只执行对应右侧表达式。
- 可以为绑定模式附带守卫条件 `if <bool>`（如 `n if n >= 60 && n < 80`）。
- 标量整数的取值空间远大于显式列举的字面量，因此必须用 `_` 兜底以满足编译期穷尽检查。

---

## 权衡与惯用写法

| 推荐（Do） | 避免（Avoid） |
| --- | --- |
| 用 `let x = if cond { a } else { b }` 保持绑定不可变 | 先声明 `let mut x = 0` 再在 `if/else` 里分别赋值 |
| 已知步数或范围优先使用 `for i in 0..n` / `0..=n` | 手动维护 `let mut i = 0; while i < n { i += 1 }` |
| 多分支等值或区间分派优先用 `match` | 连续堆叠五层以上 `else if` |
| 用提前 `return` 拍平边界检查（守卫子句） | 把正常逻辑层层包进深层嵌套的 `if` 里 |

---

## 小结与微验证

- **核心结论**：Kova 的控制流以“严格 `bool`、表达式求值、无穿透穷尽 `match`、无多余循环关键字”为核心，把分支遗漏（`E0205`）和非法跳转（`E0206`）全部前移到编译期。

**微验证题**：

1. 把 `for n in 0..=6` 改成 `for n in 0..6` 后，`sum_even_up_to(6)` 的返回值会变成多少？为什么？
2. 编写一个 `@pure` 函数 `is_ascii_digit(ch: char) -> bool`，使用 `match` 区间模式判断字符是否在 `'0'..='9'` 之间，并配一条 `@test` 验证 `'0'`、`'9'` 与 `'a'`。
