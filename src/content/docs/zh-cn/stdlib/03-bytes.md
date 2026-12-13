---
title: "std.bytes · 字节缓冲、位流与线协议帧"
description: "std.bytes 参考：@unique 可变字节缓冲 Bytes、std.bytes.bitpack 编译期位宽校验与 BitpackReader、std.bytes.bytesize 单位解析格式化、std.bytes.wire 零拷贝线帧校验与 SharedBuffer 桥接。"
sidebar:
  order: 4
---

`std.bytes` 围绕网络、存储与二进制协议处理提供四个内聚模块：
- **`std.bytes`**：仿射（`@unique`）可变字节缓冲区 `Bytes` 及与 `std.mem.SharedBuffer[u8]` 的零拷贝/受控桥接。
- **`std.bytes.bitpack`**：编译期位宽验证与无分配位流解码器 `BitpackReader`。
- **`std.bytes.bytesize`**：强类型字节大小 `ByteSize`（支持 KiB/MiB/GiB/TiB 与 KB/MB/GB/TB 解析及格式化）。
- **`std.bytes.wire`**：带魔数（Magic）、Schema 哈希、对齐与 UTF-8 校验的列式线协议帧视图 `WireSliceView`。

> **导入方式**：
> ```kova
> import std.bytes.{Bytes, BytesErr, shared_buffer_from_bytes}
> import std.bytes.bitpack.{BitpackReader, BitpackOrder, BitpackErr, bitpack_byte_width}
> import std.bytes.bytesize.{ByteSize, ByteSizeErr}
> import std.bytes.wire.{WireSliceView, SchemaSpec, FieldSpec, FieldKind, WireErr, verify_slice}
> ```
> 速查命令：`kova query std.bytes --json`

---

## 核心类型、枚举与常量

| 名称 | 所在包 | 种类 | 关键字段 / 变体与所有权 |
| --- | --- | --- | --- |
| `Bytes` | `std.bytes` | `@unique struct` | 仿射可变字节缓冲区，支持全局堆或显式 `M: BufferManager`；需调用 `destroy(move self)` 释放。 |
| `BytesErr` | `std.bytes` | `enum` | `InvalidCapacity`、`OutOfBounds`、`InvalidText`、`OutOfMemory`、`CapacityExceeded`。 |
| `BitpackReader` | `std.bytes.bitpack` | `struct` | `pub input: []u8`、`pub order: BitpackOrder`、`pub bit_offset: i64 = 0`。纯借用游标，无需堆分配。 |
| `BitpackOrder` | `std.bytes.bitpack` | `enum` | `BigEndian`、`LittleEndian`。 |
| `BitpackErr` | `std.bytes.bitpack` | `enum` | `InvalidWidth`、`OutOfBounds`、`Unaligned`。 |
| `ByteSize` | `std.bytes.bytesize` | `struct` | 包装 `u64` 字节数，纯值类型，全方法 `@pure @no_alloc`。 |
| `ByteSizeErr` | `std.bytes.bytesize` | `enum` | `InvalidFormat`、`Overflow`、`Inexact`、`BufferTooSmall`。 |
| `WireSliceView` / `WireField` | `std.bytes.wire` | `@unique struct` | 经完整性校验的线协议帧与字段拥有者，均须 `destroy(move self)`。 |
| `SchemaSpec` / `FieldSpec` / `FieldKind` | `std.bytes.wire` | `struct` / `enum` | 线协议模式描述：`FieldKind` 含 `Bytes`、`Utf8`、`EnumU8(u16)`；常量 `HEADER_LEN = 8`。 |
| `WireErr` | `std.bytes.wire` | `enum` | `TruncatedHeader`、`BadMagic`、`SchemaMismatch`、`InvalidSchema`、`Misaligned`、`OutOfBounds`、`InvalidLength`、`InvalidUtf8`、`InvalidEnumTag`、`OutOfMemory`。 |

---

## 常用函数与方法速查

### `Bytes` 与桥接（`std.bytes`）

| 签名 | 效应注解 | 说明与契约 |
| --- | --- | --- |
| `Bytes.new() -> Bytes` | `@no_alloc` `@no_suspend` | 创建空缓冲区，0 次分配。 |
| `Bytes.new_in[M: BufferManager](mgr: M) -> Bytes` | — | 绑定显式内存管理器，后续扩容沿用该管理器。 |
| `Bytes.with_capacity(capacity: i64) -> Bytes` / `try_with_capacity(capacity: i64) -> Result[Bytes, BytesErr]` | — | 预分配缓冲区（另有 `with_capacity_in[M: BufferManager](capacity, mgr)`）。 |
| `Bytes.from_str(text: String) -> Result[Bytes, BytesErr]` | — | 复制 UTF-8 字符串内容生成 `Bytes`。 |
| `b.len(self) -> i64` / `capacity(self) -> i64` / `is_empty(self) -> bool` / `is_arena_backed(self) -> bool` | `@no_alloc` `@no_suspend` | 查询长度、容量及是否由自定义管理器支持。 |
| `b.as_slice(self) -> []u8` / `as_mut_slice(mut self) -> []mut u8` | `@no_alloc` `@no_suspend` | 借用已初始化前缀；可变操作（如扩容）前必须结束借用。 |
| `b.try_reserve(mut self, additional: usize) -> Result[void, BytesErr]` / `try_reserve_total(mut self, capacity: usize) -> Result[void, BytesErr]` | — | 分别按增量与绝对总量预留空间（快速中止版为 `reserve` / `reserve_total`）。 |
| `b.set_len(mut self, length: i64) -> void` / `clear(mut self) -> void` | — | 扩展时自动零填充新字节，截断时保留前缀。 |
| `b.push_byte(mut self, byte: u8) -> Result[void, BytesErr]` | — | 追加单字节。 |
| `b.append_bytes(mut self, source: []u8) -> Result[void, BytesErr]` / `append_str(mut self, text: String) -> Result[void, BytesErr]` / `append(mut self, source: []u8) -> Result[void, BytesErr]` | — | 追加切片或文本；`append` 允许传入指向自身已初始化区域的切片并在重分配时安全重定位。 |
| `b.at(self, index: i64) -> Option[u8]` / `set(mut self, index: i64, byte: u8) -> Result[void, BytesErr]` / `pop(mut self) -> Option[u8]` / `swap_remove(mut self, index: i64) -> Option[u8]` | — | 单字节安全访问、修改与弹出。 |
| `b.slice_copy(self, start: i64, end: i64) -> Result[Bytes, BytesErr]` / `evacuate(self) -> Result[Bytes, BytesErr]` | — | 拷贝出独立堆上 `Bytes`（常用于将 Arena 缓冲逃逸到长期作用域）。 |
| `b.eq(self, other: []u8) -> bool` / `starts_with(self, prefix: []u8) -> bool` / `ends_with(self, suffix: []u8) -> bool` / `index_of_byte(self, byte: u8, start: i64) -> Option[i64]` | — | 字节内容比对与检索。 |
| `b.to_str(self) -> Result[String, BytesErr]` | — | 校验有效 UTF-8 并生成字符串快照；非法 UTF-8 返回 `BytesErr.InvalidText`。 |
| `b.destroy(move self) -> void` | — | 释放缓冲区。 |
| `shared_buffer_from_bytes(alloc_id: u64, pool_id: u32, src: Bytes) -> Result[SharedBuffer[u8], BlockErr]` | — | 将 `Bytes` 内容复制封装为 `std.mem.SharedBuffer[u8]`。 |

### 位流解包（`std.bytes.bitpack`）

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `comptime bitpack_byte_width[Widths](widths: Widths) -> Result[i64, String]` | `comptime` | 编译期校验定长字段位宽数组（如 `[3]u8`）是否凑满整字节并返回字节数。 |
| `reader.read_unsigned(mut self, width: i64) -> Result[u64, BitpackErr]` | `@no_alloc` `@no_suspend` | 读取 `width` 位无符号整数；失败时不推进 `bit_offset`。 |
| `reader.read_signed(mut self, width: i64) -> Result[i64, BitpackErr]` | `@no_alloc` `@no_suspend` | 按二进制补码符号扩展读取有符号整数。 |
| `reader.read_bool(mut self) -> Result[bool, BitpackErr]` | `@no_alloc` `@no_suspend` | 读取 1 位布尔标志。 |
| `reader.remaining(self) -> Result[[]u8, BitpackErr]` | `@pure` `@no_alloc` `@no_suspend` | 当处于字节边界时返回剩余输入切片，否则返回 `BitpackErr.Unaligned`。 |

### `ByteSize`（`std.bytes.bytesize`）与线帧校验（`std.bytes.wire`）

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `ByteSize.new(value: u64) -> ByteSize` / `b(value: u64) -> ByteSize` | `@pure` `@no_alloc` | 构造原始字节数；另有 `kib`/`mib`/`gib`/`tib` 及 `kb`/`mb`/`gb`/`tb` 返回 `Option[ByteSize]`（防溢出）。 |
| `bs.checked_add` / `checked_sub` / `checked_mul` / `checked_div` | `@pure` `@no_alloc` | 返回 `Option[ByteSize]` 的溢出安全算术（另有 `saturating_*`）。 |
| `ByteSize.parse(text: String) -> Result[ByteSize, ByteSizeErr]` | `@pure` `@no_alloc` | 解析人类可读容量字符串（如 `"16MiB"`、`"512KB"`）。 |
| `bs.format_binary(self, out: []mut u8) -> Result[i64, ByteSizeErr]` / `format_decimal(self, out: []mut u8) -> Result[i64, ByteSizeErr]` | `@pure` `@no_alloc` | 写入调用方切片，返回写入字节数；切片过小返回 `BufferTooSmall`。 |
| `verify_slice(input: []u8, schema: SchemaSpec) -> Result[WireSliceView, WireErr]` | — | 校验整段帧头、魔数、Schema 哈希、偏移表、UTF-8 与枚举标签。 |
| `verify_range(input: []u8, start: i64, length: i64, schema: SchemaSpec) -> Result[WireSliceView, WireErr]` | — | 校验嵌入大缓冲区 4 字节对齐子区间内的帧，失败返回 `Misaligned` 或 `OutOfBounds`。 |
| `view.field_bytes(self, index: i64) -> Result[WireField, WireErr]` | — | 按字段索引取出经校验的字段载荷（用毕需 `field.destroy()`）。 |

---

## 实战代码范例

### 范例 1：可失败预分配 `Bytes` 并生成 UTF-8 快照

```kova
package demo.bytes_codec

import std.bytes.{Bytes, BytesErr}

pub fn build_greeting(name: String) -> Result[String, BytesErr] {
    let mut buf = Bytes.try_with_capacity(64)?
    defer buf.destroy()

    buf.append_str("Hello, ")?
    buf.append_str(name)?
    buf.push_byte(33)? // '!'

    return buf.to_str()
}
```

### 范例 2：编译期校验位域总宽度的 `@no_alloc` 位流解包

```kova
package demo.bytes_bitpack

import std.bytes.bitpack.{BitpackErr, BitpackOrder, BitpackReader, bitpack_byte_width}

const HEADER_BYTES: i64 = comptime match bitpack_byte_width[[3]u8]([4, 4, 8]) {
    Ok(n) => n,
    Err(_) => 0,
}

@no_alloc
@no_suspend
pub fn parse_packet_header(raw: []u8) -> Result[(u64, u64, u64), BitpackErr] {
    let mut reader = BitpackReader { input: raw, order: BitpackOrder.BigEndian }
    let version = reader.read_unsigned(4)?
    let flags = reader.read_unsigned(4)?
    let payload_len = reader.read_unsigned(8)?
    return Ok((version, flags, payload_len))
}
```

---

## 工程注意事项与常见陷阱

1. **Arena 托管的 `Bytes` 跨作用域传递**：`Bytes.new_in(arena)` 在销毁时若由 Arena 分配，不得把视图或未撤离的 `Bytes` 逃逸出 Arena 生命周期；如需长期保留，请调用 `buf.evacuate()?` 或 `buf.slice_copy(...)` 拷贝到全局堆。
2. **原生 FFI 写入后必须 `set_len`**：通过 `runtime_handle()` 或 `as_mut_ptr()` 由外部 C 函数直接填充缓冲区后，必须调用 `set_len(written)` 提交有效长度，否则 `len()` 与 `as_slice()` 看不到写入内容。
3. **线协议帧起始对齐**：`verify_range` 强制要求帧起始偏移 `start % 4 == 0`，且所有字段解码前需先通过 `verify_slice` / `verify_range` 一次性验证整帧结构。
