---
title: "std.err · 动态错误链与故障隔离"
description: "std.err 参考：@unique 链式动态错误 AnyError、ErrorDisplay trait、结构化上下文与敏感字段脱敏、ServiceErrMgr / StrictErrMgr 故障策略与 isolate[T] 任务 Trap 隔离。"
sidebar:
  order: 7
---

在 Kova 中，库接口通常使用具体枚举错误（如 `BytesErr`、`FsErr`）提供零开销的精确匹配；而当进入应用编排层、跨模块聚合错误、或需要沿调用边界逐层附加上下文与结构化字段时，`std.err` 提供完整的解决方案：
- **`AnyError`**：`@unique` 堆分配动态错误对象，支持多层 `context` 包装、错误聚合（`aggregate`）、结构化键值字段（及敏感字段脱敏 `with_sensitive_field`）与 JSON/链式输出。
- **故障管理器与隔离边界**：`ErrorManager` trait、`ServiceErrMgr`、`StrictErrMgr`、`TrapInfo`、`TrapDecision` 以及 `isolate[T: ModeCrossing]`，用于在受控边界捕获不可恢复 Trap 并防止锁污染扩散。

> **导入方式**：
> ```kova
> import std.err.{AnyError, ErrorDisplay, ErrorFrame, bail, err_ctx, err_field, ensure}
> import std.err.{ServiceErrMgr, StrictErrMgr, TrapInfo, TrapKind, TrapDecision, ErrorManager, isolate}
> ```
> 速查命令：`kova query std.err --json`

---

## 核心类型、枚举与 Trait

| 名称 | 种类 | 关键字段 / 变体与所有权 | 说明 |
| --- | --- | --- | --- |
| `ErrorDisplay` | `trait` | `fn error_code(self) -> String`<br/>`fn error_message(self) -> String` | 统一错误展示接口；`AnyError` 已默认实现。 |
| `ErrorFrame` | `struct` | `pub site_id: u32`、`pub depth: i64` | 错误链中的单个调用点与深度帧信息。 |
| `AnyError` | `@unique struct` | `handle: OpaqueHandle[ColdErrorTag]` | 动态错误链核心拥有者；**必须显式销毁** `destroy(move self)` 或通过 `context` / `err_ctx` 转移所有权。 |
| `ServiceErrMgr` / `StrictErrMgr` | `struct` | `destroy(self) -> void`、`trap_count() -> i64`、`last_trap() -> String` | 两种内置故障策略实现：服务端隔离恢复策略与严格立即中止策略。 |
| `TrapKind` | `enum` | `QuotaExceeded`、`BoundsOutOfRange`、`ArithmeticOverflow`、`DivByZero`、`PoisonedLock`、`ReentrantIter`、`IslandViolation`、`ExplicitPanic`、`RuntimeTrap` | 运行时 Trap 分类枚举。 |
| `TrapInfo` | `struct` | `pub kind: TrapKind`、`pub message: String`、`pub pcs: [8]usize`、`pub pc_count: u32`、`pub holding_shared_lock: bool` | 捕获的 Trap 快照（含最多 8 帧 PC 地址与持锁标记）。 |
| `TrapDecision` | `enum` | `IsolateTask`、`AbortProcess`、`PoisonAndAbort` | `ErrorManager.decide` 返回的处置决策。 |
| `ErrorManager` | `trait` | `@no_suspend fn decide(self, info: TrapInfo, holding_shared_lock: bool) -> TrapDecision` | 自定义 Trap 策略接口（强制 `@no_suspend`）。 |

---

## 常用函数与方法速查

### `AnyError` 构造、包装与观测

| 签名 | 效应注解 | 说明 |
| --- | --- | --- |
| `AnyError.out_of_memory() -> AnyError` | `@no_alloc` | 零堆分配构造静态 OOM 错误哨兵（可在内存耗尽路径安全返回）。 |
| `AnyError.new(message: String) -> AnyError` / `msg(message: String) -> AnyError` | — | 创建带消息的错误节点。 |
| `AnyError.coded(code: String, message: String) -> AnyError` | — | 创建带机器可读错误码 `code` 与描述消息的错误。 |
| `err.context(move self, message: String) -> AnyError` | — | 消费原错误并包装一层新上下文消息，返回新的 `AnyError`。 |
| `err.context_coded(move self, code: String, message: String) -> AnyError` | — | 包装带自定义错误码的上下文层。 |
| `AnyError.aggregate(code: String, message: String, move children: []AnyError) -> AnyError` | — | 将多个子错误聚合为一个父级错误链。 |
| `err.with_field(move self, key: String, val: String) -> AnyError` | — | 附加结构化键值字段（适合日志与追踪导出）。 |
| `err.with_sensitive_field[T](move self, key: String, _value: T) -> AnyError` | — | 记录脱敏占位字段，绝不把明文敏感值写入错误链。 |
| `err.code(self) -> String` / `message(self) -> String` | — | 获取顶层错误码与消息。 |
| `err.root_code(self) -> String` / `root_message(self) -> String` | — | 沿因果链直达最底层根因的错误码与消息。 |
| `err.depth(self) -> i64` / `cause_count(self) -> i64` | — | 查询错误链深度与聚合子因数量。 |
| `err.has_code(self, code: String) -> bool` / `frame_at(self, index: i64) -> Option[ErrorFrame]` / `find_code(self, code: String) -> Option[ErrorFrame]` | — | 检查链中是否包含特定错误码或按帧索引检索。 |
| `err.format_json(self) -> String` / `format_chain(self) -> String` | — | 序列化为结构化 JSON 或多行人类可读因果链文本。 |
| `err.destroy(move self) -> void` | — | 释放冷路径错误链（`AnyError.live_count() -> i64` 可在测试中断言无泄漏）。 |

### 组合辅助函数与故障隔离

| 签名 | 说明 |
| --- | --- |
| `bail(code: String, message: String) -> AnyError` | 语义化构造带错误码的 `AnyError`。 |
| `err_ctx[T](move res: Result[T, AnyError], message: String) -> Result[T, AnyError]` | 对 `Err(e)` 附加上下文信息，`Ok(v)` 原样透传。 |
| `err_field[T](move res: Result[T, AnyError], key: String, val: String) -> Result[T, AnyError]` | 对 `Err(e)` 附加结构化字段，`Ok(v)` 原样透传。 |
| `ensure(cond: bool, code: String, message: String) -> Result[void, AnyError]` | 当 `!cond` 时立即返回 `Err(AnyError.coded(code, message))`。 |
| `isolate[T: ModeCrossing](body: fn() -> T) -> Result[T, TrapInfo]` | 在隔离沙箱内执行回调，捕获运行期 Trap 并运行已注册清理，返回 `Err(TrapInfo)`（而非直接崩溃整个进程）。 |

---

## 实战代码范例

### 范例 1：`AnyError` 分层上下文包装与敏感字段脱敏

```kova
package demo.err_chain

import std.err.{AnyError, bail, ensure, err_ctx, err_field}

fn parse_port(raw: i64) -> Result[i64, AnyError] {
    ensure(raw > 0 && raw <= 65535, "E_PORT_RANGE", "port out of valid TCP range")?
    return Ok(raw)
}

pub fn load_endpoint(raw_port: i64, api_token: String) -> Result[i64, AnyError] {
    let port = err_ctx(parse_port(raw_port), "failed to load service endpoint")
    let port_val = err_field(move port, "port_raw", f"{raw_port}") catch err {
        let enriched = (move err).with_sensitive_field("api_token", api_token)
        return Err(move enriched)
    }
    return Ok(port_val)
}
```

### 范例 2：使用 `isolate` 捕获任务边界 Trap

```kova
package demo.err_isolate

import std.err.{TrapInfo, TrapKind, isolate}

pub fn safe_compute(divisor: i64) -> Result[i64, TrapKind] {
    let res: Result[i64, TrapInfo] = isolate(|| -> i64 {
        return 100 / divisor
    })
    let val = res catch trap {
        return Err(trap.kind)
    }
    return Ok(val)
}
```

---

## 工程注意事项与常见陷阱

1. **不要忘记释放 `AnyError`**：`AnyError` 是 `@unique` 类型；如果你用 `catch err { ... }` 接住错误且不再向上返回，必须在分支内调用 `err.destroy()`（或用 `AnyError.live_count()` 在测试收尾检查是否归零）。
2. **`out_of_memory()` 是零分配哨兵**：在底层内存不足分支应使用 `AnyError.out_of_memory()`（`@no_alloc`），避免构造错误消息本身再次触发 OOM。
3. **及时复制 `TrapInfo` 消息**：`isolate` 返回的 `TrapInfo.message` 来自运行时线程/任务本地陷阱缓冲区，若后续在同一执行流再次触发新的 Trap，应先复制或消费其消息内容。
4. **持锁期间 Trap 判定**：当 `holding_shared_lock == true` 时，`ServiceErrMgr` 与 `StrictErrMgr` 会评估锁状态以决定是安全隔离（`IsolateTask`）还是防毒化中止（`PoisonAndAbort`），避免损坏共享状态。
