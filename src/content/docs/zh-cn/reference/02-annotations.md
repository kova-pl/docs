---
title: "全部 18 个公开 @ 注解权威参考"
description: "Kova v0.5.0 严格冻结的 18 个应用级公开注解完整规范：适用目标、参数 Schema、可重复性、编译期校验规则、冲突矩阵、内部保留注解与禁用注解说明。"
sidebar:
  label: "02　公开 @ 注解参考"
  order: 2
---

Kova v0.5.0 将应用源码可使用的内置公开注解**严格冻结在恰好 18 个（18/18 预算）**。全部命名参数统一使用冒号 `key: value` 语法；禁止使用 `=` 传参。

---

## 1. 18 个公开注解总览矩阵

| # | 注解 | 可附着目标 | 可重复 | 参数形式 | 核心职责 | 关键诊断码 |
| :-: | --- | --- | :-: | --- | --- | --- |
| 1 | `@allow` | `package` / 声明 / 语句 / `return` / `let` | 是 | `(<rule>, reason: "<非空>")` | 静默指定 Lint 规则 | `E0805`/`E0807`/`E0808` |
| 2 | `@annotation` | `struct`（纯值） | 否 | `(targets: [...], repeatable: bool)` | 声明自定义类型化注解 Schema | `E0804`/`E0801`/`E0802`/`E0803` |
| 3 | `@cfg` | `package` / 项声明 / `field` / `variant` | 是 | `(target_os/arch/family/pointer_width)` | 按目标平台谓词条件编译 | `E0803` |
| 4 | `@deny` | `package` / 声明 / 语句 / `return` / `let` | 是 | `(<rule>)` | 将指定 Lint 提升为编译错误 | `E0809`/`E0807`/`E0808` |
| 5 | `@deprecated` | `fn`/`struct`/`enum`/`trait`/`field`/`variant`/`type`/`const` | 否 | `(since: ..., note: ..., replace_with: ...)` | 标记废弃声明并告警调用方 | `W0110`/`E0803` |
| 6 | `@derive` | `struct`、`enum` | 是 | `(Eq, Hash, Clone, Debug, Display, Json, ...)` | 确定性生成 Trait 实现与布局见证 | `E0825`/`E0826`/`E0946` |
| 7 | `@expect` | `package` / 声明 / 语句 / `return` / `let` | 是 | `(<rule>, reason: "<非空>")` | 静默预期 Lint 并校验其确实触发 | `E0805`/`E0807`/`unfulfilled_expect` |
| 8 | `@export` | `fn`（非泛型自由函数） | 否 | 无参 或 `("c_symbol")` | 以 C ABI 导出符号 | `E0817`/`E0818` |
| 9 | `@hot` | `fn` | 否 | 无参 | 发射 LLVM `hot` 优化提示并引导性能 Lint | `E0803` |
| 10 | `@io` | `fn` | 否 | 无参 | 显式声明函数执行 I/O 副作用 | `E0802`/`E0238` |
| 11 | `@json` | `struct`、`enum`、`field`、`variant` | 否 | 线格式命名选项 | 配置 `@derive(Json)` 序列化映射 | `E0803`/`E0828` |
| 12 | `@must_use` | `fn`、`struct`、`enum` | 否 | `("原因")` | 要求调用方检查或 `let _ =` 显式忽略 | `W0109`/`E0803` |
| 13 | `@no_alloc` | `fn`、函数类型 `fn(...)` | 否 | 无参 | 静态禁止函数体及可达调用链触发堆分配 | `E0219` |
| 14 | `@no_suspend` | `fn`、函数类型 `fn(...)` | 否 | 无参 | 静态禁止函数体及可达调用链挂起 | `E0220` |
| 15 | `@pure` | `fn`、函数类型 `fn(...)` | 否 | 无参 | 声明函数或回调无可观测副作用 | `E0209`/`E0802` |
| 16 | `@repr` | `struct`、`enum`、`field` | 否 | `.c`/`.packed`/`.transparent`/`.u8`..`/.i32`/`align: N` | 控制内存布局、枚举判别式宽度与对齐 | `E0815`/`E0816` |
| 17 | `@test` | `fn` | 否 | 无参 / `("名称")` / `("名称", todo: "原因")` | 注册 `kova test` 测试函数 | `E0803`/`E0810` |
| 18 | `@unique` | `struct`、`enum` | 否 | 无参 | 标记为单所有权仅移动资源类型，离开作用域自动按 LIFO 顺序调用 `drop` | `E0208`/`E0713`/`E0714` |

> **`kova fmt` 效应注解规范顺序**：同一函数上的四个静态效应注解由格式化器自动按 `@pure` → `@no_alloc` → `@no_suspend` → `@io` 排序。

---

## 2. 逐项详细规范

### 2.1 `@allow`
- **语法**：`@allow(<rule>, reason: "<非空理由>")`
- **适用目标**：`package`、所有顶层/成员声明、语句、`return`、`let`（可重复）
- **编译期规则**：
  - `<rule>` 可填诊断代码（如 `W1201`）或规则 slug（如 `must_use`、`experimental`）。
  - 缺失或空白 `reason:` 触发硬错误 `E0805`（及 `W1205`）。
  - 禁止用于豁免任何 `E0xxx` 硬编译错误（触发 `E0807`）；未知规则名报 `E0808`。

### 2.2 `@annotation`
- **语法**：`@annotation(targets: [.fn, .field], repeatable: false)`
- **适用目标**：仅纯值 `struct`（不可重复）
- **编译期规则**：
  - 目标 `struct` 不得标注 `@unique`，且全部字段必须为纯值类型（禁止含 `@unique`、视图、trait 对象或闭包），否则报 `E0804`。
  - `repeatable` 默认为 `false`；未设为 `true` 时在同一声明重复应用自定义注解报 `E0802`。
  - `targets` 限定允许附着的目标种类（如 `.fn`、`.struct`、`.enum`、`.field` 等），误用报 `E0801`。
  - 自定义注解实例化参数由 `ComptimeVM` 执行编译期类型检查与求值；字段类型为 `Option[T]` 时允许直接写裸值（自动包装为 `Some(...)`）；遗漏必填字段或传未知键报 `E0803`。
  - 跨包引用的自定义注解结构体须声明为 `pub`，支持 `@pkg.AnnotationName(...)` 限定调用。

### 2.3 `@cfg`
- **语法**：`@cfg(target_os: "linux", target_arch: "x86_64")`
- **适用目标**：`package`、所有项声明、`field`、`variant`（可重复，多个 `@cfg` 取逻辑与）
- **支持谓词**：

| 谓词名 | 值类型 | 合法取值 |
| --- | --- | --- |
| `target_os` | `String` | `"linux"`、`"macos"`、`"windows"` |
| `target_arch` | `String` | `"x86_64"`、`"aarch64"`、`"wasm32"`、`"wasm64"` |
| `target_family` | `String` | `"native"`、`"wasm"` |
| `pointer_width` | 整数 | `32`、`64` |

- **编译期规则**：谓词键或取值非法报 `E0803`；未激活分支跳过体与类型检查，可通过 `kova check --all-targets` 覆盖多目标校验。

### 2.4 `@deny`
- **语法**：`@deny(<rule>)`
- **适用目标**：`package`、声明、语句、`return`、`let`（可重复）
- **编译期规则**：将指定 Lint 提升为硬错误 `E0809`；不可作用于 `E0xxx`（`E0807`）；未知规则报 `E0808`。

### 2.5 `@deprecated`
- **语法**：`@deprecated(since: "0.5.0", note: "说明", replace_with: "新符号")`
- **适用目标**：`fn`、`struct`、`enum`、`trait`、`field`、`variant`、`type`、`const`（不可重复）
- **编译期规则**：三个命名字符串参数均为可选，重复键或未知键报 `E0803`；调用点触发 `W0110`（`deprecated`）。

### 2.6 `@derive`
- **语法**：`@derive(<Recipe1>, <Recipe2>, ...)`
- **适用目标**：`struct`、`enum`（可重复）
- **内置配方清单**：

| 分类 | 配方 | 生成内容与约束 |
| --- | --- | --- |
| **通用行为** | `Eq` | 生成 `eq` 与结构相等支持（若字段不支持报 `E0715`） |
| **通用行为** | `Hash` | 生成 `hash`（用于 `HashMap` / `HashSet` 键） |
| **通用行为** | `Clone` | 生成显式值克隆方法 `clone` |
| **通用行为** | `Debug` | 生成 `debug_str`，支持 `f"{val:?}"`（缺失报 `E0833`） |
| **通用行为** | `Display` | 生成 `to_string` 人类可读格式化 |
| **通用行为** | `Json` | 生成序列化/反序列化方法（配合 `@json`；枚举采用带标签数组 `[Tag, ...]`） |
| **布局见证** | `BitwiseCopy` | 静态见证类型可按位安全复制 |
| **布局见证** | `AnyBitPattern` | 静态见证任意位模式合法；**必须配合 `@repr(.c)`**（否则报 `E0946`） |
| **布局见证** | `NoPadding` | 静态验证字段间及尾部无未初始化填充字节 |

- **编译期规则**：派生方法与手写方法重名报 `E0825`；递归派生闭环报 `E0826`；缺少依赖 Trait 报 `E0827`。

### 2.7 `@expect`
- **语法**：`@expect(<rule>, reason: "<非空理由>")`
- **适用目标**：`package`、声明、语句、`return`、`let`（可重复）
- **编译期规则**：静默预期内的 Lint 并在编译结束时核验该 Lint 确实至少触发一次；若未触发则报告 `unfulfilled_expect`。缺失 `reason:` 报 `E0805`；不可用于 `E0xxx`（`E0807`）。

### 2.8 `@export`
- **语法**：`@export` 或 `@export("c_symbol_name")`
- **适用目标**：非泛型自由 `fn`（不可重复）
- **编译期规则**：
  - 禁止用于 `main`、方法（带 `self`/`mut self`/`move self`）、泛型函数、含 `mut` 或 `move` 形参的函数，以及签名含非 C ABI 类型的函数（违反报 `E0817`）。
  - 导出的 C 符号名必须为合法 C 标识符且不与标准关键字冲突；重复符号报 `E0818`。
  - 不接受 `symbol = "..."` / `name = "..."` 命名参数，必须使用位置字符串 `@export("...")`。

### 2.9 `@hot`
- **语法**：`@hot`（无参数；传参报 `E0803`）
- **适用目标**：`fn`（不可重复）
- **编译期规则**：向 LLVM 后端发射 `hot` 属性，并引导性能 Lint 检查该路径下的内联与大值拷贝开销。

### 2.10 `@io`
- **语法**：`@io`（无参数）
- **适用目标**：`fn`（不可重复）
- **编译期规则**：显式声明函数执行 I/O 副作用；与 `@pure` 互斥（报 `E0802`）；在接口重写/Trait 实现时参与效应契约检查（`E0238`）。

### 2.11 `@json`
- **语法与适用目标矩阵**（不可重复，需配合 `@derive(Json)` 使用）：

| 选项 | 可用目标 | 类型/默认值 | 语义 |
| --- | --- | --- | --- |
| `transparent` | `struct` | 标志 | 新类型包装直接透传其唯一公开字段的 JSON 表示 |
| `decoder: "fn_name"` | `struct`、`field` | `String` | 指定自定义反序列化方法名 |
| `rename: "wire_name"` | `field`、`variant` | `String` | 覆盖 JSON 线格式键名或枚举变体标签 |
| `aliases: ["a", "b"]` | `field`、`variant` | `[]String` | 反序列化时额外接受的兼容别名列表 |
| `omit_none` | `field` | 标志 | `Option[T]` 为 `None` 时序列化省略该键 |
| `skip_serializing` | `field` | 标志 | 序列化时跳过该字段 |
| `skip_deserializing` | `field` | 标志 | 反序列化时跳过该字段（需默认值或 `Option`） |
| `flatten` | `field` | 标志 | 将嵌套结构体字段展平到外层 JSON 对象 |

- **编译期规则**：选项与目标不匹配或非法键报 `E0803`；线协议形状冲突报 `E0828`。

### 2.12 `@must_use`
- **语法**：`@must_use("检查返回值或显式丢弃")`（或无参标记形式）
- **适用目标**：`fn`、`struct`、`enum`（不可重复）
- **编译期规则**：若提供参数，必须为单个位置字符串（否则报 `E0803`）；调用方忽略返回值且未使用 `let _ = ...` 时触发 `W0109`（在 `--preset=agent` 中默认升级为错误）。

### 2.13 `@no_alloc`
- **语法**：`@no_alloc`（无参数）
- **适用目标**：`fn`、函数类型 `fn(...) -> ...`（不可重复）
- **编译期规则**：静态传递检查函数体及全部可达被调函数（包括回调实参）不触发任何堆分配；违反报 `E0219`（可用 `--explain-trace=E0219` 展开调用链）。

### 2.14 `@no_suspend`
- **语法**：`@no_suspend`（无参数）
- **适用目标**：`fn`、函数类型 `fn(...) -> ...`（不可重复）
- **编译期规则**：静态传递检查函数体及全部可达被调函数不触发任何协程挂起或等待；违反报 `E0220`；在 `@sync_lock_guard` 持锁区间或 `match` 守卫中自动强制生效（`E0975` / `E0845`）。

### 2.15 `@pure`
- **语法**：`@pure`（无参数）
- **适用目标**：`fn`、函数类型 `fn(...) -> ...`（不可重复）
- **编译期规则**：静态声明函数无可观测副作用（无 I/O、无可变全局/外部状态修改）；违反报 `E0209`，与 `@io` 互斥报 `E0802`。

### 2.16 `@repr`
- **语法与适用目标**：
  - `struct`：`@repr(.c)`、`@repr(.packed)`、`@repr(.transparent)`、`@repr(align: N)`、`@repr(.c, align: N)`
  - `enum`：`@repr(.c)`、`@repr(.u8)`、`@repr(.u16)`、`@repr(.u32)`、`@repr(.u64)`、`@repr(.i32)`，可叠加 `align: N`
  - `field`：`@repr(align: N)`
- **编译期规则**：
  - `align: N` 中 `N` 必须为 `1..4096` 之间的 2 的幂（超出报 `E0816`，非 2 的幂报 `E0815`）。
  - `@repr(.transparent)` 要求结构体恰好包含一个非零大小字段（否则报 `E0815`）。
  - 枚举判别式宽度不足以容纳变体值时报 `E0815`。

### 2.17 `@test`
- **语法**：`@test`、`@test("显示名称")`、`@test("显示名称", todo: "原因")`
- **适用目标**：`fn`（不可重复）
- **编译期规则**：注册由 `kova test` 发现的测试函数；`todo:` 必须为非空字符串且仅允许用于 `@test`（否则报 `E0803`）；带 `todo:` 的测试若意外通过则报 `E0810`（强制移除过期 `todo:`）。

### 2.18 `@unique`
- **语法**：`@unique`（无参数）
- **适用目标**：`struct`、`enum`（不可重复）
- **编译期规则**：将类型标记为单所有权（Affine）仅移动资源类型（类似 Rust 的 move-only + `Drop`）：
  - 禁止隐式按值拷贝；所有权转移需显式 `move`（移动后原绑定不可再读取，否则报 `E0208`）；
  - 作用域退出时（包括正常返回与 `?` 提前返回），编译器对未被 `move` 消费的活跃 `@unique` 值**按 LIFO 顺序自动调用 `drop`**；
  - 只能从自有绑定或可变可写自有位置移出（`E0713`）；
  - 禁止放入共享引用位置（`E0714`）。

---

## 3. 冲突与约束矩阵

| 组合 / 条件 | 结果 | 诊断码 | 说明 |
| --- | :-: | --- | --- |
| `@pure` + `@io` | **禁止** | `E0802` | 纯计算与 I/O 语义直接冲突 |
| `@annotation` + `@unique` | **禁止** | `E0804` | 自定义注解 Schema 必须为纯值类型 |
| `@annotation` 含 `@unique`/视图/`dyn`/闭包字段 | **禁止** | `E0804` | 自定义注解字段须可由 `ComptimeVM` 纯值求值 |
| `@derive(AnyBitPattern)` 缺 `@repr(.c)` | **禁止** | `E0946` | 全位模式见证要求先锁定标准 C 布局 |
| `@repr(.transparent)` 非单一非零字段 | **禁止** | `E0815` | 透明包装必须且只能有一个非零大小字段 |
| `@export` 用于 `main`/方法/泛型/`mut`/`move` | **禁止** | `E0817` | 仅限非泛型、纯值参数自由函数 |
| `@allow` / `@expect` 缺少非空 `reason:` | **禁止** | `E0805` | 必须提供可审计豁免理由 |
| `@allow` / `@expect` / `@deny` 作用于 `E0xxx` | **禁止** | `E0807` | 硬编译错误永不可豁免或改写级别 |
| 不可重复注解重复附着同一目标 | **禁止** | `E0802` | 仅 `@allow`/`@cfg`/`@deny`/`@derive`/`@expect` 及 `repeatable: true` 自定义注解可重复 |
| 自定义 `@annotation` 参数传 `=` 而非 `:` | **禁止** | `E0803` | 全语言统一 `key: value` 命名参数语法 |

---

## 4. 内部保留注解与禁用注解说明

### 4.1 官方分发包内部保留注解（应用源码禁止使用）

以下注解保留给编译器、标准库（`std.*`）、契约层（`std.contracts`）与运行时实现；外部应用源码误用将触发 `E0920` / `E0922` / `E0928`：

- **包边界与运行时标记**：`@experimental`（`E0920`）、`@internal`、`@doc(hidden)`、`@sync_lock_guard`、`@thread_local`（`E0928`）、`@no_sanitize`（`E0922`）、`@domain_entry`、`@effects_of`、`@composition_root`、`@cache_invariant`、`@inline(always)`、`@sensitive`。
- **形式化规约注解（`std.contracts`）**：`@requires`、`@ensures`、`@loop_invariant`、`@decreases`、`@model_invariant`、`@proves`、`@assumes`、`@observes`、`@complexity`、`@trusted`。

### 4.2 禁用与编译器拒绝的注解映射表

| 禁用注解 | 触发诊断码 | v0.5.0 规范替代方案 |
| --- | --- | --- |
| `@value` | `E0700` | 直接删除（结构体与枚举默认即为纯值） |
| `@context_value` | `E0702` | 将能力句柄作为显式函数参数传递 |
| `@may_suspend` | `E0725` | 直接删除（普通函数默认可挂起，反面使用 `@no_suspend`） |
| `@todo` | `E0801` | 生产代码使用 `std.todo("...")`；测试函数使用 `@test("...", todo: "...")` |
| `@any_bit_pattern` | `E0946` | `@repr(.c)` 配合 `@derive(BitwiseCopy, AnyBitPattern, NoPadding)` |
| `@unroll` / `@simd` / `@prefetch` / `@multiversion` | `E0800` | 未在当前编译器内核开放 |
