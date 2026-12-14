---
title: "第 4 章：所有权与借用"
description: "在不写生命周期参数 'a 的前提下理解 Kova 的所有权与借用模型：纯值复制 vs @unique 移动，显式 move / ref / ref mut，以及与 Rust 的核心差异。"
---

## 本章目标

- **工程矛盾**：没有垃圾回收器（GC）的系统语言，必须在编译期回答“谁拥有资源、何时释放、谁能同时读写”；但一旦引入显式生命周期参数 `'a`，函数签名与结构体定义又会迅速膨胀。
- **前置依赖**：第 1–3 章（`let`/`mut`、函数、控制流、`@test`、`kova explain`）。
- **本章不变量**：任意 `@unique` 资源在任一时刻有且仅有一个所有者；资源被 `move` 后原绑定立即失效；同一对象在同一时刻满足“多读或单写”；所有借用视图只在当前调用作用域内有效，绝不逃逸存储。

---

## 为什么需要所有权

当一个对象背后绑定着堆内存、文件描述符或网络连接时，普通按值复制会直接引发灾难：

```text
let h1 = open_handle()
let h2 = h1           // 如果允许静默复制两个句柄
close(h1)             // 释放底层资源
read(h2)              // 悬垂访问（Use-After-Free）
close(h2)             // 重复释放（Double Free）
```

相反，如果忘记调用 `close(h1)`，资源就会永久泄漏。Kova 把**所有权**前置为语言的核心原语：让编译器在编译期保证每份资源始终只有一个所有者；一旦所有权未移出而离开作用域，编译器按 LIFO 顺序自动执行 `drop`，彻底杜绝泄漏与重复释放。

---

## 最小示例

先用最小的数据载体 `@unique struct Lease`（第 5 章会完整展开结构体，这里只需把它看作一个包装了 `id` 的资源句柄）来观察 Kova 的所有权转移与借用：

```kova
package ownership_demo

@unique
struct Lease {
    id: i64,
}

// 1. 只读借用（ref）：可读不可改，不夺走所有权
@pure
fn inspect_id(lease: ref Lease) -> i64 {
    return lease.id
}

// 2. 独占可变借用（ref mut）：可原地修改，不夺走所有权
fn renew_id(lease: ref mut Lease, next_id: i64) -> void {
    lease.id = next_id
}

// 3. 所有权转移（move）：接管并负责最终消费
@pure
fn close_lease(move lease: Lease) -> i64 {
    let Lease { id } = lease
    return id
}

@test("copy values vs @unique move and borrow")
fn test_ownership_and_borrowing() -> void {
    // 普通标量与非 @unique 纯值默认按值复制，原绑定继续有效
    let a: i64 = 42
    let b: i64 = a
    assert_eq(a + b, 84)

    // @unique 资源受唯一所有权约束
    let mut lease = Lease { id: 100 }
    assert_eq(inspect_id(lease), 100)

    // 临时借出修改权（调用点显式标明 mut）
    renew_id(mut lease, 200)
    assert_eq(inspect_id(lease), 200)

    // 显式转移所有权并消费
    let final_id = close_lease(move lease)
    assert_eq(final_id, 200)
}
```

运行 `kova test` 通过。注意调用点的视觉透明度：`inspect_id(lease)` 一眼看出只是只读观察，`renew_id(mut lease, 200)` 一眼看出可能被修改，`close_lease(move lease)` 一眼看出所有权在此结束。

---

## 编译器会拦截什么

### 拒绝 1：使用已被 `move` 转移的绑定（`E0208`）

在 `close_lease(move lease)` 之后尝试再读取 `lease`：

```kova
fn use_after_move() -> i64 {
    let lease = Lease { id: 1 }
    let _ = close_lease(move lease)
    return inspect_id(lease)
}
```

`kova check` 立即报错 **`E0208`**（使用已移动 Moved-From 绑定）。执行 `kova explain --diagnostic E0208` 可以确认：一旦绑定被 `move` 交出，该变量槽在当前作用域内即刻失效，任何后续读取都会在编译期被阻断，彻底消灭 Use-After-Free。

### 拒绝 2：把借用视图存入结构体（`E0901`）

```kova
struct BadHolder {
    borrowed: ref Lease,
}
```

`kova check` 直接报错 **`E0901`**（禁止存储借用视图）。执行 `kova explain --diagnostic E0901` 可见：`ref T` 与 `ref mut T` 只能作为函数调用期间的词法临时借用，不能带出作用域长期存储——正是这条规则让 Kova 不需要手写生命周期参数 `'a`。

---

## 工作原理与边界

### 1. 两类数据：纯值（Copy）vs 资源（`@unique`）

- **纯值类型**：所有标量（`i64`、`bool`、`f64`、`char`）、不可变 `String` 以及未标注 `@unique` 的普通结构体。它们不持有外部资源句柄，赋值与传参按值复制，原变量保持有效。
- **`@unique` 资源类型**：代表堆缓冲、文件句柄、锁令牌或业务凭证的仅移动（move-only）类型。编译器强制**单一所有权**：禁止隐式拷贝、禁止放入共享引用（`E0714`），所有权只能通过 `move` 显式移交。
- **作用域退出自动 `drop`**：当一个未被 `move` 走的 `@unique` 绑定离开词法作用域时——无论是正常到达函数末尾，还是中途提前返回——编译器都会按 **后进先出（LIFO）** 顺序自动调用其 `drop` 释放资源（与 Rust 的 `Drop` 一致）。如果该绑定已通过 `move` 移交给下游，原作用域则不会重复执行 `drop`。

如果一个 `let mut` 绑定被 `move` 走了，后续给它赋予一个新的有效值后，该变量槽会重新变为可用状态。

### 2. 三种传递模式一览

| 形态 | 参数写法 | 调用侧写法 | 读写权限 | 所有权变化 |
| --- | --- | --- | --- | --- |
| **所有权转移** | `move x: T` | 显式写 `move val` | 完全拥有，可移交或提前消费 | 移出原绑定（原绑定报 `E0208`，不再触发 `drop`） |
| **只读借用** | `x: ref T` | 传入绑定即可 | 只读，允许同时存在多个 `ref` | 保持在调用方 |
| **独占可变借用** | `x: ref mut T` | 显式写 `mut val` | 原地修改，同时只能有一个 `ref mut` | 保持在调用方 |

### 3. 为什么 Kova 不需要手写生命周期参数 `'a`？

Kova 遵守两条硬边界：

1. **多读或单写**：同一时刻对同一对象，要么有任意多个 `ref`，要么只有一个独占 `ref mut`，两者绝不可并存。
2. **借用视图不可持久化存储（`E0901`）**：`ref T` 与 `ref mut T` 只作为词法调用期间的临时参数视图存在，**不能**被塞进结构体字段里带出当前作用域。

正因为借用不能脱离词法调用栈存活，编译器无需让你在每个结构体和函数上标注 `'a`、`'b: 'a` 就能静态证明不存在悬垂引用。需要跨作用域长期持有数据时，直接移交所有权（`move`）即可。

---

## 与 Rust 的对比

如果你写过 Rust，会发现 Kova 的所有权与借用共享同一套无 GC 静态安全底座，同时在工程人体工学上做了四处刻意取舍：

- **共同点**：无 GC；资源遵循单一所有权与移动语义；借用严格执行“多读或单写（shared-read XOR exclusive-write）”别名规则；未移出的 `@unique` 资源在离开作用域时按 LIFO 顺序自动执行 `drop`（与 Rust 的 `Drop` 一致），正常退出与错误提前返回均不泄漏。
- **刻意不同的四点**：

| 维度 | Rust | Kova |
| --- | --- | --- |
| **复制与移动默认行为** | 结构体默认移动，需 `#[derive(Copy)]` 开启按值复制 | 普通纯值默认按值复制，只有资源类型通过 `@unique` 显式启用仅移动与自动 `drop` |
| **调用点显式性** | `f(x)` 可能是复制也可能是移动，需查类型是否实现 `Copy` | 转移写 `move x`、可变借用写 `mut x`、只读传 `x`，调用点一眼可辨 |
| **生命周期标注** | 结构体与函数签名需显式标注 `'a` 与生命周期约束 | **无 `'a` 标注**：借用仅限词法调用期，不可存入结构体（`E0901`） |
| **临时与错误路径清理** | 一次性收尾动作通常需手写自定义 `Drop` 守卫结构体 | 除 `@unique` 自动 `drop` 外，内置 `defer` 与 `errdefer`（第 8 章）处理临时动作与失败回滚 |

---

## 实践建议

| 推荐（Do） | 避免（Avoid） |
| --- | --- |
| 只需要读取数据时传 `ref T`，需要原地更新时传 `ref mut T` | 为了看一眼字段就把 `@unique` 对象 `move` 进去再 `return move` 出来 |
| 只有真正代表资源或不可伪造凭证的类型才加 `@unique` | 给纯数值坐标、配置参数也盲目加上 `@unique` |
| 用 `move` 明确表达“从这一行起，清理责任归下游” | 试图把 `ref` 引用存进长期对象字段（会触发 `E0901`） |
| 在同一作用域内尽早结束 `ref mut` 使用，再发起新的只读借用 | 同时向同一函数传入同一变量的只读视图与可变视图 |
