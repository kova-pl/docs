---
title: "std.regex：线性时间 NFA 正则引擎"
description: "Kova v0.5.0 标准库 std.regex 参考手册：无回溯线性时间 Regex 编译、匹配查找、批量替换与切分。"
sidebar:
  order: 33
---

`std.regex` 属于 Kova v0.5.0 **Tier 1 冻结核心标准库**，实现基于 Thompson NFA 模拟的**线性时间正则表达式引擎**。无论输入文本或正则模式如何组合，匹配时间均严格受限于 $O(|pattern| \times |text|)$，彻底免疫指数级回溯（ReDoS）拒绝服务攻击。

## 模块定位与导入方式

```kova
import std.regex.{Regex, Match, RegexErr}
```

> 使用 `kova query std.regex --json` 可查阅语法支持范围与复杂度上限。

---

## 核心类型与错误枚举

| 类型 / 枚举 | 定位 | 关键字段 / 变体 | 所有权与释放语义 |
| --- | --- | --- | --- |
| `Regex` | 已编译 NFA 正则程序 | 私有 `program: Vec[i64]`, `size: i64`, `start: i64` | 持有已编译指令 `Vec`；使用后必须调用 `destroy(move self)` |
| `Match` | 单次匹配切片信息 | `pub start: i64`, `pub end: i64`, `pub text: String` | 值类型，`start` 含、`end` 不含 |
| `RegexErr` | 编译期语法与复杂度错误 | `EmptyPattern`, `UnclosedGroup`, `UnmatchedParen`, `UnclosedClass`, `InvalidEscape`, `InvalidQuantifier`, `InvalidRange`, `PatternTooComplex` | 在 `Regex.new` / `Regex.compile` 时返回 |

---

## 常用函数与方法速查表

| 签名 | 说明 |
| --- | --- |
| `Regex.new(pattern: String) -> Result[Regex, RegexErr]` | 编译正则表达式（等价 `Regex.compile`） |
| `Regex.is_match(self, text: String) -> bool` | 检查 `text` 中是否存在任意匹配 |
| `Regex.find(self, text: String) -> Option[Match]` | 查找最左侧第一个匹配 |
| `Regex.find_at(self, text: String, start_pos: i64) -> Option[Match]` | 从指定字节偏移 `start_pos` 开始查找下一个匹配 |
| `Regex.find_all(self, text: String) -> Vec[Match]` | 返回所有互不重叠的匹配列表（注意释放返回的 `Vec`） |
| `Regex.replace(self, text: String, replacement: String) -> String` | 替换第一个匹配项 |
| `Regex.replace_all(self, text: String, replacement: String) -> String` | 替换全部非重叠匹配项 |
| `Regex.split(self, text: String) -> Vec[String]` | 按匹配分隔符切分字符串（注意释放返回的 `Vec`） |
| `Regex.destroy(move self) -> void` | 释放编译后的 NFA 程序指令表 |

---

## 实战代码范例

### 范例 1：编译一次、多次匹配与批量替换

```kova
import std.regex.{Regex, RegexErr}

fn redact_tokens(input: String) -> Result[String, RegexErr] {
    let re = Regex.new("tok_[0-9a-zA-Z]+")?
    defer re.destroy()

    if !re.is_match(input) {
        return Ok(input)
    }
    return Ok(re.replace_all(input, "[REDACTED]"))
}

fn collect_numbers(line: String) -> Result[i64, RegexErr] {
    let re = Regex.compile("[0-9]+")?
    defer re.destroy()

    let mut matches = re.find_all(line)
    defer matches.destroy()
    return Ok(matches.len())
}
```

---

## 工程注意事项与常见陷阱

1. **仅支持无回溯线性时间特性**：为保证抗 ReDoS 的 $O(n)$ 最坏情况保证，NFA 引擎刻意不支持反向引用（backreferences）或任意前瞻/后顾断言（lookaround）；需要复杂上下文解析时建议使用手写词法扫描或 `std.json` 等专用解析器。
2. **注意释放 `Regex` 与 `find_all` / `split` 的返回值**：`Regex` 自身持有 `Vec[i64]`，`find_all` 与 `split` 返回的 `Vec[Match]` / `Vec[String]` 也分别持有堆缓冲，请配合 `defer` 显式调用 `.destroy()`。
3. **跨调用复用编译结果**：`Regex.new(pattern)` 会解析模式并生成 NFA 状态图，切勿在热循环内反复编译同一固定模式，应在外层编译一次并传递只读借用。
