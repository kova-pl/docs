---
title: "词法、语法与操作符优先级规范"
description: "Kova v0.5.0 词法关键字、上下文关键字、操作符优先级与语义、类型与泛型记法、f 字符串插值及核心语法骨架权威参考（核对自 compiler/fmt_rules.kova）。"
sidebar:
  label: "01　词法、语法与操作符"
  order: 1
---

本规范以 `dev/0.5.0` 编译器共享词法与格式化规则（`compiler/fmt_rules.kova`）为准，定义 Kova v0.5.0 的词法单元、关键字边界、操作符优先级与结合性、类型表示法以及核心声明/控制流语法。

---

## 1. 关键字规范

### 1.1 核心保留关键字

| 分类 | 关键字 | 规范语义 |
| --- | --- | --- |
| **模块与可见性** | `package`、`import`、`pub` | 声明包命名空间、导入包或符号、导出跨包可见性（默认包内私有） |
| **类型与声明** | `struct`、`enum`、`trait`、`impl`、`fn`、`type`、`const`、`let` | 声明结构体、代数枚举、Trait、方法实现块、函数、透明类型别名、编译期常量、局部绑定 |
| **所有权与内存修饰** | `mut`、`move`、`ref`、`own`、`new`、`dyn` | 可变绑定/接收者、线性所有权转移、借用引用、显式拥有、放置构造、虚表动态分发 |
| **控制流与并发** | `if`、`else`、`match`、`select`、`for`、`in`、`while`、`break`、`continue`、`return` | 条件分支、穷尽模式匹配、并发多路复用、循环迭代与函数返回 |
| **错误处理与清理** | `catch`、`orelse`、`defer`、`errdefer` | `Result` 就地捕获、`Option`/`Result` 回退、作用域退出清理、错误返回路径清理 |
| **编译期、上下文与 FFI** | `comptime`、`with`、`context`、`extern`、`unsafe`、`as` | 编译期求值/函数、作用域资源绑定、上下文环境、C ABI 外部声明、不安全块、受限转换 |
| **字面量与特殊符号** | `true`、`false`、`void`、`_` | 布尔字面量、单元类型、通配丢弃模式 |

### 1.2 上下文关键字与保留词元

| 词元 | 合法上下文 | 说明 |
| --- | --- | --- |
| `frozen` | 仅紧跟在 `ref` 之后（`ref frozen T`） | 表示深度不可变冻结视图；编译器内核保留其词法识别 |
| `lazy` | 仅在导入行首（`lazy import <pkg>`） | 声明分层 WebAssembly 懒加载边界 |
| `try` | 保留词元（仅用于诊断报错） | 前缀 `try expr` 不可用（触发 `W0114` 告警）；统一使用后缀 `?` |

### 1.3 刻意不存在的关键字

Kova 语言中**不存在**以下关键字：`async`、`await`、`gen`、`yield`、`class`、`null`、`nil`、`goto`、`macro`。

---

## 2. 词法规则：注释、字面量与语句分隔

### 2.1 注释与文档标记

| 形式 | 作用域 | 用途 |
| --- | --- | --- |
| `// ...` | 单行 | 普通行内或独立行注释 |
| `//! ...` | 文件/模块顶部 | 模块级文档注释（`kova doc` 提取） |
| `/// ...` | 紧邻声明之前 | 公开 API 文档注释（`kova doc` 与 `kova test --doc` 提取） |
| `// @governance-ack: ...` | 源码行/提交旁注 | CI 治理棘轮（`E1905`）人工签核标记 |

### 2.2 字面量与转义序列

| 类别 | 合法形式 | 备注 |
| --- | --- | --- |
| **整数** | `42`、`1_000_000`、`0xDEAD_BEEF`、`0o755`、`0b1010_0101` | 无后缀默认推导为 `i64`；支持任意位置 `_` 分隔 |
| **浮点** | `3.14`、`2.5e-4`、`0.995` | IEEE-754；无注解默认推导为 `f64` |
| **字符** | `'a'`、`'中'`、`'\n'` | Unicode 标量值（`char`） |
| **字符串** | `"hello"` | 不可变 UTF-8 `String` 值 |
| **转义序列** | `\n`、`\r`、`\t`、`\0`、`\"`、`\'`、`\\`、`\xNN`、`\u{XXXX}` | 适用于字符串与字符字面量 |

### 2.3 语句分隔与块求值

- 换行即语句自然结束，行尾不写 `;`；仅在同一行并列多条语句时以 `;` 分隔。
- 花括号块 `{ ... }` 为表达式，其值为块内最后一条不带 `;` 的尾表达式的值。

---

## 3. 操作符分类与优先级表

### 3.1 运算符优先级与结合性（从高到低）

| 优先级 | 类别 | 运算符 | 结合性 | 说明 |
| :-: | --- | --- | :-: | --- |
| 1 | 路径与后缀操作 | `::`、`.`、`()`、`[]`、`?`、`?.` | 左结合 | 关联路径、成员访问、函数调用、下标/切片、后缀错误传播、可选链 |
| 2 | 一元前缀 | `+`、`-`、`!`、`~`、`*`、`&` | 右结合 | 一元正负、逻辑非、按位取反、裸指针解引用（`unsafe`）、取地址 |
| 3 | 乘除取余 | `*`、`/`、`%` | 左结合 | 算术乘、除、取余 |
| 4 | 加减与字符串拼接 | `+`、`-` | 左结合 | 算术加减；`String + String`（不支持 `++`；循环内频繁 `+` 触发 `W1213`） |
| 5 | 按位移动 | `<<`、`>>` | 左结合 | 左移、右移 |
| 6 | 按位与 | `&` | 左结合 | 按位与 |
| 7 | 按位异或 | `^` | 左结合 | 按位异或 |
| 8 | 按位或 | `\|` | 左结合 | 按位或（类型位置中 `ErrA \| ErrB` 表示错误联合） |
| 9 | 区间构造 | `..`、`..=` | 无结合 | 半开区间 `[a, b)` 与闭区间 `[a, b]` |
| 10 | 序比较 | `<`、`<=`、`>`、`>=` | 无结合 | 数值与可序类型比较，返回 `bool` |
| 11 | 相等比较 | `==`、`!=` | 无结合 | 值的结构/内容相等（如 `String` 按内容比较） |
| 12 | 短路逻辑与 | `&&` | 左结合 | 操作数严格为 `bool` |
| 13 | 短路逻辑或 | `\|\|` | 左结合 | 操作数严格为 `bool` |
| 14 | 空合并与错误回退 | `??`、`orelse`、`catch` | 右结合 | `Option` 空合并、`Option`/`Result` 显式回退、`Result` 就地捕获 |
| 15 | 赋值与复合赋值 | `=`、`+=`、`-=`、`*=`、`/=`、`%=`、`&=`、`\|=`、`^=`、`<<=`、`>>=` | 右结合 | 要求左值为可变可写位置（否则报 `E0203`） |

### 3.2 错误传播、可选值与结构分隔符语义

| 形式 | 作用对象 | 精确语义与诊断约束 |
| --- | --- | --- |
| `expr?` | `Result[T, E]` / `Option[T]` | 成功解包 `T`；失败立即执行 `return Err(e)` 或 `return None` |
| `expr?.field` | `Option[S]` | 为 `Some(s)` 时投影为 `Some(s.field)`，为 `None` 时短路返回 `None` |
| `opt ?? fallback` | `Option[T]` | `Some(v)` 得 `v`；`None` 时惰性求值 `fallback`（支持 `?? { return ... }` 发散块） |
| `expr orelse fallback` | `Option[T]` / `Result[T, E]` | 显式解包与发散控制流回退 |
| `res catch err { ... }` | `Result[T, E]` | `Ok(v)` 得 `v`；`Err(err)` 进入块处理；对非 `Result` 使用报 `E0207`；空 `catch {}` 触发 `W1001` |
| `let pat = expr else { ... }` | 可反驳模式 | `else` 块必须发散（`return` / `break` / `continue`）；不可反驳 `let` 后附 `else` 报 `E0847` |
| `->` / `=>` | 签名 / 分支 | 函数返回类型箭头 / `match` 与 `select` 分支映射箭头（缺 `->` 报 `E0701`） |
| `.` / `::` | 成员与路径 | 成员访问、关联函数 `Type.new()`、枚举构造 `Enum.Variant` / 路径分隔 |
| `@` | 注解前缀 | 附着 18 个公开注解或自定义 `@annotation`（如 `@no_alloc`、`@derive(Eq)`） |

### 3.3 显式数值转换与安全算术

Kova 禁止整数间、有符号与无符号间、整数与浮点间的隐式转换；禁止有损或变号的隐式 `as` 转换（违反报 `E0973`）。

| 原语 / 方法族 | 语义 | 返回类型 |
| --- | --- | --- |
| `builtin.to[T](x)` | 静态保证无损的拓宽转换 | `T` |
| `builtin.try_to[T](x)` | 运行期范围检查，越界或负值转无符号时失败 | `Option[T]` |
| `builtin.lossy_to[T](x)` | 显式有损或跨符号转换（实际无损时触发 `W1101`） | `T` |
| `builtin.truncate[T](x)` | 显式保留低位比特的截断转换 | `T` |
| `builtin.bitcast[T](x)` | 同位宽按位重解释 | `T` |
| `builtin.addr(ptr)` | 获取原始指针的整数地址 | `usize` |
| `checked_add/sub/mul` | 溢出检查算术 | `Option[T]` |
| `wrapping_add/sub/mul` | 二补数模回绕算术 | `T` |
| `saturating_add/sub/mul` | 上下界饱和钳制算术 | `T` |

---

## 4. 类型与泛型语法规范

```kova
// 1. 标量类型与发散类型
i8, i16, i32, i64, i128, isize
u8, u16, u32, u64, u128, usize
f32, f64, bool, char, void, String, !

// 2. 固定长度数组：[N]T（长度 N 在前，元素类型 T 在后；禁止 [T; N]）
let magic: [4]u8 = [0x4B, 0x4F, 0x56, 0x41]
let zeros: [512]u8 = [builtin.truncate[u8](0); 512]
let grid: [2][3]f64 = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]

// 3. 切片视图（只读与独占可变）
[]u8
[]mut u8

// 4. 方括号泛型与常量泛型（禁用尖括号 <...>）
Option[String]
Result[i64, MyErr]
Result[void, OrderErr | DbErr]          // 错误联合类型
Vec[i64]
HashMap[String, Vec[u8]]
ArrayVec[u8, 64]
fn fixed_len[T, const N: usize](arr: [N]T) -> usize

// 5. 原始指针（解引用须在 unsafe { ... } 内）
*u8                                     // 只读指针（C: const uint8_t*）
*mut u8                                 // 可变指针（C: uint8_t*）

// 6. 借用引用与动态分发
ref Config
ref mut Config
ref frozen Snapshot
dyn Reader

// 7. 函数类型与静态效应约束
fn(i64, i64) -> i64
@pure @no_alloc @no_suspend fn(u8) -> u32
extern "C" fn(*mut void) -> i32
```

---

## 5. 字符串插值模板

Kova v0.5.0 **仅提供一种带标签模板字符串 `f"..."`**（不支持 `sql"..."`、`cmd"..."`、`log"..."` 等前缀模板）。

| 语法 | 含义与约束 |
| --- | --- |
| `f"hello {name}"` | 通用表达式插值 |
| `f"hex=0x{code:x} / {code:X}"` | 整数十六进制格式化（小写 / 大写） |
| `f"pi={ratio:.2}"` | 浮点数小数精度控制 |
| `f"dbg={val:?}"` | 调试格式化，要求类型实现 `Debug`（`debug_str`），否则报 `E0833` |
| `f"{{literal}}"` | 双写 `{{` / `}}` 转义字面量花括号 |

- 插值语法错误码：`E0830`（未闭合插值）、`E0831`（空插值 `{}`）、`E0832`（无效格式说明符）、`E0833`（缺失 `debug_str`）。

---

## 6. 核心语法骨架

### 6.1 包声明、导入与格式化排序

```kova
package app.pricing

import std.collections.{CapacityRejected, HashMap, Vec}
import std.io

import support.parser as input
import x.toml
```

- 每个文件首条非注释语句必须为 `package <name>`；同目录同 `package` 名共享包内私有可见性，但每个文件**独立管理 `import`**。
- 严禁通配符导入 `import pkg.*`（报 `E0152`）；严禁循环导入（报 `E0150`）。
- `kova fmt` 按两段字典序重排并去重：第 1 段为 `std` / `std.*`，空一行后第 2 段为项目内部包与 `x.*`。

### 6.2 结构体、枚举、Trait 与实现块

```kova
@derive(Eq, Debug)
pub struct Pair[A, B] {
    pub first: A,
    pub second: B = default_val,
}

// 结构体具名构造与展开更新
let p = Pair[i64, i64] { first: 1, second: 2 }
let q = Pair[i64, i64] { first: 9, ..p }

pub enum ParseState {
    Idle,
    Reading(usize),
    Done { text: String, bytes: usize },
}

// Trait 永久禁止默认方法体：所有方法必须由 impl 显式实现（否则报 E0723）
pub trait Encoder {
    type Output
    fn encode(self, dst: []mut u8) -> Result[Self.Output, String]
}

impl[A, B] Pair[A, B] {
    pub fn get_first(self) -> A { return self.first }
    pub fn set_first(mut self, v: A) -> void { self.first = v }
    pub fn swap(move self) -> Pair[B, A] {
        return Pair[B, A] { first: self.second, second: self.first }
    }
}
```

### 6.3 控制流、资源清理与并发骨架

```kova
// 条件与模式匹配（条件无括号、分支强制 {}、match 守卫禁可挂起调用 E0845）
if cond {
    do_a()
} else if other {
    do_b()
} else {
    do_c()
}

if let Some(v) = opt {
    process(v)
}

let Some(n) = maybe else { return Err(ParseErr.Missing) }

match state {
    ParseState.Idle => 0,
    ParseState.Reading(len) if len > 0 => len,
    ParseState.Done { text, .. } => text.len(),
    _ => 0,
}

// 确定性清理（@unique 自动 drop，非托管动作可用 defer/errdefer）与作用域内存管理器
let mut buf = Vec[u8].try_with_capacity(1024)?  // 离开作用域（含 ? 提前返回）时自动按 LIFO 顺序调用 drop
errdefer rollback_tx(tx_id)                       // 仅在后续提前返回 Err 时执行

with (mem: arena) {
    let tmp = Vec[i64].new()
}

// 闭包与并发多路复用
let add_one = |x: i64| -> i64 { return x + 1 }
scope.spawn(move || { work(item) })?

select {
    msg = recv(ch) => handle(msg),
    tick_ns(10_000_000) => on_tick(),
    canceled => return Err(SyncErr.Canceled),
}
```
