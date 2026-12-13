---
title: "第 16 章：comptime、@derive 与类型化切面注解"
description: "理解 Kova 为什么拒绝过程宏黑盒，掌握受控编译期求值与反射、确定性 @derive 配方、@annotation 用户自定义类型化模式、@cfg 条件编译与 @json 线协议配置。"
sidebar:
  label: "16　编译期求值与派生"
  order: 16
---

系统编程绕不开代码生成与元编程：序列化、深拷贝、结构相等、二进制布局校验、路由表、跨平台分支——如果全靠手写，样板代码会淹没核心逻辑。但传统语言的元编程方案往往走入两个极端：

- **C/C++ 预处理器宏**：纯文本替换，无作用域、无类型检查，错误信息面目全非。
- **Rust 过程宏（Proc-Macro）**：把任意用户编写的动态库加载进编译器进程执行任意代码与 Token 流重写——它带来漫长的二次编译开销、IDE/LSP 补全失效、难以审计的构建期副作用（甚至供应链安全隐患），也让 AI Agent 难以静态推理「这段宏到底展开成了什么」。

Kova v0.5.0 明确**拒绝黑盒过程宏与任意 Token 流重写**，代之以四块彼此正交、100% 确定性且可缓存的编译期积木：

1. **受控 `comptime` 求值与编译期反射**：在沙箱化的 `ComptimeVM` 内求值纯 Kova 表达式与常量，禁止 I/O 与堆分配逃逸。
2. **声明式 `@derive` 配方**：由编译器直接生成常见 trait 与底层内存布局见证。
3. **用户自定义 `@annotation` 类型化模式**：用纯值结构体定义强类型注解 schema，让元数据本身接受完整的类型检查。
4. **`@cfg` 与 `@json`**：声明式条件编译与零魔法 JSON 线协议映射。

---

## 16.1 受控 `comptime` 编译期求值

Kova 的 `comptime` 用于在编译期计算常量、查表数组、固定数组长度以及注解参数。它的执行器（`ComptimeVM`）严格受控：

- **纯 Kova 语法**：不需要另学一套宏语言（如 `macro_rules!`），用普通的 `comptime fn` 书写编译期逻辑。
- **确定性沙箱**：禁止在 `comptime` 中使用 `new` 分配托管内存（报 `E0812`）、禁止调用非 `comptime` 私有函数（报 `E0811`）、禁止循环依赖（报 `E0810`）、禁止非穷尽 `match`（报 `E0846`）。
- **与类型布局无缝联动**：固定数组 `[N]T` 的长度、查找表以及常量结构体都可直接引用 `comptime fn` 的求值结果。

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

### 编译期反射与 `std.meta`

当需要针对类型的字段或枚举变体展开零成本代码时，Kova 提供受控的编译期反射循环（`comptime for`）与 `std.meta`（目前处于 `@experimental` 层级）的线协议描述：

- 字段反射要求显式传入编译期类型参数（缺失时报 `E0915`），遍历严格遵循声明顺序，只暴露公开字段与显式线协议注解。
- 在开发工具链中，你可以用 `kova inspect wire-shape <package|file.kova|project> --json` 直接导出任何类型的编译期 `WireShape` JSON 契约，用于审计 API 兼容性或驱动跨语言 SDK 生成，而无需运行目标程序。

---

## 16.2 `@derive`：零样板的确定性配方

`@derive(...)` 只能应用于 `struct` 和 `enum`，且支持重复标注（多行 `@derive` 会自动合并）。如果生成的派生方法与用户手写方法重名，编译器报 `E0825`；若派生依赖递归闭环，报 `E0826`。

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
