---
title: "文本、格式与校验"
description: "详解 std.fmt、std.text、std.regex、std.unicode、std.encoding、std.json、std.csv、压缩归档、Schema 校验以及 x.toml/x.yaml。"
sidebar:
  order: 23
  label: "文本、格式与校验"
---

本章涵盖文本处理、序列化格式、压缩归档、数据校验与语义化版本相关的标准库及 `x.*` 扩展包。所有解析器均强调**有界输入（Bounded Limits）**，防止恶意畸形输入导致内存耗尽或栈溢出。

## 文本、Unicode 与正则

- **`std.fmt`（`stable`）**：
  - 写入抽象：`FormatWriter` trait、`Buf`、`StringWriter`、`BoundedWriter`（带上限的安全缓冲写入器，超限返回 `FmtErr`）。
  - 格式化函数：`format_to`、`fmt_bool`、`fmt_debug_str`、`fmt_f64`、`fmt_hex_lower`。
- **`std.text`（`stable`）**：
  - 提供高性能字节扫描器 `ByteScanner` 与编译型词法分析器 `CompiledLexer`（配合 `LexRule`、`LexSpan`、`MatchPolicy` 与 `LexErr`）。
- **`std.regex`（`stable`）**：
  - 基于有限自动机（NFA）的线性时间正则引擎，杜绝灾难性回溯（ReDoS）。核心类型为 `Regex` / `RxRegex`、`Match` 与 `RegexErr`。
- **`std.unicode`**：
  - 包含 `std.unicode.properties` 与 `std.unicode.text` 子包，提供版本化的 Unicode 码点属性表（`UNICODE_VERSION`、`DATASET_SHA256`、`PropertyKind`、`CodePointRange`）。

## 编码与结构化数据格式

### `std.encoding`（`stable`）

提供基础字节流读取与多进制编解码：
- 核心类型：`ByteReader`、`ByteString`、`EncodingErr`。
- 子包 `std.encoding.bases`：支持 `Base` 枚举下的无分配原地编解码（`encoded_len`、`decoded_len`、`encode_into`、`decode_into`）。

### `std.json`（`stable`）

`std.json` 提供游标式解析、构建器与特征驱动编解码：
- **`JsonBuilder`**：增量构建 JSON 字符串，需配合 `defer builder.drop()` 释放。
  - 方法：`JsonBuilder.new()`、`begin_object(mut self)`、`begin_array(mut self)`、`field_str(mut self, key: String, val: String)`、`finish(mut self) -> String`。
- **`JsonCursor` 与 `JsonVal`**：流式/低分配解析 JSON 文本，错误通过 `JsonErr` 返回。
- **`JsonCodec` trait**：与 `@json` 注解及 `@derive` 配合实现结构化类型与 JSON 的双向映射。

```kova
import std.json.{JsonBuilder}

fn build_payload() -> String {
    let mut jb = JsonBuilder.new()
    defer jb.drop()
    jb.begin_object()
    jb.field_str("status", "ok")
    jb.field_str("lang", "kova")
    return jb.finish()
}
```

### `std.csv`

提供流式回调（`CsvFieldVisitor`）与零拷贝字段视图（`CsvFieldView`），支持可配置的 `CsvReadOptions`、`CsvWriteOptions` 及带行列定位的 `CsvError` / `CsvErrKind`。

### `x.toml` 与 `x.yaml`（扩展包）

配置格式解析放在 `x.*` 扩展命名空间中，均内置深度与大小限制以防御 DoS：
- **`x.toml`（`x`）**：提供 `Toml.parse(text: String) -> Result[TomlDoc, TomlError]`、`Toml.parse_with_limits(text: String, limits: TomlLimits)`、`Toml.parse_layer(text: String) -> Result[ConfigLayer, TomlError]` 与 `Toml.format(doc: TomlDoc) -> String`。
- **`x.yaml`（`x`）**：提供安全的 YAML 解析与向 `ConfigLayer` 的转换，用于驱动应用配置文件加载。

## 压缩、归档与位包提取

- **`std.compress`（`experimental`）**：
  - 支持 Brotli（`BrotliCompressor`、`BrotliDecompressor`）、Deflate（`DeflateReader`、`DeflateWriter`）、Gzip（`std.compress.gzip`）与 Zstd 流（`std.compress.zstd_stream`）。
  - 通过 `std.compress.bounded_stream` 与 `BoundedLimits` 强制限制最大窗口与解压输出大小（防 Zip/Decompression Bomb）。
- **`std.archive`**：
  - 子包 `std.archive.tar` 提供 POSIX/USTAR 归档读写：`TarEntry`、`TarType`、`TarErr`。
- **`std.extract`**：
  - 提供按位解包原语 `BitpackReader`、`BitpackOrder` 与 `BitpackErr`，适用于音视频帧头、压缩码流与硬件寄存器解析。

## 校验、Schema、版本与线缆形状

| 模块 | 核心能力 | 关键类型/函数 |
| :--- | :--- | :--- |
| **`std.schema`** | JSON Schema 2020-12 方言校验（`std.schema.json2020`） | `SchemaRegistry`、`Validator`、`Engine`、`supported_dialect` |
| **`std.validate`** | 结构体字段级契约校验（`experimental`） | `Validate` trait、`ValidateHook`、`Validator`、`FieldError`、`Violation` |
| **`std.semver`** | 语义化版本解析与范围匹配（`std.semver.kernel`） | `Version`、`Range`、`parse_version`、`parse_range`、`SemVerError` |
| **`std.meta`** | 编译期/线缆元信息反射（`experimental`） | `WireShape` |
