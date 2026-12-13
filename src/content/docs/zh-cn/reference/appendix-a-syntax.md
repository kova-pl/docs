---
title: "附录 A：关键字、运算符与语法速查表"
description: "Kova v0.5.0 完整关键字表、上下文关键字、运算符优先级与语义、类型与泛型记法、模式与控制流速查手册（核对自 compiler/fmt_rules.kova）。"
sidebar:
  label: "A　语法速查表"
  order: 21
---

本附录以 `dev/0.5.0` 编译器共享词法与格式化规则（`compiler/fmt_rules.kova`）为准，汇总 Kova v0.5.0 的全部关键字、运算符、类型记法与核心语法骨架，供日常开发与代码评审快速查阅。

---

## A.1 关键字清单

### 核心保留关键字（按用途分组）

| 分类 | 关键字 | 说明 |
| --- | --- | --- |
| **模块与可见性** | `package`、`import`、`pub` | 声明包名、导入模块或符号、公开可见性 |
| **类型与声明** | `struct`、`enum`、`trait`、`impl`、`fn`、`type`、`const`、`let` | 声明结构体、枚举、trait、实现块、函数、类型别名、常量、局部绑定 |
| **所有权与内存修饰** | `mut`、`move`、`ref`、`own`、`new`、`dyn` | 可变绑定/接收者、所有权转移、借用引用、显式拥有、放置构造、动态分发 trait 对象 |
| **控制流与并发** | `if`、`else`、`match`、`select`、`for`、`in`、`while`、`break`、`continue`、`return` | 分支、模式匹配、并发多路复用、循环与返回 |
| **错误处理与清理** | `catch`、`orelse`、`defer`、`errdefer` | `Result` 捕获、`Option`/`Result` 回退、作用域退出与错误路径清理 |
| **编译期、上下文与 FFI** | `comptime`、`with`、`context`、`extern`、`unsafe`、`as` | 编译期函数/求值、作用域资源/内存管理器绑定、C ABI 与不安全块、受限类型转换 |
| **字面量与基础类型** | `true`、`false`、`void`、`_` | 布尔字面量、空类型、通配丢弃绑定 |

### 上下文关键字与特殊说明

- **`frozen`**：在格式化器中仅紧跟在 `ref` 之后（`ref frozen T`）作为上下文关键字处理，编译器内核保留其词法识别。
- **`lazy`**：仅在导入行首组成 `lazy import <pkg>`，用于分层 WebAssembly 懒加载边界声明。
- **`try`**：词法层仍保留该词元以给出清晰的 v0.4 → v0.5 迁移诊断（`W0114`），**v0.5.0 新代码禁止使用前缀 `try`**，统一使用后缀 `?`。
- **刻意不存在的关键字**：Kova 没有 `async`、`await`、`gen`、`yield`、`class`、`null`、`nil`、`goto`、`macro`。

---

## A.2 运算符速查表

### 算术、位运算、比较与逻辑运算符

| 类别 | 运算符 | 说明 |
| --- | --- | --- |
| **算术** | `+`、`-`、`*`、`/`、`%` | 标准加、减、乘、除、取余；一元前缀 `+`、`-` |
| **字符串连接** | `+`、`++` | 字符串拼接（循环内频繁拼接会触发 `W1213` 警告，建议改用缓冲区） |
| **比较** | `==`、`!=`、`<`、`<=`、`>`、`>=` | 相等与序比较 |
| **逻辑** | `!`、`&&`、`||` | 布尔非、短路与、短路或 |
| **位运算** | `~`、`&`、`|`、`^`、`<<`、`>>` | 按位取反、与、或、异或、左移、右移 |
| **赋值与复合赋值** | `=`、`+=`、`-=`、`*=`、`/=`、`%=`、`&=`、`|=`、`^=`、`<<=`、`>>=` | 要求左值为可变可写位置（否则报 `E0203`） |

### 错误传播、可选值与结构分隔运算符

| 运算符 | 含义与示例 |
| --- | --- |
| `expr?` | **后缀错误传播**：`Result[T, E]` 成功解包 `T`，失败立即提前返回 `Err(e)` |
| `expr?.field` | **可选链访问**：对 `Option[T]` 安全投影，为空时短路返回 `None` |
| `opt ?? fallback` | **空合并**：`Option[T]` 为 `None` 时求值右侧回退值（支持 `?? { return ... }` 块） |
| `expr orelse fallback` | **显式回退表达式**：用于 `Option` / `Result` 解包与发散控制流 |
| `res catch err { ... }` | **`Result` 捕获**：显式处理错误并产出回退值或提前返回（空 `catch {}` 触发 `W1001`） |
| `a..b` / `a..=b` | 半开区间 `[a, b)` 与闭区间 `[a, b]` |
| `->` / `=>` | 函数返回类型箭头 / `match` 与 `select` 分支映射箭头 |
| `.` / `::` | 成员访问、枚举缩写 `.Variant` / 关联项路径分隔 |
| `@` | 注解前缀（如 `@no_alloc`、`@derive(Eq)`） |
| `*` / `&` | 前缀解引用原始指针 / 取地址（底层不安全场景） |

---

## A.3 类型与泛型语法速查

```kova
// 标量类型
i8, i16, i32, i64, isize
u8, u16, u32, u64, usize
f32, f64, bool, char, void, String

// 固定长度数组：长度在前，元素类型在后
let magic: [4]u8 = [0x4B, 0x4F, 0x56, 0x41]

// 切片（只读与可变）
[]u8
[]mut u8

// 泛型：统一使用方括号 [...]
Vec[i64]
Option[String]
Result[i64, MyErr]
HashMap[String, Vec[u8]]
Channel[JobPacket]

// 原始指针（仅在 unsafe 边界解引用）
*u8          // 只读原始指针（C: const uint8_t*）
*mut u8      // 可变原始指针（C: uint8_t*）

// 引用与动态分发
ref Config
ref frozen Snapshot
dyn Reader

// 函数类型与效应约束
fn(i64, i64) -> i64
@pure @no_alloc @no_suspend fn(u8) -> u32
extern "C" fn(*mut void) -> i32
```

---

## A.4 字符串与插值模板

Kova v0.5.0 **仅保留 `f"..."` 一种标签模板字符串**（旧版 `sql""`、`cmd""`、`log""` 已正式退役）。

```kova
let name = "kova"
let code: i64 = 255
let ratio: f64 = 3.14159

let s1 = f"hello {name}"           // 普通插值
let s2 = f"hex=0x{code:x} / {code:X}"  // 整数十六进制（小写/大写）
let s3 = f"pi={ratio:.2}"          // 浮点精度
let s4 = f"dbg={val:?}"            // 要求类型实现 Debug（debug_str，否则报 E0833）
```

---

## A.5 常用语法骨架一览

### 结构体、枚举、Trait 与泛型实现

```kova
@derive(Eq, Debug)
pub struct Pair[A, B] {
    pub first: A,
    pub second: B,
}

pub enum ParseState {
    Idle,
    Reading(usize),
    Done(String),
}

// Trait 不允许包含默认方法体（所有方法均须由 impl 显式实现，否则报 E0723）
pub trait Encoder {
    fn encode(self, dst: []mut u8) -> Result[usize, String]
}

impl[A, B] Pair[A, B] {
    pub fn swap(move self) -> Pair[B, A] {
        return Pair[B, A] { first: self.second, second: self.first }
    }
}
```

### 控制流、闭包、资源管理与 `select`

```kova
// if-let 与 while-let
if let Some(v) = opt {
    process(v)
}

// 带解构与守卫的 match（守卫中禁止调用可挂起函数，否则报 E0845）
match state {
    ParseState.Idle => 0,
    ParseState.Reading(n) if n > 0 => n,
    ParseState.Done(s) => s.len(),
    _ => 0,
}

// defer 与 errdefer
let mut buf = Vec[u8].try_with_capacity(1024)?
errdefer buf.destroy()   // 仅在后续提前返回 Err 时执行

// 内存管理器作用域绑定
with (mem: arena) {
    let tmp = Vec[i64].new()
    // ...
}

// 闭包与移动捕获
let f = |x: i64| { return x + 1 }
scope.spawn(move || { work(item) })?

// 并发多路复用
select {
    msg = recv(ch) => handle(msg),
    tick_ns(10_000_000) => on_tick(),
    canceled => return Err(SyncErr.Canceled),
}
```
