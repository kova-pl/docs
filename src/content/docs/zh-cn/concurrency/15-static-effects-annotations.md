---
title: "第 15 章：静态效应与 18 个公开注解"
description: "掌握 Kova 的静态效应约束（@pure、@no_alloc、@no_suspend、@io）、@unique 线性资源权威、持锁区间自动局部 @no_suspend 护栏（E0975），以及 18/18 公开注解预算冻结设计。"
sidebar:
  label: "15　静态效应与注解"
  order: 15
---

第 14 章介绍了 Kova 如何通过「默认可挂起 + `@no_suspend` 反向约束」消灭函数染色。这实际上是 Kova 更宏大的设计哲学的一个切面：**基于反向否定契约的静态效应系统（Static Effect Constraints）**，以及**严格冻结在 18/18 预算内的公开注解表**。

在许多语言里，注解（Annotation / Attribute）会随着版本演进无节制膨胀到上百个，形成一套比核心语法还复杂的隐式元语言。Kova v0.5.0 刻意反其道而行之：**面向应用源码的内置公开注解被硬性冻结为恰好 18 个**。编译器内部、标准库与运行时保留的实现注解不向应用层开放（外部误用会直接报 `E0920` / `E0928`），确保语言表面长期保持小巧、稳定、易于人类和 Agent 完整记忆。

---

## 15.1 四大效应注解与规范排序

Kova 的函数效应注解共有 4 个，对应 4 条正交的静态契约：

| 注解 | 适用目标 | 静态保证 | 违反错误码 |
| --- | --- | --- | --- |
| `@pure` | `fn`、函数类型 `fn(...) -> ...` | 无可观测副作用（不得执行 I/O、不得读取可变外部状态或隐式环境） | `E0209` |
| `@no_alloc` | `fn`、函数类型 | 函数体及全部可达被调函数绝不触发堆分配 | `E0219` |
| `@no_suspend` | `fn`、函数类型 | 函数体及全部可达被调函数绝不挂起（不得等待通道、定时器、阻塞式协程 I/O 等） | `E0220` |
| `@io` | `fn` | 显式声明该函数执行 I/O 操作（与 `@pure` 互斥，同时书写报 `E0802`） | `E0802` |

### 规范格式化顺序

`kova fmt` 依据编译器内部的 `effect_modifier_rank` 固定效应注解的排列顺序：

1. `@pure`（rank 1）
2. `@no_alloc`（rank 2）
3. `@no_suspend`（rank 3）
4. `@io`（rank 4）

```kova
@pure
@no_alloc
@no_suspend
pub fn crc32_step(acc: u32, byte: u8) -> u32 {
    let mut x = acc ^ builtin.to[u32](byte)
    for _ in 0..8 {
        let mask = 0u32.wrapping_sub(x & 1)
        x = (x >> 1) ^ (0xEDB88320 & mask)
    }
    return x
}
```

### 静态传播与调用链归因

Kova 的效应检查不是「浅层文本扫描」，而是**跨函数、跨模块的完整调用图验证**（函数效应摘要会被写入 `.bmeta` 二进制元数据中）：

- 若 `@no_alloc` 函数 `parse_header` 调用了 `helper_a`，`helper_a` 又调用了内部执行 `Vec.push` 扩容的 `helper_b`，编译器会在编译期直接拒绝并报错 `E0219`，同时给出完整的违规调用链 `parse_header -> helper_a -> helper_b`。
- 若 `@no_suspend` 函数通过任何间接路径触达可挂起调用，编译器报 `E0220` 并展示完整的挂起调用链。
- 当你在 `kova check --format=agent` 下排查时，还可以用 `--explain-trace=E0220` 按需展开整条违规调用栈，而不必在第一轮就淹没在长文本里。

### 函数类型上的效应约束

`@pure`、`@no_alloc` 与 `@no_suspend` 不仅能修饰函数声明，还能直接修饰**回调参数的函数类型**。例如 `std.task.TaskMgr.offload_cpu` 的签名：

```kova
pub fn offload_cpu[T](self, body: @no_suspend fn() -> T) -> Result[T, SpawnErr]
```

因为 `offload_cpu` 在独立的 OS 线程池中运行，回调绝不能尝试向虚拟线程调度器挂起；把 `@no_suspend` 写在函数类型上，任何试图传入可挂起闭包的调用都会在编译期被拦下。

同样，如果某个低延迟解析框架要求外部回调零堆分配，只需写：

```kova
@no_alloc
@no_suspend
pub fn scan_tokens(buf: []u8, on_token: @no_alloc @no_suspend fn(i64, i64) -> void) -> i64 {
    let mut count: i64 = 0
    let mut i: i64 = 0
    while i < buf.len() {
        if buf[i] != 32 {
            let start = i
            while i < buf.len() && buf[i] != 32 {
                i += 1
            }
            on_token(start, i)
            count += 1
        } else {
            i += 1
        }
    }
    return count
}
```

:::note[为什么没有手写「四维参数注解」？]
Kova 的语言负向不变量明确禁止在参数声明上引入复杂的手写多维效应/生命周期矩阵注解。参数只表达普通类型、所有权（`mut` / `move` / `ref`）与函数类型上的精简效应约束；其余过程间分析事实由编译器自动推导并固化在 `.bmeta` 中。
:::

---

## 15.2 持锁区间自动局部 `@no_suspend` 护栏（`E0975`）

在无染色并发模型里，开发者最担心的问题只有一个：**「如果我在持有同步互斥锁（Mutex Guard）期间，不小心调用了一个会挂起的函数，会不会导致整个工作线程死锁？」**

在 Go 里，这是一个经典的运行时线上死锁事故（只有在压测或生产流量下才会暴露）。在 Rust 的 `async` 世界里，它靠 `!Send` 守卫跨越 `.await` 间接报错，但如果是非多线程执行器或者局部同步锁，依然容易踩坑。

Kova 通过编译器内置的词法级持锁活跃区间追踪器（`sema_lock_guard`）彻底解决了这个问题——**零运行时开销，纯编译期拦截**：

1. **自动激活局部 `@no_suspend`**：每当当前词法块内获取了一个同步锁守卫（标准库中标注了内部属性 `@sync_lock_guard` 的守卫类型），编译器自动在当前词法区间内激活局部 `@no_suspend` 约束，无需把整个外层函数都标记为 `@no_suspend`。
2. **任何可能挂起或效应未知的调用都会触发 `E0975`**：在守卫仍然存活的语句范围内，如果调用了可挂起函数（或静态效应未知的间接调用，`Unknown != No`），编译器立即报错 `E0975`，并精确指出：
   - 持有的锁守卫变量名与类型；
   - 冲突的挂起调用位置；
   - 完整的挂起传播链（`suspend chain`）。
3. **精确退场解除约束**：一旦离开持锁的词法块，或通过显式提前释放（`unlock` / `destroy(move guard)`）终结守卫的生命周期，局部 `@no_suspend` 约束立即解除；同一个函数后续的挂起调用完全合法，绝无误报。

```kova
// 概念示例：把临界区收窄到最小词法块，离开块后即可安全挂起
pub fn update_and_notify(mu: SyncMutex[i64], out: Channel[i64], delta: i64) -> Result[void, SyncErr] {
    let mut snapshot: i64 = 0
    {
        let mut guard = mu.lock()
        // ↓ 此区间自动处于局部 @no_suspend 护栏之下
        // 若在这里误写 `out.send(...)`，编译期直接报 E0975！
        snapshot = guard.get() + delta
        guard.set(snapshot)
        // ↑ 离开词法块，guard 释放，局部 @no_suspend 解除
    }

    // 锁已释放，安全挂起发送到通道
    out.send(snapshot)?
    return Ok(void)
}
```

这一机制将无染色并发的最大隐患消灭在编译期：函数依然保持干净无染色，而同步锁临界区却获得了与静态效应系统同等强度的安全保证。

---

## 15.3 `@unique`：线性资源与能力权威

在 Kova 中，普通 `struct` 和 `enum` 默认都是**纯值（Pure Value）**——旧版中的 `@value` 注解已正式退役（误用报 `E0700`）。

当某个结构体代表一项不可复制的系统资源或能力权威（例如文件描述符、预留槽位 `SendPermit[T]`、任务许可 `SpawnPermit[Payload]`、数据库事务句柄或内存所有权句柄）时，必须标注 `@unique`：

```kova
@unique
@must_use("commit or rollback the transaction")
pub struct TxHandle {
    id: i64,
}

impl TxHandle {
    pub fn commit(move self) -> void {
        let TxHandle { id: _ } = move self
        // 提交并消费所有权
    }

    pub fn destroy(move self) -> void {
        let TxHandle { id: _ } = move self
        // 回滚并消费所有权
    }
}
```

`@unique` 带来的编译期线性保证：

- **禁止隐式拷贝**：所有权只能通过 `move` 转移，源绑定移动后不可再读取（`E0208`）。
- **禁止静默丢弃**：一个活跃的 `@unique` 值在作用域结束前必须被显式消费（移交给另一个所有者、解构或传给 `destroy(move self)`），否则触发 `E0709`。
- **禁止偷渡到共享引用背后**：不能把 `@unique` 资源放进不可变共享引用后绕过唯一性（`E0714`），也不能从非自有位置移出（`E0713`）。
- **私有字段 ≠ 权威，只有 `@unique` 携带权威**：在 Kova 的安全模型中，普通纯值类型的私有字段仅保护数据不变式，值拷贝后依然有效；真正的资源操作权威由 `@unique` 线性句柄携带，应用函数通过显式参数接收能力，而非伪造值字段或读取隐式全局上下文（旧版 `@context_value` 已退役，报 `E0702`）。

---

## 15.4 18/18 公开注解预算冻结

Kova v0.5.0 将应用代码可用的内置注解严格冻结为 **18 个**，按职责分为五大类：

| 类别 | 公开注解（共 18 个） | 核心职责 |
| --- | --- | --- |
| **静态效应（4）** | `@pure`、`@no_alloc`、`@no_suspend`、`@io` | 静态验证副作用、堆分配、挂起与 I/O 边界 |
| **所有权与 ABI 布局（3）** | `@unique`、`@repr`、`@export` | 线性资源所有权、内存布局（`.c`/`.packed`/`.transparent`/整数判别式/对齐）、C ABI 符号导出 |
| **元编程与条件编译（4）** | `@derive`、`@annotation`、`@cfg`、`@json` | 确定性 trait/配方代码生成、用户类型化注解模式、目标平台条件编译、JSON 线协议配置 |
| **策略、契约与优化提示（6）** | `@allow`、`@expect`、`@deny`、`@must_use`、`@deprecated`、`@hot` | Lint 治理（强制带 `reason:`）、未使用返回值检查、废弃迁移警告、热点路径优化与性能 Lint 联动 |
| **测试发现（1）** | `@test` | 注册单元测试函数（支持显示名与 `todo: "原因"` 预期失败标记） |

:::tip[统一的命名参数语法：`key: value`]
所有注解的命名参数统一使用**冒号 `key: value`**，不再使用等号 `key = value`。例如：
- `@allow(W1201, reason: "startup one-time table initialization")`
- `@expect(must_use, reason: "exercising the discard path")`
- `@cfg(target_os: "linux", target_arch: "x86_64")`
- `@deprecated(since: "0.5.0", note: "use reserve_total", replace_with: "reserve_total")`
- `@repr(.c, align: 64)`
:::

### 为什么 `@allow` 与 `@expect` 强制要求 `reason:`？

在 Kova 中，写一个光秃秃的 `@allow(must_use)` 是**不会生效的**——编译器直接报 `E0805`（或针对 `@allow(experimental)` 报 `W1205`），要求提供非空的 `reason: "..."` 字符串。

- **`@allow(rule, reason: "...")`**：在当前作用域静默一条 Lint 警告，并把理由固化进代码评审与审计追踪中。
- **`@expect(rule, reason: "...")`**：比 `@allow` 更严谨——它声明「此处预期会触发该 Lint，并且应当抑制它」；一旦日后代码修改导致该 Lint **不再触发**，编译器会反过来告警 `unfulfilled_expect`，提醒你清理已经过期的豁免注解！
- **`@deny(rule)`**：把匹配的 Lint 警告提升为硬编译错误（`E0809`）。
- **硬语言错误不可被策略豁免**：任何 `E0xxx` 硬错误都不能用 `@allow` 或 `@expect` 绕过（尝试这样做会报 `E0807`）。

### 为什么保持 18/18 预算冻结？

编译器、标准库与运行时内部确实存在少量实现专用注解（如 `@experimental`、`@internal`、`@sync_lock_guard`、`@thread_local`、`@no_sanitize`、`@doc(hidden)` 等），但它们严格限定在官方分发包中，对应用代码关闭（`E0920` / `E0928`）。这种「核心 18 项公开 + 应用可扩展 `@annotation`」的分层策略，使得：

1. 开发者与 AI Agent 只需掌握一张 18 行的速查表即可读懂任何 Kova 项目的注解语义（完整参考见附录 B）；
2. 团队或框架专属的元信息（如路由、ORM 列映射、权限标签）无需污染语言核心关键字，统一通过下一章的 `@annotation` 类型化模式来声明。

---

## 本章小结

- `@pure`、`@no_alloc`、`@no_suspend`、`@io` 构成了 Kova 简洁而可跨模块静态验证的效应约束体系，并可直接约束高阶回调函数类型。
- 持有同步锁守卫时，编译器通过词法活跃区间追踪自动激活局部 `@no_suspend` 护栏，在编译期用 `E0975` 彻底拦截持锁挂起死锁。
- `@unique` 把不可复制的线性资源与能力权威编码进类型系统，杜绝隐式拷贝与静默泄漏。
- 18/18 公开注解预算冻结和强制 `reason:` 策略，保持了语言表面的克制与审计透明度。下一章我们将学习 `comptime`、`@derive` 与用户自定义 `@annotation` 模式。
