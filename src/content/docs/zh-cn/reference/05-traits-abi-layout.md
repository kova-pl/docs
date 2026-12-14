---
title: "核心标准 Trait 与内存布局/ABI 规范"
description: "Kova v0.5.0 Trait 系统与派发规则（禁止默认方法体 E0723）、核心标准 Trait 全表、@derive 配方、@repr 内存布局与对齐约束，以及 C99 ABI 类型映射与互操作交付规范。"
sidebar:
  label: "05　Trait 与 ABI 布局规范"
  order: 5
---

本规范定义 Kova v0.5.0 的 Trait 语义与派发模型、标准库核心 Trait 契约、`@derive` 派生规则、`@repr` 内存布局与对齐约束，以及 C99 ABI 类型映射表与构建交付接口。

---

## 1. Trait 模型与派发规范

### 1.1 语言级 Trait 铁律

| 规则 | 规范要求 | 违规诊断码 |
| --- | --- | --- |
| **禁止默认方法体** | `trait` 块内仅允许声明方法签名与关联类型 `type Item`，**永久禁止包含任何方法体**；共性逻辑必须提取为独立辅助函数并在 `impl` 中显式调用 | `E0723` |
| **孤儿规则（Coherence）** | `impl Trait for Type` 要求 `Trait` 或 `Type` 至少一方定义在当前包内 | `E0720` |
| **禁止重叠实现** | 不得对同一类型与 Trait 存在多个冲突/重叠的 `impl` | `E0721` |
| **关联类型完备** | `impl` 必须绑定 Trait 声明的全部关联类型，且不得声明未知关联类型 | `E0722` / `E0724` |
| **效应约束传递** | `impl` 中方法实现不得违背 Trait 签名声明的 `@pure` / `@no_alloc` / `@no_suspend` 约束 | `E0238` |

### 1.2 静态派发 vs `dyn Trait` 动态派发

| 维度 | 泛型静态派发 `[T: Trait]` | 动态派发 `dyn Trait` |
| --- | --- | --- |
| **底层表示** | 编译期单态化为具体类型机器码 | 双字胖指针：**数据指针 + 虚表（vtable）指针** |
| **装箱开销** | 零开销；可完全内联与常量折叠 | 栈上值与 `new T` 托管引用直接隐式转胖指针，**无需额外装箱分配** |
| **异构集合** | 不支持（需同质类型或封闭 `enum`） | 支持异构对象集合与跨包接口隔离 |
| **约束限制** | 实例化过多会增加代码体积 | 需满足对象安全、关联类型绑定与可变性约束（`E0880`–`E0886`） |

---

## 2. 标准库核心 Trait 权威清单

| 领域 | Trait | 所在包 | 必需成员 / 核心方法签名 | 用途与约束 |
| --- | --- | --- | --- | --- |
| **I/O 流** | `Reader` | `std.io` | `fn read(mut self, dst: []mut u8) -> Result[usize, IoErr]` | 借用式字节流读取；非空 `dst` 返回 `0` 表示 EOF |
| **I/O 流** | `Writer` | `std.io` | `fn write(mut self, src: []u8) -> Result[usize, IoErr]`<br/>`fn flush(mut self) -> Result[void, IoErr]` | 借用式字节流写入与刷新 |
| **格式化** | `FormatWriter` | `std.fmt` | `fn write_str(mut self, s: String) -> Result[void, FmtErr]` | `Buf` 与 `BoundedWriter` 实现的统一文本写入接口 |
| **迭代** | `Iterator` | `std.iter.generic` | `type Item`<br/>`fn next(mut self) -> Option[Self.Item]` | 零分配适配器与消费者统一协议（回调须为 `@no_suspend`） |
| **错误** | `ErrorDisplay` | `std.err` | `fn error_code(self) -> String`<br/>`fn error_message(self) -> String` | 统一错误码与诊断消息展示 |
| **错误治理** | `ErrorManager` | `std.err` | `@no_suspend fn decide(self, info: TrapInfo, holding_shared_lock: bool) -> TrapDecision` | 自定义 Trap 隔离决策接口（强制 `@no_suspend`） |
| **底层分配** | `Allocator` | `std.alloc` (`@experimental`) | `fn alloc(mut self, layout: Layout) -> Result[i64, AllocErr]`<br/>`fn free(mut self, ptr: i64, layout: Layout) -> void` | 原始字节偏移/地址分配器接口 |
| **内存管理** | `MemManager` / `MemPolicy` / `IslandManager` | `std.mem` | 作用域分配器后端、准入策略（`admit`/`record`）与隔离岛预算提供方 | 供 `ArenaMgr`/`PolicyMgr`/`MutIsland` 等实现 |
| **容器桥接** | `BufferManager` | `std.collections` | 内存管理器桥接接口（供 `Vec.new_in(mgr)` 等使用） | 将 `ArenaMgr` 等注入标准容器 |
| **版本发布** | `VersionSlotValue` | `std.mem` | 多读者单写者版本槽载荷约束 | 内置支持 `i64`、`SharedBuffer[T]`、`FrozenIsland[T]` |
| **布局见证** | `BitwiseCopy` / `AnyBitPattern` / `NoPadding` | `std.mem` | 标记 Trait（由 `@derive(...)` 验证并生成） | 编译期二进制布局安全见证（配合 `bitwise_copy_proof[T]()` 等） |
| **集合键** | `HashKey` | `std.collections` | `fn hash(self) -> i64`<br/>`fn equal(self, other: Self) -> bool` | 哈希映射与集合键协议（内置覆盖整数、`bool`、`String`） |
| **集合键** | `BTreeKey` | `std.collections.btree` | `fn compare(self, other: Self) -> i64` | 有序 B 树全序键协议 |
| **稳定键** | `StableHashKey` / `StableOrdKey` | `std.collections` / `btree` | 约束哈希与比较仅依赖 `KeyDependencies.ImmutableValue` | 配合 `StableKey[T]` 使用 |
| **缓存撤离** | `Evacuable` | `std.collections.lru` | 允许将 Arena 内值安全撤离入堆上 `LruCache` | 用于 `put_evacuated` |
| **JSON** | `JsonEncode` / `JsonDecode` / `JsonCodec` | `std.json` | `to_json(self) -> String`、`from_json(text: String) -> Result[Self, JsonDecodeErr]` | `JsonCodec` 组合前两者；可由 `@derive(Json)` 生成 |
| **JSON 投影** | `JsonProject` / `JsonProjectOwned` | `std.json` | `with_projected_slice`、`with_projected_slice_scratch`、`project_slice` | `@no_alloc @no_suspend` 零分配切片投影 |
| **文件系统** | `Fs` | `std.fs.capability` | 抽象文件打开/元数据/目录能力 | 解耦 `OsFs`（native）与 `MemFs`/`EmbedFs`（Wasm/测试） |
| **命令行** | `FromCliValue` | `std.cli` (`@experimental`) | `fn from_cli_value(raw: String) -> Result[Self, String]` | 强类型参数解析 |
| **并发任务** | `TaskManager` / `LocalValue` | `std.task` | `spawn_entry`/`join_all`/`active_count` 与 `encode_local`/`decode_local` | 调度器抽象与任务局部存储编解码 |
| **任务隔离** | `ModeCrossing` | `std.task` / `std.err` | 跨隔离任务边界返回值的安全约束 | 用于 `isolate[T: ModeCrossing]` |
| **压缩流** | `Compressor` / `Decompressor` | `std.compress` (`@experimental`) | `compress_step(...)`、`decompress_step(...)`、`reset(mut self)` | 增量压缩/解压流统一接口 |

---

## 3. `@derive` 编译期派生与布局见证

### 3.1 支持配方与编译期约束

| 配方 | 生成内容 / 语义 | 冲突与诊断码 |
| --- | --- | --- |
| `Eq` / `Hash` / `Clone` / `Debug` / `Display` | 分别生成 `eq`、`hash`、`clone`、`debug_str`、`to_string` | 与手写同名方法冲突报 `E0825`；递归闭环报 `E0826`；字段不支持报 `E0715` / `E0827` |
| `Json` | 生成序列化/反序列化方法；枚举采用带标签数组 `[Tag, ...]` | 与 `@json` 联动；线协议冲突报 `E0828` |
| `BitwiseCopy` | 见证类型可按位安全复制 | 含非按位安全字段时编译失败 |
| `AnyBitPattern` | 见证任意字节序列解释为该类型均合法 | **强制要求同时标注 `@repr(.c)`**，否则报 `E0946` |
| `NoPadding` | 静态证明字段间及结构体尾部不存在未初始化填充空洞 | 存在填充字节直接阻断编译 |

### 3.2 `std.meta` 编译期布局校验原语（`@experimental`）

- `meta.size_of[T]() -> i64`、`meta.align_of[T]() -> i64`：按目标三元组（含交叉编译目标）求精确字节尺寸与对齐。
- `meta.is_repr_c[T]() -> bool`、`meta.is_bitwise_copy_sound[T]() -> bool`、`meta.is_any_bit_pattern_sound[T]() -> bool`、`meta.has_no_padding[T]() -> bool`。
- `meta.fields(comptime T)`：在 `comptime for` 中暴露字段 `index`、`name`、`is_pub`、`offset_bytes`、`size_bytes`、`align_bytes`、`has_default`、`default_value`（省略 `comptime` 关键字报 `E0915`）。

---

## 4. `@repr` 内存布局与对齐规则

默认情况下，编译器可自由重排普通 `struct` 字段以减少填充字节并优化缓存局部性。需要与 C ABI、二进制协议帧或硬件寄存器对齐时，必须使用 `@repr`。

| 写法 | 适用目标 | 精确布局语义与硬性约束 |
| --- | --- | --- |
| `@repr(.c)` | `struct`、`enum` | 锁定目标平台标准 C 字段声明顺序、对齐与填充规则 |
| `@repr(.packed)` | `struct` | 消除字段间与尾部填充（自然对齐降为 1 字节） |
| `@repr(.transparent)` | `struct` | **必须恰好包含一个非零大小字段**（其余字段若有须为零大小，否则报 `E0815`）；ABI 与该单一字段完全等价 |
| `@repr(.u8)` / `.u16` / `.u32` / `.u64` / `.i32` | 无载荷 `enum` | 显式固定判别式底层整数宽度；变体值溢出宽度报 `E0815` |
| `@repr(align: N)` / `@repr(.c, align: N)` | `struct`、`enum`、`field` | 显式提高最小对齐字节数；**`N` 必须为 `1..4096` 之间的 2 的幂**（非 2 的幂报 `E0815`，超范围报 `E0816`） |

### 4.1 显式字节序定宽类型（`std.mem`）

`Le16`、`Le32`、`Le64`、`Be16`、`Be32`、`Be64` 均为 `@repr(.c)` 且已派生 `BitwiseCopy, AnyBitPattern, NoPadding` 的纯值结构体，提供 `.new(v)`、`.get()`、`.from_bytes(...)`、`.to_bytes()`，用于跨平台零拷贝二进制协议解析。

### 4.2 `@unique`、自动 `drop` 与布局约束

- **`@unique` 自动析构**：标注 `@unique` 的单所有权仅移动类型定义 `drop`，编译器在绑定离开作用域（含正常返回与 `?` 早退）时按 LIFO 顺序自动调用。
- **布局与 FFI 边界**：`@unique` 类型不可按位浅拷贝，因此不可派生 `BitwiseCopy` / `AnyBitPattern`；跨 C ABI 时不可直接作为普通 `@repr(.c)` 值类型导出（`E0225` / `E0817`），应传递不透明指针（`*mut T`）或通过句柄封装。

---

## 5. C99 ABI 类型映射与 FFI 边界规则

### 5.1 Kova ↔ C99 类型映射表

编译器校验 `extern "C"`（`E0225`/`E0226`）、`@export`（`E0817`）以及 `kova bindgen` / `kova emit-header` 时执行统一映射：

| Kova 类型 | C99 类型 | 约束与边界说明 |
| --- | --- | --- |
| `i8` / `i16` / `i32` / `i64` | `int8_t` / `int16_t` / `int32_t` / `int64_t` | C ABI 整型上限为 64 位（`i128`/`u128` 不可直接跨 C ABI） |
| `u8` / `u16` / `u32` / `u64` | `uint8_t` / `uint16_t` / `uint32_t` / `uint64_t` | 固定宽度无符号整型 |
| `isize` / `usize` | `intptr_t` / `size_t` | 目标平台指针宽度整数 |
| `f32` / `f64` | `float` / `double` | IEEE-754 单/双精度浮点 |
| `bool` | `bool`（`<stdbool.h>`） | 标准 C99 布尔类型 |
| `char` | `uint32_t` | 32 位 Unicode 标量值 |
| `void` | `void` | 仅可作为函数返回类型或 `*void` / `*mut void` 指向类型 |
| `*T` / `*mut T` | `const T *` / `T *` | 只读与可变原始指针 |
| `[N]T`（结构体字段内） | `T field[N]` | 仅允许作为 `@repr(.c)` 结构体的正长度内嵌数组字段（不可直接按值作 C 函数参数） |
| `String`（仅直接参数/返回） | `const char *` | 仅支持顶层函数参数/返回适配；**禁止作为 `@repr(.c)` 结构体字段** |
| `@repr(.c) struct` | `struct Name` | 所有字段必须递归满足 C ABI 布局要求 |
| 无载荷 `@repr(.u8/.u16/.u32/.u64/.i32/.c) enum` | 对应整型或枚举判别式 | 含载荷枚举（tagged union）不可直接跨越 C ABI |
| `extern "C" fn(...) -> R` | C 函数指针 | **严禁捕获外部环境变量**（捕获闭包作 C 回调报 `E0729`） |

### 5.2 `unsafe`、`extern "C"` 与 `@export` 规范

1. **`unsafe { ... }` 强制边界**：调用 `extern "C"` 函数或 C 函数指针（缺 `unsafe` 报 `E0223`/`E0224`）、解引用/读写原始指针（`*T`/`*mut T`、`ptr_load`/`ptr_store`）、跨 FFI 传递裸句柄。受 `kova check --ci-governance`（`E1905`）棘轮审计。
2. **`extern "C"` 效应叠加**：外部声明可叠加 `@no_suspend` / `@no_alloc`，使确认不会回调挂起的 C 函数可在 `@no_suspend` 路径或持锁区间调用。
3. **`@export` 约束**：仅允许非泛型自由函数（禁止 `main`、方法、泛型、`mut`/`move` 形参）；支持 `@export` 或 `@export("c_symbol_name")`，冲突报 `E0818`，不合规报 `E0817`。

### 5.3 头文件与多目标交付接口

| 命令 / 选项 | 作用与约束 |
| --- | --- |
| `kova bindgen <in.h> -o <out.kova>` | 将 C 头文件映射为强类型 Kova 绑定（`const T*`→`*T`、`T*`→`*mut T`、`T[N]`→`[N]T`、结构体自动附加 `@repr(.c)`） |
| `kova emit-header <src.kova> -o <out.h>` | 从经过 PIR 验证的导出表生成含 `<stdbool.h>`/`<stddef.h>`/`<stdint.h>` 的拓扑有序 C99 头文件（亦可 `kova build --emit-c-header <out.h>`） |
| `kova build --shared -o <lib>` | 构建原生动态库（Linux `.so` / macOS `.dylib` / Windows `.dll`） |
| `kova build --emit-obj [--export-only] -o <obj>` | 输出可重定位目标文件；配合 `kova print-link-args --emit-obj-runtime --json` 获取链接参数 |
| `kova build --target=wasm32-unknown-unknown \| wasm64-unknown-unknown --freestanding-archive[=standalone\|layered]` | 构建不依赖宿主 OS 的独立 WebAssembly 归档（要求默认 `llvm` 后端、单 chunk 模式，不可与 `--wasm-chunks=layered` 或 `--wasm-trace` 混用） |
