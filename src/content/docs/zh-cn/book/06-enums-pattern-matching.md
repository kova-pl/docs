---
title: "第 6 章：枚举与穷尽模式解构"
description: "掌握 Kova 的代数枚举（无载荷、元组与具名载荷）、枚举 impl 方法、带 ref/move 语义的穷尽 match 解构、let ... else 守卫解包，以及 Option[T] 与 ?? / ?. 惯用法。"
---

## 本章目标

- **工程矛盾**：用“魔法整数（如 `-1`）+ 可空字段 + 注释约定”表达多种互斥状态，会让“不可能的状态”在运行期合法存在，并在新增状态时悄悄漏改旧分支。
- **前置依赖**：第 1–5 章（`match`、所有权与 `move`/`ref`、`struct`、`impl`）。
- **本章不变量**：互斥状态由 `enum` 精确建模；`Option[T]` 彻底取代 `null`；所有 `match` 静态穷尽，且解构过程严格遵守第 4 章的所有权与借用规则。

---

## 为什么需要代数枚举与 Option

假设你要表示一条解析后的客户端指令：要么退出，要么回显一段文本，要么调整窗口尺寸。如果硬塞进一个结构体里：

```text
struct Command {
    kind: i32,       // 0=Quit, 1=Echo, 2=Resize
    text: String,    // Quit 和 Resize 时毫无意义
    width: u32,      // 只有 Resize 时有效
    height: u32,
}
```

这种设计允许构造出 `kind = 0`（退出）却带着 `width = 1920` 的矛盾数据；更糟的是，一旦将来新增 `kind = 3`，所有老代码里的 `if kind == ...` 都不会报错。Kova 的代数 `enum` 和内置 `Option[T]` 正是为此而生。

---

## 基本用法

```kova
package enums_demo

pub enum Command {
    Quit,
    Echo(String),
    Resize { width: u32, height: u32 },
}

impl Command {
    @pure
    pub fn summary(self) -> String {
        return match self {
            Command.Quit => "quit",
            Command.Echo(text) => f"echo:{text}",
            Command.Resize { width, height } => f"resize:{width}x{height}",
        }
    }
}

@pure
fn parse_positive_port(raw: i64) -> Option[u16] {
    if raw < 1 || raw > 65535 {
        return None
    }
    return Some(builtin.truncate[u16](raw))
}

@pure
fn effective_port(raw: i64) -> u16 {
    // 简单回退使用空值合并 ??
    return parse_positive_port(raw) ?? 8080
}

@pure
fn doubled_port(raw: i64) -> i64 {
    // 需要提前返回时使用 let ... else 守卫解包，保持主路径平直
    let Some(port) = parse_positive_port(raw) else {
        return -1
    }
    return builtin.to[i64](port) * 2
}

@test("tagged enum, exhaustive match, Option and let-else")
fn test_enums_and_option() -> void {
    let c1 = Command.Quit
    let c2 = Command.Echo("ping")
    let c3 = Command.Resize { width: 1280, height: 720 }

    assert_eq(c1.summary(), "quit")
    assert_eq(c2.summary(), "echo:ping")
    assert_eq(c3.summary(), "resize:1280x720")

    assert_eq(effective_port(443), 443)
    assert_eq(effective_port(0), 8080)
    assert_eq(doubled_port(80), 160)
    assert_eq(doubled_port(-5), -1)
}
```

运行 `kova test` 通过。注意枚举变体统一采用点号限定语法 `Command.Quit`，与模块路径和方法调用保持一致；而内置 `Option[T]` 的两个构造器 `Some(v)` 与 `None` 在全局作用域可直接书写。

---

## 编译器会拦截什么

### 拒绝 1：遗漏枚举变体的非穷尽 `match`

把 `Command.summary` 里的 `Command.Resize` 分支删掉：

```kova
@pure
fn broken_summary(cmd: Command) -> String {
    return match cmd {
        Command.Quit => "quit",
        Command.Echo(text) => f"echo:{text}",
    }
}
```

`kova check` 立即拒绝编译：编译器静态检测到 `Command.Resize` 未被覆盖。每当你在 `enum` 中新增一个业务状态时，编译器会自动标出全项目所有尚未处理该状态的 `match` 位置。

### 拒绝 2：对不可反驳模式写冗余 `let ... else`（`E0847`）

`let ... else` 仅用于可能匹配失败的可反驳模式（如 `Some(x)`）。如果把它用在必然成功的绑定上：

```kova
@pure
fn bad_let_else(x: i64) -> i64 {
    let y = x else { return 0 }
    return y
}
```

`kova check` 报错 **`E0847`**（不可反驳 `let` 后冗余 `else`）。运行 `kova explain --diagnostic E0847` 可见：`else` 分支永远不可达，直接去掉 `else { ... }` 即可。

---

## 工作原理与边界

### 1. 代数枚举的三种变体形态

同一个 `enum` 可以自由组合三种变体，并且和 `struct` 一样支持 `impl` 方法块：

- **单元变体**：`Command.Quit`（不携带额外数据）。
- **元组变体**：`Command.Echo(String)`（按位置携带匿名载荷）。
- **结构体变体**：`Command.Resize { width: u32, height: u32 }`（携带具名字段，解构时可用 `..` 忽略无关字段，如 `Command.Resize { width, .. }`）。

### 2. `match` 解构中的所有权：`ref` vs `move`

当枚举携带 `@unique` 资源载荷时，`match` 严格遵守第 4 章的所有权与借用规则：

```kova
@unique
struct Token {
    code: i64,
}

@unique
enum AuthSlot {
    Empty,
    Active(Token),
}

// 只读借用枚举：解构出的载荷也是只读借用，不夺走所有权
@pure
fn peek_code(slot: ref AuthSlot) -> i64 {
    return match slot {
        AuthSlot.Empty => 0,
        AuthSlot.Active(tok) => tok.code,
    }
}

// 接管枚举所有权：move 移出并消费内部 @unique 载荷
@pure
fn take_code(move slot: AuthSlot) -> i64 {
    return match slot {
        AuthSlot.Empty => 0,
        AuthSlot.Active(tok) => {
            let Token { code } = tok
            code
        },
    }
}
```

核心边界只有一条：**只能从自有位置移出 `@unique` 载荷**。如果试图从只读借用 `slot: ref AuthSlot` 中把 `Token` 整个 `move` 走，编译器会直接抛出 **`E0713`** 拒绝编译，防止原所有者留下半残的悬垂枚举。

### 3. `Option[T]` 与平直解包工具箱

Kova 没有 `null` 或 `nil`。任何“可能有值、也可能为空”的结果都用标准库内置的 `Option[T]`（`Some(T)` / `None`）表达，配合三种互补解包方式：

| 场景 | 语法 | 规则与注意点 |
| --- | --- | --- |
| 需要处理双分支或提取不同语义 | `match opt { Some(v) => ..., None => ... }` | 静态穷尽 |
| 空值时回退到默认值或块 | `opt ?? fallback` | 惰性求值右侧；支持 `?? { return ... }` |
| 仅在有值时进入局部块 | `if let Some(v) = opt { ... }` | 适合忽略 `None` 的可选操作 |
| 为空时提前退出，保持主路径不缩进 | `let Some(v) = opt else { return ... }` | `else` 块必须发散（`return`/`break`/`continue`） |

当 `Option` 内部是结构体时，还可以使用可选链 `opt?.field ?? default` 安全投影字段，为空时自动短路返回 `None`。

---

## 实践建议

| 推荐（Do） | 避免（Avoid） |
| --- | --- |
| 用 `enum` 表达互斥状态，让非法组合在类型层无法构造 | 用 `kind: i32` + 一堆只在部分状态有效的结构体字段 |
| 对小枚举在 `match` 中逐一列出全部变体 | 随手写 `_ => ...` 兜底（会触发 `W1103`，掩盖未来新增变体） |
| 早返回守卫优先用 `let Some(v) = opt else { return ... }` | 连续嵌套三层 `match` 把主逻辑推到屏幕最右侧 |
| 简单缺省值用 `opt ?? default`，只读观察 `@unique` 枚举用 `ref` | 为查看一个字段而把 `@unique` 枚举整个 `move` 进函数再退回 |
