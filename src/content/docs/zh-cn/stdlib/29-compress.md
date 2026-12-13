---
title: "std.compress：有界压缩解压、流式编解码与 Tar/Zip 归档"
description: "Kova v0.5.0 实验性标准库 std.compress 参考手册：DecompressLimits 防放大配额、LZ4/Zstd/Deflate/Gzip/Zlib/Brotli 编解码器、Tar/Zip 安全路径归档以及有界流子包。"
sidebar:
  order: 30
---

`std.compress` 为 Kova v0.5.0 提供纯 Kova 实现的压缩、解压与归档栈，涵盖 **LZ4**、**Zstd**、**Deflate**、**Gzip**、**Zlib**、**Brotli** 以及 **Tar** / **Zip** 归档读写器。所有解压与解包入口都强制显式传入解压配额（`DecompressLimits`、`ZstdLimits` 或 `BoundedLimits`），从源头防御压缩炸弹与路径穿越攻击。

> **稳定性提示（`W0113`）**：`std.compress` 在 v0.5.0 中属于**实验性标准库（`STD_EXPERIMENTAL`）**。导入时会触发 `W0113`，可通过 `@allow(experimental, reason: "...")` 显式确认。

## 模块定位与导入方式

```kova
@allow(experimental, reason: "use std.compress for bounded compression and archives")
import std.compress.{
    DecompressLimits,
    CompressErr,
    Compressor,
    Decompressor,
    compress_stream,
    decompress_stream,
    zstd_compress_bytes,
    zstd_decompress_bytes,
    lz4_compress_bytes,
    lz4_decompress_bytes,
    gzip_compress_bytes,
    gzip_decompress_bytes,
    TarWriter,
    TarReader,
    ZipWriter,
    ZipReader,
    ZipMethod,
}
// 精细流式控制子包按需导入：
// import std.compress.zstd_stream.{ZstdEncoder, ZstdDecoder, ZstdLimits, ZstdOptions, ZstdErr}
// import std.compress.bounded_stream.{GzipWriter, GzipReader, DeflateWriter, DeflateReader, BoundedLimits}
```

> 使用 `kova query std.compress --json` 查询各算法与子包完整签名。

---

## 核心类型、Trait 与错误枚举

| 类型 / Trait / 枚举 | 定位 | 关键字段 / 变体 | 所有权与释放语义 |
| --- | --- | --- | --- |
| `DecompressLimits` | 解压安全配额（防压缩炸弹） | `max_output_bytes`, `max_expansion_ratio`, `max_window_bytes`, `max_entries` | `@pure @no_alloc` 值类型；提供 `.default()` / `.bounded(n)` / `.strict(...)` |
| `Compressor` / `Decompressor` | 统一增量流编解码 Trait | `compress_step(...)`, `decompress_step(...)`, `reset(mut self)` | 由 `Zstd*`/`Lz4*`/`Deflate*`/`Gzip*`/`Zlib*`/`Brotli*` 实现；`Compressor` 使用后须 `destroy(move self)` |
| `StreamStep` / `StreamStatus` | 流式步进状态 | `status: NeedInput \| NeedOutput \| Done`, `consumed`, `produced` | 用于驱动零拷贝/分块流循环 |
| `TarWriter` / `TarReader` | Tar 归档读写器 | `TarArchiveEntry { path, data: Bytes, mode, mtime, kind }` | `TarWriter` 与 `TarArchiveEntry` 须调用 `destroy(move self)`（或 `finish(move self)` 移交结果） |
| `ZipWriter` / `ZipReader` | Zip 归档读写器（`Stored`/`Deflate`/`Zstd`） | `ZipArchiveEntry { path, data: Bytes, method, crc32 }` | `ZipWriter`、`ZipReader` 与 `ZipArchiveEntry` 均须调用 `destroy(move self)` |
| `GzipWriter` / `GzipReader` / `DeflateWriter` / `DeflateReader` | `bounded_stream` `@unique` 状态机 | 严格窗口/块/成员上限控制 | 标记为 `@unique`；务必通过 `close(move self)` 释放 |
| `ZstdEncoder` / `ZstdDecoder` | `zstd_stream` 增量编解码器 | 支持 `ZstdTrailingPolicy.Reject \| Concatenated` | 退出前调用 `close(mut self)` |
| `CompressErr` | 通用压缩与归档错误 | `Malformed`, `Unsupported`, `ChecksumMismatch`, `QuotaExceeded`, `UnsafePath`, `InvalidText` | 遇目录穿越、绝对路径或超配额立即拒绝 |

---

## 常用函数与方法速查表

### 1. 配额构造与一次性字节级编解码

| 签名 | 注解 | 说明 |
| --- | --- | --- |
| `DecompressLimits.default() -> DecompressLimits` | `@no_alloc @pure` | 返回默认安全解压预算 |
| `DecompressLimits.bounded(max_output_bytes: i64) -> DecompressLimits` | `@no_alloc @pure` | 按最大输出字节数构造配额 |
| `DecompressLimits.with_entries(self, max_entries: i64) -> DecompressLimits` | `@no_alloc @pure` | 限制归档最大条目数（防条目炸弹） |
| `zstd_compress_bytes(input: []u8) -> Result[Bytes, CompressErr]` | — | 压缩为 Zstd 帧（另有 `lz4_*`、`gzip_*`、`zlib_*`、`deflate_*`、`brotli_*`） |
| `zstd_decompress_bytes(input: []u8, limits: DecompressLimits) -> Result[Bytes, CompressErr]` | — | 受 `limits` 约束解压 Zstd 帧（另有各算法对应 `*_decompress_bytes`） |
| `lz4_block_compress_slice(...)` / `lz4_block_decompress_slice(...)` | `@no_alloc` | 直接读写调用方切片的零堆分配 LZ4 块编解码 |
| `deflate_stored_compress_slice(src: []u8, dst: []mut u8) -> Result[i64, CompressErr]` | `@no_alloc` | 无分配 Stored Deflate 切片编码（另有 `deflate_stored_decompress_slice`） |

### 2. 流适配器与 Tar / Zip 归档

| 签名 | 说明 |
| --- | --- |
| `compress_stream[R: Reader, W: Writer, C: Compressor](mut reader: R, mut writer: W, mut codec: C, chunk_size: i64) -> Result[i64, CompressErr]` | 通用 `Reader -> Writer` 压缩流适配器 |
| `decompress_stream[R: Reader, W: Writer, D: Decompressor](mut reader: R, mut writer: W, mut codec: D, limits: DecompressLimits, chunk_size: i64) -> Result[i64, CompressErr]` | 受配额保护的 `Reader -> Writer` 解压流适配器 |
| `TarWriter.new() -> Result[TarWriter, CompressErr]` | 创建 Tar 归档写入器（配合 `add_file`、`add_dir`、`finish(move self)`） |
| `TarReader.open(archive: []u8) -> Result[TarReader, CompressErr]` | 打开 Tar 字节切片并逐项 `next_entry(limits)` 校验路径解压 |
| `ZipWriter.new() -> Result[ZipWriter, CompressErr]` | 创建 Zip 写入器；`add_file(path, data, ZipMethod.Deflate)` 后 `finish(move self)` |
| `ZipReader.open(archive: []u8, limits: DecompressLimits) -> Result[ZipReader, CompressErr]` | 打开 Zip 归档并校验中央目录配额 |
| `validate_safe_archive_path(path: String) -> Result[String, CompressErr]` | 校验归档成员路径不含 `..` 穿越、前导 `/` 或空段 |

---

## 实战代码范例

### 范例 1：受配额保护的 Zstd 压缩与解压往返

```kova
@allow(experimental, reason: "std.compress zstd roundtrip")
import std.compress.{DecompressLimits, CompressErr, zstd_compress_bytes, zstd_decompress_bytes}

fn zstd_roundtrip(raw: []u8) -> Result[i64, CompressErr] {
    let mut compressed = zstd_compress_bytes(raw)?
    defer compressed.destroy()

    let limits = DecompressLimits.bounded(1048576) // 上限 1 MiB
    let mut restored = zstd_decompress_bytes(compressed.as_slice(), limits)?
    defer restored.destroy()

    return Ok(restored.len())
}
```

### 范例 2：构建 Zip 归档并安全解包读取

```kova
@allow(experimental, reason: "std.compress zip archive")
import std.compress.{ZipWriter, ZipReader, ZipMethod, DecompressLimits, CompressErr}

fn zip_pack_and_read(payload: []u8) -> Result[i64, CompressErr] {
    let mut zw = ZipWriter.new()?
    zw.add_file("docs/hello.txt", payload, ZipMethod.Deflate) catch err {
        zw.destroy()
        return Err(err)
    }
    let mut archive = zw.finish()?
    defer archive.destroy()

    let limits = DecompressLimits.bounded(1048576).with_entries(64)
    let mut zr = ZipReader.open(archive.as_slice(), limits)?
    defer zr.destroy()

    let mut total: i64 = 0
    while true {
        let maybe_entry = zr.next_entry(limits)?
        let Some(mut entry) = maybe_entry else { break }
        total += entry.data.len()
        entry.destroy()
    }
    return Ok(total)
}
```

---

## 工程注意事项与常见陷阱

1. **严禁对不可信输入使用宽松无上限配额**：处理外部上传或网络接收的压缩数据时，必须同时约束 `max_output_bytes`、`max_expansion_ratio` 与 `max_entries`（如 `.strict(...)` 或 `.bounded(...).with_entries(...)`），否则恶意 10 KiB 载荷可能解压出数 GiB 数据触发 `QuotaExceeded` 之外的系统压力。
2. **注意 `move self` 在错误路径的消费语义**：`TarWriter.finish(move self)` 与 `ZipWriter.finish(move self)` 会消耗写入器自身；若在调用 `finish` 之前 `add_file` 失败，必须在 `catch` 分支显式调用 `zw.destroy()` 再返回错误，避免编译器报错或资源泄漏。
3. **归档条目路径安全检查**：`TarWriter`/`ZipWriter`/`TarReader`/`ZipReader` 内部已调用 `validate_safe_archive_path` 拒绝 `../` 与绝对路径并返回 `CompressErr.UnsafePath`；落盘到文件系统前仍应避免将未经消毒的外部路径直接拼接到目标根目录之外。
4. **`Compressor` vs `Decompressor` 的析构差异**：`ZstdCompressor` 等压缩器内部持有输出缓冲区，需要 `defer comp.destroy()`；而 `ZstdDecompressor` 等解压器仅持有状态字段，按值结束即可。
