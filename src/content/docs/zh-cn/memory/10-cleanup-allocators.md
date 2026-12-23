---
title: "清理契约与三级内存模型"
description: "掌握 defer 与 errdefer 的精确执行语义、destroy(move self) 清理契约，以及从 ArenaMgr 作用域到 std.alloc 字节分配器的三级内存架构。"
sidebar:
  order: 10
  label: "清理与分配器"
---

系统编程中，内存与资源管理的核心难题不在于“如何分配”，而在于**“在正常返回、早退分支和错误路径交织时，如何保证零泄漏且零重复释放”**。Kova 将确定性清理语法（`defer` / `errdefer`）与清晰的三级内存架构结合起来，让大多数业务代码完全无需手动计算字节偏移，同时保留对底层布局与分配策略的完全控制。

---

## 1. `defer` 与 `errdefer`：作用域清理契约

### `defer`：离开作用域必执行

`defer` 将一条语句或代码块注册为当前词法作用域的退出清理动作。无论函数是通过正常 `return`、条件早退还是 `?` 传播退出，已注册的 `defer` 都会按**后进先出（LIFO）**顺序执行：

```kova
import std.mem.{ArenaMgr}

fn process_batch() -> i64 {
    let arena = ArenaMgr.new(64 * 1024)
    defer arena.destroy()

    let live = with (mem: arena) {
        // 在此作用域内的临时分配均绑定到 arena
        42
    }
    return live
}
```

### `errdefer`：仅在错误路径执行

在多步初始化场景中，若第 1 步成功、第 2 步失败，第 1 步分配的资源需要回滚；而一旦全部成功，资源则应移交给调用方。`errdefer` 专为此而生——**只有当函数返回 `Err(...)` 时才会触发**，正常返回 `Ok(...)` 时自动跳过。

```kova
import std.err.{AnyError}

struct ChannelPair {
    tx_id: i64,
    rx_id: i64,
}

fn open_pair(fail_second: bool) -> Result[ChannelPair, AnyError] {
    let tx_id = 101
    let mut tx_released = false
    errdefer {
        if !tx_released {
            // 仅在后续步骤返回 Err 时执行回滚清理
            tx_released = true
        }
    }

    if fail_second {
        return Err(AnyError.coded("INIT_FAIL", "failed to initialize rx endpoint"))
    }

    return Ok(ChannelPair { tx_id: tx_id, rx_id: 202 })
}
```

:::caution[`errdefer` 的返回类型约束]
`errdefer` 只能出现在返回 `Result[T, E]` 的函数中。若在返回 `Option[T]` 或普通值的函数中使用 `errdefer`，编译器会直接报错拒绝，避免产生歧义的“失败”语义。
:::

---

## 2. 所有权与 `Drop` 清理契约

Kova 标准库中持有资源的 `@unique` 类型通过 `impl Drop` 在作用域退出时自动清理。需要提前结束生命周期时，仍可调用消费式 `destroy(move self)` 或 `close(move self)`：

- `ArenaMgr.destroy(self) -> void`
- `AnyError`：`@unique` + `impl Drop`
- `TaskScope`：`@unique` + `impl Drop`
- `Channel`：通道本身没有 `Drop`，由拥有者消费式 `close(move self)` / `destroy(move self)`，通常配合 `defer channel.destroy()`
- `ByteBoundedChannel`：通道本身没有 `Drop`，由拥有者调用 `destroy(move self)` 释放。其 `ByteReservation` 实现 `Drop`，会自动释放未提交的预留

对于仍由调用方负责的资源，将 `destroy` 与 `defer` 紧邻资源创建处成对编写。`@unique` 类型则由编译器根据所有权在作用域退出时调用 `Drop`：

```kova
import std.collections.{Vec}

fn collect_ids() -> i64 {
    let mut ids = Vec[i64].new()
    defer ids.drop()

    ids.push(1)
    ids.push(2)
    ids.push(3)
    return ids.len()
}
```

---

## 3. 三级内存架构

Kova 把内存管理划分为三个职责分明的层级，按需逐层下探：

| 层级 | 核心抽象 | 适用场景 | 生命周期模型 |
| :--- | :--- | :--- | :--- |
| **Tier 1：作用域 Arena** | `ArenaMgr` + `with (mem: arena)` | 请求处理、编译器 Pass、批处理循环 | 随 `arena.destroy()` 整块回收，零逐个释放开销 |
| **Tier 2：受管容器与引用** | `Vec[T]`、`ArenaRef[T]` | 动态集合、跨局部帧传递的受控对象 | 显式 `drop()` / 借用检查 |
| **Tier 3：字节级分配器** | `std.alloc`（`Allocator`、`Layout`） | `@no_alloc` 嵌入式缓冲、自定义内存池、OOM 故障注入测试 | 手动按 `Layout` 分配与归还 |

### Tier 1：`ArenaMgr` 与 `with (mem: ...)`

`ArenaMgr` 管理带有硬性字节预算（`ByteSize` / `i64`）的内存区域。通过 `with (mem: arena) { ... }`，你可以将代码块内的隐式临时分配重定向到指定 Arena：

```kova
import std.mem.{ArenaMgr}

fn parse_request(payload: String) -> i64 {
    let scratch = ArenaMgr.new(1024 * 1024)
    defer scratch.destroy()

    let score = with (mem: scratch) {
        // 复杂解析与临时字符串拼接在此完成
        payload.len()
    }
    // 离开 with 块后，可通过 scratch.used() / scratch.live() 观测水位
    return score
}
```

:::tip[消除循环尾部延迟抖动]
在高频循环内部直接触发全局分配容易导致尾部延迟抖动（编译器静态检查 `W1201` 也会主动提示）。将 `ArenaMgr` 提升到循环外或在每次迭代绑定局部 `with (mem: scratch)`，即可在毫秒级完成整批回收。
:::

### Tier 3：`std.alloc` 底层分配器

当编写 `@no_alloc` 代码、内核/驱动数据结构或需要确定性测试内存耗尽（OOM）恢复逻辑时，可以使用 `std.alloc`：

- **`Layout`**：描述对齐与字节大小（`Layout.new(size, align)`），内置 `is_valid()`（校验 2 的幂对齐且无溢出）与 `aligned_size()`。
- **`Allocator` trait**：定义 `alloc(mut self, layout: Layout) -> Result[i64, AllocErr]` 与 `free(mut self, ptr: i64, layout: Layout) -> void`。
- **内置实现**：
  - `SystemAllocator`：封装宿主系统分配器；
  - `FixedBufferAllocator`：在自身内嵌固定缓冲区上做 bump 分配，**完全可用于 `@no_alloc` 上下文**；
  - `FaultInjectAllocator`：人为注入 `AllocErr.OutOfMemory` / `AllocErr.BudgetExceeded`，用于验证系统在极端内存压力下的恢复路径。

```kova
import std.alloc.{Layout, AllocErr, FixedBufferAllocator}

@no_alloc
fn check_layout() -> bool {
    let layout = Layout.new(64, 16)
    return layout.is_valid() && layout.aligned_size() == 64
}
```

---

## 下一步

- 下一章：[错误设计与恢复策略](../11-error-design/) —— 学习 `Result` 传播操作符、`std.err` 冷错误包、调用点追踪与敏感字段脱敏。
