---
title: "附录 D：从 Rust / Go / Zig / C++ 迁移到 Kova"
description: "面向 Rust、Go、Zig 与 C++ 工程师的 Kova v0.5.0 快速心智映射表、并发与内存模型对照，以及最容易踩中的迁移陷阱。"
sidebar:
  label: "D　从其他语言迁移"
  order: 24
---

如果你已经熟练掌握 Rust、Go、Zig 或 C++ 中的任意一门，掌握 Kova v0.5.0 通常只需要半天时间——真正需要调整的不是语法细节，而是**少量的核心心智模型**。本附录为你提供四门语言的速查对照与避坑清单。

---

## D.1 四语言核心维度总对照

| 维度 | Kova v0.5.0 | Rust | Go | Zig | C++20/23 |
| --- | --- | --- | --- | --- | --- |
| **内存管理** | 纯值默认 + `@unique` 线性所有权 + `ArenaMgr` + `destroy(move self)` | 所有权 + 借用检查 + 自动 `Drop` | 并发三色 GC | 显式 `Allocator` + `defer deinit` | RAII 析构 + 手动/智能指针 |
| **并发模型** | 无染色结构化并发（普通函数默认可挂起，`@no_suspend` 反向约束） | `async`/`await` 函数染色 + 第三方运行时 | 无染色 goroutine + channel + GC | 显式 I/O / 协程 | `std::thread` / 无栈协程（染色） |
| **泛型写法** | 方括号 `Vec[T]` | 尖括号 `Vec<T>`（turbofish `::<T>`） | 方括号 `[]T` / `Map[K, V]` | `comptime T: type` 函数返回类型 | 尖括号 `std::vector<T>` |
| **固定数组** | `[N]T`（如 `[16]u8`） | `[T; N]` | `[N]T` | `[N]T` | `std::array<T, N>` |
| **错误处理** | `Result[T, E]` + 后缀 `?` / `catch` / `orelse`（未观测报错 `E0711`） | `Result<T, E>` + `?` | 多返回值 `(T, error)` | 错误联合 `E!T` + `try` / `catch` | 异常 / `std::expected` |
| **元编程** | 受控 `comptime` + 确定性 `@derive` + 类型化 `@annotation` | 声明宏 + 过程宏（`proc-macro`） | `go generate` / 反射 | `comptime`（类型即一等值） | 模板 + `constexpr` + 预处理器 |
| **Trait 默认实现** | **禁止**（`E0723`，必须全部显式实现） | 支持默认方法体 | 接口无实现 | 无内建 trait | 虚函数默认实现 |
| **资源清理** | 显式 `defer x.destroy()` + `@unique` 编译期防遗漏 | 隐式作用域退出自动 `Drop` | `defer` + GC | `defer` / `errdefer` | 隐式析构函数 |

---

## D.2 如果你来自 Rust

### 立刻感到亲切的地方
- `struct`、`enum`（带载荷代数数据类型）、`trait`/`impl`、`Option[T]`、`Result[T, E]`、后缀 `?`、穷尽 `match`、无 GC 原生 LLVM 性能。
- `@repr(.c)`、`@must_use("...")`、`unsafe { ... }`。

### 必须切换的 5 个心智习惯

1. **丢掉 `async`/`await` 与 `tokio` 选择焦虑**：
   普通函数默认就可挂起；把同步锁临界区用 `{ ... }` 收窄，编译器会自动在该词法块启用局部 `@no_suspend`（持锁挂起直接报 `E0975`）。
2. **泛型用 `[T]`、固定数组用 `[N]T`**：
   写 `Vec[i64]` 而不是 `Vec<i64>`；写 `[64]u8` 而不是 `[u8; 64]`；彻底告别 `::<>` turbofish。
3. **没有隐式 `Drop`，清理全靠 `defer` + `destroy(move self)`**：
   Kova 刻意避免隐式析构带来的隐藏控制流。拥有堆内存或句柄的容器在创建后立刻写 `defer v.destroy()`；对于 `@unique` 类型，如果你忘了销毁或移交，编译器会直接报 `E0709`。
4. **Trait 没有默认方法体，也没有过程宏**：
   共享逻辑写成普通辅助函数由各 `impl` 显式调用；不要试图写 `proc-macro` 改写 AST，请用 `@derive`、`@annotation` 与 `comptime`。
5. **容量与失败所有权更严格**：
   `reserve(additional)` 传增量、`reserve_total(capacity)` 传总容量；有界或可失败插入返回 `Result[void, CapacityRejected[T]]`，失败时完整退还 `T`，不会像丢弃参数那样弄丢 `@unique` 所有权。

---

## D.3 如果你来自 Go

### 立刻感到亲切的地方
- **无染色并发**：像写 goroutine 一样在普通函数里直接收发 `Channel[T]` 与 `select`，没有任何 `async`/`await` 传染。
- **固定数组 `[N]T`、`defer` 与简洁的 `package` 导入**。
- **内置极速工具链与全局构建缓存**：`kova fmt`、`kova test`、`kova lint` 开箱即用，多 Worktree 共享全局 CAS。

### 必须切换的 5 个心智习惯

1. **没有 GC，也没有「随手 `go fn()` 孤儿协程」**：
   所有并发任务都应放进词法绑定的 `TaskScope.new(mgr, limit)` 并在退出前 `scope.join()`；没有隐藏的全局后台泄漏。
2. **错误不是「多返回值 + `if err != nil`」，而是 `Result[T, E]` + `?`**：
   并且**每一个 `Result` 都必须被显式观测**（`?`、`catch`、`match`），静默忽略会直接编译失败（`E0711`）。
3. **结构体默认按值传递且无隐式 `nil`**：
   可空性只能用 `Option[T]`（`Some(v)` / `None`）表达；大结构体传递请用 `ref`（否则会触发 `W1207`）。
4. **通道发送与容器销毁要显式负责**：
   `Channel[T].new(cap)` 必须由创建者 `defer ch.destroy()`；传输 `@unique` 资源时使用两阶段 `ch.reserve_deadline(limit)` 获取 `SendPermit[T]`，避免超时丢资源。
5. **用 `Deadline` 替代到处传 `context.Context`**：
   绝对单调 `std.time.Deadline` 透传全链路，不会因重试而超时漂移；能力依赖通过显式参数传递，而非往 `context.WithValue` 里塞无类型键值。

---

## D.4 如果你来自 Zig

### 立刻感到亲切的地方
- **`[N]T` 定长数组、`defer` / `errdefer`、`orelse` / `catch`、`comptime` 哲学**。
- **显式内存管理与 `ArenaMgr`**：默认 `new()` 零分配，`*_in(mgr)` 显式绑定内存管理器，所有隐式堆分配都受 `@no_alloc` 静态审查。
- **原生 C 互操作与清晰的内存布局控制**。

### 必须切换的 4 个心智习惯

1. **错误传播是后缀 `?`，不是前缀 `try`**：
   写 `let n = io.read_exact(r, buf)?` 而不是 `try io.read_exact(...)`；错误类型是显式泛型 `Result[T, E]` 而非 `E!T`（误写 `T ! E` 会报 `E0121`）。
2. **`comptime` 受控且不做「类型作为运行期风格返回值」的 duck-typing**：
   Kova 拥有显式声明的 `trait` 约束与参数化泛型 `fn foo[T: Eq](x: T)`，泛型错误在定义点与实例化点都清晰归因（`E0913`），且支持基于 `.bmeta` 的跨包接口摘要防火墙。
3. **内置高阶并发与持锁禁挂起静态护栏**：
   无需手搭事件循环，直接用 `std.task.TaskScope`、`Channel[T]` 与 `select`，编译器静态拦截跨挂起借用（`E0912`）与持锁挂起（`E0975`）。
4. **强约束的数值转换**：
   拒绝隐式窄化或变号转换（`E0973`）；无损拓宽用 `builtin.to[T](x)`，显式有损截断用 `builtin.lossy_to[T](x)`，位重解释用 `builtin.bitcast[T](x)`。

---

## D.5 如果你来自 C++

### 立刻感到亲切的地方
- **零成本 LLVM 23 原生代码质量**、确定性内存占用、`@repr(.c)` 精确布局、无 GC 停顿、`@export` + `kova emit-header` 一键产出标准 C99 头文件无缝集成进 CMake/Ninja。
- **AddressSanitizer / ThreadSanitizer** 与运行时内存消毒器开箱可用。

### 必须切换的 5 个心智习惯

1. **告别未定义行为（UB）大礼包、头文件包含地狱与预处理器宏**：
   没有 `#include` 文本拷贝重复解析，也没有隐式构造/拷贝构造/移动赋值运算符重载陷阱；条件编译用类型安全的 `@cfg`，代码生成用 `@derive` 与 `comptime`。
2. **默认不可变，没有隐式深拷贝与隐式析构**：
   普通纯值结构体按值拷贝，资源句柄必须标注 `@unique` 并通过 `move` 转移，清理用 `defer obj.destroy()` 显式书写，控制流 100% 肉眼可见。
3. **无异常（Exceptions），无 C++ 协程染色**：
   所有失败路径都是 `Result[T, E]` 返回值；不需要把函数拆成 `co_await` 状态机，也不用担心栈展开异常安全。
4. **无模块级可变全局状态（`E0213`）**：
   彻底消灭「静态初始化顺序惨案（Static Initialization Order Fiasco）」。
5. **显式数值转换与安全切片**：
   优先传 `[]u8` / `[]mut u8` 切片而非裸 `(T* ptr, size_t len)` 对；只在最窄的 `extern "C"` 适配层内使用 `unsafe` 与原始指针 `*T` / `*mut T`。
