---
title: "从 Rust / Go / Zig / C++ 迁移到 Kova"
description: "面向 Rust、Go、Zig 与 C++ 工程师的高密度心智模型对照表、代码习惯切换清单与常见编译错误速查。"
sidebar:
  label: "从 Rust / Go / Zig / C++ 迁移"
  order: 4
---

如果你已熟练掌握 Rust、Go、Zig 或 C++ 中的任意一门，切入 Kova v0.5.0 通常只需半天——真正的摩擦力不在语法，而在**少数几个必须主动切换的核心心智模型**。本指南提供四语言速查矩阵与按语言分类的习惯陷阱清单。

---

## 1. 四语言核心维度总对照

| 维度 | Kova v0.5.0 | Rust | Go | Zig | C++20/23 |
| --- | --- | --- | --- | --- | --- |
| **内存管理** | 纯值默认拷贝 + `@unique` 独占所有权与自动 `drop` + `ArenaMgr` | 所有权 + 借用检查 + 自动 `Drop` | 并发三色 GC | 显式 `Allocator` + `defer deinit` | RAII 析构 + 手动/智能指针 |
| **并发模型** | 无染色结构化并发（普通函数默认可挂起，`@no_suspend` 反向约束） | `async`/`await` 函数染色 + 第三方运行时 | 无染色 goroutine + channel + GC | 显式 I/O / 协程 | `std::thread` / 无栈协程（染色） |
| **泛型写法** | 方括号 `Vec[T]` | 尖括号 `Vec<T>`（turbofish `::<T>`） | 方括号 `[]T` / `Map[K, V]` | `comptime T: type` 返回类型 | 尖括号 `std::vector<T>` |
| **固定数组** | `[N]T`（如 `[16]u8`） | `[T; N]` | `[N]T` | `[N]T` | `std::array<T, N>` |
| **错误处理** | `Result[T, E]` + 后缀 `?` / `catch` / `orelse`（未观测报 `E0711`） | `Result<T, E>` + `?` | 多返回值 `(T, error)` | 错误联合 `E!T` + `try` / `catch` | 异常 / `std::expected` |
| **元编程** | 受控 `comptime` + 确定性 `@derive` + 类型化 `@annotation` | 声明宏 + 过程宏（`proc-macro`） | `go generate` / 反射 | `comptime`（类型即一等值） | 模板 + `constexpr` + 预处理器 |
| **Trait 默认实现** | **禁止**（`E0723`，必须全部显式实现） | 支持默认方法体 | 接口无实现 | 无内建 trait | 虚函数默认实现 |
| **资源清理** | `@unique` 离开作用域自动 LIFO `drop` + 显式 `defer` / `errdefer` | 隐式作用域退出自动 `Drop` | `defer` + GC | `defer` / `errdefer` | 隐式析构函数 |

---

## 2. 如果你来自 Rust

**直接复用的直觉**：单一所有权与作用域退出自动 `drop`（`@unique`）、`struct`、带载荷 `enum`、`trait`/`impl`、`Option[T]`、`Result[T, E]`、后缀 `?`、穷尽 `match`、`@repr(.c)`、`@must_use("...")`、`unsafe { ... }` 与无 GC 原生 LLVM 性能。

### 5 个必须切换的习惯陷阱

1. **丢掉 `async`/`await` 与运行时选型**：
   普通函数默认可挂起。不要寻找 `async fn` 或 `tokio`；把同步锁临界区收窄到独立 `{ ... }` 块中，编译器会自动在该词法块启用局部 `@no_suspend`（持锁挂起直接报 `E0975`）。
2. **泛型用 `[T]`，定长数组用 `[N]T`**：
   写 `Vec[i64]` 而不是 `Vec<i64>`；写 `[64]u8` 而不是 `[u8; 64]`；彻底告别 `::<>` turbofish。
3. **纯值默认拷贝，只有 `@unique` 走移动与自动 `drop`；且无需 `'a` 生命周期标注**：
   普通结构体默认按值拷贝，资源类型通过 `@unique` 显式声明独占所有权，离开作用域时编译器自动按 LIFO 顺序调用 `drop`（正常退出与 `?` 提前返回均生效，与 Rust `Drop` 一致）。函数签名无需 `'a` 生命周期标注，调用点显式写出 `move` / `ref` / `ref mut`，临时清理与错误路径回滚则使用 `defer` / `errdefer`。
4. **Trait 禁止默认方法体，也没有过程宏**：
   `trait` 中写默认实现会报 `E0723`——把共享逻辑提取为普通辅助函数由各 `impl` 显式调用。不要试图用 `proc-macro` 改写 AST，改用 `@derive`、`@annotation` 与 `comptime`。
5. **容量动词区分增量/总量，且失败绝不丢所有权**：
   `reserve(additional)` 传增量，`reserve_total(capacity)` 传总容量；有界或可失败插入返回 `Result[void, CapacityRejected[T]]`，失败时原样退还未消费的 `T`，不会像丢弃参数那样弄丢 `@unique` 值。

---

## 3. 如果你来自 Go

**直接复用的直觉**：无染色并发（普通函数直接收发 `Channel[T]` 与 `select`）、定长数组 `[N]T`、`defer`、简洁的 `package` 导入，以及开箱即用的 `kova fmt` / `kova test` / `kova lint` 与全局构建缓存。

### 5 个必须切换的习惯陷阱

1. **没有 GC，也没有「随手 `go fn()`」孤儿协程**：
   所有并发任务都应放入词法绑定的 `TaskScope.new(mgr, limit)` 并在退出前 `scope.join()`，杜绝不可追踪的后台泄漏。
2. **错误不是 `(T, error)` + `if err != nil`，而是强制观测的 `Result[T, E]` + `?`**：
   每一个 `Result` 都必须被显式处理（`?`、`catch`、`match`），静默忽略直接编译失败（`E0711`）。
3. **结构体默认按值传递且无隐式 `nil`**：
   可空性只能用 `Option[T]`（`Some(v)` / `None`）表达；大结构体传递请使用 `ref` 参数（否则触发 `W1207` 拷贝告警）。
4. **通道与容器按作用域确定性回收，且传输 `@unique` 不丢所有权**：
   `Channel[T]` 是可共享的普通句柄，不属于 `@unique` 资源，也不会自动调用 `drop`。创建后由拥有者登记 `defer ch.destroy()`，向有界通道发送 `@unique` 资源时，使用两阶段 `ch.reserve_deadline(limit)` 获取 `SendPermit[T]`，避免超时丢弃资源。
5. **用绝对单调 `Deadline` 替代到处透传 `context.Context`**：
   全链路透传 `std.time.Deadline` 防止重试导致超时漂移；能力依赖通过显式参数传递，而非往 `context.WithValue` 里塞无类型键值。

---

## 4. 如果你来自 Zig

**直接复用的直觉**：`[N]T` 定长数组、`defer` / `errdefer`、`orelse` / `catch`、显式内存管理与 `ArenaMgr`（默认 `new()` 零分配、`*_in(mgr)` 显式绑定、`@no_alloc` 静态审查）、以及原生 C 互操作与精确布局控制。

### 5 个必须切换的习惯陷阱

1. **错误传播是后缀 `?`，不是前缀 `try`**：
   写 `let n = io.read_exact(r, buf)?` 而不是 `try io.read_exact(...)`；错误返回类型是显式泛型 `Result[T, E]` 而非 `E!T`（误写 `T ! E` 直接报 `E0121`）。
2. **`@unique` 资源自动 `drop`，无需为每个容器手写 `defer x.deinit()`**：
   标准容器与 `@unique` 句柄在离开作用域时由编译器自动按 LIFO 顺序调用 `drop`（包括 `?` 错误返回路径）；`defer` / `errdefer` 专注用于临时作用域动作、多步事务回滚或未封装的原始 FFI 句柄。
3. **`comptime` 受控，不做运行期风格 duck-typing 泛型**：
   Kova 采用显式 `trait` 约束的参数化泛型（`fn foo[T: Eq](x: T)`），泛型错误在定义点与实例化点清晰归因（`E0913`），并由此支撑 `.bmeta` 跨包接口摘要防火墙。
4. **内置结构化并发与持锁禁挂起护栏**：
   无需手搓事件循环，直接使用 `std.task.TaskScope`、`Channel[T]` 与 `select`；编译器静态拦截跨挂起借用（`E0912`）与持锁挂起（`E0975`）。
5. **强约束数值转换**：
   拒绝隐式窄化或变号转换（`E0973`）；无损拓宽用 `builtin.to[T](x)`，显式有损截断用 `builtin.lossy_to[T](x)`，位模式重解释用 `builtin.bitcast[T](x)`。

---

## 5. 如果你来自 C++

**直接复用的直觉**：零成本 LLVM 原生代码质量、确定性内存占用、`@repr(.c)` 精确布局、无 GC 停顿、`@export` + `kova emit-header` 一键输出 C99 头文件接入 CMake/Ninja，以及开箱即用的 AddressSanitizer / ThreadSanitizer。

### 5 个必须切换的习惯陷阱

1. **告别 UB、头文件包含地狱与预处理器宏**：
   没有 `#include` 文本拷贝重复解析，也没有隐式构造/拷贝构造/移动赋值重载陷阱；条件编译用类型安全的 `@cfg`，代码生成用 `@derive` 与 `comptime`。
2. **默认不可变，没有隐式深拷贝，只有 `@unique` 拥有自动 `drop`**：
   没有隐式拷贝构造或赋值运算符重载；纯值结构体只做按位浅拷贝，资源句柄通过 `@unique` 声明独占所有权、经由显式 `move` 转移，并在离开作用域时自动按 LIFO 顺序调用 `drop`（确定性 RAII，同时彻底告别隐式拷贝与移动构造陷阱）。
3. **无异常（Exceptions），无 C++20 协程染色**：
   所有失败路径均显式表现为 `Result[T, E]`；无需把函数改写成 `co_await` 状态机，也无需心智负担异常安全与栈展开。
4. **禁止模块级可变全局状态（`E0213`）**：
   从语言层面彻底消灭「静态初始化顺序惨案（Static Initialization Order Fiasco）」。
5. **用安全切片替代 `(T* ptr, size_t len)` 裸指针配对**：
   Kova 内部接口统一传递 `[]u8` / `[]mut u8` 切片，仅在最窄的 `extern "C"` 适配层内使用 `unsafe` 与原始指针 `*T` / `*mut T`。

---

## 第一天上手检查清单

- [ ] 遇到任何不确定的标准库 API，先跑 `kova query <symbol> --json --schema=3`。
- [ ] 改代码期间高频运行 `kova check --format=agent`，修完报错再 `kova build`。
- [ ] 确认 `@unique` 资源的所有权移交显式标注了 `move`，并将临时清理、错误回滚或未封装的原始 FFI 句柄放入 `defer` / `errdefer`。
- [ ] 检查同步锁临界区是否收窄到独立 `{ ... }` 块中，不夹带可能挂起的调用。
- [ ] 提交前跑通 `kova fmt --check .`、`kova lint .`、`kova test .`。
