---
title: 第 4 章：变量、基础类型与字符串
description: 深入掌握 Kova v0.5.0 的变量绑定、常量、标量类型、溢出安全算术、显式数值转换以及 String 与 f"..." 插值字符串。
sidebar:
  label: "04　变量、类型与字符串"
  order: 4
---

一门追求显式与确定性的系统语言，必须从最基础的“数据如何绑定、数值如何运算、文本如何表示”就消灭模糊地带。本章介绍 Kova 的绑定语义、标量类型体系、显式转换哲学以及字符串处理方式。

## 变量绑定与可变性

Kova 使用 `let` 声明局部变量，并支持局部类型推导；需要显式标注时，类型写在冒号 `:` 之后：

```kova
let port = 8080               // 推导为 i64
let timeout_ms: u32 = 5_000   // 显式类型与下划线分隔符
let enabled: bool = true
```

### 默认不可变，显式 `mut`

所有 `let` 绑定默认**不可变（immutable）**。如果一个变量需要重新赋值，或者你需要通过它调用 `mut self` 方法修改内部状态，必须显式加上 `mut`：

```kova
let limit = 100
// limit = 200  // 编译错误：不能对不可变绑定重新赋值

let mut retries: i64 = 0
retries += 1
```

对于仅用于占位或显式丢弃结果的绑定，使用 `_`（或 `_name` 前缀来避免未使用变量警告）：

```kova
let _ = writer.flush()
```

### 常量 `const`

编译期常量使用 `const` 声明，必须带显式类型标注，并且初始化表达式必须在编译期可求值。常量可以在模块顶层、函数内部或 `impl` 关联上下文中声明：

```kova
pub const MAX_HEADER_BYTES: usize = 8192
const ALIGN_MASK: i64 = 16 - 1
```

`const` 与不可变 `let` 的本质区别在于：`const` 的值在编译期已知并可直接参与定长数组长度 `[MAX_HEADER_BYTES]u8` 与常量泛型实参，而 `let` 是运行期栈槽绑定。

## 基础标量类型

Kova 提供明确位宽的整数与浮点类型，避免 C 语言中 `int`/`long` 随平台漂移的隐患。

### 整数类型

| 位宽 | 有符号 | 无符号 | 常见用途 |
| --- | --- | --- | --- |
| 8 位 | `i8` | `u8` | 字节流、协议头、原始缓冲 |
| 16 位 | `i16` | `u16` | 网络端口、UTF-16 编码单元 |
| 32 位 | `i32` | `u32` | Unicode 标量、紧凑计数器、C `int` 互操作 |
| 64 位 | `i64` | `u64` | 默认整型、纳秒时间戳、位掩码 |
| 128 位 | `i128` | `u128` | 高精度计数、UUID 数值表示 |
| 指针宽度 | `isize` | `usize` | 内存尺寸、容量（`reserve(additional: usize)`）、数组常量泛型 `const N: usize` |

整数字面量支持十进制、十六进制（`0x`）、八进制（`0o`）、二进制（`0b`）以及任意位置的下划线分组：

```kova
let dec = 1_000_000
let hex: u32 = 0xDEAD_BEEF
let bits: u8 = 0b1010_0101
let oct: u32 = 0o755
```

### 浮点类型

- `f32`：IEEE-754 单精度浮点数
- `f64`：IEEE-754 双精度浮点数（默认浮点字面量类型）

```kova
let ratio: f64 = 0.995
let gain: f32 = 1.5
let sci: f64 = 2.5e-4
```

### 布尔、字符、`void` 与发散类型 `!`

- `bool`：取值仅为 `true` 或 `false`（不支持整数隐式转为布尔值）。
- `char`：Unicode 标量值，使用单引号表示，例如 `'a'`、`'中'`、`'\n'`。
- `void`：单元类型，表示“无有意义的返回值”，例如 `Result[void, IoErr]` 中成功分支使用 `Ok(void)`。
- `!`（Never / 发散类型）：表示函数永不正常返回（例如 `std.todo("未实现") -> !` 或 `return`、`break`、`continue` 等控制流转移表达式），可以与任意期望类型统一。

## 安全算术与溢出语义

整数溢出是系统程序中最危险的静默缺陷之一。Kova 为所有整数类型提供三种语义清晰的显式算术方法族，方便在关键路径上明确表达意图：

```kova
let a: i64 = 100

// 1. 检查溢出：返回 Option[T]，溢出时为 None
let Some(checked) = a.checked_add(50) else { return -1 }

// 2. 模回绕（二补数环绕）：适用于哈希、校验和、序号计数器
let wrapped = a.wrapping_add(23)

// 3. 饱和运算：到达类型上下界时钳制，不回绕
let sat = a.saturating_add(50)
```

同理，减法与乘法也对应提供 `checked_sub` / `checked_mul`、`wrapping_sub` / `wrapping_mul` 与 `saturating_sub` / `saturating_mul`。在计算内存布局（如对齐向上取整 `value.checked_add(align - 1)`）或容量增长时，标准库一律优先使用 `checked_*` 系列。

## 显式数值转换

Kova 拒绝在整型之间、有符号与无符号之间、整数与浮点之间进行隐式类型转换。更重要的是，v0.5.0 通过 `builtin` 命名空间把“无损、可失败、有损、截断”四种语义彻底区分开：

| 转换函数 | 语义 | 返回类型 | 典型场景 |
| --- | --- | --- | --- |
| `builtin.to[T](x)` | 静态保证无损的拓宽转换（如 `u8 -> i64`） | `T` | 安全提升位宽 |
| `builtin.try_to[T](x)` | 运行期范围检查，越界或负转无符号时返回 `None` | `Option[T]` | `i64` 索引/长度转 `usize` 容量 |
| `builtin.lossy_to[T](x)` | 显式承认可能损失精度或符号语义的转换（如 `f64 <-> i64`） | `T` | 浮点取整、低层 ABI 桥接 |
| `builtin.truncate[T](x)` | 显式保留低位比特的位截断（如 `i64 -> u8`） | `T` | 协议字节打包、位操作 |

实际写法示例：

```kova
fn reserve_for_count(len: i64) -> Option[usize] {
    // 负数会在运行期安全地返回 None，而非变成巨大的无符号数
    let cap = builtin.try_to[usize](len)?
    return Some(cap)
}

fn byte_low(word: i64) -> u8 {
    return builtin.truncate[u8](word & 0xFF)
}

fn to_millis(seconds: f64) -> i64 {
    return builtin.lossy_to[i64](seconds * 1000.0)
}
```

> **为什么不全部塞进一个 `as`？**
> 统一使用单一强转运算符会让代码审查者和静态检查器无法分辨“作者认为这里不可能越界”还是“作者刻意丢弃高位比特”。把转换拆成 `to` / `try_to` / `lossy_to` / `truncate` 后，代码本身就携带了审计意图。

## 字符串与 `f"..."` 插值

### `String`：不可变 UTF-8 文本值

在 Kova 中，`String` 是不可变（immutable）的文本值，字符串字面量默认为 `String` 类型：

```kova
let greeting: String = "你好，Kova"
let path = "/var/log/service.log"
let escaped = "line1\nline2\t\"quoted\"\\"
```

支持的标准转义序列包括 `\n`、`\r`、`\t`、`\0`、`\"`、`\'`、`\\`、`\xNN` 与 `\u{XXXX}`。

两个字符串可以使用 `+` 拼接（注意：早期草案中的 `++` 运算符已移除，v0.5.0 统一使用 `+`）：

```kova
let full = "hello, " + "kova"
```

字符串比较直接使用 `==` 和 `!=`（按内容比较，而非指针地址）。常用的文本操作位于标准库 `std.text` 中，例如 `starts_with`、`ends_with`、`contains`、`trim`、`byte_len`、`byte_at`、`byte_slice` 等。

### 唯一模板语法：`f"..."` 格式化字符串

需要把表达式拼入文本时，使用 Kova 唯一的带标签模板字面量 `f"..."`：

```kova
let host = "127.0.0.1"
let port: u16 = 8080
let latency_ms: f64 = 3.456
let flags: u32 = 0x2A

let msg = f"listening on {host}:{port} (avg={latency_ms:.2}ms, flags=0x{flags:x})"
```

`f"..."` 的核心规则：

- 花括号 `{expr}` 内可放入任意合法表达式（变量、字段访问、函数调用、算术运算）。
- 支持格式说明符：
  - 整数十六进制：`{val:x}`（小写）与 `{val:X}`（大写）
  - 浮点精度：`{val:.2}`（保留两位小数）
- 字面量花括号通过双写 `{{` 和 `}}` 转义：
  ```kova
  let json_hint = f"{{ \"status\": \"{status}\" }}"
  ```

> **v0.5.0 规范注意**：`f"..."` 是 Kova v0.5.0 **唯一**的带标签模板字符串语法。旧版本中出现过的 `sql"..."`、`cmd"..."`、`log"..."` 模板语法已在 v0.5.0 正式退役——SQL 参数化查询、子进程命令构建与结构化日志请直接调用对应标准库或扩展库的类型安全构造器。

### `String` vs `std.bytes.Bytes`

当你需要处理**可变的原始字节缓冲区**（如网络帧、压缩流、二进制协议解析，或包含非 UTF-8 字节序列的数据）时，请使用 `std.bytes.Bytes`（`@unique` 线性拥有字节缓冲，遵循第 12 章的统一容量契约），而不是反复用 `+` 拼接不可变 `String`。

```kova
import std.bytes.{Bytes}

fn build_frame() -> Bytes {
    let mut buf = Bytes.with_capacity(64)
    buf.push_byte(builtin.truncate[u8](0x01)) catch { return move buf }
    return move buf
}
```

下一章，我们将进入 Kova 的控制流与穷尽模式匹配体系。
