---
title: "第 5 章：结构体与方法接收者"
description: "学习 Kova 的结构体定义、具名构造与展开更新、私有字段不变量、透明 type 别名，以及建立在第 4 章所有权模型之上的 self / mut self / move self 方法接收者。"
---

## 契约导言

- **工程矛盾**：零散的原始标量传参既容易把参数顺序传反，也无法把数据不变量和操作权限绑定在类型边界上；而传统面向对象的继承树又会把内存布局与行为纠缠在一起。
- **前置依赖**：第 1–4 章（绑定可变性、标量、函数、仿射所有权与 `move`/`ref`/`ref mut`）。
- **本章不变量**：数据布局由 `struct` 声明，行为由 `impl` 附着；每一个方法接收者（`self` / `mut self` / `move self`）都在签名上直接声明其对调用方绑定的借用或所有权消费契约。

---

## 痛点现场

假设一个重试策略需要传递“最大尝试次数”和“退避毫秒数”两个整数：

```text
retry_request(50, 3)   // 到底是重试 50 次间隔 3ms，还是重试 3 次间隔 50ms？
```

位置参数在重构字段顺序时极其脆弱。同时，如果一个代表活跃会话的对象允许在关闭之后继续调用写入方法，运行期崩溃就只是时间问题。Kova 用具名 `struct`、私有字段不变量与三态 `impl` 接收者一次性封死这两类缺陷。

---

## 最小可运行真相

```kova
package structs_demo

pub type Millis = i64

pub const DEFAULT_MAX_ATTEMPTS: i64 = 3

pub struct RetryPolicy {
    pub max_attempts: i64 = DEFAULT_MAX_ATTEMPTS,
    pub backoff_ms: Millis = 50,
}

@unique
pub struct Session {
    id: i64,
    bytes_sent: i64,
}

impl Session {
    // 1. 关联函数（无 self）：通过 Session.open(...) 调用
    @pure
    pub fn open(id: i64) -> Session {
        return Session { id: id, bytes_sent: 0 }
    }

    // 2. 只读接收者 self：只读观察，不修改对象
    @pure
    pub fn sent(self) -> i64 {
        return self.bytes_sent
    }

    // 3. 可变接收者 mut self：原地更新，要求调用方绑定为 let mut
    pub fn record_write(mut self, n: i64) -> void {
        self.bytes_sent += n
    }

    // 4. 消耗接收者 move self：接管并终结所有权，调用后原绑定失效
    @pure
    pub fn close(move self) -> i64 {
        let Session { id: _, bytes_sent } = self
        return bytes_sent
    }
}

@test("struct defaults, spread update and 3-mode impl receivers")
fn test_structs_and_methods() -> void {
    // 字段默认值与展开更新 ..base
    let base = RetryPolicy {}
    let slow = RetryPolicy { backoff_ms: 250, ..base }
    assert_eq(base.max_attempts, 3)
    assert_eq(base.backoff_ms, 50)
    assert_eq(slow.max_attempts, 3)
    assert_eq(slow.backoff_ms, 250)

    // @unique 结构体的三态方法调用
    let mut sess = Session.open(7)
    sess.record_write(128)
    sess.record_write(256)
    assert_eq(sess.sent(), 384)

    let total = sess.close()
    assert_eq(total, 384)
}
```

运行 `kova test` 通过。可以看到：`Session.open(7)` 创建唯一资源，`record_write` 通过 `mut self` 原地累加，`sent` 通过 `self` 只读观察，`close` 通过 `move self` 消耗所有权并汇总最终字节数。

---

## 故意触发一次编译器拒绝

### 拒绝 1：在不可变绑定上调用 `mut self` 方法（`E0203`）

```kova
fn bad_immutable_call() -> i64 {
    let sess = Session.open(1)
    sess.record_write(64)
    return sess.close()
}
```

`kova check` 拒绝编译并报 **`E0203`**（非法可变写入）：`sess` 是不可变 `let` 绑定，无法满足 `record_write(mut self, ...)` 的可变接收者契约。

### 拒绝 2：调用 `move self` 后继续使用已关闭会话（`E0208`）

```kova
fn bad_use_after_close() -> i64 {
    let sess = Session.open(2)
    let _ = sess.close()
    return sess.sent()
}
```

`kova check` 立即报 **`E0208`**（使用已移动绑定）。执行 `kova explain --diagnostic E0208` 可确认：`close(move self)` 已经消耗了 `sess` 的所有权，任何“先关闭再写入”或“重复关闭”的状态机违规都会在编译期被彻底拦截。

---

## 心智模型与机制边界

### 1. 结构体构造、默认值与展开更新

- **强制具名构造**：构造结构体必须写出字段名 `RetryPolicy { backoff_ms: 250, ..base }`，杜绝字段重排引发的静默错位。
- **编译期默认值**：字段可以声明默认值，省略时自动填充。
- **不可变展开更新 `..base`**：基于已有纯值结构体构造仅修改少数字段的新副本，原值保持不变。
- **可见性与封装**：结构体和每个字段默认均为**包内私有**；跨包暴露需显式加 `pub`。当跨包代码尝试直接访问私有字段或直接字面量构造含私有字段的结构体时，编译器会抛出 `E0211` / `E0212`，迫使调用方走经过校验的关联构造器。

### 2. 三态方法接收者与第 4 章所有权的精确对应

`impl TypeName { ... }` 中的接收者不是一套新规则，而是第 4 章四态访问在方法语法上的直接投影：

| 接收者 | 对应第 4 章语义 | 调用方要求 | 典型场景 |
| --- | --- | --- | --- |
| 无 `self` | 普通关联函数 | `Type.func(...)` | 构造器 `new()`、`open(...)` |
| `self` | 只读访问（纯值按值/资源按 `ref`） | `let` 或 `let mut` 均可 | 查询字段、计算派生值 |
| `mut self` | 独占可变借用（`ref mut`） | 必须是 `let mut`（否则 `E0203`） | 原地累加、修改内部状态 |
| `move self` | 所有权转移（`move`） | 移出所有权（后续使用报 `E0208`） | `close()`、`destroy()`、状态机迁移 |

### 3. `type` 透明别名 vs 单字段新类型（Newtype）

```kova
pub type Millis = i64        // 透明别名：Millis 与 i64 完全等价，可混用

pub struct UserId {          // 独立新类型：UserId 与 i64 互不兼容
    raw: i64,
}
```

- `type` 只起可读别名或跨包重导出，**不**创建新类型身份。
- 需要防止“把毫秒传给微秒”或“把 `UserId` 传给 `OrderId`”这类类型混淆时，应定义包含私有单字段的 `pub struct`。

> **内存布局说明**：默认情况下编译器可自由重排普通 `struct` 的字段以优化对齐与缓存。若你需要与 C ABI 或二进制协议精确对齐字段布局，请参阅第 17 章（`@repr` 与 FFI）。

---

## 权衡与惯用写法

| 推荐（Do） | 避免（Avoid） |
| --- | --- |
| 构造器统一写成无 `self` 的关联函数（如 `Type.new(...)`） | 暴露所有内部字段让调用方绕过合法性校验 |
| 状态终结与资源销毁方法一律使用 `move self` | 用布尔标志 `closed: bool` 在运行期临时检查“是否已关闭” |
| 需要类型隔离的业务 ID 使用单字段 `struct` 新类型 | 用 `type UserId = i64` 误以为编译器会阻止和 `OrderId` 混用 |
| 纯值配置更新优先用 `..base` 产出新值保持不可变 | 把配置结构体到处声明成 `let mut` 原地篡改 |

---

## 小结与微验证

- **核心结论**：`struct` 负责具名数据与不变量边界，`type` 提供透明别名，`impl` 通过 `self` / `mut self` / `move self` 把第 4 章的所有权与借用规则直接编码进方法签名，把非法写入（`E0203`）与关闭后访问（`E0208`）消灭在编译期。

**微验证题**：

1. 如果给 `Session` 增加一个方法 `pub fn reset(mut self) -> void`，在一个 `let s = Session.open(1)` 绑定上调用 `s.reset()` 会发生什么？为什么？
2. `pub type PortNum = u16` 与 `pub struct Port { raw: u16 }` 在类型检查上有什么本质区别？分别适合什么场景？
