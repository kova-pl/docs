---
title: "值、类型与文本"
description: "掌握 Kova 的变量绑定、标量与复合值类型、显式数值转换、切片与 UTF-8 文本处理。"
sidebar:
  order: 4
  label: "04 · 值、类型与文本"
---

Kova 是一门静态强类型语言。与动态语言或依赖隐式类型提升的语言不同，Kova 坚持**显式优于隐式**：没有隐式整数截断，没有隐式空指针，也没有隐藏的堆分配。

## 变量绑定与不可变默认

Kova 使用 `let` 声明局部变量，默认不可变；需要修改时显式标注 `mut`：

```kova
package demo.values

const MAX_RETRIES: i64 = 3     // 模块级编译期常量，必须显式标注类型

pub fn main() -> i64 {
    let port: u16 = 8080
    let timeout_ms = 5000          // 类型推导为 i64
    let mut retries: i64 = 0
    retries += 1

    if retries <= MAX_RETRIES {
        return 0
    }
    return 1
}
```

- `let`：运行期绑定，作用域内不可重新赋值。
- `let mut`：允许重新赋值或通过可变引用修改。
- `const`：编译期常量，支持基本标量与定长数组字面量，必须显式写出类型。

## 标量类型与显式转换

Kova 提供固定位宽的整数、浮点数、布尔与字符标量：

| 类别 | 类型 | 说明 |
| :--- | :--- | :--- |
| 有符号整数 | `i8`, `i16`, `i32`, `i64`, `isize` | 整数字面量默认推导为 `i64` |
| 无符号整数 | `u8`, `u16`, `u32`, `u64`, `usize` | 字节缓冲、长度、位掩码常用 `u8` / `usize` |
| 浮点数 | `f32`, `f64` | 浮点字面量默认推导为 `f64` |
| 布尔与字符 | `bool`, `char` | `true` / `false`；`char` 为 Unicode 标量值 |
| 空单元 | `void` | 无返回值函数或 `Result[void, E]` 的成功占位 |

### 显式转换与溢出语义

Kova 禁止不同位宽或有/无符号整数之间的隐式转换，必须使用 `as` 显式转换；对于可能溢出的算术运算，标准类型提供 `wrapping_*`、`checked_*` 与 `saturating_*` 方法：

```kova
package demo.arith

pub fn scale(count: u32, factor: i64) -> i64 {
    let total = (count as i64) * factor
    let wrapped = 100.wrapping_add(23)
    return total + wrapped
}
```

:::caution[整数字面量可读性]
较长的数值可以使用下划线分隔，例如 `1_000_000` 或十六进制 `0x237c_68b9_bfb5_c3a1`。
:::

## 复合值类型：元组、数组与切片

### 元组（Tuple）

元组用于轻量级多值返回或临时组合，支持索引或解构：

```kova
fn div_rem(a: i64, b: i64) -> (i64, i64) {
    return (a / b, a % b)
}
```

### 定长数组（Fixed Array）

`[N]T` 表示编译期已知长度的连续值数组，直接存储在栈或结构体内部：

```kova
const PUBLIC_CODES: [3]i64 = [200, 201, 204]
```

### 切片（Slice）

切片是对连续内存区域的借用视图，不拥有底层内存：

- `[]T`：只读切片，常用于只读遍历、解析与网络报文读取。
- `[]mut T`：可变切片，常用于 `Reader.read(mut self, dst: []mut u8)` 等就地填充缓冲区的场景。

## 文本与字节：`String`、`Bytes` 与 `std.text`

Kova 严格区分**合法 UTF-8 文本**与**原始字节序列**：

- `String`：保证为合法 UTF-8 编码的字符串类型，支持 `+` 拼接、`len()`、切片与常用方法。
- `Bytes` / `ByteBuffer`（`std.bytes`）：面向二进制协议、文件 I/O 与加密哈希的字节序列。
- `std.text` 与 `std.unicode`：提供高性能的字符串切分、前缀/后缀判定、大小写规范化与 Unicode 标量迭代。
- `std.fmt`：提供结构化格式化输出。

```kova
package demo.text

import std.text.{starts_with}

@io
pub fn main() -> i64 {
    let service = "kova-proxy"
    let port: i64 = 8443
    let banner = service + ":" + port.to_string()
    if starts_with(banner, "kova-") {
        println(banner)
    }
    return 0
}
```

:::tip[何时用 `String`，何时用 `Bytes`？]
配置项、日志标签、路径展示使用 `String`；网络帧、TLS 载荷、磁盘块与压缩流一律使用 `[]u8` 或 `Bytes`，避免不必要的 UTF-8 校验开销。
:::
