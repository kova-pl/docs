---
title: "std.text · UTF-8 文本处理与编译期词法扫描"
description: "std.text 参考：字符串扫描与验证（byte_len/is_valid_utf8/char_count）、剪裁与切分（Split/split_once/lines/join）、数字与布尔解析，以及编译期确定性 DFA 词法扫描器 compile_lexer 与 ByteScanner。"
sidebar:
  order: 9
---

`std.text` 提供两类互补的文本处理能力：
1. **日常 UTF-8 字符串操作**（`scan.kova` / `ops.kova`）：字节级切片、子串检索、UTF-8 合法性与字符计数、空白剪裁、懒惰切分迭代器 `Split`、按行拆分、大小写转换以及标量解析（`parse_i64`、`parse_u64`、`parse_f64`、`parse_bool`）。
2. **编译期确定性 DFA 词法扫描器**（`lexer.kova`）：使用 `comptime compile_lexer` 在编译期将固定规则数组编译为有限状态转移表 `CompiledLexer`，在运行期搭配 `ByteScanner` 实现 **`@no_alloc @no_suspend`** 零堆分配扫描。

> **导入方式**：
> ```kova
> import std.text.{trim, split, split_once, split_vec, lines, join, replace_all}
> import std.text.{parse_i64, parse_u64, parse_f64, parse_bool, is_valid_utf8, char_count}
> import std.text.{ByteScanner, CompiledLexer, LexRule, LexSpan, MatchPolicy, LexErr, compile_lexer}
> ```
> 速查命令：`kova query std.text --json`

---

## 核心类型、枚举与规则结构

| 名称 | 种类 | 关键字段 / 变体 | 说明 |
| --- | --- | --- | --- |
| `Split` / `SplitPart` | `struct` | `SplitPart { pub value: String, pub rest: Split }` | 零拷贝分隔符步进视图；每次 `next(mut self)` 产出 `Option[SplitPart]`。 |
| `MatchPolicy` | `@repr(.u8) enum` | `Longest`、`First` | 词法匹配策略：最长匹配（Maximal Munch）或首个接受状态即停。 |
| `LexRule` | `struct` | `pub pattern: String`、`pub tag: u16` | 单条词法规则；`tag == 0` 或能匹配空串的规则会在编译期被拒绝。 |
| `LexSpan` | `struct` | `pub tag: u16`、`pub start: usize`、`pub end: usize` | 成功匹配的字节半开区间 `[start, end)` 与对应规则 `tag`。 |
| `LexErr` | `@repr(.u8) enum` | `NoMatch`、`InvalidUtf8` | 运行期词法扫描错误；失败时保持 `scanner.cursor` 不变或指示错误位置。 |
| `ByteScanner` | `struct` | `pub input: []u8`、`pub cursor: usize` | 本地无堆分配输入字节游标（直接以结构体字面量初始化 `cursor: 0`）。 |
| `CompiledLexer` | `struct` | `class_map: [256]u8`、`accept_tag: [64]u16`、`trans: [2048]u16` 等 | 编译期生成的定长 DFA 状态转移表，纯值类型。 |

---

## 常用函数与方法速查

### 1. 字符串扫描与校验

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `byte_len(s: String) -> i64` / `byte_at(s: String, index: i64) -> i64` / `byte_address(s: String) -> i64` | `byte_len` 为 `@pure` | 获取字节长度、单字节值或基地址（注：绑定字符串亦可用内置 `s.as_bytes() -> []u8` 零开销借用）。 |
| `byte_slice(s: String, start: i64, end: i64) -> String` | — | 按字节半开区间切片。 |
| `starts_with(s: String, prefix: String) -> bool` / `ends_with(s: String, suffix: String) -> bool` / `contains(s: String, needle: String) -> bool` | — | 前缀、后缀与子串包含判定。 |
| `find_byte_offset(s: String, needle: String, start: i64) -> Option[i64]` | — | 从 `start` 起查找子串首次出现的字节偏移。 |
| `is_valid_utf8(s: String) -> bool` | — | 严格校验 UTF-8 编码合法性（拒绝过长编码、代理区与越界码位）。 |
| `char_count(s: String) -> i64` | — | 统计 Unicode 标量值（Scalar）个数。 |

### 2. 变换、切分与标量解析

| 签名 | 说明 |
| --- | --- |
| `trim(s: String)` / `trim_ascii(s: String)` / `trim_start(s: String)` / `trim_end(s: String)` | 去除首尾或单侧空白。 |
| `to_lower(s: String)` / `to_upper(s: String)` | ASCII/文本大小写转换。 |
| `strip_prefix(s: String, prefix: String) -> Option[String]` / `strip_suffix(s: String, suffix: String) -> Option[String]` | 剥离指定前缀或后缀。 |
| `split_once(s: String, sep: String) -> Option[(String, String)]` | 按首次出现的分隔符拆分为左右两段。 |
| `split(s: String, delimiter: String) -> Split` | 构造惰性切分游标（`split_iter.next()`）。 |
| `split_vec(s: String, sep: String) -> Vec[String]` / `lines(s: String) -> Vec[String]` | 切分为拥有所有权的 `Vec[String]`（须 `defer v.destroy()`）。 |
| `join(items: Vec[String], sep: String) -> String` / `replace_all(s: String, old: String, replacement: String) -> String` / `repeat(s: String, count: i64) -> String` | 字符串拼接、全量替换与重复。 |
| `parse_i64(s: String) -> Option[i64]` / `parse_u64(text: String) -> Option[u64]` / `parse_f64(text: String) -> Option[f64]` / `parse_bool(text: String) -> Option[bool]` | 严格解析整数、有限浮点数（支持正负号与科学计数法）与布尔值。 |

### 3. 编译期 DFA 词法扫描器

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `comptime compile_lexer[Rules](policy: MatchPolicy, rules: Rules) -> Result[CompiledLexer, String]` | `comptime` | 编译定长 `LexRule` 数组（如 `[3]LexRule`）；等长冲突时优先规则序靠前者，且拒绝可匹配空串或 `tag == 0` 的规则及嵌套量词爆炸（如 `(a+)+`）。 |
| `lexer.next(self, mut scanner: ByteScanner) -> Result[Option[LexSpan], LexErr]` | `@no_alloc` `@no_suspend` | 从 `scanner.cursor` 扫描下一个 Token；到达 EOF 返回 `Ok(None)`。 |
| `scanner.is_eof(self) -> bool` / `remaining(self) -> []u8` / `slice_span(self, span: LexSpan) -> []u8` / `parse_u64_span(self, span: LexSpan) -> Option[u64]` | `@pure` `@no_alloc` `@no_suspend` | 查询扫描状态、提取切片或直接把数字 Token 解析为 `u64`。 |

---

## 实战代码范例

### 范例 1：配置行切分与键值解析

```kova
package demo.text_kv

import std.text.{parse_u64, split_once, trim}

pub fn parse_kv_port(line: String) -> Option[(String, u64)] {
    let cleaned = trim(line)
    let (raw_key, raw_val) = split_once(cleaned, "=")?
    let key = trim(raw_key)
    let port = parse_u64(trim(raw_val))?
    return Some((key, port))
}
```

### 范例 2：编译期构建 `@no_alloc` DFA 词法扫描器

```kova
package demo.text_lexer

import std.text.{ByteScanner, LexErr, LexRule, LexSpan, MatchPolicy, compile_lexer}

const TOKEN_RULES: Result[CompiledLexer, String] = comptime compile_lexer[[3]LexRule](
    MatchPolicy.Longest,
    [
        LexRule { pattern: "[0-9]+", tag: 1 },
        LexRule { pattern: "[a-z_][a-z0-9_]*", tag: 2 },
        LexRule { pattern: "[ \t]+", tag: 3 },
    ],
)

@no_alloc
@no_suspend
pub fn sum_numeric_tokens(input: []u8) -> Result[u64, LexErr] {
    let Ok(lexer) = TOKEN_RULES else { return Err(LexErr.NoMatch) }
    let mut scanner = ByteScanner { input: input, cursor: 0 }
    let mut sum: u64 = 0

    while !scanner.is_eof() {
        let maybe_span = lexer.next(mut scanner)?
        let Some(span) = maybe_span else { break }
        if span.tag == 1 {
            sum += scanner.parse_u64_span(span) ?? 0
        }
    }
    return Ok(sum)
}
```

---

## 工程注意事项与常见陷阱

1. **临时字符串调用 `.as_bytes()`**：`text.as_bytes() -> []u8` 借用命名变量的存储位置（含内联短串），绝不能对临时表达式直接取视图跨语句保留，请先绑定到局部变量。
2. **`split_vec` 与 `lines` 返回 `Vec[String]`**：它们会在堆上分配结果向量，调用方负责通过 `defer parts.destroy()` 释放。若只需单遍顺序消费且不想分配 `Vec`，请使用 `split(s, delim)` 游标。
3. **`compile_lexer` 的静态容量预算**：内置 DFA 状态表容量固定（`accept_tag: [64]u16`、`trans: [2048]u16`，最大 NFA 位置预算为 62）；超出预算或包含潜在指数回溯构造（如 `(a+)+`）会在编译期返回 `Err(String)`。
