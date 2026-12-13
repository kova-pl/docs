---
title: "附录 B：全部 18 个公开 @ 注解完整参考"
description: "Kova v0.5.0 严格冻结的 18 个应用级公开注解完整规格：适用目标、可重复性、命名参数语法、冲突规则、错误码与标准示例（核对自 docs/annotations.md 与 compiler/annotations.kova）。"
sidebar:
  label: "B　公开注解参考"
  order: 22
---

Kova v0.5.0 将应用源码可使用的内置公开注解**严格冻结在恰好 18 个（18/18 预算）**。所有命名参数统一使用冒号 `key: value`（如 `@expect(must_use, reason: "...")`）。

---

## B.1 18 个公开注解总览表

| # | 注解 | 可附着目标 | 可重复 | 一句话职责 |
| :-: | --- | --- | :-: | --- |
| 1 | `@allow` | `package` / 声明 / 语句 / `return` / `let` | 是 | 在标注作用域内静默指定 Lint（必须附带 `reason:`） |
| 2 | `@annotation` | `struct`（纯值） | 否 | 声明用户自定义的类型化注解 Schema |
| 3 | `@cfg` | `package` / 所有项声明 / `field` / `variant` | 是 | 按目标平台谓词条件编译声明 |
| 4 | `@deny` | `package` / 声明 / 语句 / `return` / `let` | 是 | 将指定 Lint 警告提升为硬编译错误（`E0809`） |
| 5 | `@deprecated` | `fn`/`struct`/`enum`/`trait`/`field`/`variant`/`type`/`const` | 否 | 标记即将移除的声明并在调用点触发 `W0110` 警告 |
| 6 | `@derive` | `struct`、`enum` | 是 | 生成内置 trait（`Eq`/`Hash`/`Clone`/`Debug`/`Display`/`Json`）与布局见证 |
| 7 | `@expect` | `package` / 声明 / 语句 / `return` / `let` | 是 | 静默预期发生的 Lint（必须附带 `reason:`），若未触发则告警 `unfulfilled_expect` |
| 8 | `@export` | `fn`（自由函数） | 否 | 以 C ABI 导出符号，可选 `@export("symbol")` |
| 9 | `@hot` | `fn` | 否 | 标记高频热路径函数以指导 LLVM 优化与性能 Lint |
| 10 | `@io` | `fn` | 否 | 声明函数执行 I/O（与 `@pure` 互斥） |
| 11 | `@json` | `struct`、`enum`、`field`、`variant` | 否 | 配置 `@derive(Json)` 的 JSON 线格式映射 |
| 12 | `@must_use` | `fn`、`struct`、`enum` | 否 | 要求调用方检查或显式丢弃返回值（否则触发 `W0109`） |
| 13 | `@no_alloc` | `fn`、函数类型 `fn(...)` | 否 | 静态禁止函数或回调触发任何堆分配（违反报 `E0219`） |
| 14 | `@no_suspend` | `fn`、函数类型 `fn(...)` | 否 | 静态禁止函数或回调挂起（违反报 `E0220`） |
| 15 | `@pure` | `fn`、函数类型 `fn(...)` | 否 | 声明函数或回调无可观测副作用（违反报 `E0209`，与 `@io` 互斥） |
| 16 | `@repr` | `struct`、`enum`、`field` | 否 | 控制结构体/枚举的内存布局、判别式宽度与对齐 |
| 17 | `@test` | `fn` | 否 | 注册测试函数，可选显示名与 `todo: "原因"` |
| 18 | `@unique` | `struct`、`enum` | 否 | 标记资源所有权类型为线性仅移动（move-only） |

---

## B.2 逐项详细参考

### 1. `@allow`
- **语法**：`@allow(<rule>, reason: "<非空理由>")`
- **说明**：在标注作用域内抑制匹配的 Lint 规则（可填规则码如 `W1201` 或规则名如 `must_use`）。缺失或空白 `reason:` 报 `E0805`；尝试豁免硬错误 `E0xxx` 报 `E0807`；未知规则报 `E0808`。

### 2. `@annotation`
- **语法**：`@annotation(targets: [.fn, .field], repeatable: false)`
- **说明**：只能修饰纯值 `struct`（不得与 `@unique` 共用，字段不可含 `@unique`/视图/trait 对象/闭包，违反报 `E0804`）。`repeatable` 默认为 `false`。应用自定义注解时参数由 `ComptimeVM` 静态类型检查，支持 `Option[T]` 裸值自动包装。

### 3. `@cfg`
- **语法**：`@cfg(target_os: "linux", target_arch: "x86_64")`
- **支持谓词**：`target_os`（`"linux"`/`"macos"`/`"windows"`）、`target_arch`（`"x86_64"`/`"aarch64"`/`"wasm32"`/`"wasm64"`）、`target_family`（`"native"`/`"wasm"`）、`pointer_width`（`32`/`64`）。
- **说明**：同一声明上叠加多个 `@cfg` 取逻辑与；谓词无效报 `E0803`。

### 4. `@deny`
- **语法**：`@deny(<rule>)`
- **说明**：在当前作用域将指定 Lint 提升为编译错误（`E0809`）。不可作用于硬错误 `E0xxx`（`E0807`）。

### 5. `@deprecated`
- **语法**：`@deprecated(since: "0.5.0", note: "说明", replace_with: "新符号")`
- **说明**：三个命名字符串参数均为可选，但不得重复或传未知键（否则报 `E0803`）。调用方使用被废弃声明时触发 `W0110`（`deprecated`）。

### 6. `@derive`
- **语法**：`@derive(Eq, Hash, Clone, Debug, Display, Json)` 或 `@derive(BitwiseCopy, AnyBitPattern, NoPadding)`
- **说明**：支持在同一 `struct`/`enum` 上重复书写。`AnyBitPattern` 要求类型同时带有 `@repr(.c)`（否则报 `E0946`）。派生方法与手写方法重名报 `E0825`，递归派生闭环报 `E0826`。

### 7. `@expect`
- **语法**：`@expect(<rule>, reason: "<非空理由>")`
- **说明**：抑制预期内的 Lint 并在编译结束时核验该 Lint 确实发生；若未发生则报告 `unfulfilled_expect`，防止陈旧豁免永久残留。

### 8. `@export`
- **语法**：`@export` 或 `@export("c_symbol_name")`
- **说明**：以 C ABI 导出非泛型自由函数（禁止用于 `main`、方法、泛型函数、含 `mut`/`move` 参数或非 C ABI 类型，违反报 `E0817`；符号冲突报 `E0818`）。旧版 `@export(symbol = "...")` / `@export(name = "...")` 已触发迁移提示，请改用位置字符串 `@export("...")`。

### 9. `@hot`
- **语法**：`@hot`（无参数，传参报 `E0803`）
- **说明**：向 LLVM 后端发射 `hot` 优化属性，并提示性能 Lint 重点关注该函数的内联与大值拷贝开销。

### 10. `@io`
- **语法**：`@io`（无参数）
- **说明**：显式声明函数执行 I/O 操作。与 `@pure` 冲突（报 `E0802`）。在 `kova fmt` 效应排序中位列第 4 位。

### 11. `@json`
- **语法**：
  - 结构体级：`@json(transparent)`、`@json(decoder: "from_json_raw")`
  - 字段级：`@json(rename: "k", aliases: ["a", "b"], omit_none, skip_serializing, skip_deserializing, flatten, decoder: "decode_field")`
  - 变体级：`@json(rename: "tag", aliases: ["old_tag"])`
- **说明**：需配合 `@derive(Json)` 使用；非法选项或目标不匹配报 `E0803`。

### 12. `@must_use`
- **语法**：`@must_use("检查返回值或显式丢弃")`
- **说明**：必须提供一个位置字符串原因（否则报 `E0803`）。调用方忽略该返回值（且未写 `let _ = ...`）时触发 `W0109`（在 `--preset=agent` 中默认升级为错误）。

### 13. `@no_alloc`
- **语法**：`@no_alloc`（无参数）
- **说明**：静态禁止函数体及所有可达被调函数分配堆内存（违反报 `E0219`）。可修饰函数类型参数。在 `kova fmt` 中位列效应第 2 位。

### 14. `@no_suspend`
- **语法**：`@no_suspend`（无参数）
- **说明**：静态禁止函数体及所有可达被调函数挂起（违反报 `E0220`）。可修饰函数类型参数。在 `kova fmt` 中位列效应第 3 位。

### 15. `@pure`
- **语法**：`@pure`（无参数）
- **说明**：声明函数无可观测副作用（违反报 `E0209`，与 `@io` 互斥报 `E0802`）。可修饰函数类型参数。在 `kova fmt` 中位列效应第 1 位。

### 16. `@repr`
- **语法**：
  - `struct`：`@repr(.c)`、`@repr(.packed)`、`@repr(.transparent)`、`@repr(align: N)`、`@repr(.c, align: N)`
  - `enum`：`@repr(.c)`、`@repr(.u8)`、`@repr(.u16)`、`@repr(.u32)`、`@repr(.u64)`、`@repr(.i32)`，可叠加 `align: N`
  - `field`：`@repr(align: N)`
- **说明**：`N` 必须为 `1..4096` 之间的 2 的幂；`@repr(.transparent)` 要求恰好一个非零大小字段；非法布局报 `E0815`。

### 17. `@test`
- **语法**：`@test`、`@test("显示名称")`、`@test("显示名称", todo: "原因")`
- **说明**：注册 `kova test` 自动发现的测试函数。`todo:` 必须为非空字符串且仅允许用于 `@test`（否则报 `E0803`）；带 `todo:` 的测试若意外通过将报 `E0810`。

### 18. `@unique`
- **语法**：`@unique`（无参数）
- **说明**：将 `struct` 或 `enum` 标记为线性仅移动资源类型：禁止隐式拷贝、禁止静默丢弃（`E0709`）、禁止置入共享引用（`E0714`）、只能从自有位置移出（`E0713`）。

---

## B.3 内部保留注解与已退役注解说明

### 官方分发包内部保留注解（应用代码不可用）

以下注解仅用于编译器、标准库（`std.*`）、扩展包（`x.*`）与运行时自身实现，应用源码使用将直接报错 `E0920` / `E0928`：

- `@experimental`（仅限捆绑 `std`/`x` 包标注实验性 API，外部使用报 `E0920`）
- `@internal`、`@doc(hidden)`、`@sync_lock_guard`、`@thread_local`（`E0928`）、`@no_sanitize`（`E0922`）、`@domain_entry`、`@effects_of`、`@composition_root`、`@cache_invariant` 等。

### 已退役的历史注解（触发确定性迁移错误）

| 旧注解 | 诊断码 | v0.5.0 替代写法 |
| --- | --- | --- |
| `@value` | `E0700` | 直接删除（结构体与枚举默认即为纯值） |
| `@context_value` | `E0702` | 将能力句柄作为显式参数传递 |
| `@may_suspend` | `E0725` | 直接删除（普通函数默认可挂起，反面用 `@no_suspend`） |
| `@todo` | `E0801` | 生产代码用 `std.todo("...")`，测试用 `@test("...", todo: "...")` |
| `@any_bit_pattern` | `E0946` | `@repr(.c)` + `@derive(BitwiseCopy, AnyBitPattern, NoPadding)` |
| `@unroll` / `@simd` / `@prefetch` / `@multiversion` | `E0800` | 已在当前内核暂停 |
