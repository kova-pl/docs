---
title: "std.json：流式游标、构建器、路径查询、零拷贝投影与格式化"
description: "Kova v0.5.0 标准库 std.json 参考手册：JsonEncode/JsonDecode 编解码 Trait、流式 JsonCursor、零分配 JsonSliceCursor/JsonProject 投影、JsonBuilder、JsonPatch 与格式化校验。"
sidebar:
  order: 28
---

`std.json` 属于 Kova v0.5.0 **Tier 1 冻结核心标准库**，提供纯 Kova 实现的 JSON 工具族：面向领域对象的 `JsonEncode` / `JsonDecode` Trait、单遍流式 `JsonCursor`、零堆分配且 `@no_suspend` 的切片投影框架 `JsonSliceCursor` / `JsonProject`、流式输出 `JsonBuilder`、按路径局部读取与补丁，以及校验/压缩/缩进格式化工具。

## 模块定位与导入方式

```kova
import std.json.{
    JsonEncode,
    JsonDecode,
    JsonCodec,
    JsonCursor,
    JsonBuilder,
    JsonDecodeErr,
    decode,
    encode,
    json_get_string,
    json_get_i64,
    json_pretty,
    json_minify,
    json_valid,
}
import std.json.{JsonSliceCursor, JsonProject, JsonProjectOwned, JsonProjectErr, project_slice_with}
```

> 使用 `kova query std.json --json` 可检查全部编码、投影与路径接口细节。

---

## 核心类型、Trait 与错误枚举

| 类型 / Trait / 枚举 | 定位 | 关键字段 / 变体 / 约束 | 生命周期与执行约束 |
| --- | --- | --- | --- |
| `JsonEncode` / `JsonDecode` / `JsonCodec` | 类型编解码 Trait | `to_json(self) -> String`, `from_json(text: String) -> Result[Self, JsonDecodeErr]` | `JsonCodec: JsonEncode + JsonDecode` |
| `JsonCursor` | 流式拉取式解析游标 | 内部持有 `source: String` 视图与游标状态 | 所有方法均标有 `@no_suspend`；解析回调不得挂起协程 |
| `JsonSliceCursor` | 零堆分配字节切片游标 | `pub input: []u8`, `pub state: JsonSliceState` | **全方法 `@no_alloc @no_suspend`**；读取未转义字段零拷贝；转义字符串需传入持久 `scratch: []mut u8` |
| `JsonProject` / `JsonProjectOwned` | 零分配结构体投影 Trait | `with_projected_slice`, `with_projected_slice_scratch`, `project_slice` | `@no_alloc @no_suspend`；回调 `f(Self) -> R` 不得分配或挂起 |
| `JsonBuilder` | 增量 JSON 序列化构建器 | 内部缓冲句柄 | 通过 `JsonBuilder.new()` 创建，结束时调用 `finish(mut self) -> String` 或 `close(mut self)` |
| `JsonNode` / `JsonPatch` | 路径读取节点与 `@experimental` 补丁 | `raw()`, `as_i64()`, `as_bool()`, `as_string()`; `apply(doc)` | `JsonPatch` 当前为实验接口 |
| `JsonDecodeErr` | 标准解码错误（`@repr(.u8)`） | `UnexpectedEof`, `InvalidSyntax`, `InvalidEscape`, `InvalidNumber`, `TypeMismatch`, `MissingField`, `TrailingGarbage`, `MaxDepthExceeded` | 涵盖嵌套深度保护 |
| `JsonProjectErr` | 零分配投影错误 | 含 `JsonDecodeErr` 全部变体及 `EscapedStringRequiresScratch`, `ValidationFailed`, `DuplicateField` | 严格禁止未知或重复字段时触发 |

---

## 常用函数与方法速查表

### 编解码入口与格式化工具

| 签名 | 注解 | 说明 |
| --- | --- | --- |
| `encode[T: JsonEncode](value: T) -> String` | — | 序列化实现 `JsonEncode` 的值（等价 `json_encode` / `to_string`） |
| `to_string_pretty[T: JsonEncode](value: T, indent_spaces: i64) -> Result[String, JsonDecodeErr]` | — | 序列化并按指定缩进空格美化 |
| `decode[T](text: String, read: @no_suspend fn(JsonCursor) -> Result[T, JsonDecodeErr]) -> Result[T, JsonDecodeErr]` | `@effects_of(read)` | 创建 `JsonCursor` 执行回调并自动校验 `expect_eof()`（别名 `from_string`） |
| `json_valid(text: String) -> bool` | — | 校验输入是否为合法完整 JSON |
| `json_minify(text: String) -> Result[String, JsonDecodeErr]` | — | 移除非必要空白字符压缩 JSON |
| `json_pretty(text: String, indent_spaces: i64) -> Result[String, JsonDecodeErr]` | — | 格式化缩进输出 JSON |
| `json_get_raw(text: String, path: String) -> Result[Option[String], JsonDecodeErr]` | — | 按点分/下标路径提取原始 JSON 片段（另有 `json_get_string`、`json_get_i64`、`json_get_bool`） |
| `json_get_path(doc: String, path: String) -> Result[JsonNode, JsonPathError]` | — | 返回带错误偏移与路径定位的 `JsonNode` |

### `JsonCursor` 与 `JsonSliceCursor` 常用方法

| 签名 | 注解 | 说明 |
| --- | --- | --- |
| `JsonCursor.new(input: String) -> JsonCursor` | `@no_suspend` | 构造字符串流式游标 |
| `JsonCursor.expect_object_start(self)` / `expect_array_start(self)` | `@no_suspend` | 断言并消耗 `{` 或 `[` |
| `JsonCursor.next_object_key(self) -> Result[Option[String], JsonDecodeErr]` | `@no_suspend` | 迭代对象键；遇到 `}` 返回 `Ok(None)` |
| `JsonCursor.next_array_elem(self) -> Result[bool, JsonDecodeErr]` | `@no_suspend` | 检查是否还有数组元素；遇到 `]` 返回 `Ok(false)` |
| `JsonCursor.read_string(self)` / `read_i64(self)` / `read_f64(self)` / `read_bool(self)` / `read_null(self)` / `skip_value(self)` | `@no_suspend` | 读取标量或跳过未知字段 |
| `JsonSliceCursor.next_object_key_slice(mut self) -> Result[Option[[]u8], JsonProjectErr]` | `@no_alloc @no_suspend` | 零拷贝借用对象键切片 |
| `JsonSliceCursor.read_slice_unescaped(mut self) -> Result[[]u8, JsonProjectErr]` | `@no_alloc @no_suspend` | 读取无转义字符的字符串切片；含转义时改用 `read_slice_into_scratch` |
| `JsonSliceCursor.read_u8/u16/u32/u64/i8/i16/i32/i64/f64(mut self)` | `@no_alloc @no_suspend` | 无分配数值解析与范围检查 |

### `JsonBuilder` 构建方法

| 签名 | 说明 |
| --- | --- |
| `JsonBuilder.new() -> JsonBuilder` | 创建 JSON 构建器（复用可调用 `reset(mut self)`） |
| `begin_object(mut self)` / `end_object(mut self)` | 写入对象边界 `{` ... `}` |
| `begin_field_object(mut self, key: String)` / `begin_field_array(mut self, key: String)` | 在对象中开启嵌套对象或数组字段 |
| `field_str` / `field_i64` / `field_f64` / `field_bool` / `field_null` / `field_raw` | 在当前对象内写入具名字段 |
| `elem_str` / `elem_i64` / `elem_f64` / `elem_bool` / `elem_null` / `elem_raw` | 在当前数组内追加元素 |
| `finish(mut self) -> String` / `close(mut self) -> void` | 结束并返回完整 JSON 字符串，或直接丢弃关闭缓冲 |

---

## 实战代码范例

### 范例 1：使用 `JsonBuilder` 与 `decode` + `JsonCursor` 完成对象往返

```kova
import std.json.{JsonBuilder, JsonCursor, JsonDecodeErr, decode}

struct User {
    id: i64,
    name: String,
    active: bool,
}

fn encode_user(u: User) -> String {
    let mut b = JsonBuilder.new()
    defer b.close()
    b.begin_object()
    b.field_i64("id", u.id)
    b.field_str("name", u.name)
    b.field_bool("active", u.active)
    b.end_object()
    return b.finish()
}

@no_suspend
fn read_user(c: JsonCursor) -> Result[User, JsonDecodeErr] {
    c.expect_object_start()?
    let mut id: i64 = 0
    let mut name = ""
    let mut active = false
    let mut seen_id = false

    while true {
        let maybe_key = c.next_object_key()?
        let Some(key) = maybe_key else { break }
        if key == "id" {
            id = c.read_i64()?
            seen_id = true
        } else if key == "name" {
            name = c.read_string()?
        } else if key == "active" {
            active = c.read_bool()?
        } else {
            c.skip_value()?
        }
    }
    if !seen_id {
        return Err(JsonDecodeErr.MissingField)
    }
    return Ok(User { id: id, name: name, active: active })
}

fn parse_user(text: String) -> Result[User, JsonDecodeErr] {
    return decode[User](text, read_user)
}
```

### 范例 2：零堆分配 `JsonSliceCursor` 解析热点载荷

```kova
import std.json.{JsonSliceCursor, JsonProjectErr, slice_eq_str}

@no_alloc
@no_suspend
fn extract_event_id(payload: []u8) -> Result[u64, JsonProjectErr] {
    let mut cur = JsonSliceCursor { input: payload }
    cur.expect_object_start()?
    while true {
        let maybe_k = cur.next_object_key_slice()?
        let Some(k) = maybe_k else { break }
        if slice_eq_str(k, "event_id") {
            let id = cur.read_u64()?
            return Ok(id)
        } else {
            cur.skip_value()?
        }
    }
    return Err(JsonProjectErr.MissingField)
}
```

---

## 工程注意事项与常见陷阱

1. **游标生命周期与 `@no_suspend` 约束**：`JsonCursor` 和 `JsonSliceCursor` 持有对输入字符串或 `[]u8` 切片的短生命周期视图，且不允许在解析过程中挂起协程（`@no_suspend`）；切勿把 `JsonCursor` 跨任务发送或存储在持久化结构体中。
2. **`JsonSliceCursor` 遇到转义字符串时**：`read_slice_unescaped()` 为保证绝对零拷贝与零分配，遇到包含 `\` 转义的字符串会返回 `JsonProjectErr.EscapedStringRequiresScratch`。若输入可能含转义符，请为整次解析全程提供同一个足够大的 `scratch: []mut u8` 并调用 `read_slice_into_scratch(scratch)`。
3. **出错后立即丢弃游标**：`JsonSliceCursor` 在任一方法返回 `Err` 后即处于未定义中间状态，禁止继续复用该游标读取后续字段。
4. **尾部垃圾校验**：手动创建 `JsonCursor.new(text)` 时别忘了在解析结束后显式调用 `cursor.expect_eof()`；直接使用 `decode(text, reader)` 则会自动代为校验。
