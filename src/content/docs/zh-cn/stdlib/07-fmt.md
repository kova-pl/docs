---
title: "std.fmt · 格式化缓冲与无分配转换"
description: "std.fmt 参考：@unique 可增长文本缓冲 Buf、有界截断写入器 BoundedWriter、FormatWriter trait、FmtErr 与 @pure 原生整数/十六进制/浮点/调试字符串格式化函数。"
sidebar:
  order: 8
---

`std.fmt` 提供 Kova 运行时字符串拼装与数值文本化的核心原语。除了编译器内置的字符串插值 `f"..."`，当需要高效复用可变格式化缓冲区、限制最大输出字节数防止日志/协议膨胀、或直接调用无多余包装的 `@pure` 数值格式化函数时，应使用 `std.fmt`。

> **导入方式**：
> ```kova
> import std.fmt.{Buf, BoundedWriter, FormatWriter, FmtErr, format_to}
> import std.fmt.{fmt_i64, fmt_u64, fmt_hex_lower, fmt_hex_upper, fmt_bool, fmt_debug_str, fmt_f64}
> ```
> 速查命令：`kova query std.fmt --json`

---

## 核心类型、枚举与 Trait

| 名称 | 种类 | 关键字段 / 变体与所有权 | 说明 |
| --- | --- | --- | --- |
| `FmtErr` | `enum` | `BufferFull`、`InvalidSpec` | 格式化错误分类；当 `BoundedWriter` 剩余空间不足时返回 `BufferFull`。 |
| `FormatWriter` | `trait` | `fn write_str(mut self, s: String) -> Result[void, FmtErr]` | 统一文本输出接收器接口；`Buf` 与 `BoundedWriter` 均已实现。 |
| `Buf` | `@unique struct` | `buffer: i64` | 可增长 UTF-8 格式化缓冲；`Buf.new()` 为 `@no_alloc`（空句柄无底层分配）；须调用 `into_string(move self)` 或 `destroy(move self)` 释放。 |
| `BoundedWriter` | `struct` | `buffer: i64`、`max_bytes: i64` | 严格限制最大字节容量 `max_bytes` 的写入器；须调用 `close(self)` 释放底层缓冲。 |

---

## 常用函数与方法速查

### `Buf` 可增长格式化接收器

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `Buf.new() -> Buf` | `@no_alloc` | 创建空缓冲（`buffer == 0`，0 次堆分配）。 |
| `Buf.with_capacity(capacity: usize) -> Buf` / `try_with_capacity(capacity: usize) -> Result[Buf, FmtErr]` | — | 按字节容量预分配接收器。 |
| `buf.len(self) -> i64` / `capacity(self) -> i64` / `is_empty(self) -> bool` | — | 查询已写入字节数、当前容量及是否为空。 |
| `buf.clear(mut self) -> void` | — | 重置写入长度但保留已分配底层容量以供复用。 |
| `buf.reserve(mut self, additional: usize)` / `reserve_total(mut self, capacity: usize)` / `try_reserve` / `try_reserve_total` | — | 增量或绝对总量预留字节空间。 |
| `buf.push_str(mut self, s: String) -> void` / `append(mut self, s: String) -> void` | — | 追加字符串（另有 `FormatWriter.write_str` 返回 `Result[void, FmtErr]`）。 |
| `buf.finish(self) -> String` / `as_str(self) -> String` | — | 拷贝当前快照为独立 `String`；`Buf` 仍可继续写入。 |
| `buf.into_string(move self) -> String` | — | 消费 `Buf`，物化返回最终 `String` 并立即释放暂存缓冲。 |
| `buf.destroy(move self) -> void` | — | 释放暂存缓冲。 |

### `BoundedWriter` 与工具函数

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `BoundedWriter.new(max_bytes: i64) -> BoundedWriter` | — | 创建最大容量为 `max_bytes` 的有界写入器。 |
| `w.write_str(mut self, s: String) -> Result[void, FmtErr]` / `format_to(mut w: BoundedWriter, s: String) -> Result[void, FmtErr]` | — | 追加字符串；若超过剩余字节配额则保持原内容不变并返回 `Err(FmtErr.BufferFull)`。 |
| `w.finish(self) -> String` | — | 拷贝已写入字符串快照。 |
| `w.close(self) -> void` | — | 释放 `BoundedWriter` 底层缓冲。 |
| `fmt_i64(v: i64) -> String` / `fmt_u64(v: u64) -> String` | `@pure` | 十进制整数格式化（安全处理 `i64` 最小值与全宽 `u64`）。 |
| `fmt_hex_lower(v: i64) -> String` / `fmt_hex_upper(v: i64) -> String` | `@pure` | 按 64 位二进制补码格式化小写/大写十六进制字符串（无 `0x` 前缀）。 |
| `fmt_bool(v: bool) -> String` | `@pure` `@no_alloc` | 返回 `"true"` 或 `"false"`，零堆分配。 |
| `fmt_debug_str(s: String) -> String` | — | 生成带双引号与转义符（`\t`、`\n`、`\r`、`\"`、`\\`、`\xHH`）的调试表示。 |
| `fmt_f64(value: f64) -> String` | — | 使用运行时往返（round-trip）十进制转换器精确格式化 `f64`。 |

---

## 实战代码范例

### 范例 1：复用 `Buf` 构造多行报告并在结束时一次性转移为 `String`

```kova
package demo.fmt_buf

import std.fmt.{Buf, fmt_i64}

pub fn format_metrics(names: []String, counts: []i64) -> String {
    let mut out = Buf.with_capacity(128)
    let mut i: i64 = 0
    while i < names.len() && i < counts.len() {
        out.push_str(names[i])
        out.push_str(": ")
        out.push_str(fmt_i64(counts[i]))
        out.push_str("\n")
        i += 1
    }
    // into_string 消费 Buf 并释放其内部暂存缓冲，无需额外 destroy()
    return (move out).into_string()
}
```

### 范例 2：用 `BoundedWriter` 限制日志/响应摘要体积

```kova
package demo.fmt_bounded

import std.fmt.{BoundedWriter, FmtErr, fmt_debug_str}

pub fn render_bounded_preview(items: []String, max_bytes: i64) -> Result[String, FmtErr] {
    let mut w = BoundedWriter.new(max_bytes)
    defer w.close()

    for item in items {
        let line = fmt_debug_str(item) + "\n"
        w.write_str(line)?
    }
    return Ok(w.finish())
}
```

---

## 工程注意事项与常见陷阱

1. **区分 `finish()` 与 `into_string()`**：`Buf.finish()`（及别名 `as_str()`）会拷贝一份快照且保留 `Buf` 所有权，之后仍须 `defer buf.destroy()`；而 `Buf.into_string(move self)` 会直接消费 `Buf` 并释放暂存内存，二者不可混用以免漏释放或移动后使用。
2. **`BoundedWriter` 的清理动词是 `close(self)`**：由于历史兼容性原因，`BoundedWriter` 使用 `close(self)` 而非 `destroy(move self)`，请配合 `defer w.close()` 使用。
3. **`fmt_hex_lower` / `fmt_hex_upper` 对负数的行为**：负数 `i64` 会先按位转为 `u64`（完整 64 位补码位模式）再格式化，而非输出带负号的十六进制。
