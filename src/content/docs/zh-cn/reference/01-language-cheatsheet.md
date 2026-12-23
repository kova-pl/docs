---
title: "语言速查表"
description: "Kova 关键字、18 个公开注解、所有权与借用规则、错误处理操作符、builtin 原语及高频 CLI 命令一站式速查。"
sidebar:
  order: 27
  label: "语言速查表"
---

本速查表汇总 Kova 的核心语法、注解清单、所有权规则与 CLI 工具链命令，适合日常编码时快速核对。

## 关键字与声明形式

| 类别 | 关键字 / 语法 | 说明 |
| :--- | :--- | :--- |
| 包与导入 | `package name`、`import pkg.{Sym}` | 包声明与显式符号导入 |
| 可见性 | `pub` | 导出类型、函数、特征、字段或常量 |
| 绑定 | `let x = ...`、`let mut x = ...` | 默认不可变绑定；`mut` 显式声明可变 |
| 类型定义 | `struct`、`enum`、`trait`、`impl`、`type` | 默认均为值语义；`type` 定义别名 |
| 函数与常量 | `fn`、`once fn`、`const`、`comptime fn` | `once fn` 表示最多调用一次的消费闭包 |
| 所有权与清理 | `move`、`ref`、`ref mut`、`ref frozen`、`defer`、`errdefer` | 显式移动、借用与作用域退出清理 |
| 控制流 | `if`、`else`、`match`、`if let`、`let ... else`、`while`、`for ... in` | 穷尽模式匹配与早退绑定 |
| 并发与底层 | `select { ... }`、`unsafe { ... }`、`extern "C"` | 无染色通道多路复用与最小 C ABI 边界 |

## 18 个公开注解全表

Kova 对应用源码开放封闭集合的 **18 个公开注解**：

| 注解 | 合法目标 | 核心语义 |
| :--- | :--- | :--- |
| `@pure` | `fn`, `fn_type` | 禁止 I/O、全局可变状态与非纯调用（违者 `E0209`） |
| `@no_alloc` | `fn`, `fn_type` | 编译期证明调用链零堆分配（违者 `E0219`） |
| `@no_suspend` | `fn`, `fn_type` | 编译期证明调用链不挂起任务（违者 `E0220`） |
| `@io` | `fn` | 显式声明函数可执行 I/O 效应（受 trait 契约约束，`E0238`） |
| `@unique` | `struct`, `enum` | 线性资源语义：单一所有权、不可隐式拷贝、必须显式消费或清理 |
| `@must_use` | `fn`, `struct`, `enum` | 返回值或构造值不可被静默丢弃 |
| `@repr(...)` | `struct`, `enum`, `field` | 控制内存布局（如 `@repr(C)`、`@repr(u8)`） |
| `@derive(...)` | `struct`, `enum` | 自动派生标准特征实现 |
| `@json` | `struct`, `enum`, `field`, `variant` | 定制 JSON 序列化/反序列化映射规则 |
| `@cfg(...)` | 包、声明、字段、测试等 | 编译期条件编译裁剪 |
| `@test` | `fn` | 标记单元测试函数，配合 `kova test` 运行 |
| `@export` | `fn` | 导出为 C ABI 符号（常与 `extern "C"` 配合） |
| `@hot` | `fn` | 提示编译器按热路径优化内联与布局 |
| `@deprecated` | 声明、字段、变体等 | 标记已弃用符号并生成迁移提示 |
| `@allow` / `@expect` / `@deny` | 包、声明、语句等 | 控制诊断/Lint 规则的抑制、预期与升级 |
| `@annotation` | `struct` | 声明自定义元数据注解结构 |

## 所有权、借用与错误处理速查

- **值语义默认**：普通 `struct` 与 `enum` 默认按值传递/复制（大对象受复制阈值保护）；资源句柄应标注 `@unique`。
- **借用形式**：
  - 不可变借用：`ref x` / 只读视图 `[]T` / `bind[T]`
  - 可变借用：`ref mut x` / `[]mut T`
  - 冻结不可变共享：`ref frozen x`
- **清理约定**：
  - `defer obj.drop()`：常规集合与缓冲类型（`Vec`、`AnyError`、`BufFileReader`、`JsonBuilder`）。
  - `defer mgr.destroy()`：仍由调用方管理的区域管理器与句柄（`ArenaMgr`、`SharedTlsClientConfig`）。`TaskScope` 通过 `@unique` + `Drop` 自动清理。`Channel` 是可共享句柄，创建后由拥有者登记 `defer ch.destroy()`。
- **错误处理操作符**：
  - `?`：将 `Result[T, E]` 中的 `Err` 或 `Option[T]` 中的 `None` 向上传播。
  - `?.`：可选链访问。
  - `??`：为 `Option` / `Result` 提供默认值回退（如 `val ?? default`）。
  - `catch err { ... }`：就地捕获并处理错误分支。

## 编译期 `builtin.*` 原语

以下内建原语均为**纯安全（无需 `unsafe`）**，可在编译期与普通函数中直接调用：

- `builtin.size_of[T]() -> usize`：返回类型 `T` 的字节大小。
- `builtin.align_of[T]() -> usize`：返回类型 `T` 的对齐要求。
- `builtin.offset_of[T](field_path) -> usize`：返回字段在 `T` 中的字节偏移量。

## 高频 CLI 命令速查

```sh
# 静态检查（人类 / AI Agent 紧凑格式）
kova check ./...
kova check --format=agent --diagnostic-page=1

# 构建、运行与测试
kova build -o app --release
kova run main.kova -- arg1 arg2
kova test ./... --sim --seed=42

# 格式化与代码规范
kova fmt ./... --check
kova lint ./... --preset=agent

# 元数据检索与诊断解释
kova query std.sync.ByteBoundedChannel --json
kova explain --diagnostic E0975
kova inspect wire-shape mypkg --json

# C FFI 头文件与布局断言校验
kova emit-header api.kova -o api.h --emit-layout-asserts --check api.h

# 常驻编译守护进程与运行时观测
kova daemon start
kova obs overview --target /tmp/app.obs.sock
```
