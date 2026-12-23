---
title: "错误设计与恢复策略"
description: "掌握 Kova 的 Result 与 Option 操作符、std.err 冷错误包与 site_id 追踪、with_sensitive_field 脱敏，以及按可恢复性分层的错误设计原则。"
sidebar:
  order: 11
  label: "错误设计与 std.err"
---

Kova 没有隐式异常（Exceptions），也不鼓励用哨兵值掩盖故障。所有可恢复的失败都通过类型系统显式体现在函数签名中，而真正的上下文诊断信息则由 `std.err` 的**冷路径错误包（Cold Error Packet）**在几乎零热路径开销的前提下完整保留。

---

## 1. 错误传播操作符：`?`、`?.`、`??` 与 `catch`

Kova 为 `Result[T, E]` 和 `Option[T]` 提供了一组紧凑且无歧义的控制流操作符：

| 操作符 | 适用类型 | 语义 |
| :--- | :--- | :--- |
| `expr?` | `Result[T, E]` / `Option[T]` | 成功解包 `Ok`/`Some`；失败则立即向当前函数外层返回 `Err`/`None` |
| `expr?.field` | `Option[T]` | 可选链访问，若为 `None` 则整体求值为 `None` |
| `expr ?? fallback` | `Option[T]` 或 `Result[T, E]` | 空值合并，失败时返回右侧默认值或执行右侧发散块（如 `return Err(...)`） |
| `expr catch { ... }` | `Result[T, E]` | 局部捕获错误并就地处理或转换，无需向外传播 |

```kova
import std.err.{AnyError}

fn parse_port(raw: Option[i64]) -> Result[i64, AnyError] {
    let port = raw ?? { return Err(AnyError.coded("CFG_MISSING", "port is required")) }
    if port <= 0 || port > 65535 {
        return Err(AnyError.coded("CFG_RANGE", "port out of range"))
    }
    return Ok(port)
}

fn load_port(raw: Option[i64]) -> i64 {
    let port = parse_port(raw) catch {
        return 8080
    }
    return port
}
```

---

## 2. `std.err`：冷路径错误包与 `site_id`

在高性能服务中，如果每次错误都分配堆上的堆栈帧字符串，会污染正常执行路径的指令缓存与分支预测。`std.err.AnyError` 采用**冷错误包（Cold Packet）**设计：

- `AnyError` 内部仅持有一个轻量不透明句柄，正常成功路径（`Ok(...)`）完全不触碰错误包分配。
- 编译器会在直接调用 `AnyError.new`、`AnyError.coded`、`context`、`context_coded` 时自动注入源码位置编号 **`site_id: u32`**，无需昂贵的运行时符号表回溯即可精确定位错误产生与包装的每一跳。
- 多个错误上下文视图共享底层冷错误包，并支持聚合多子错误（`AnyError.aggregate`）。

### 常用构造方法与上下文链

```kova
import std.err.{AnyError, bail, ensure, err_ctx}

fn validate_token(token: String) -> Result[void, AnyError] {
    ensure(token.len() >= 8, "AUTH_SHORT", "token length must be at least 8")?
    return Ok(void)
}

fn authenticate(token: String) -> Result[void, AnyError] {
    let res = validate_token(token)
    return err_ctx(move res, "authentication failed")
}
```

遍历 `AnyError` 中的完整因果链与诊断输出：

- `err.code()` / `err.root_code()`：获取当前层或根因错误码；
- `err.message()` / `err.root_message()`：获取当前层或根因描述；
- `err.has_code("AUTH_SHORT")`：沿因果链检索特定错误码；
- `err.frames()`：返回 `ErrorFrames` 迭代器，逐帧产出包含 `code`、`message`、`site_id` 和 `depth` 的 `ErrorFrame`；
- `err.format_chain()` / `err.format_json()`：直接输出人类可读链式文本或结构化 JSON。

`AnyError` 标记为 `@unique` 并实现 `Drop`。当它离开作用域且没有被 `move` 消费时，编译器会自动释放底层冷错误包，无需手写 `defer`。

---

## 3. 安全脱敏：`with_sensitive_field`

在向外部日志、审计或监控导出错误报告时，绝不能把密钥、令牌或用户隐私直接拼进错误消息。`AnyError` 提供了 `with_field` 与 `with_sensitive_field` 两个接口：

```kova
import std.err.{AnyError}

fn verify_secret(key_id: String, raw_secret: String) -> Result[void, AnyError] {
    let err = AnyError.coded("SECRET_MISMATCH", "key verification failed")
        .with_field("key_id", key_id)
        .with_sensitive_field("secret", raw_secret)
    return Err(err)
}
```

:::tip[零泄露保证]
`with_sensitive_field[T](self, key: String, _value: T)` 在设计上**根本不会把 `_value` 传递给运行时**——冷错误包仅记录该字段名存在且被标记为不透明敏感字段（`opaque: true`），从而在架构层面杜绝敏感数据意外序列化到日志或遥测流中。
:::

---

## 4. 按可恢复性设计错误类型

良好的错误设计应该与调用方的**恢复能力**相匹配，遵循以下四级决策树：

1. **缺失是预期常态 → `Option[T]`**
   如哈希表查找、配置可选字段、迭代器 `next()`。不要用 `Result` 包装“正常情况下本来就可能没有”的值。
2. **调用方可按枚举分支精确恢复 → `Result[T, DomainErr]`**
   如 `std.alloc.AllocErr`（`OutOfMemory` / `BudgetExceeded` / `InvalidLayout`）或 `std.net.NetErr`。强类型枚举让调用方必须通过 `match` 显式处理每一种可恢复分支。
3. **跨边界聚合与诊断报告 → `Result[T, AnyError]`**
   在 CLI 入口、RPC 边界、配置加载器等需要携带多层上下文链和结构化字段的层使用 `AnyError`。
4. **程序逻辑不变量被破坏（Bug）→ `assert_msg` / `TrapAction`**
   数组越界、内部状态机不可能到达的分支属于程序员 Bug，而非运行时环境故障，应尽早失败（Fail Fast）或由任务隔离边界（`TrapAction.IsolateTask`）捕获隔离，而不是伪装成业务错误继续运行。

---

## 下一步

- 下一章：[编译期求值与元数据内建](../12-comptime-builtins/) —— 探索 `comptime` 沙箱、`@cfg`、`@annotation` 以及编译期类型布局反射。
