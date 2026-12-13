---
title: "std.url：URL 解析、相对路径合并、查询参数与百分号编码"
description: "Kova v0.5.0 标准库 std.url 参考手册：Url 结构化解析、RFC 相对路径合并 join、QueryParams 多值字典以及 percent_encode/query_escape。"
sidebar:
  order: 27
---

`std.url` 属于 Kova v0.5.0 **Tier 1 冻结核心标准库**，提供严格校验控制字符与合法方案/端口的 URL 解析器、相对引用合并、查询参数容器 `QueryParams`，以及路径与表单语义区分的百分号编解码函数。

## 模块定位与导入方式

```kova
import std.url.{Url, QueryParams, UrlErr}
import std.url.{percent_encode, percent_decode, query_escape, query_unescape}
```

> 使用 `kova query std.url --json` 可查看完整解析规则与错误分类。

---

## 核心类型与错误枚举

| 类型 / 枚举 | 定位 | 关键字段 / 变体 | 所有权与释放语义 |
| --- | --- | --- | --- |
| `Url` | 解析后的结构化 URL | `pub scheme: String`, `pub username: String`, `pub password: Option[String]`, `pub host: String`, `pub port: Option[i64]`, `pub path: String`, `pub raw_query: String`, `pub fragment: Option[String]` | 纯值组合结构，无需显式释放 |
| `QueryParams` | 有序多值查询参数容器 | 内部 `entries: Vec[QParam]` | 持有动态 `Vec`，不再使用时须调用 `destroy(move self)` |
| `UrlErr` | URL 解析与编码错误 | `EmptyInput`, `InvalidScheme`, `InvalidHost`, `InvalidPort`, `InvalidPercentEncoding`, `ControlCharacter`, `InvalidRelativeUrl` | 按值返回于 `Result[T, UrlErr]` |

---

## 常用函数与方法速查表

### URL 解析、格式化与相对合并

| 签名 | 说明 |
| --- | --- |
| `Url.new(raw: String) -> Result[Url, UrlErr]` | 解析绝对 URL 字符串（等价 `Url.parse`） |
| `Url.effective_port(self) -> Option[i64]` | 返回显式端口；若未指定则按 `http`/`https`/`ws`/`wss` 等默认端口推导 |
| `Url.authority(self) -> String` | 构造规范 `userinfo@host:port` 权威段 |
| `Url.request_target(self) -> String` | 返回用于 HTTP 请求行的 `path?raw_query` 目标串 |
| `Url.to_string(self) -> String` | 重新序列化为完整 URL 字符串 |
| `Url.join(self, reference: String) -> Result[Url, UrlErr]` | 按标准相对引用解析规则将 `reference` 合并到当前基 URL |
| `Url.query_params(self) -> Result[QueryParams, UrlErr]` | 将 `raw_query` 解析为可查询/修改的 `QueryParams` |

### 查询参数容器 `QueryParams`

| 签名 | 说明 |
| --- | --- |
| `QueryParams.new() -> QueryParams` | 创建空查询参数容器 |
| `QueryParams.parse(raw: String) -> Result[QueryParams, UrlErr]` | 解析 `k1=v1&k2=v2` 格式查询串（允许可选前导 `?`） |
| `QueryParams.get(self, key: String) -> Option[String]` | 获取指定键的第一个值 |
| `QueryParams.get_all(self, key: String) -> Vec[String]` | 获取指定键的所有值（适用于多选参数，如 `?tag=a&tag=b`） |
| `QueryParams.has(self, key: String) -> bool` | 检查键是否存在 |
| `QueryParams.len(self) -> i64` | 返回参数条目总数 |
| `QueryParams.set(mut self, key: String, value: String) -> void` | 替换或新增键值对（覆盖同名旧条目） |
| `QueryParams.append(mut self, key: String, value: String) -> void` | 追加键值对，保留已有同名条目 |
| `QueryParams.remove(mut self, key: String) -> void` | 删除所有匹配 `key` 的条目 |
| `QueryParams.encode(self) -> String` | 编码为 `application/x-www-form-urlencoded` 查询字符串 |
| `QueryParams.destroy(move self) -> void` | 释放底层参数列表内存 |

### 百分号编码与表单转义

| 签名 | 说明 |
| --- | --- |
| `percent_encode(text: String) -> String` | RFC 3986 路径/组件百分号编码（空格编码为 `%20`） |
| `percent_decode(text: String) -> Result[String, UrlErr]` | 解码 `%XX` 序列（不将 `+` 视为空格） |
| `query_escape(text: String) -> String` | 查询参数/表单转义（空格编码为 `+`） |
| `query_unescape(text: String) -> Result[String, UrlErr]` | 解码查询参数/表单文本（将 `+` 还原为空格） |

---

## 实战代码范例

### 范例 1：解析基准 URL、合并相对路径并更新查询参数

```kova
import std.url.{Url, QueryParams, UrlErr}

fn build_api_target(base_raw: String, endpoint: String, page: i64) -> Result[String, UrlErr] {
    let base = Url.parse(base_raw)?
    let target = base.join(endpoint)?

    let mut params = target.query_params()?
    defer params.destroy()

    params.set("page", f"{page}")
    params.append("tag", "v0.5.0")

    let qs = params.encode()
    return Ok(f"{target.path}?{qs}")
}
```

---

## 工程注意事项与常见陷阱

1. **区分 `percent_encode` 与 `query_escape`**：URL 路径段中的空格必须编码为 `%20`（使用 `percent_encode` / `percent_decode`），而查询参数和表单数据遵循 `application/x-www-form-urlencoded` 语义（空格转 `+`，使用 `query_escape` / `query_unescape`）。混用会导致 `+` 被误解释或保留字面加号。
2. **记得释放 `QueryParams`**：无论通过 `QueryParams.new()`、`QueryParams.parse()` 还是 `url.query_params()` 获得的实例都持有堆内存 `Vec`，请始终配合 `defer params.destroy()`。
3. **控制字符拒绝机制**：输入中若包含 ASCII 控制字符或非法 `%` 十六进制序列，会直接返回 `UrlErr.ControlCharacter` 或 `UrlErr.InvalidPercentEncoding`，防止 HTTP 头注入与请求走私。
4. **`get_all` 返回拥有权 `Vec[String]`**：使用 `QueryParams.get_all` 返回的结果集在不再使用时也应及时 `destroy()`。
