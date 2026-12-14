---
title: "第 16 章：编译期求值与 @derive"
description: "学习如何在编译期用 comptime 提前算出查表和数组长度，用 @derive 自动生成常见方法，以及用 @cfg 和 @json 做条件编译与序列化映射。"
sidebar:
  label: "16　编译期求值与派生"
  order: 16
---

写系统代码时，我们经常希望两类工作能交给编译器帮我们做：

1. **提前把固定查表算好**：不要等到程序启动后再用循环初始化一个固定数组；
2. **自动生成机械样板代码**：比如给结构体加上相等比较（`Eq`）、打印调试（`Debug`）或 JSON 编解码（`Json`）。

在 C/C++ 里这通常靠文本替换宏，在 Rust 里靠编写过程宏（需要额外编译动态库并操作 Token 流）。Kova 选择了更简单、更易读的方案：**用普通的 Kova 语法写 `comptime` 函数，用 `@derive` 自动派生常用能力。**

## 16.1 用 `comptime` 在编译期做计算

只要给一个纯函数加上 `comptime`，你就可以在定义 `const` 常量或定长数组长度时直接调用它：

```kova
package example.comptime_demo

comptime fn table_size(buckets: i64) -> i64 {
    return buckets * 2
}

comptime fn build_lut() -> [8]u8 {
    return [1, 2, 4, 8, 16, 32, 64, 128]
}

const BUCKET_SLOTS: i64 = table_size(4)
const BIT_MASKS: [8]u8 = build_lut()

pub struct HeaderFrame {
    pub slots: [BUCKET_SLOTS]u8,
    pub flags: u8,
}

@pure
@no_alloc
@no_suspend
pub fn mask_for(bit: i64) -> u8 {
    return BIT_MASKS[bit & 7]
}
```

这里没有单独的宏语法要背——`comptime fn` 写的还是普通 Kova 代码。只不过编译器会在编译阶段沙箱执行它，禁止在里面做 I/O 或堆分配，算出来的结果直接嵌进最终程序里，运行时零开销。

## 16.2 用 `@derive` 自动生成常见实现

对于 `Eq`、`Hash`、`Clone`、`Debug`、`Display`、`Json` 这类规则完全确定的能力，直接用 `@derive(...)` 交给编译器生成：

```kova
@derive(Eq, Hash, Debug)
pub struct CacheKey {
    pub tenant: i64,
    pub path: String,
}
```

配合 `@json` 注解，还可以直接控制字段在 JSON 里的键名和跳过规则：

```kova
@derive(Json)
pub struct UserProfile {
    @json(rename: "user_id")
    pub id: i64,
    @json(skip_serializing)
    internal_flag: bool = false,
}
```

如果手写了一个和 `@derive` 同名的方法，编译器会报错提示冲突，避免出现“不知道到底用了哪个实现”的歧义。

Kova v0.5.0 支持两大类 `@derive` 配方：

### 1. 通用行为配方

| 配方 | 生成内容 | 说明 |
| --- | --- | --- |
| `Eq` | `eq` 方法与结构相等支持 | 按字段顺序逐一比较 |
| `Hash` | `hash` 方法 | 供 `HashMap[K, V]` / `HashSet[T]` 作为键使用 |
| `Clone` | `clone` 方法 | 显式值克隆 |
| `Debug` | `debug_str` 方法 | 支持在 `f"{val:?}"` 插值中使用（未实现时报 `E0833`） |
| `Display` | `to_string` 方法 | 面向人类可读的格式化输出 |
| `Json` | JSON 编解码方法 | 与 `@json` 注解联动，支持结构体与枚举 |

```kova
@derive(Eq, Hash, Debug, Json)
pub struct UserId {
    pub tenant: String,
    pub seq: i64,
}
```

### 2. 底层二进制布局见证配方

面向网络协议解包、零拷贝反序列化与硬件寄存器映射，Kova 提供了编译期布局见证派生，替代了已退役的 `@any_bit_pattern`（误用旧注解会报 `E0946` 并给出迁移提示）：

- **`BitwiseCopy`**：见证该类型可按位安全复制。
- **`AnyBitPattern`**：见证任意字节序列解释为该类型都是合法值（**必须配合 `@repr(.c)` 使用**，否则报 `E0946`）。
- **`NoPadding`**：静态验证结构体各字段之间及尾部不存在未初始化填充字节（padding）。

```kova
@repr(.c)
@derive(BitwiseCopy, AnyBitPattern, NoPadding)
pub struct WirePacketHeader {
    pub magic: u32,
    pub version: u16,
    pub flags: u16,
    pub payload_len: u64,
}
```

如果日后有人不小心在 `version: u16` 前面插入一个 `u8` 字段引入了隐式填充空洞，`NoPadding` 会在编译期立刻阻断构建，彻底杜绝未初始化栈字节泄露到网络或磁盘的经典安全漏洞。

---

## 16.3 `@annotation`：用户自定义类型化切面模式

很多框架（Web 路由、ORM、校验器、配置绑定、审计标记）需要在函数、结构体或字段上附加结构化元数据。在 Kova 中，你**不需要**等待语言团队新增内置注解，也**不需要**写过程宏——只需用 `@annotation` 声明一个**纯值结构体**作为自定义注解的 Schema！

### 定义与使用自定义注解

```kova
package api.meta

// 1. 声明一个类型化的注解模式（必须是纯值 struct，不能是 @unique）
@annotation(targets: [.fn])
pub struct Route {
    pub method: String,
    pub path: String,
    pub timeout_ms: i64 = 5000,
    pub tag: Option[String] = None,
}

@annotation(targets: [.field], repeatable: true)
pub struct Column {
    pub name: String,
    pub nullable: bool = false,
}

comptime fn api_v1(sub: String) -> String {
    return "/api/v1" + sub
}

// 2. 在目标声明上应用：所有参数都在编译期由 ComptimeVM 进行类型检查与求值
@Route(method: "GET", path: api_v1("/orders"), tag: "billing")
pub fn list_orders() -> i64 {
    return 200
}
```

### 类型化 Schema 的关键规则

1. **必须为纯值结构体（`E0804`）**：`@annotation` 只能修饰 `struct`，且该结构体不得标记 `@unique`，其字段也必须是纯值类型（不能包含 `@unique`、视图、trait 对象或闭包）。
2. **显式目标约束（`E0801`）**：通过 `targets: [...]` 指定允许附着的声明类型（如 `.fn`、`.struct`、`.enum`、`.field` 等），误挂到其他声明上会报 `E0801`。
3. **默认禁止重复（`E0802`）**：除非 Schema 显式设置 `repeatable: true`，否则同一目标上重复出现相同自定义注解会报 `E0802`。
4. **`Option[T]` 语法糖**：Schema 字段类型为 `Option[T]` 时，调用方既可以写 `tag: None`，也可以直接写裸值 `tag: "billing"`（编译器自动包装为 `Some("billing")`），大幅减少模板噪音。
5. **必填与默认值校验（`E0803`）**：支持按位置或按 `key: value` 命名传参；遗漏没有默认值的必填字段、传入未知字段名或类型不匹配的编译期表达式，都会在编译期以 `E0803` 精确报错。
6. **包可见性与限定名**：跨包使用自定义注解时，该 Schema 结构体必须是 `pub`，支持通过导入或限定路径（如 `@api.meta.Route(...)`）引用。

---

## 16.4 `@cfg`：声明式条件编译

`@cfg` 用于根据目标平台或架构选择性包含声明，支持标注在 `package`、`fn`、`struct`、`enum`、`trait`、`impl`、`field`、`variant`、`type`、`const`、`let` 等声明上，且支持多个 `@cfg` 叠加（逻辑与关系）。

当前支持的 4 个命名目标谓词：

| 谓词 | 值类型 | 示例 |
| --- | --- | --- |
| `target_os` | 字符串 | `"linux"`、`"macos"`、`"windows"` |
| `target_arch` | 字符串 | `"x86_64"`、`"aarch64"`、`"wasm32"`、`"wasm64"` |
| `target_family` | 字符串 | `"native"` 或 `"wasm"` |
| `pointer_width` | 整数 | `32` 或 `64` |

```kova
@cfg(target_os: "macos", target_arch: "aarch64")
pub fn platform_label() -> String {
    return "macOS Apple Silicon"
}

@cfg(target_family: "wasm", pointer_width: 32)
pub fn platform_label() -> String {
    return "WebAssembly 32-bit"
}
```

当 `@cfg` 谓词不匹配时，编译器会直接跳过非激活声明的体与类型检查，不会因缺失其他平台的系统调用或类型而报错。搭配 `kova check --all-targets`，你可以在本地一次检查多目标矩阵的静态正确性。

---

## 16.5 `@json`：声明式线协议配置

搭配 `@derive(Json)` 使用时，`@json(...)` 允许在不手写样板解析器的前提下精细控制结构体、枚举、字段与变体的 JSON 线格式：

| 选项 | 可用目标 | 作用 |
| --- | --- | --- |
| `rename: "wire_name"` | 字段、变体 | 覆盖序列化与反序列化使用的 JSON 键名或变体标签 |
| `aliases: ["old", "legacy"]` | 字段、变体 | 反序列化时额外接受的历史别名列表，便于向后兼容演进 |
| `omit_none` | 字段 | 当 `Option[T]` 为 `None` 时在序列化输出中省略该键 |
| `skip_serializing` | 字段 | 序列化时跳过该字段 |
| `skip_deserializing` | 字段 | 反序列化时忽略该字段（需配合默认值或 `Option`） |
| `flatten` | 字段 | 将嵌套结构体的字段展平到外层 JSON 对象中 |
| `transparent` | 结构体 | 新类型包装（newtype）直接透传内部单一字段的 JSON 表示 |
| `decoder: "MethodName"` | 结构体、字段 | 指定自定义反序列化静态方法（接收完整 JSON 值 `String`） |

```kova
@derive(Json, Debug)
pub struct AuditEvent {
    @json(rename: "event_id", aliases: ["id"])
    pub id: i64,

    @json(omit_none)
    pub actor: Option[String] = None,

    @json(skip_serializing)
    pub internal_seq: i64 = 0,
}

@derive(Json)
@json(transparent)
pub struct RequestId {
    pub raw: String,
}
```

:::note[枚举的 JSON 线格式]
由 `@derive(Json)` 生成的枚举编解码采用紧凑的**带标签数组（tagged array）**布局：变体标签位于 JSON 数组索引 `0` 处（例如 `["Ready", 42]`）。你可以通过 `kova inspect wire-shape <file.kova> --json` 随时检查精确的线格式契约。
:::

---

## 本章小结

- Kova 用「受控 `comptime` + 确定性 `@derive` + 类型化 `@annotation` Schema + `@cfg`/`@json`」取代黑盒过程宏，兼顾低样板、高安全与极速增量编译。
- `@repr(.c)` 与 `@derive(BitwiseCopy, AnyBitPattern, NoPadding)` 让底层二进制协议校验完全前移到编译期。
- `@annotation` 让用户能在不扩张语言核心的前提下定义经过编译期类型校验的领域元数据。下一章我们将探讨系统编程的另一块基石：`unsafe` 与 C 语言双向互操作。
