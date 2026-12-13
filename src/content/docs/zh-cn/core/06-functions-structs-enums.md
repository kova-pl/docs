---
title: 第 6 章：函数、结构体与枚举
description: 系统学习 Kova 的函数签名与闭包、结构体定义与展开更新、impl 方法接收者（self/mut self/move self）、枚举代数类型、type 别名与 @repr 布局控制。
sidebar:
  label: "06　函数、结构体与枚举"
  order: 6
---

数据和作用于数据的变换构成程序的骨架。Kova 采用数据与行为分离的组织方式：`struct` 和 `enum` 专注描述内存中的数据布局，`impl` 块为其附着方法，普通 `fn` 和闭包承载独立逻辑。

## 函数声明

函数以 `fn` 关键字声明，参数与返回值均须显式标注类型（当返回类型为 `void` 时，`-> void` 可省略，但公共 API 推荐显式写出以提高可读性）：

```kova
@pure
@no_alloc
pub fn clamp(value: i64, low: i64, high: i64) -> i64 {
    if value < low { return low }
    if value > high { return high }
    return value
}
```

### 参数传递语义

函数参数默认按值/只读借用语义传递。对需要修改调用方位置或转移线性资源所有权的参数，Kova 要求在形参位置显式标注修饰词：

| 形参修饰 | 含义 | 典型用途 |
| --- | --- | --- |
| `x: T` | 只读值或只读引用（`ref T`） | 纯计算、只读观察 |
| `mut x: T` | 可变参数（或配合 `ref mut T` 可变借用） | 原地更新 |
| `move x: T` | 显式接管 `@unique` 线性资源所有权 | 容器 `push(mut self, move value: T)`、资源转移 |

我们将在第 10 章深入剖析 `move`、`ref`、`ref mut` 和 `ref frozen` 的完整规则。

### 闭包与函数类型

Kova 支持一等函数类型 `fn(Arg1, Arg2) -> Ret` 以及使用竖线语法 `|args| { ... }` 书写的匿名闭包：

```kova
fn apply_twice(x: i64, f: fn(i64) -> i64) -> i64 {
    return f(f(x))
}

fn demo() -> i64 {
    let double: fn(i64) -> i64 = |n: i64| -> i64 { n * 2 }
    return apply_twice(3, double) // 12
}
```

闭包在标准库中被广泛用于带作用域的资源回调（例如 `trace.with(id, || { ... })`、`frozen.with_ref(|root: ref frozen T| { ... })`）。若回调函数绝不允许触发堆分配或协程挂起，调用方接口会为其标注 `@no_alloc` 或 `@no_suspend`，编译器会在调用点静态校验闭包体。

## 结构体（`struct`）

结构体将一组具名字段聚合为连续的复合值类型。结构体和每个字段默认均为**包内私有**，需要跨包暴露时加 `pub`：

```kova
pub struct Money {
    pub currency: u16,
    pub cents: i64,
}
```

### 字段默认值与具名构造

结构体构造必须显式写出每个字段名（无位置参数猜测，杜绝重构字段顺序导致的静默错位）；字段也可以声明编译期默认值：

```kova
pub const DEFAULT_RETRY_LIMIT: i64 = 3

pub struct RetryPolicy {
    pub max_attempts: i64 = DEFAULT_RETRY_LIMIT,
    pub backoff_ms: i64 = 50,
}

let default_policy = RetryPolicy {}
let custom_policy = RetryPolicy { backoff_ms: 200, ..default_policy }
```

### 结构体展开更新（`..base`）

对于不可变值对象，可以使用展开语法 `..base` 构造一个仅修改少量字段的新值，原值保持不变：

```kova
@pure
@no_alloc
pub fn apply_discount(price: Money, off_cents: i64) -> Money {
    let next = if price.cents > off_cents { price.cents - off_cents } else { 0 }
    return Money { cents: next, ..price }
}
```

### 私有字段保护不变量

当你希望结构体内部始终满足某种数学或状态不变量时，将字段保持私有，仅暴露经过校验的构造器与访问方法：

```kova
pub struct Port {
    raw: u16,
}

impl Port {
    @pure
    @no_alloc
    pub fn try_new(value: u16) -> Option[Port] {
        if value == 0 {
            return None
        }
        return Some(Port { raw: value })
    }

    @pure
    @no_alloc
    pub fn as_u16(self) -> u16 {
        return self.raw
    }
}
```

> **关键区分**：私有字段用于保护**纯值类型的表示与不变量**，但纯值类型可以自由复制，因此它**不代表资源权限（Authority）**。如果一个类型代表文件句柄、锁令牌、内存拥有权或不可伪造的能力凭证，必须同时标注 `@unique` 使其成为线性移动类型（详见第 10 章）。

## `impl` 块与方法接收者

类型的方法写在 `impl TypeName { ... }` 块中。Kova 的方法接收者只有三种清晰形态，再加上无 `self` 的关联函数：

```kova
pub struct Counter {
    value: i64,
}

impl Counter {
    // 1. 关联函数（无 self）：通过 Counter.new() 调用
    @pure
    @no_alloc
    pub fn new() -> Counter {
        return Counter { value: 0 }
    }

    // 2. 只读接收者 `self`：不修改对象，可被不可变绑定调用
    @pure
    @no_alloc
    pub fn get(self) -> i64 {
        return self.value
    }

    // 3. 可变接收者 `mut self`：原地修改对象，要求调用者为 `let mut`
    @no_alloc
    pub fn increment(mut self, delta: i64) -> void {
        self.value += delta
    }

    // 4. 消耗接收者 `move self`：转移并消费所有权（常用于 destroy 或状态机迁移）
    @no_alloc
    pub fn into_raw(move self) -> i64 {
        return self.value
    }
}
```

注意 Kova 关联函数的调用语法使用点号 `Counter.new()`，与模块限定调用 `parser.parse(...)` 保持完全一致。

## 枚举（`enum`）：代数数据类型

Kova 的 `enum` 不仅是整型标签，而是完整的标签联合（Tagged Union / Sum Type）。每个变体可以是无载荷单元、元组载荷或具名结构体载荷：

```kova
pub enum SocketEvent {
    Closed,
    Readable(usize),
    Error { code: i32, retryable: bool },
}
```

构造枚举变体时使用类型名加点号：

```kova
let e1 = SocketEvent.Closed
let e2 = SocketEvent.Readable(4096)
let e3 = SocketEvent.Error { code: 104, retryable: true }
```

枚举同样可以拥有自己的 `impl` 块：

```kova
impl SocketEvent {
    @pure
    @no_alloc
    pub fn is_terminal(self) -> bool {
        return match self {
            SocketEvent.Closed => true,
            SocketEvent.Error { retryable, .. } => !retryable,
            SocketEvent.Readable(_) => false,
        }
    }
}
```

### 零字段结构体与零成本标签

像 `struct ColdErrorTag {}` 这样的空结构体在 Kova 标准库中常被用作幻影类型参数（如 `OpaqueHandle[ColdErrorTag]`），在编译期区分不同底层句柄种类而不增加任何运行期体积。

## 类型别名（`type`）

`type` 用于为已有类型起一个透明别名：

```kova
type ByteCount = usize
pub type TaskResult = Result[i64, IoErr]
```

`pub type Alias = upstream.T` 是**透明重导出（transparent re-export）**：别名与原类型在类型系统中是完全等价的同一身份，保留原类型的字段可见性与所有方法。如果你需要创建一个互不兼容的独立新类型（Newtype），应使用包含单字段的 `pub struct`。

## 内存布局控制：`@repr`

默认情况下，编译器有权自由重排普通 `struct` 的字段顺序以减少填充字节、优化缓存局部性。当你与 C ABI、硬件寄存器或磁盘二进制格式交互而需要确定的内存布局时，使用 18 个公开注解之一的 `@repr`：

```kova
@repr(C)
pub struct PacketHeader {
    pub version: u8,
    pub flags: u8,
    pub length: u16,
    pub sequence: u32,
}

@repr(u8)
pub enum FrameKind {
    Data = 1,
    Ack = 2,
    Ping = 3,
}
```

关于 `@repr(C)`、`@repr(transparent)` 及 FFI 二进制布局的更多细节，请参阅第 17 章《`unsafe` 与 C FFI》。

下一章，我们将进入定长数组 `[N]T`、切片 `[]T` 以及方括号泛型与常量泛型。
