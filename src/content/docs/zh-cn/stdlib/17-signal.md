---
title: "std.signal — 进程信号枚举与优雅停机监视"
description: "Kova v0.5.0 std.signal 标准库参考（@experimental）：Signal/SignalErr 枚举、跨平台信号编号映射与 ShutdownSignal 优雅停机等待。"
sidebar:
  order: 18
---

`std.signal` 在 `std.os.SignalWatcher` 之上提供了强类型的信号枚举与面向服务的优雅停机等待接口（`ShutdownSignal`），支持无超时阻塞等待、毫秒级超时等待以及单元测试信号注入。

> [!NOTE]
> `std.signal` 整包标注为 `@experimental(reason: "Signal handling is platform dependent")`，在应用中使用时可能需要配合 `@allow(experimental, reason: "...")` 显式确认，或关注跨平台语义差异。

- **包路径**：`std.signal`
- **常用导入**：
  ```kova
  import std.signal.{
      Signal, SignalErr, ShutdownSignal,
      signal_from_num, signal_to_num, signal_name,
  }
  ```
- **API 速查**：`kova query std.signal --json`

---

## 核心类型与错误枚举

| 类型 | 变体 / 字段 | 说明 |
| --- | --- | --- |
| `Signal` | `SigHup`、`SigInt`、`SigQuit`、`SigTerm`、`SigUsr1`、`SigUsr2`、`Other(i64)` | 标准信号类型；未知编号保留在 `Other(num)` 中 |
| `SignalErr` | `Busy`、`Canceled`、`Closed`、`InvalidSignal`、`System` | 信号监视器注册、等待或测试触发错误 |
| `ShutdownSignal` | 内部封装 `std.os.SignalWatcher` | 进程级优雅停机信号监视器（拷贝共享同一底层句柄，需调用 `close()` 释放） |

---

## 常用函数与方法速查

### 信号映射函数

| 函数 | 签名 | 说明 |
| --- | --- | --- |
| `signal_from_num` | `pub fn signal_from_num(num: i64) -> Signal` | 将操作系统信号编号转换为 `Signal` 枚举 |
| `signal_to_num` | `pub fn signal_to_num(sig: Signal) -> i64` | 将 `Signal` 转换回当前目标平台的系统编号 |
| `signal_name` | `pub fn signal_name(sig: Signal) -> String` | 返回规范名称（`"SIGHUP"`、`"SIGINT"`、`"SIGQUIT"`、`"SIGTERM"`、`"SIGUSR1"`、`"SIGUSR2"`、`"SIGOTHER"`） |

### `ShutdownSignal` 方法

| 方法 | 签名 | 说明 |
| --- | --- | --- |
| `ShutdownSignal.new` / `watch` | `pub fn new() -> Result[ShutdownSignal, SignalErr]`<br/>`pub fn watch() -> Result[ShutdownSignal, SignalErr]` | 注册进程级停机信号监听；若已有活跃监听器则返回 `Err(SignalErr.Busy)` |
| `wait` | `pub fn wait(self) -> Result[Signal, SignalErr]` | 挂起等待直到收到信号，若当前任务被取消则返回 `Err(SignalErr.Canceled)` |
| `wait_timeout_ms` | `pub fn wait_timeout_ms(self, timeout_ms: i64) -> Result[Option[Signal], SignalErr]` | 带毫秒超时的等待；超时返回 `Ok(None)`，负超时返回 `Err(SignalErr.InvalidSignal)` |
| `trigger_for_test` | `pub fn trigger_for_test(self, sig: Signal) -> Result[void, SignalErr]` | 测试用信号合成接口（仅支持 `SigInt` 与 `SigTerm`） |
| `close` | `pub fn close(self) -> void` | 关闭监视器并归还全局槽位 |

---

## 实战代码范例

### 范例 1：服务端主循环监听 `SIGINT` / `SIGTERM` 并优雅停机

```kova
package example.signal_shutdown

import std.io.{eprintln}
import std.signal.{ShutdownSignal, Signal, SignalErr, signal_name}

pub fn await_shutdown() -> Result[Signal, SignalErr] {
    let watcher = ShutdownSignal.watch()?
    defer watcher.close()

    eprintln("waiting for shutdown signal...")
    let sig = watcher.wait()?
    eprintln(f"received {signal_name(sig)}, shutting down gracefully")
    return Ok(sig)
}
```

### 范例 2：带轮询超时的停机检查与测试合成

```kova
package example.signal_test

import std.signal.{ShutdownSignal, Signal}

@test("ShutdownSignal receives synthetic SIGTERM")
fn test_synthetic_sigterm() -> void {
    let watcher = ShutdownSignal.new() catch { return }
    defer watcher.close()

    watcher.trigger_for_test(Signal.SigTerm) catch { return }
    let res = watcher.wait_timeout_ms(1000) catch { return }
    let _ = res
}
```

---

## 工程注意事项与常见陷阱

1. **进程级单实例限制（`SignalErr.Busy`）**：`ShutdownSignal` 底层复用 `std.os.SignalWatcher`，同一时刻整个进程只能有一个活跃的停机信号监视器。如果在架构中有多个子系统需要响应停机，应在进程入口处统一 `watch()`，收到信号后通过 `std.sync.Broadcast` 或 `TaskScope.cancel()` 广播给各个子模块。
2. **POSIX 与 Windows 平台差异**：
   - `SIGUSR1` 与 `SIGUSR2` 的数值随平台变化：在 macOS 上分别为 `30` / `31`，而在 Linux 与 Windows 映射表上分别为 `10` / `12`（`SIGHUP=1`、`SIGINT=2`、`SIGQUIT=3`、`SIGTERM=15` 跨表一致）。
   - Windows 控制台信号与 POSIX 异步信号的投递机制不同，`SIGUSR1`/`SIGUSR2`/`SIGHUP` 在 Windows 原生控制台环境中不可作为标准控制台中断信号产生。
3. **`trigger_for_test` 的信号白名单**：运行时的测试注入钩子目前仅支持合成 `Signal.SigInt` 与 `Signal.SigTerm`；传入其他 `Signal` 变体将直接返回 `Err(SignalErr.InvalidSignal)`。
4. **可协同取消**：当运行 `watcher.wait()` 的任务所在 `TaskScope` 被取消时，`wait` 会及时唤醒并返回 `Err(SignalErr.Canceled)`，不会导致退出挂死。
