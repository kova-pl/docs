---
title: 第 13 章：错误处理与传播体系
description: 全面掌握 Kova v0.5.0 的分层错误处理模型：Option 与 Result、后缀 ?、?.、??、let...else、orelse、catch、错误联合、std.err.AnyError 诊断链与 I/O 截止时间边界。
sidebar:
  label: "13　错误处理与传播"
  order: 13
---

在系统软件中，失败从来不是“异常情况”，而是日常现实：磁盘会满、网络会超时、报文会截断、配额会耗尽。如果语言用隐式异常把错误路径藏在正常控制流之下，资源清理与边界审计就会变得极其脆弱。

Kova 没有 `try`/`throw` 异常机制。所有可恢复的失败都作为**显式返回值**流经类型系统，并配有一组高度顺手的后缀与组合运算符，让你既能写得简洁，又能让每一个提前退出点肉眼可见。

## 三种失败类别的清晰边界

在写下任何函数签名之前，先判断它可能遇到的状况属于哪一类：

1. **正常的“值不存在” → `Option[T]`**
   例如哈希表按 key 查找未命中、数组下标安全访问越界、解析可选命令行参数。缺少值本身不包含复杂错误原因，返回 `Some(value)` 或 `None`。
2. **可预期的运行时失败 → `Result[T, E]`**
   例如文件打不开、网络连接超时、JSON 语法非法、容器分配失败。调用方可以且应当决策是重试、降级还是向上汇报，返回 `Ok(value)` 或 `Err(error)`。
3. **违反程序不变量的 Bug → 断言/中止（Trap）**
   例如数组裸下标越界、不变量断言 `assert_msg(cond, "...")` 失败、非 `try_*` 容量方法在内存耗尽时快速失败。这类错误表明代码逻辑本身存在缺陷或不可恢复环境故障。

## 运算符与语法全景（v0.5.0 规范）

> **v0.5.0 重要语法提醒**：早期版本的**前缀 `try expr` 语法已正式退役**！在 Kova v0.5.0 中，错误传播一律使用**后缀 `?`**，配合 `?.`、`??`、`let ... else`、`orelse` 和 `catch` 构成完整体系。

| 语法 | 作用对象 | 行为说明 | 典型写法 |
| --- | --- | --- | --- |
| `expr?` | `Result[T, E]` / `Option[T]` | **后缀传播**：成功解包 `T`，失败立即 `return Err(e)`（或 `return None`） | `let cfg = load_config(path)?` |
| `expr?.field` | `Option[S]` | **可选链**：为 `Some(s)` 时返回 `Some(s.field)`，为 `None` 时短路返回 `None` | `let port = cfg?.server?.port` |
| `expr ?? fallback` | `Option[T]` | **空值合并**：为 `Some(v)` 返回 `v`，为 `None` 求值并返回 `fallback` | `let host = env_host ?? "127.0.0.1"` |
| `let Some(x) = opt else { ... }` | `Option[T]` | **守卫解包**：`None` 时执行发散块（`return` / `break` / `continue`） | `let Some(n) = a.checked_add(1) else { return -1 }` |
| `expr orelse fallback` | `Option[T]` | **备选/早退**：支持值回退或带控制流块回退（简单值回退推荐 `??`，早退推荐 `let Some(...) = ... else`） | `let head = list.get(0) orelse { return Err(Empty) }` |
| `expr catch e { ... }` | `Result[T, E]` | **就地捕获**：`Ok(v)` 得 `v`，`Err(e)` 进入块内处理（返回替代值或提前返回） | `let n = parse(s) catch e { return Err(wrap(e)) }` |

### 后缀 `?` 的链式组合

因为 `?` 是后缀运算符，它可以自然地与方法调用和链式操作无缝衔接，完全避免了嵌套括号：

```kova
fn read_user_port(path: String) -> Result[u16, ConfigErr] {
    let raw = read_text(path)?
    let parsed = parse_config(raw)?
    let port = parsed.network?.port ?? 8080
    return Ok(port)
}
```

### `catch`：就地恢复或转换错误

当你不想直接把底层错误原封不动往上抛，而是想提供默认值、记录日志或转换成上层领域错误时，使用 `catch`：

```kova
// 1. 不关心具体错误值，直接提供兜底值
let timeout_ms = parse_timeout(raw) catch { 5000 }

// 2. 绑定错误值 `e`，进行穷尽匹配或转换
let code = process_order(service, order_id) catch e {
    match e {
        OrderErr.NotFound(id) => {
            println(f"订单不存在: {id}")
            404
        },
        OrderErr.InvalidAmount => 400,
    }
}

// 3. 在 catch 块中提前返回转换后的错误
let payload = decode_frame(bytes) catch err {
    return Err(ServiceErr.BadFrame(err))
}
```

## 领域错误枚举与错误联合（Error Unions）

在编写库代码或核心业务逻辑时，推荐使用强类型的 `enum` 定义领域错误：

```kova
pub enum OrderErr {
    NotFound(i64),
    InvalidAmount,
}

pub enum DbErr {
    Timeout,
    ConnectionLost,
}
```

如果一个中层函数同时调用了返回 `Result[_, OrderErr]` 和 `Result[_, DbErr]` 的两个子函数，在很多语言里你不得不专门再写一个包装枚举和一堆 `From` 转换样板。

Kova 支持轻量级的**错误联合类型 `OrderErr | DbErr`**：

```kova
fn process_order(id: i64, db_ok: bool) -> Result[i64, OrderErr | DbErr] {
    let base = fetch_price(id)?
    let bonus = query_db(db_ok)?
    return Ok(base + bonus)
}
```

调用方使用 `catch` + `match` 可以直接对联合中的全部变体进行穷尽匹配：

```kova
let status = process_order(404, true) catch e {
    match e {
        OrderErr.NotFound(_) => 404,
        OrderErr.InvalidAmount => 400,
        DbErr.Timeout => 504,
        DbErr.ConnectionLost => 503,
    }
}
```

编译器会静态检查联合中的所有错误变体是否都已覆盖，既消除了样板转换，又不损失一丝类型安全。

## 应用级诊断链：`std.err.AnyError`

当错误跨越多个模块向上冒泡至 CLI、HTTP 网关或后台工作线程边界时，光有一个裸枚举往往不够——运维和排障需要知道**完整的调用上下文链、机器可读错误码、结构化诊断字段，以及多个子任务的聚合错误**。

标准库 `std.err` 提供了专为冷路径优化的 `@unique` 错误包 **`AnyError`**：

- **正常路径零开销**：`AnyError` 在内存中只是一个单字不透明句柄（Opaque Handle），不膨胀 `Result` 的热路径体积；
- **严格线性所有权**：标记为 `@unique`，在跨边界附加 context、字段或聚合时通过 `move self` 零拷贝转移包所有权，消费完毕后由顶层调用 `.destroy()` 释放；
- **OOM 安全兜底**：`AnyError.out_of_memory()` 标注了 `@no_alloc`，返回运行时预发布的静态不可变视图，即使在内存完全耗尽时也能安全构造错误而不触发二次崩溃；
- **敏感字段脱敏**：`.with_sensitive_field(key, value)` **刻意绝不将敏感值传入底层运行时存储**，防止密码、令牌意外泄露进错误日志或 JSON 序列化输出。

### 完整实战示例

```kova
import std.err.{AnyError, bail, ensure}

fn load_tenant_quota(tenant_id: String, api_secret: String) -> Result[i64, AnyError] {
    ensure(tenant_id != "", "INVALID_TENANT", "tenant_id 不能为空")?

    let raw = fetch_quota_record(tenant_id) catch err {
        return Err(
            err
                .context_coded("QUOTA_LOAD_FAILED", "读取租户配额失败")
                .with_field("tenant_id", tenant_id)
                .with_sensitive_field("api_secret", api_secret)
        )
    }

    if raw < 0 {
        return Err(bail("CORRUPT_QUOTA", f"非法配额值: {raw}"))
    }
    return Ok(raw)
}

@io
fn handle_cli() -> i64 {
    let quota = load_tenant_quota("acme", "sk-live-secret") catch err {
        defer err.destroy()
        println(err.format_chain())
        // 也可输出机器可读 JSON 供日志采集或智能体消费：
        // println(err.format_json())
        return 1
    }
    println(f"quota = {quota}")
    return 0
}
```

### `AnyError` 常用能力速查

- **构造**：`AnyError.new(msg)`、`AnyError.coded(code, msg)`、`AnyError.out_of_memory()`、`bail(code, msg)`、`ensure(cond, code, msg)`
- **附加语境（`move self -> AnyError`）**：`.context(msg)`、`.context_coded(code, msg)`、`.with_field(k, v)`、`.with_sensitive_field(k, secret)`
- **聚合多错误**：`AnyError.aggregate(code, msg, move children)`（适合并发 fan-out 收集多个失败分支）
- **检索与格式化**：`.code()`、`.message()`、`.root_code()`、`.root_message()`、`.depth()`、`.has_code(code)`、`.format_chain()`、`.format_json()`
- **释放**：`.destroy()`（遵守唯一规范析构签名）

### 库代码 vs 应用代码的选型原则

- **底层库与领域模块**：优先返回精确的强类型 `enum`（如 `IoErr`、`CollectionErrorKind`、`ParseErr`），使调用方可以无分配、无字符串匹配地精确分支处理；
- **顶层应用、CLI、RPC/HTTP 边界**：使用 `AnyError` 汇集来自不同层的错误并挂接业务上下文、脱敏字段与结构化 JSON 输出。

## I/O 错误边界与单调截止时间（Deadline）

在网络与存储 I/O 中，最容易引发线上雪崩的错误设计是把“超时、取消、对端正常关闭（EOF）与内存不足”混为一谈。Kova v0.5.0 标准库 `std.io` 对此做出了清晰划分：

1. **单一绝对单调截止时间（Monotonic Deadline）**：一次带超时的复合 I/O 操作（包括多次短读/短写与内部重试）全程共用同一个绝对截止时间点，绝不在重试时静默重置超时。
2. **错误语义严格正交**：`IoErr` 明确区分 `TimedOut`（截止时间到期）、`Canceled`（上级任务取消）、`UnexpectedEof`（提前遇到 EOF）、`WriteZero`（写入零进展）、`OutOfMemory`（分配失败）与 `Closed` / `InvalidInput`。
3. **短读/短写原语与完整循环辅助分离**：
   - `Reader.read(mut self, dst: []mut u8) -> Result[usize, IoErr]`：允许短读，仅初始化返回的字节前缀；对非空 `dst` 返回 `Ok(0)` 表示正常 EOF。
   - `Writer.write(mut self, src: []u8) -> Result[usize, IoErr]`：允许短写，绝不保留 `src`。
   - `io.read_exact(reader, dst)` 与 `io.write_all(writer, src)`：负责在剩余切片上推进直到全部完成，空切片立即成功，遇到提前 EOF 或零写入进展时立刻返回精确错误，并原样保留截止时间。

---

至此，你已经系统掌握了 Kova 的语言核心、线性所有权、显式清理、内存管理器与错误处理体系。在接下来的第四部分中，我们将探讨 Kova 如何在此基础上构建**无染色结构化并发、静态效果验证、编译期元编程与安全的 C FFI 边界**。
