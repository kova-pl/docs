---
title: "第 7 章：失败模型与错误处理体系"
description: "建立 Kova 的三态失败分类边界，掌握 Result[T, E]、错误联合、后缀传播 ?、??、let ... else、catch，以及领域错误枚举与 std.err.AnyError 的分层选型。"
---

> **契约导言**
> - **工程矛盾**：隐式异常（`try/throw`）将错误控制流藏在调用栈之下，使资源释放顺序和失败审计难以追踪；而把一切失败都塞进裸 `bool` 或哨兵值（`-1`、`""`），又会导致错误原因静默丢失。Kova 要求所有可恢复失败都通过类型系统显式返回，且编译期禁止静默丢弃错误。
> - **前置依赖**：第 4 章仿射所有权与 `move`、第 5 章结构体、第 6 章枚举与穷尽 `match`（含 `Option[T]`）。
> - **本章不变量**：区分 `Option` / `Result` / Trap 三类失败；`Result[T, E]` 必须被观测或传播（`E0711`）；库边界用强类型 `enum` 或错误联合，应用边界用 `@unique` 的 `std.err.AnyError`。

---

## 1. 痛点现场：被吞掉的错误与隐藏的控制流

在系统工程中，磁盘满、配置格式损坏、校验不通过不是“意外”，而是常规控制流的一部分。常见的两类反模式会导致线上静默故障：

1. **哨兵值掩盖失败**：解析端口号失败时返回 `0` 或 `-1`，调用方一旦漏掉特殊值判断，就会把非法端口一路传进绑定逻辑。
2. **隐式异常打断清理**：函数体内看似顺序执行了三步资源申请，中间任意一行抛出不可见异常，开发者根本看不出哪些退出路径会跳过后续收尾。

Kova 没有 `throw`/`try-catch` 异常栈展开。在 v0.5.0 中，**每一个可能提前失败退出的点，都必须以 `?`、`catch`、`match` 或 `let ... else` 显式写在源码行上**。

---

## 2. 三种失败类别的正交边界

在写下函数签名之前，先判定失败属于哪一类：

| 失败类别 | Kova 承载类型 | 适用场景 | 典型处理方式 |
| --- | --- | --- | --- |
| **正常“值不存在”** | `Option[T]`（`Some(v)` / `None`） | 哈希表按 Key 未命中、可选配置项缺省、安全索引越界 | `??` 提供默认值、`?.` 链式投影、`let Some(x) = ... else` |
| **可预期运行时失败** | `Result[T, E]`（`Ok(v)` / `Err(e)`） | 配置语法错、文件打不开、缓冲区满、分配失败 | `?` 向上传播、`catch` 就地恢复/转换、`match` 分支处理 |
| **违反程序不变量的 Bug** | Trap / `assert` / `assert_msg` | 数组裸下标越界、除零、内部逻辑不变量被破坏 | 快速中止当前执行流（或由边界隔离策略处理，见第 15 章） |

> **准则**：不要把正常缺失包装成 `Err("not found")` 迫使调用方拆解错误，也不要在返回 `Result` 的函数里用 `-1` 充当错误哨兵（Static Lint `W1102` 会直接告警）。

---

## 3. 最小可运行真相：传播、回退与联合匹配

Kova v0.5.0 提供了一组正交的后缀与组合运算符，让显式错误处理保持扁平控制流（注意：早期版本的前缀 `try expr` 已废弃，触发 `W0114`；旧错误联合 `T ! E` 已移除，触发 `E0121`）：

| 语法 | 作用对象 | 语义说明 |
| --- | --- | --- |
| `expr?` | `Result[T, E]` / `Option[T]` | 成功解包 `T`；失败立即从当前函数 `return Err(e)`（或 `return None`） |
| `expr?.field` | `Option[S]` | `Some(s)` 时投影为 `Some(s.field)`，`None` 时短路返回 `None` |
| `opt ?? fallback` | `Option[T]` | `Some(v)` 返回 `v`，`None` 惰性求值并返回 `fallback` |
| `let Some(x) = opt else { ... }` | `Option[T]` | `None` 时执行发散块（`return` / `break` / `continue`） |
| `expr orelse fallback` | `Option[T]` | 显式回退表达式，右侧可为值或控制流块 |
| `res catch e { ... }` | `Result[T, E]` | `Ok(v)` 得 `v`；`Err(e)` 进入块内产生兜底值或提前返回 |

下面的完整示例演示了**强类型领域错误枚举**、**错误联合 `ParseErr | RangeErr`**、**后缀 `?`** 以及 **`@test` 验证**：

```kova
package demo.errors

import std.text.{parse_u64, trim}

pub enum ParseErr {
    EmptyInput,
    NotANumber,
}

pub enum RangeErr {
    PortOutOfRange(u64),
}

fn parse_raw_u64(raw: String) -> Result[u64, ParseErr] {
    let text = trim(raw)
    if text == "" {
        return Err(ParseErr.EmptyInput)
    }
    let Some(num) = parse_u64(text) else {
        return Err(ParseErr.NotANumber)
    }
    return Ok(num)
}

fn validate_port(port: u64) -> Result[u16, RangeErr] {
    if port == 0 || port > 65535 {
        return Err(RangeErr.PortOutOfRange(port))
    }
    return Ok(builtin.truncate[u16](port))
}

// 组合两个不同错误类型的子调用：无需手写包装枚举，直接声明错误联合 ParseErr | RangeErr
pub fn parse_port(raw: String, fallback_port: Option[u16]) -> Result[u16, ParseErr | RangeErr] {
    if trim(raw) == "" {
        if let Some(fb) = fallback_port {
            return Ok(fb)
        }
    }
    let n = parse_raw_u64(raw)?
    let port = validate_port(n)?
    return Ok(port)
}

@test("parse_port propagates union errors and applies ?? fallback")
fn test_parse_port_flow() -> void {
    let default_port: Option[u16] = None
    let effective = default_port ?? 8080
    assert_eq(parse_port("", Some(effective)) == Ok(8080), true)

    let bad = parse_port("70000", None)
    let code = bad catch err {
        match err {
            ParseErr.EmptyInput => 400,
            ParseErr.NotANumber => 400,
            RangeErr.PortOutOfRange(_) => 422,
        }
    }
    assert_eq(code, 422)
}
```

运行 `kova test`，测试直接通过。注意 `parse_port` 内部先后在 `parse_raw_u64(raw)?` 与 `validate_port(n)?` 处使用 `?` 传播了两种不同的错误枚举，编译器自动将它们归并进 `ParseErr | RangeErr`；而在测试里用 `catch err` 接住后，`match err` 强制穷尽覆盖两个枚举的全部变体。

---

## 4. 故意触发一次编译器拒绝：`E0711`

在 Kova 中，忘记处理一个 `Result` 不会编译通过。尝试故意丢弃 `validate_port` 的返回值：

```kova
fn broken_caller() -> void {
    validate_port(70000)
}
```

执行 `kova check` 会立即被编译器拒绝：

```text
error[E0711]: unused `Result` value must be observed via `?`, `catch`, `match`, or `let _ = ...`
 --> src/main.kova:2:5
  |
2 |     validate_port(70000)
  |     ^^^^^^^^^^^^^^^^^^^^ `Result[u16, RangeErr]` cannot be silently discarded
```

使用内置诊断说明查询原因与修复路径：

```bash
kova explain E0711
```

`Result` 承载着必须被决策的失败契约：
- 若函数自身返回 `Result`，用后缀 `?` 向上传播；
- 若在当前层兜底或转换，用 `catch err { ... }` 或 `match`；
- 极少数确信可安全忽略的场景，必须显式写出 `let _ = ...` 留痕。

> 注意：写成空恢复块 `catch {}` 同样会被 Static Lint `W1001`（`silent_catch_swallow`）拦截，且在 `--preset=agent` 下直接升为硬错误。

---

## 5. 心智模型与机制边界：领域枚举 vs `std.err.AnyError`

随着调用链变深，错误传播呈现清晰的两层结构：

```text
底层库 / 领域函数              ──▶ 返回精确 enum 或 A | B 错误联合（零堆分配、可穷尽匹配）
        │
        ▼  跨模块编排 / CLI / RPC 边界
应用层与诊断边界                ──▶ 转为 @unique std.err.AnyError（携带上下文链与脱敏字段）
```

### `std.err.AnyError` 的核心机制

标准库 `std.err` 为冷路径诊断提供了 `@unique` 动态错误链 `AnyError`：

1. **热路径零膨胀**：`AnyError` 在内存中只是一个单字不透明句柄，正常 `Ok` 分支不会因为携带堆栈/上下文字段而膨胀结构体尺寸。
2. **线性所有权（`@unique`）**：`.context(...)`、`.context_coded(...)`、`.with_field(...)` 均接收 `move self` 并返回包装后的新 `AnyError`。若在顶层用 `catch err` 接住且不再向上返回，**必须调用 `err.destroy()` 释放**（下一章我们将用 `defer` 让它在所有退出分支自动生效）。
3. **OOM 安全与脱敏**：
   - `AnyError.out_of_memory()` 标注 `@no_alloc`，返回静态哨兵，内存耗尽时不会二次崩溃；
   - `.with_sensitive_field(key, secret)` **绝不将明文敏感值写入运行时存储**，防止口令或令牌泄露进 JSON 日志。

```kova
import std.err.{AnyError, bail, ensure}

fn load_port_for_cli(raw: String, secret_token: String) -> Result[u16, AnyError] {
    ensure(raw != "", "E_EMPTY_ARG", "端口参数不能为空")?

    let port = parse_port(raw, None) catch err {
        let detail = match err {
            ParseErr.EmptyInput => "空输入",
            ParseErr.NotANumber => "非法数字格式",
            RangeErr.PortOutOfRange(v) => f"端口越界: {v}",
        }
        return Err(
            bail("E_INVALID_PORT", detail)
                .context_coded("E_CLI_CONFIG", "加载服务监听配置失败")
                .with_field("raw_input", raw)
                .with_sensitive_field("auth_token", secret_token)
        )
    }
    return Ok(port)
}

@io
pub fn main() -> i64 {
    let port = load_port_for_cli("70000", "sk-live-999") catch err {
        println(err.format_chain())
        err.destroy()
        return 1
    }
    println(f"listening on :{port}")
    return 0
}
```

注意不要在转换 `AnyError` 时只写裸 `?` 而不附加上下文（会触发 Lint `W111` `bare_anyerror_erasure`），应当在边界处补全 `.context(...)` 或 `.with_field(...)`。

---

## 6. 权衡与惯用写法（Do / Avoid）

| 场景 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **库与模块内部 API** | 返回具体领域 `enum` 或 `ErrA | ErrB` 联合 | 过早把底层库全换成 `AnyError`，剥夺调用方精确分支与零分配能力 |
| **值缺失 vs 操作失败** | 查表未命中返回 `Option[T]`，I/O 或解析错误返回 `Result[T, E]` | 在返回 `Result` 的函数里返回 `-1` 或 `""` 充当错误码（`W1102`） |
| **错误转换与恢复** | `catch err { return Err(...) }` 或 `let Some(x) = opt else { return ... }` | 使用空的 `catch {}` 静默吞掉错误（`W1001`） |
| **敏感上下文记录** | 使用 `err.with_sensitive_field("token", tok)` | 用 `with_field("token", tok)` 或 `f"{tok}"` 把密钥拼进错误消息 |
| **I/O 与并发超时边界** | 本章仅覆盖纯同步/解析失败；涉及单调截止时间 `Deadline` 与通道取消见第 15 章 | 把所有网络失败笼统归为字符串 `"io error"` |

---

## 7. 小结与微验证题

### 核心小结
1. `Option[T]` 表达正常缺失，`Result[T, E]` 表达可预期失败，Trap/断言拦截逻辑不变量 Bug。
2. `?`（传播）、`?.`（可选链）、`??`（空合并）、`let ... else`（早退）与 `catch`（就地恢复/转换）构成完整的显式错误流。
3. 编译器通过 `E0711` 强制所有 `Result` 必须被显式观测；`ErrA | ErrB` 消除中间层包装枚举样板；应用边界用 `@unique` 的 `std.err.AnyError` 串联诊断上下文。

### 微验证题
1. **代码诊断**：若一个函数声明返回 `Result[i64, AnyError]`，内部调用了返回 `Result[i64, ConfigErr]` 的辅助函数，为什么不能在调用处直接写 `?` 而不做 `catch` 转换？应该用什么组合最简洁地保留根因与字段？
2. **动手改造**：将本节 `load_port_for_cli` 中的 `err.format_chain()` 改为 `err.format_json()` 并运行，观察 `with_sensitive_field` 对 `auth_token` 的输出表现；思考如果在函数里有多个提前 `return` 分支，每次都手动写 `err.destroy()` 会有什么风险？（提示：下一章 `defer` 将彻底解决它。）
