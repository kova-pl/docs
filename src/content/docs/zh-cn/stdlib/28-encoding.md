---
title: "std.encoding：Hex、Base64、端序、Varint/ZigZag 与零分配 RFC 4648 编解码"
description: "Kova v0.5.0 标准库 std.encoding 与 std.encoding.bases 参考手册：ByteString、端序整数编解码、Varint/ZigZag、Hex/Base64 以及零分配 Base16/Base32/Base64 引擎。"
sidebar:
  order: 29
---

`std.encoding` 属于 Kova v0.5.0 **Tier 1 冻结核心标准库**，面向二进制协议与文本表示提供两种互补接口：
- 顶层 `std.encoding`：提供 `ByteString`（内联小缓冲避免 NUL 截断陷阱）、定长端序读写、Varint / ZigZag 变长整数，以及便捷 `Hex` / `Base64` 字符串接口；
- 子包 `std.encoding.bases`：提供严格校验填充与尾比特的**零分配（`@pure @no_alloc`）RFC 4648 编解码器**（支持 Base16、Base32、Base32Hex、Base64、Base64Url 的填充与无填充变体）。

## 模块定位与导入方式

```kova
import std.encoding.{
    ByteString,
    ByteReader,
    EncodingErr,
    u32_encode_be,
    u32_decode_be,
    varint_encode_u64,
    varint_decode_u64,
    zigzag_encode,
    zigzag_decode,
    hex_encode_bytes,
    hex_decode,
    base64_encode_bytes,
    base64_decode,
}
import std.encoding.bases.{Base, EncodingErr as BaseErr, encoded_len, decoded_len, encode_into, decode_into}
```

> 使用 `kova query std.encoding --json` 或 `kova query std.encoding.bases --json` 查询详细边界条件。

---

## 核心类型与错误枚举

| 类型 / 枚举 | 所属包 | 定位 | 关键成员 / 变体 |
| --- | --- | --- | --- |
| `ByteString` | `std.encoding` | 可安全承载内嵌 `NUL`（`\0`）的二进制串抽象 | `new(bytes)`, `from_str(s)`, `from_bytes(b)`, `from_slice(s)` |
| `ByteReader` | `std.encoding` | `ByteString` 不可变游标 | `remaining()`, `byte()`, `advance()` |
| `EncodingErr` | `std.encoding` | 通用编解码错误 | `InvalidLength`, `InvalidCharacter`, `InvalidPadding`, `Overflow` |
| `Base` | `std.encoding.bases` | RFC 4648 字母表与填充策略 | `Base16Lower`, `Base16Upper`, `Base32Padded`, `Base32Unpadded`, `Base32HexPadded`, `Base32HexUnpadded`, `Base64Padded`, `Base64Unpadded`, `Base64UrlPadded`, `Base64UrlUnpadded` |
| `EncodingErr` | `std.encoding.bases` | 严格 RFC 4648 错误 | `InvalidLength`, `InvalidCharacter`, `InvalidPadding`, `InvalidTrailingBits`, `InsufficientCapacity`, `Overflow` |

---

## 常用函数与方法速查表

### 1. 端序整数、Varint 与基础编码（`std.encoding`）

| 签名 | 说明 |
| --- | --- |
| `u16_encode_be` / `u16_encode_le`（及 `u32_*`、`u64_*`）`(value) -> ByteString` | 大端 / 小端定长无符号整数编码 |
| `u16_decode_be` / `u16_decode_le`（及 `u32_*`、`u64_*`）`(input: ByteString) -> Result[u*, EncodingErr]` | 严格校验长度的端序整数解码 |
| `zigzag_encode(value: i64) -> u64` / `zigzag_decode(value: u64) -> i64` | 将有符号整数映射为小幅无符号整数（适合配合 Varint） |
| `varint_encode_u64(mut value: u64) -> ByteString` / `varint_decode_u64(input: ByteString) -> Result[u64, EncodingErr]` | LEB128 无符号变长整数编解码 |
| `varint_encode_i64(value: i64) -> ByteString` / `varint_decode_i64(input: ByteString) -> Result[i64, EncodingErr]` | 基于 ZigZag 的有符号变长整数编解码 |
| `hex_encode(s: String) -> String` / `hex_encode_bytes(input: ByteString) -> String` | 十六进制编码 |
| `hex_decode(s: String) -> Result[ByteString, EncodingErr]` | 十六进制解码为 `ByteString` |
| `base64_encode(s: String) -> String` / `base64_encode_bytes(input: ByteString) -> String` | 标准 Base64 编码 |
| `base64_decode(s: String) -> Result[ByteString, EncodingErr]` | 标准 Base64 解码 |
| `ByteString.to_bytes(self) -> Result[Bytes, BytesErr]` | 转为拥有权 `Bytes` 缓冲区 |

### 2. 零分配严格 RFC 4648 编解码（`std.encoding.bases`）

| 签名 | 注解 | 说明 |
| --- | --- | --- |
| `encoded_len(base: Base, byte_count: i64) -> Result[i64, EncodingErr]` | `@pure @no_alloc` | 计算编码所需精确输出字节数 |
| `decoded_len(base: Base, src: []u8) -> Result[i64, EncodingErr]` | `@pure @no_alloc` | 根据输入及尾随 `=` 精确计算解码最大字节数 |
| `encode_into(base: Base, src: []u8, dst: []mut u8) -> Result[i64, EncodingErr]` | `@pure @no_alloc` | 零分配编码写入调用方缓冲 `dst`，返回实际写入字节数 |
| `decode_into(base: Base, src: []u8, dst: []mut u8) -> Result[i64, EncodingErr]` | `@pure @no_alloc` | 零分配严格解码至 `dst`，校验规范尾比特与填充 |

---

## 实战代码范例

### 范例 1：零分配 Base64Url 无填充编解码（JWT / Token 场景）

```kova
import std.encoding.bases.{Base, EncodingErr, encoded_len, encode_into, decode_into}

fn base64url_roundtrip(payload: []u8) -> Result[i64, EncodingErr] {
    let need = encoded_len(Base.Base64UrlUnpadded, payload.len())?
    let mut enc_buf: [128]u8 = [builtin.truncate[u8](0); 128]
    if need > 128 {
        return Err(EncodingErr.InsufficientCapacity)
    }
    let written = encode_into(Base.Base64UrlUnpadded, payload, enc_buf[0..need])?

    let mut dec_buf: [128]u8 = [builtin.truncate[u8](0); 128]
    let dec_len = decode_into(Base.Base64UrlUnpadded, enc_buf[0..written], dec_buf[0..128])?
    return Ok(dec_len)
}
```

### 范例 2：Varint + 端序二进制帧编码

```kova
import std.encoding.{ByteString, EncodingErr, varint_encode_i64, varint_decode_i64, u32_encode_be, u32_decode_be}

fn encode_and_decode_metric(delta: i64, tag: u32) -> Result[i64, EncodingErr] {
    let raw_delta: ByteString = varint_encode_i64(delta)
    let raw_tag: ByteString = u32_encode_be(tag)
    let _tag_val = u32_decode_be(raw_tag)?
    return varint_decode_u64_checked(raw_delta)
}

fn varint_decode_u64_checked(bs: ByteString) -> Result[i64, EncodingErr] {
    return varint_decode_i64(bs)
}
```

---

## 工程注意事项与常见陷阱

1. **避免同时未起别名地导入两个 `EncodingErr`**：`std.encoding` 与 `std.encoding.bases` 各自定义了独立的 `EncodingErr` 枚举（后者额外包含 `InvalidTrailingBits` 与 `InsufficientCapacity`）。同一文件中同时使用时，请通过 `as` 起别名区分（如 `import std.encoding.bases.{EncodingErr as BaseErr}`）。
2. **`std.encoding.bases` 严格校验非规范尾比特**：对于 Base32/Base64 最后一个量子块的未用比特，若非全零，`decode_into` 会拒绝并返回 `InvalidTrailingBits`，可防止编码延展性（malleability）安全漏洞。
3. **NUL 字节敏感数据优先用 `ByteString` 或 `Bytes`**：由于引导期 `String` 底层 ABI 以 NUL 结尾，`ByteString` 专门通过内联打包和编码视图保留 `\0` 字节，需要原始字节切片时请调用 `.to_bytes()`。
4. **栈上固定数组切片语法**：注意 Kova v0.5.0 使用 `[128]u8`（而非 `[u8; 128]`）声明固定长度栈缓冲，配合 `encode_into` / `decode_into` 即可实现零堆分配流水线。
