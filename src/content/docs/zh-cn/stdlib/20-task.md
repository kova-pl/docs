---
title: "std.task — 结构化并发、任务作用域与任务本地上下文"
description: "Kova v0.5.0 std.task 标准库参考：TaskMgr 管理器、TaskScope 结构化作用域、LimitMgr、SpawnPermit、par/par3/par_settled 并行组合子、取消传播与 Local[T]。"
sidebar:
  order: 21
---

`std.task` 是 Kova 无染色结构化并发模型的执行底座。所有并发任务都在显式传递的 `TaskMgr` 上调度，并在词法受限的 `TaskScope` 内派发与等待。父任务取消或超时会自动向下游子任务传播，同时支持基于静态栈传递的任务本地元数据槽 `Local[T]`。

- **包路径**：`std.task`
- **常用导入**：
  ```kova
  import std.task.{
      TaskMgr, TaskScope, LimitMgr, SpawnPermit, TaskManager,
      TaskEntry, TaskErr, SpawnErr,
      scope, par, par3, par_settled,
      is_canceled, cancel_current, with_cancel_shield,
      worker_index, monotonic_now_ns,
      Local, LocalValue, request_id, locale, deadline,
  }
  ```
- **API 速查**：`kova query std.task --json`

---

## 核心类型、Trait 与错误枚举

| 类型 | 注解 / 变体 / 字段 | 语义与生命周期 |
| --- | --- | --- |
| `TaskErr` | `Timeout`、`Canceled` | `TaskMgr.join_until` 返回的等待错误 |
| `SpawnErr` | `Overloaded`、`ShuttingDown`、`TimedOut`、`Canceled`、`Other` | 准入过载、关闭、作用域超时或取消错误 |
| `TaskEntry` | `type TaskEntry = fn() -> void` | 任务入口闭包签名 |
| `TaskMgr` | `TaskMgr.new(workers)` / `isolated(workers, max_tasks)` / `local(max_tasks)` | 显式虚拟线程执行管理器；必须在所有子 `TaskScope` 销毁之后调用 `destroy(self)` |
| `TaskScope` | 结构化并发作用域 | 绑定 `TaskMgr` 与 `Deadline`（自动取父任务更早的截止时间）；使用 `defer scope.destroy()` 保证退出前收口排干（drain） |
| `SpawnPermit[Payload]` | `@unique` | 两阶段任务准入令牌；先预留槽位再通过 `spawn_with_permit(move self, body)` 提交，确保移动 `@unique` 载荷不会因过载丢失 |
| `LimitMgr` | 包装 `TaskMgr` 与并发上限 | 实现 `TaskManager` trait，统计 `admitted_count()` / `rejected_count()`，需调用 `destroy(self)` |
| `TaskManager` | Trait：`spawn_entry`、`join_all`、`active_count` | `TaskMgr` 与 `LimitMgr` 共同实现的管理器抽象 |
| `Local[T]` | 只读继承的任务本地槽位（`T: LocalValue`） | 通过 `with(value, body)` 临时覆盖，子任务在 `spawn` 时自动继承快照 |
| `LocalValue` | Trait：`encode_local` / `decode_local` | 内置实现：`String`、`i64`、`u64`、`bool` |

---

## 常用函数与方法速查

### `TaskMgr` 与 `SpawnPermit`

| 方法 | 签名 | 效应 / 说明 |
| --- | --- | --- |
| `TaskMgr.new` | `pub fn new(workers: i64) -> TaskMgr` | 创建多线程管理器（`workers == 0` 取宿主核数，任务数不限） |
| `TaskMgr.isolated` | `pub fn isolated(workers: i64, max_tasks: i64) -> TaskMgr` | 创建独立池并限制最大同时活跃任务数 |
| `TaskMgr.local` | `pub fn local(max_tasks: i64) -> TaskMgr` | 创建单线程本地管理器（任务仅在创建线程运行 `join` 时推进） |
| `spawn` | `pub fn spawn(self, body: TaskEntry) -> Result[void, SpawnErr]` | 直接派发任务（仅推荐在托管顶层或受控生命周期内使用） |
| `try_spawn_permit` | `pub fn try_spawn_permit[Payload](self) -> Result[SpawnPermit[Payload], SpawnErr]` | 预留任务槽位；通过 `permit.spawn_with_permit(move || { ... })` 提交或 `permit.destroy()` 放弃 |
| `offload_cpu` | `pub fn offload_cpu[T](self, body: @no_suspend fn() -> T) -> Result[T, SpawnErr]` | 将 CPU 密集计算卸载到专用 OS 线程池，不阻塞协作调度器 |
| `join_until` / `join` | `pub fn join_until(self, limit: Deadline) -> Result[void, TaskErr]`<br/>`pub fn join(self, deadline_ns: i64) -> bool` | 等待所有任务完成 |
| `spawned` / `completed` / `active` | `pub fn active(self) -> i64` 等 | 观测调度计数 |
| `destroy` | `pub fn destroy(self) -> void` | 销毁管理器 |

### `TaskScope` 与结构化组合子

| 符号 | 签名 | 说明 |
| --- | --- | --- |
| `TaskScope.new` | `pub fn new(mgr: TaskMgr, limit: Deadline) -> TaskScope` | 创建绑定到 `mgr` 的作用域（有效截止时间取 `limit` 与父级截止时间的较早者） |
| `TaskScope.spawn` | `pub fn spawn(self, body: TaskEntry) -> Result[void, SpawnErr]` | 在作用域内派发子任务 |
| `TaskScope.cancel` / `join` / `destroy` | `cancel(self)`、`join(self) -> Result[void, SpawnErr]`、`destroy(self)` | 主动取消作用域内全部子任务；`join` 关闭准入并等待全部子任务结束 |
| `scope` | `pub fn scope[T](mgr: TaskMgr, limit: Deadline, body: fn(TaskScope) -> T) -> Result[T, SpawnErr]` | 闭包式作用域封装：运行 `body` 并自动完成 `join` 与清理 |
| `par` | `pub fn par[A, B, E](mgr: TaskMgr, first: fn() -> Result[A, E], second: fn() -> Result[B, E], discard_first: fn(Result[A, E]) -> void, discard_second: fn(Result[B, E]) -> void) -> Result[Result[(A, B), E], SpawnErr]` | 并行运行两分支，任一业务出错即快速取消另一分支；未返回的分支结果由 `discard_*` 在 drain 后清理 |
| `par3` | `pub fn par3[A, B, C, E](...) -> Result[Result[(A, B, C), E], SpawnErr]` | 三分支并行 fail-fast 组合子（同样通过 `discard_*` 保证线性值不泄漏） |
| `par_settled` | `pub fn par_settled[A, B, E](...) -> Result[(Result[A, E], Result[B, E]), SpawnErr]` | 独立等待两分支各自结算业务错误，仅在作用域失败时调用 `discard_*` |

### 取消、屏蔽与任务本地槽

| 符号 | 签名 | 效应 / 说明 |
| --- | --- | --- |
| `is_canceled` | `pub fn is_canceled() -> bool` | 检查当前任务是否已被取消或超过有效截止时间 |
| `cancel_current` | `pub fn cancel_current() -> void` | `@no_suspend`；标记当前任务为已取消 |
| `with_cancel_shield` | `pub fn with_cancel_shield[T](timeout_ms: i64, body: fn() -> T) -> T` | 在清理关键期屏蔽外部取消信号（受非负 `timeout_ms` 有界保护） |
| `worker_index` | `pub fn worker_index() -> i64` | `@no_suspend`；查询当前 OS 工作线程索引 |
| `monotonic_now_ns` | `pub fn monotonic_now_ns() -> i64` | `@no_suspend`；读取单调时钟纳秒计数 |
| `Local.new` / `get` / `get_or` / `with` | `pub fn with[R](self, value: T, body: fn() -> R) -> R` 等 | 自定义或标准上下文槽的读写与作用域覆盖 |
| `request_id` / `locale` / `deadline` | `pub fn request_id() -> Local[String]` 等<br/>`pub fn deadline() -> Option[Deadline]` | 标准上下文槽与当前有效截止时间查询（含 `with_cancel_shield` 影响） |

---

## 实战代码范例

### 范例 1：使用 `scope`、继承 `Local` 与 `par` 并行获取数据

```kova
package example.task_par

import std.task.{Local, SpawnErr, TaskMgr, par, request_id}
import std.time.{Deadline, Duration}

fn noop_discard(res: Result[i64, String]) -> void {
    match res {
        Ok(_) => {},
        Err(_) => {},
    }
}

pub fn load_dashboard(mgr: TaskMgr, req_id: String) -> Result[Result[(i64, i64), String], SpawnErr] {
    return request_id().with(req_id, || {
        return par[i64, i64, String](
            mgr,
            || -> Result[i64, String] {
                let current_req = request_id().get_or("none")
                let _ = current_req
                return Ok(42)
            },
            || -> Result[i64, String] {
                return Ok(100)
            },
            noop_discard,
            noop_discard,
        )
    })
}
```

### 范例 2：卸载 CPU 密集计算与取消检查

```kova
package example.task_offload

import std.task.{SpawnErr, TaskMgr, is_canceled}

@no_suspend
fn heavy_checksum(seed: i64) -> i64 {
    let mut acc = seed
    for i in 0..100000 {
        acc = (acc * 31 + i) % 1000000007
    }
    return acc
}

pub fn compute_with_cancel_check(mgr: TaskMgr, seed: i64) -> Result[i64, SpawnErr] {
    if is_canceled() {
        return Err(SpawnErr.Canceled)
    }
    return mgr.offload_cpu(|| -> i64 {
        return heavy_checksum(seed)
    })
}
```

---

## 工程注意事项与常见陷阱

1. **不要在主线程直接对 `TaskMgr.local` 调用 `scope()`**：`TaskMgr.local` 的任务只在调用 `mgr.join(...)` 时于当前线程推进。如果从外部线程调用阻塞等待 `children.join()` 的 `scope(local_mgr, ...)`，在单线程无推进驱动的情况下会导致永久等待；`scope()` 要求传入 `TaskMgr.isolated` / `TaskMgr.new`，或仅在已经在运行中的 `local` 任务内部使用。
2. **清理时销毁顺序与防死锁**：`TaskScope` 的 `defer scope.destroy()` 必须位于 `TaskMgr` 的 `defer mgr.destroy()` 之后（即先销毁所有 `TaskScope`、再销毁 `TaskMgr`），以确保所有子任务在管理器释放之前已经完成排干（drain）。
3. **关键清理段使用 `with_cancel_shield` 必须设有限超时**：`with_cancel_shield(timeout_ms, ...)` 会暂缓取消信号以便提交写日志或释放远端租约，但 `timeout_ms` 必须非负且合理有界，否则会延迟整个 `TaskScope` 的优雅停机。
4. **`par` / `par3` 的所有权安全**：当分支返回包含 `@unique` 资源的结果时，失败取消路径下未返回给调用方的那一支会在全部子任务排干后交给 `discard_first` / `discard_second` 清理，切勿在 `discard` 回调里空置 `@unique` 值。
