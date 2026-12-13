---
title: "std.unicode · Unicode 16.0 属性与有界规范化"
description: "std.unicode (@experimental) 参考：std.unicode.properties Unicode 16.0.0 码位属性、脚本扩展与范围遍历，以及 std.unicode.text 有界 NFC/NFD 规范化与字素簇切分。"
sidebar:
  order: 10
---

`std.unicode` 基于内置校验的 **Unicode 16.0.0** 数据表（带 SHA-256 完整性指纹）提供严谨的多语言文本处理能力，拆分为两个子包：
- **`std.unicode.properties`**：常规类别（General Category）、脚本与脚本扩展（Script / Script Extensions）、组合类（CCC）、字素簇断点（GCB）、指示连字断点（InCB）、二元/字符串属性判定与码位区间遍历。
- **`std.unicode.text`**：防 DoS 内存爆炸的有界正规等价规范化（`nfc` / `nfd` / `nfc_bounded`，遵循 UAX #15 与 Stream-Safe 限制）、UAX #29 字素簇（Grapheme Cluster）切分与 UTF-8 标量编码。

> **稳定性级别**：`@experimental`。导入其子包会触发 `W0113` 告警，可在包头使用 `@allow(experimental, reason: "...")` 显式确认。
>
> **导入方式**：
> ```kova
> import std.unicode.properties.{
>     UNICODE_VERSION, CODE_POINT_MAX, PropertyKind, DatasetInfo, CodePointRange,
>     general_category, script, script_extensions, combining_class,
>     matches_property, matches_code_point, matches_string, ranges, dataset_integrity_ok,
> }
> import std.unicode.text.{
>     UnicodeTextError, NfcLimits, default_nfc_limits, stream_safe_nfc_limits,
>     nfc, nfd, nfc_bounded, GraphemeCluster, GraphemeIter, graphemes, grapheme_count, encode_scalar_utf8,
> }
> ```
> 速查命令：`kova query std.unicode --json`

---

## 核心类型、枚举与常量

### `std.unicode.properties`

| 名称 | 种类 | 关键字段 / 变体 / 常量 | 说明 |
| --- | --- | --- | --- |
| `UNICODE_VERSION` / `CODE_POINT_MAX` / `DATASET_SHA256` | `const` | `"16.0.0"` / `1114111` / 校验摘要 | 内置数据集版本、最大 Unicode 码位（`0x10FFFF`）与 SHA-256。 |
| `PropertyKind` | `enum` | `Enumerated`、`ScriptExtensions`、`Binary`、`String` | Unicode 属性分类。 |
| `DatasetInfo` | `struct` | `pub unicode_version: String`、`pub sha256: String`、`pub code_point_max: i64` | 运行期数据集元信息快照。 |
| `CodePointRange` | `struct` | `pub first: i64`、`pub last: i64` | 闭区间码位范围 `[first, last]`。 |
| `Property` | `struct` | `canonical_name(self) -> String`、`kind(self) -> PropertyKind` | 解析后的规范属性句柄。 |
| `ScriptExtensions` / `ScriptExtensionWalk` | `struct` | `len()`、`contains(script_name)`、`at(index)`、`iter()` | 某码位关联的 `Script_Extensions` 集合与迭代器。 |
| `RangeWalk` | `struct` | `next(mut self) -> Option[CodePointRange]` | 按属性及取值懒惰遍历匹配码位区间。 |

### `std.unicode.text`

| 名称 | 种类 | 关键字段 / 变体 | 说明 |
| --- | --- | --- | --- |
| `UnicodeTextError` | `enum` | `InvalidUtf8`、`LimitExceeded` | 非法 UTF-8 序列或超出规范化配额限制。 |
| `NfcLimits` | `struct` | `pub max_input_bytes: i64`、`pub max_output_scalars: i64`、`pub max_combining_run: i64` | UAX #15 规范化输入长度、输出标量数及最大连续组合符上界（防 Zalgo/长组合链放大攻击）。 |
| `GraphemeCluster` | `struct` | `pub start: i64`、`pub end: i64` | 用户感知字符（扩展字素簇）的字节半开区间 `[start, end)`。 |
| `GraphemePart` / `GraphemeIter` | `struct` | `pub cluster: GraphemeCluster`、`pub rest: GraphemeIter` | 不可变进位步进封装与字素簇迭代器（支持 `offset()` 与 `next(mut self)`）。 |

---

## 常用函数与方法速查

### 1. 属性查表与集合遍历（`std.unicode.properties`）

| 签名 | 说明 |
| --- | --- |
| `dataset() -> DatasetInfo` / `unicode_version() -> String` / `dataset_sha256() -> String` / `dataset_integrity_ok() -> bool` | 查询内置表版本并校验表数据完整性。 |
| `property(name: String) -> Option[Property]` / `canonical_property(name: String) -> Option[String]` / `property_kind(name: String) -> Option[PropertyKind]` | 按标准名或别名解析 Unicode 属性。 |
| `canonical_value(property_name: String, value: String) -> Option[String]` / `default_value(property_name: String) -> Option[String]` | 归一化属性枚举值别名或查询默认值。 |
| `general_category(code_point: i64) -> Option[String]` / `script(code_point: i64) -> Option[String]` / `combining_class(code_point: i64) -> Option[i64]` | 查询常规类别（如 `"Lu"`、`"Nd"`）、主脚本与组合类（CCC）。 |
| `script_extensions(code_point: i64) -> Option[ScriptExtensions]` / `has_script_extension(code_point: i64, script_name: String) -> bool` | 查询扩展脚本集合。 |
| `grapheme_cluster_break(code_point: i64) -> Option[String]` / `indic_conjunct_break(code_point: i64) -> Option[String]` | 查询 UAX #29 GCB 与 InCB 断点分类。 |
| `matches_property(code_point: i64, property_name: String) -> bool` / `matches_code_point(code_point: i64, property_name: String, value: String) -> bool` | 判定码位是否满足二元属性或指定枚举属性取值。 |
| `matches_string(text: String, property_name: String) -> bool` | 判定字符串是否命中 RGI Emoji 等多码位字符串属性。 |
| `ranges(property_name: String, value: String) -> Option[RangeWalk]` / `binary_ranges(property_name: String, value: String) -> Option[RangeWalk]` | 获取匹配属性的连续码位区间流（另有 `range_count`、`range_at`）。 |

### 2. 规范化与字素簇切分（`std.unicode.text`）

| 签名 | 说明与错误语义 |
| --- | --- |
| `default_nfc_limits() -> NfcLimits` | 默认配额：`max_input_bytes: 1048576`、`max_output_scalars: 1048576`、`max_combining_run: 256`。 |
| `stream_safe_nfc_limits(max_input_bytes: i64, max_output_scalars: i64) -> NfcLimits` | 遵循 Unicode Stream-Safe 文本协议，将 `max_combining_run` 严格钳位至 `30`。 |
| `nfc(text: String, limits: NfcLimits) -> Result[String, UnicodeTextError]` | 执行有界 NFC 规范化（含韩文音节组合与快速路径）。 |
| `nfd(text: String, limits: NfcLimits) -> Result[String, UnicodeTextError]` | 执行有界 NFD 规范分解与规范排序。 |
| `nfc_bounded(text: String, max_input_bytes: i64, max_output_scalars: i64, max_combining_run: i64) -> Result[String, UnicodeTextError]` | 显式传入三项上限的 NFC 快捷入口。 |
| `graphemes(text: String) -> Result[GraphemeIter, UnicodeTextError]` | 校验 UTF-8 并构造 UAX #29 扩展字素簇迭代器（正确处理 Emoji ZWJ 序列、国旗区域指示符、韩文音节与印度语连字）。 |
| `grapheme_count(text: String) -> Result[i64, UnicodeTextError]` | 统计用户感知字符（字素簇）总数。 |
| `encode_scalar_utf8(code: i64) -> Option[String]` | 将合法 Unicode 标量值（排除代理区 `0xD800..=0xDFFF` 与越界值）编码为 UTF-8 字符串。 |

---

## 实战代码范例

### 范例 1：有界 NFC 规范化与按字素簇安全截断

```kova
@allow(experimental, reason: "使用 std.unicode 进行文本规范化与字素簇切分")
package demo.unicode_text

import std.text.{byte_slice}
import std.unicode.text.{UnicodeTextError, graphemes, nfc, stream_safe_nfc_limits}

pub fn preview_graphemes(raw: String, max_clusters: i64) -> Result[String, UnicodeTextError] {
    let limits = stream_safe_nfc_limits(4096, 4096)
    let normalized = nfc(raw, limits)?
    let mut iter = graphemes(normalized)?

    let mut count: i64 = 0
    let mut byte_end: i64 = 0
    while count < max_clusters {
        let Some(part) = iter.next() else { break }
        byte_end = part.cluster.end
        count += 1
    }
    return Ok(byte_slice(normalized, 0, byte_end))
}
```

### 范例 2：检查码位属性与遍历脚本码位区间

```kova
@allow(experimental, reason: "查询 Unicode 16.0.0 字符属性")
package demo.unicode_props

import std.unicode.properties.{general_category, matches_property, script}

pub fn is_cjk_ideograph(code_point: i64) -> bool {
    let Some(sc) = script(code_point) else { return false }
    let Some(gc) = general_category(code_point) else { return false }
    return sc == "Han" && gc == "Lo" && matches_property(code_point, "Unified_Ideograph")
}
```

---

## 工程注意事项与常见陷阱

1. **不要按字节或标量直接截断用户界面文本**：截断 UTF-8 字节可能破坏多字节序列，截断标量可能把 Emoji ZWJ 组合（如家庭表情）或变音符号从基字符撕裂；务必用 `graphemes(text)` 按 `cluster.end` 边界切片。
2. **输入非信任文本请使用 `stream_safe_nfc_limits`**：恶意构造的极长组合变音符号序列会导致传统 NFC 算法退化或内存暴涨；`stream_safe_nfc_limits` 将连续组合符严格限制为 30 个，超限即返回 `Err(UnicodeTextError.LimitExceeded)`。
3. **码位范围校验**：所有 `std.unicode.properties` 查询均接受 `i64` 码位并在内部校验 `[0, CODE_POINT_MAX]`，非法码位不会崩溃，而是安全返回 `None` 或 `false`。
