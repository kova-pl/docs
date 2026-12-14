---
title: "第 4 章：仿射所有权与四态借用"
description: "在不写生命周期参数 'a 的前提下理解 Kova 的仿射所有权模型：纯值复制 vs @unique 线性移动，显式 move，以及 ref / ref mut / ref frozen 四态访问边界。"
---

## 契约导言

- **工程矛盾**：没有垃圾回收器（GC）的系统语言，必须在编译期回答“谁拥有资源、何时释放、谁能同时读写”；但一旦引入显式生命周期参数 `'a`，函数签名与结构体定义又会迅速膨胀。
- **前置依赖**：第 1–3 章（`let`/`mut`、函数、控制流、`@test`、`kova explain`）。
- **本章不变量**：任意 `@unique` 资源在任一时刻有且仅有一个所有者；资源被 `move` 后原绑定立即失效；同一对象在同一时刻满足“多读或单写”；所有借用视图只在当前调用作用域内有效，绝不逃逸存储。

---

## 痛点现场

当一个对象背后绑定着堆内存、文件描述符或网络连接时，普通按值复制会直接引发灾难：

```text
let h1 = open_handle()
let h2 = h1           // 如果允许静默复制两个句柄
close(h1)             // 释放底层资源
read(h2)              // 悬垂访问（Use-After-Free）
close(h2)             // 重复释放（Double Free）
```

相反，如果忘记调用 `close(h1)`，资源就会永久泄漏。Kova 把**所有权**前置为语言的核心原语：让编译器在编译期证明每份资源**恰好被消费一次**，且所有访问都落在合法边界内。

---

## 最小可运行真相

先用最小的数据载体 `@unique struct Lease`（第 5 章会完整展开结构体，这里只需把它看作一个包装了 `id` 的资源句柄）来观察 Kova 的四态访问：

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

// 3. 深度不可变冻结借用（ref frozen）：保证整棵对象图只读
@pure
fn audit_frozen(lease: ref frozen Lease) -> i64 {
    return lease.id
}

// 4. 所有权转移（move）：接管并负责最终消费
@pure
fn close_lease(move lease: Lease) -> i64 {
    let Lease { id } = lease
    return id
}

@test("copy values vs affine @unique move and borrow")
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

## 故意触发一次编译器拒绝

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

### 拒绝 2：离开作用域前遗漏消费 `@unique` 资源（`E0709`）

```kova
fn leaked_lease() -> void {
    let lease = Lease { id: 7 }
    let _ = inspect_id(lease)
}
```

`kova check` 报错 **`E0709`**（活跃 `@unique` 资源未消费）。因为 `Lease` 标注了 `@unique`，编译器拒绝让你在函数末尾静默丢弃它——你必须显式 `move` 给下游函数、返回给调用方，或解构消费它。

---

## 心智模型与机制边界

### 1. 两类数据：纯值（Copy）vs 资源（`@unique`）

- **纯值类型**：所有标量（`i64`、`bool`、`f64`、`char`）、不可变 `String` 以及未标注 `@unique` 的普通结构体。它们不持有外部资源句柄，赋值与传参按值复制，原变量保持有效。
- **`@unique` 线性资源**：代表堆缓冲、文件句柄、锁令牌或业务凭证的类型。编译器强制**唯一所有权**：禁止隐式拷贝、禁止静默丢弃（`E0709`）、禁止放入共享引用（`E0714`），只能通过 `move` 显式移交。

如果一个 `let mut` 绑定被 `move` 走了，后续给它赋予一个新的有效值后，该变量槽会重新变为可用状态。

### 2. 四态访问模型一览

| 形态 | 参数写法 | 调用侧语义 | 读写权限 | 所有权变化 |
| --- | --- | --- | --- | --- |
| **所有权转移** | `move x: T` | 显式写 `move val` | 完全拥有，可消费/销毁 | 移出原绑定（原绑定报 `E0208`） |
| **只读借用** | `x: ref T` | 传入绑定即可 | 只读，允许同时存在多个 `ref` | 保持在调用方 |
| **独占可变借用** | `x: ref mut T` | 显式写 `mut val` | 原地修改，同时只能有一个 `ref mut` | 保持在调用方 |
| **冻结借用** | `x: ref frozen T` | 传给只读共享边界 | 深度只读（含所有嵌套字段） | 保持在调用方 |

### 3. 为什么 Kova 不需要手写生命周期参数 `'a`？

Kova 遵守两条硬边界：

1. **多读或单写**：同一时刻对同一对象，要么有任意多个 `ref`（或 `ref frozen`），要么只有一个独占 `ref mut`，两者绝不可并存。
2. **借用视图不可持久化存储（`E0901`）**：`ref T`、`ref mut T` 与 `ref frozen T` 只作为词法调用期间的临时参数视图存在，**不能**被塞进结构体字段里带出当前作用域。

正因为借用不能脱离词法调用栈存活，编译器无需让你在每个结构体和函数上标注 `'a`、`'b: 'a` 就能静态证明不存在悬垂引用。需要跨作用域长期持有数据时，直接移交所有权（`move`）即可。

---

## 权衡与惯用写法

| 推荐（Do） | 避免（Avoid） |
| --- | --- |
| 只需要读取数据时传 `ref T`，需要原地更新时传 `ref mut T` | 为了看一眼字段就把 `@unique` 对象 `move` 进去再 `return move` 出来 |
| 只有真正代表资源或不可伪造凭证的类型才加 `@unique` | 给纯数值坐标、配置参数也盲目加上 `@unique` |
| 用 `move` 明确表达“从这一行起，清理责任归下游” | 试图把 `ref` 引用存进长期对象字段（会触发 `E0901`） |
| 在同一作用域内尽早结束 `ref mut` 使用，再发起新的只读借用 | 同时向同一函数传入同一变量的只读视图与可变视图 |

---

## 小结与微验证

- **核心结论**：Kova 用“纯值默认复制 + `@unique` 显式 `move` + 词法作用域四态借用（`move`/`ref`/`ref mut`/`ref frozen`）”替代了 GC 与 `'a` 生命周期标注，用 `E0208`、`E0709`、`E0901` 锁死内存与资源边界。

**微验证题**：

1. 在 `test_ownership_and_borrowing` 中，如果把 `let mut lease = Lease { id: 100 }` 改成 `let lease = Lease { id: 100 }`，哪一行会编译失败？会触发什么错误码？
2. 为什么 Kova 禁止将 `ref T` 作为字段存储在结构体中（`E0901`），这一限制换来了什么工程收益？
