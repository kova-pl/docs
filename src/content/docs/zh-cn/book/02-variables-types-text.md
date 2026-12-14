---
title: "第 2 章：变量、标量类型与文本基础"
description: "掌握 Kova 的默认不可变绑定、const 编译期常量、定宽标量与显式溢出语义、四类显式数值转换、UTF-8 String、f\"...\" 唯一插值模板与块表达式。"
---

## 契约导言

- **工程矛盾**：隐式可变状态、静默整数回绕和模糊的 `as` 强转是系统软件中最难定位的三类底层缺陷——它们在编译期一声不响，只在生产环境边界输入下引爆。
- **前置依赖**：第 1 章（`package`、`fn`、`@test`、`kova check`、`kova explain`）。
- **本章不变量**：每一个变量的修改权限、每一次可能溢出的算术运算、每一次可能损失精度的数值转换，都必须在源码表面显式声明意图。

---

## 痛点现场

下面三行代码在不少传统语言里都能顺利通过编译，却各埋了一颗雷：

```text
let len: i64 = -1
let cap: usize = len          // 负数静默回绕成 18446744073709551615
let next: u8 = 250 + 20       // 静默回绕成 14
```

在内存分配或协议解包场景里，一个负长度变成超大无符号容量就能立刻打崩进程。Kova 在最基础的绑定、标量与文本层就关掉了这些隐式通道。

---

## 最小可运行真相

```kova
package basics_demo

pub const MAX_RETRIES: u8 = 5

@pure
fn compute_fee(amount: i64) -> i64 {
    let fee = {
        let base = amount * 2 / 100
        if base < 10 { 10 } else { base }
    }
    return fee
}

@test("variables, checked arithmetic, explicit casts and f-string")
fn test_basics() -> void {
    // 1. 默认不可变；需要修改时显式加 mut
    let fixed: i64 = 100
    let mut counter: i64 = 0
    counter += 1
    assert_eq(fixed + counter, 101)

    // 2. 显式溢出语义：checked / wrapping / saturating
    let cap: u8 = 250
    let sat: u8 = cap.saturating_add(20)
    let wrapped: u8 = cap.wrapping_add(20)
    assert_eq(sat, 255)
    assert_eq(wrapped, 14)

    // 3. 显式数值转换：无损拓宽、有损取整、位截断
    let wide: i64 = builtin.to[i64](sat)
    let ms: i64 = builtin.lossy_to[i64](3.75 * 1000.0)
    let low_byte: u8 = builtin.truncate[u8](0x1234)
    assert_eq(wide, 255)
    assert_eq(ms, 3750)
    assert_eq(low_byte, 0x34)

    // 4. 块表达式与唯一插值模板 f"..."
    let fee = compute_fee(200)
    let report = f"fee={fee}, hex=0x{low_byte:x}, max={MAX_RETRIES}"
    assert_eq(report, "fee=10, hex=0x34, max=5")
}
```

运行 `kova test` 即可验证全部断言。

---

## 故意触发一次编译器拒绝

### 拒绝 1：改写不可变绑定（`E0203`）

```kova
fn bad_mutate() -> i64 {
    let limit = 64
    limit = 128
    return limit
}
```

`kova check` 拒绝编译并抛出 **`E0203`**（非法可变写入）。未标注 `mut` 的绑定在其整个作用域内只读，读代码的人不需要通读下游就能确认 `limit` 永远是 `64`。确实需要修改时，改为 `let mut limit = 64`。

### 拒绝 2：用 `as` 执行有损或变号转换（`E0973`）

```kova
fn bad_cast(n: i64) -> usize {
    return n as usize
}
```

`kova check` 抛出 **`E0973`**（禁止有损或变号隐式 `as` 转换）。执行 `kova explain --diagnostic E0973` 可以看到，编译器要求你在四个语义明确的 `builtin` 转换函数中二选一，把审计意图写死在代码里：

- `builtin.to[T](x)`：静态保证无损拓宽（如 `u8 -> i64`）；
- `builtin.try_to[T](x)`：运行期范围检查，越界或负转无符号时返回空值（第 6 章详解 `Option[T]`）；
- `builtin.lossy_to[T](x)`：明确承认可能损失精度或改变符号含义（如 `f64 -> i64`）；
- `builtin.truncate[T](x)`：明确只保留低位比特（如 `i64 -> u8`）。

---

## 心智模型与机制边界

### 1. `let`、`let mut` 与 `const`

| 声明 | 可变性 | 类型标注 | 求值时机 |
| --- | --- | --- | --- |
| `let x = 1` | 不可变 | 可推导（默认整型 `i64`、浮点 `f64`） | 运行期或编译期 |
| `let mut x = 1` | 可重新赋值 | 可推导 | 运行期 |
| `const N: usize = 8` | 永远不可变（禁止 `mut`） | **必须显式标注** | 编译期常量表达式 |

若只需丢弃某个表达式结果，使用通配绑定 `let _ = expr`。注意：Kova 禁止模块级可变全局变量（写 `mut` 全局状态会触发 `E0213`）。

### 2. 定宽标量与特殊类型

- **有符号整数**：`i8`、`i16`、`i32`、`i64`、`i128`、`isize`。
- **无符号整数**：`u8`、`u16`、`u32`、`u64`、`u128`、`usize`（长度、容量与索引宽度）。
- **浮点数**：`f32`、`f64`（IEEE-754）。
- **布尔与字符**：`bool`（仅 `true`/`false`，不支持整数隐式转布尔）、`char`（Unicode 标量值，单引号如 `'中'`）。
- **单元类型 `void` 与发散类型 `!`**：`void` 表示无有效返回值；`!` 表示控制流永不正常返回（如 `return`、`break`），可与任意期望类型统一。

数字字面量支持 `0x`（十六进制）、`0o`（八进制）、`0b`（二进制）与下划线分隔（如 `1_000_000`、`0xDEAD_BEEF`）。

### 3. 三族显式溢出算术

所有整数类型均提供加、减、乘三组显式溢出方法：

- **`checked_add` / `checked_sub` / `checked_mul`**：溢出时安全报告无值，适合容量、尺寸与对齐计算。
- **`wrapping_add` / `wrapping_sub` / `wrapping_mul`**：二补数模回绕，适合哈希、校验和与滚动序号。
- **`saturating_add` / `saturating_sub` / `saturating_mul`**：触及类型上下界时钳制，适合计分、退避上限与进度统计。

### 4. UTF-8 `String`、`f"..."` 与块表达式

- `String` 是**不可变 UTF-8 文本值**；字面量类型为 `String`，相等比较 `==` 按内容逐字节比较，拼接统一使用 `+`（循环内反复 `+` 拼接会触发 `W1213` 告警）。
- **`f"..."` 是 Kova v0.5.0 唯一的标签模板字符串**：支持 `{expr}` 插值、`{val:x}`/`{val:X}` 十六进制、`{val:.2}` 浮点精度，以及 `{{` / `}}` 转义字面花括号。
- **块表达式 `{ ... }`**：花括号块本身有值，等于块内最后一条表达式的值。与函数体内惯用显式 `return expr` 不同，局部块通过尾表达式求值，让你无需先声明 `let mut` 再在分支里赋值。

---

## 权衡与惯用写法

| 推荐（Do） | 避免（Avoid） |
| --- | --- |
| 默认用 `let`，配合块表达式一次性初始化复杂值 | 先写 `let mut fee = 0` 再在后面多处覆盖 |
| 无损拓宽用 `builtin.to[T]`，绝不滥用 `lossy_to` | 用 `builtin.lossy_to` 应付无损转换（会触发 `W1101`） |
| 尺寸与偏移计算优先 `checked_*`，哈希/序号用 `wrapping_*` | 依赖默认算术行为去“碰运气”处理边界溢出 |
| 用 `f"host={host}:{port}"` 拼接结构化输出 | 用一连串 `"a" + b + "c"` 在循环里构造长文本（`W1213`） |

---

## 小结与微验证

- **核心结论**：Kova 在基础数据层消灭了三类隐式假设——默认不可变阻断意外写入（`E0203`），三族溢出方法消除算术歧义，四类 `builtin` 转换取代模糊的 `as`（`E0973`），而 `String` 与 `f"..."` 提供干净且唯一的文本原语。

**微验证题**：

1. 为什么 `const LIMIT = 100` 无法通过编译，而 `let limit = 100` 可以？
2. 写出一个 `@pure` 函数，将 `u8` 类型的字节值安全拓宽为 `i64`，再将另一个 `i64` 截断为低 8 位 `u8`，分别应该调用哪两个 `builtin` 函数？
