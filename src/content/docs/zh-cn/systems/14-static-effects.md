---
title: "静态效应与实时约束"
description: "理解 Kova 的静态效应系统：@pure、@no_alloc、@no_suspend、@io 的编译期传递校验，@sync_lock_guard 与 E0975 持锁挂起防护，以及 @must_use。"
sidebar:
  order: 14
  label: "静态效应与约束"
---

无染色并发降低了日常异步编程的心智负担，但在系统底层，开发者仍然需要**绝对的静态保证**：中断处理函数和音频回调不能分配内存，实时解析器不能触发协程挂起，持有同步锁期间绝不能跨挂起点让出执行权。Kova 通过**静态效应注解（Static Effects）**在编译期而非运行时验证这些约束。

---

## 1. 四大核心静态效应

Kova 在函数签名与函数类型（`fn_type`）上支持四类静态效应注解：

| 效应注解 | 静态保证 | 违例场景示例 |
| :--- | :--- | :--- |
| `@pure` | 无可观测副作用（不写全局状态、不执行 I/O、不调用非 `@pure` 函数） | 在 `@pure` 函数中写文件或调用 `@io` 函数 |
| `@no_alloc` | 禁止隐式堆分配与触发全局分配器 | 在 `@no_alloc` 函数中构造动态扩容集合或调用可分配函数 |
| `@no_suspend` | 禁止任何协作式挂起操作 | 在 `@no_suspend` 函数中调用 `select`、通道阻塞收发或未标记 `@no_suspend` 的外调 |
| `@io` | 显式声明执行外部 I/O 操作 | 在架构审计或效应 diff 中识别 I/O 边界 |

效应检查是**可传递（Transitive）**的：若 `f()` 标记了 `@no_alloc` 和 `@no_suspend`，它调用的所有子函数也必须满足相应效应，否则编译器直接在调用点给出精确诊断。

```kova
@pure
@no_alloc
@no_suspend
fn clamp_i64(value: i64, low: i64, high: i64) -> i64 {
    if value < low { return low }
    if value > high { return high }
    return value
}
```

### 与 `std.alloc` 的配合

在 `@no_alloc` 函数中如果仍需要临时缓冲区，可以使用 `std.alloc.FixedBufferAllocator` 在栈上或预先预留的固定数组中分配，因为 `FixedBufferAllocator.new()` 与 `Layout.new()` 本身均带有 `@pure @no_alloc` 保证，不会触及堆分配器。

---

## 2. 持锁挂起防护：`@sync_lock_guard` 与 `E0975`

并发程序中最隐蔽的死锁之一是**“持锁挂起”**：协程 A 获取了互斥锁或读写锁后，在释放锁之前调用了会挂起的 RPC 或通道操作；调度器切换去运行协程 B，而协程 B 也尝试获取同一把锁，导致两个任务甚至整个工作线程永久卡死。

Kova 在编译器层面彻底根除了这类问题：

1. 标准库同步锁守卫（如 `SyncRwLockWriteGuard`、`ReadGuard`、`WriteGuard`）标注了 `@sync_lock_guard`。
2. 只要一个 `@sync_lock_guard` 值在当前词法/控制流作用域内处于**存活（live）**状态，编译器就会自动对该区域施加**局部 `@no_suspend` 约束**。
3. 若在守卫释放前调用任何可能挂起的函数，编译器立即报错 **`E0975`**（*"A sync_lock_guard must not be live across a potentially suspending call."*）。

```kova
// 错误示例：持锁期间调用可能挂起的函数会触发 E0975
// {
//     let guard = lock.write()
//     let _ = fetch_remote_config() // <-- E0975!
// }

// 正确做法：缩小锁作用域，或先消费/释放守卫再挂起
fn update_and_sync(guard_active: bool) -> void {
    // 在临界区内仅更新内存状态，随后立即释放守卫
    // 离开临界区后再发起网络请求
    let _ = guard_active
}
```

:::tip[条件分支中的路径敏感检查]
Kova 的守卫存活分析是路径敏感的（Path-sensitive）：如果你在 `if` 分支释放了锁守卫，而在 `else` 分支忘记释放，后续的挂起点依然会精准报出 `E0975`，直到所有控制流汇聚路径都确保守卫已消费为止。你还可以用 `kova check --format=agent --explain-trace=E0975` 查看完整的违例调用链。
:::

---

## 3. `@must_use`：防止静默丢弃关键返回值

在系统编程中，忽略 `Result`、锁定令牌（如 `ByteBoundedChannel.reserve` 返回的 `ByteReservation`）或重要状态返回值往往意味着埋下资源泄漏或静默失败的隐患。

使用 `@must_use` 标注函数、结构体或枚举后，如果调用方既没有绑定返回值也没有显式忽略（`let _ = ...`），编译器会发出告警/错误：

```kova
@must_use("must check or propagate validation result")
fn validate_checksum(crc: u32, expected: u32) -> bool {
    return crc == expected
}

fn verify() -> void {
    // 显式消费或判断返回值
    if !validate_checksum(0x1234, 0x1234) {
        return
    }
}
```

---

## 4. 效应差异审计：`kova diff effects`

当重构底层热路径时，如何确认某个 PR 没有悄悄引入新的堆分配或挂起点？Kova 工具链内置了效应对比命令：

```sh
kova check --emit-analysis before.analysis.json src/
# 修改代码后
kova check --emit-analysis after.analysis.json src/
kova diff effects before.analysis.json after.analysis.json
```

`kova diff effects` 会精确列出哪些函数新增或移除了 `@pure`、`@no_alloc`、`@no_suspend`、`@io` 效应，让性能与实时性回归在 CI 阶段无所遁形。

---

## 下一步

- 下一章：[最小 unsafe、FFI 互操作与多目标编译](../15-unsafe-ffi-targets/) —— 探索 `unsafe` 边界、`@repr`、`extern "C"`、`kova bindgen`、`kova emit-header` 以及 Wasm/裸机目标。
