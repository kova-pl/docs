---
title: "std.process — 子进程执行、输出捕获与当前进程控制"
description: "Kova v0.5.0 std.process 标准库参考：Cmd 命令构造器、CmdOutput 捕获与资源释放、超时与输出截断限制，以及 current_pid/env_get/exit。"
sidebar:
  order: 17
---

`std.process` 提供安全的子进程生成与标准流捕获机制。在 Kova v0.5.0 中，旧版模板语法 `cmd"..."` 已正式退役，所有外部命令调用均须通过 `Cmd` 显式传递程序名与参数列表，彻底杜绝 Shell 注入，并原生支持子进程工作目录设置、环境变量覆盖、超时控制与最大捕获字节数限制。

- **包路径**：`std.process`
- **常用导入**：
  ```kova
  import std.process.{
      ProcessErr, Cmd, CmdOutput,
      current_pid, current_args, current_dir,
      env_get, env_or, exit,
  }
  ```
- **API 速查**：`kova query std.process --json`

---

## 核心类型与错误枚举

| 类型 | 变体 / 公开字段 | 语义与所有权 |
| --- | --- | --- |
| `ProcessErr` | `EmptyProgram`、`NulByte`、`InvalidUtf8`、`InvalidArgument`、`Busy`、`Canceled`、`Closed`、`TimedOut`、`NonZeroExit(i64)`、`System` | 子进程构造、参数校验、超时及非零退出码错误 |
| `Cmd` | 内部持有 `program`、`argv`、`directory`、`overrides`、`timeout`、`max_bytes` | 链式构造器全部按 `move self` 传递；执行方法（`output`/`output_checked`/`status`）会消费并自动销毁 `Cmd`，不可复用 |
| `CmdOutput` | `pub exit_code: i64`、`pub signaled: bool`、`pub signal_num: i64`、`pub timed_out: bool` | 内部持有已捕获的 stdout/stderr `Bytes` 缓冲，使用完毕必须调用 `destroy(move self)` |

---

## 常用函数与方法速查

### `Cmd` 构造与配置方法

| 方法 | 签名 | 说明 |
| --- | --- | --- |
| `Cmd.new` | `pub fn new(program: String) -> Result[Cmd, ProcessErr]` | 创建命令构造器（`program` 不可为空字符串或含 NUL） |
| `arg` | `pub fn arg(move self, value: String) -> Cmd` | 追加单个参数 |
| `args` | `pub fn args(move self, values: Vec[String]) -> Cmd` | 批量追加参数 |
| `cwd` | `pub fn cwd(move self, path: String) -> Cmd` | 设置子进程工作目录（绝不影响父进程）；不可为空字符串 |
| `env` | `pub fn env(move self, key: String, value: String) -> Cmd` | 覆盖继承自父进程的环境变量（同键以最后一次为准；空键会在执行前报错 `InvalidArgument`） |
| `timeout_ms` | `pub fn timeout_ms(move self, ms: i64) -> Cmd` | 设置子进程执行超时（毫秒，不可为负或溢出纳秒上限） |
| `max_output_bytes` | `pub fn max_output_bytes(move self, limit: i64) -> Cmd` | 设置捕获输出字节上限，防止子进程刷爆内存 |
| `preview` | `pub fn preview(self) -> String` | 返回可读命令预览串（用于日志/审计） |
| `output` | `pub fn output(move self) -> Result[CmdOutput, ProcessErr]` | 运行并捕获结果；非零退出码/超时仍返回 `Ok(CmdOutput)`，由调用方检查字段 |
| `output_checked` | `pub fn output_checked(move self) -> Result[CmdOutput, ProcessErr]` | 运行并严格校验：超时返回 `Err(TimedOut)`，被信号终止或非零退出码返回 `Err(NonZeroExit(code))` |
| `status` | `pub fn status(move self) -> Result[i64, ProcessErr]` | 运行并返回退出码（不保留 stdout/stderr）；超时返回 `Err(TimedOut)` |
| `destroy` | `pub fn destroy(move self) -> void` | 若未执行直接丢弃 `Cmd`，必须调用 `destroy` 释放内部 `Vec` |

### `CmdOutput` 检视方法

| 方法 | 签名 | 说明 |
| --- | --- | --- |
| `success` | `pub fn success(self) -> bool` | `!self.timed_out && !self.signaled && self.exit_code == 0` |
| `stdout_str` / `stderr_str` | `pub fn stdout_str(self) -> Result[String, ProcessErr]` 等 | 将输出解码为 UTF-8 字符串（非法 UTF-8 报 `InvalidUtf8`） |
| `stdout_bytes` | `pub fn stdout_bytes(self) -> Bytes` | 拷贝一份标准输出字节（调用方需负责 `destroy`） |
| `stdout_len` / `stderr_len` | `pub fn stdout_len(self) -> i64` 等 | 查询捕获字节长度 |
| `destroy` | `pub fn destroy(move self) -> void` | 释放内部 `stdout` 与 `stderr` 缓冲 |

### 当前进程辅助函数

| 函数 | 签名 | 说明 |
| --- | --- | --- |
| `current_pid` | `pub fn current_pid() -> i64` | 当前进程 PID |
| `current_args` | `pub fn current_args() -> Vec[String]` | 当前进程参数数组（含 `argv[0]`） |
| `current_dir` | `pub fn current_dir() -> Result[String, ProcessErr]` | 当前进程工作目录 |
| `env_get` | `pub fn env_get(key: String) -> Option[String]` | 读取当前进程环境变量（空键返回 `None`） |
| `env_or` | `pub fn env_or(key: String, fallback: String) -> String` | 读取环境变量，缺失时返回 `fallback` |
| `exit` | `pub fn exit(code: i64) -> void` | 以退出码 `code` 立即终止当前进程 |

---

## 实战代码范例

### 范例 1：带超时、工作目录与输出上限检查的子进程调用

```kova
package example.proc_git

import std.process.{Cmd, ProcessErr}

pub fn git_head_sha(repo_dir: String) -> Result[String, ProcessErr] {
    let cmd = Cmd.new("git")?
        .arg("rev-parse")
        .arg("HEAD")
        .cwd(repo_dir)
        .env("GIT_TERMINAL_PROMPT", "0")
        .timeout_ms(5000)
        .max_output_bytes(4096)

    // output_checked 在非零退出或超时时自动销毁 CmdOutput 并返回 Err
    let out = (move cmd).output_checked()?
    defer (move out).destroy()

    return out.stdout_str()
}
```

### 范例 2：未执行分支中确保释放 `Cmd`

```kova
package example.proc_conditional

import std.process.{Cmd, ProcessErr}

pub fn run_if_enabled(enabled: bool) -> Result[i64, ProcessErr] {
    let cmd = Cmd.new("echo")?.arg("ready")
    if !enabled {
        (move cmd).destroy()
        return Ok(0)
    }
    return (move cmd).status()
}
```

---

## 工程注意事项与常见陷阱

1. **禁止依赖 Shell 语法**：`Cmd` 直接将参数数组传给操作系统 `exec` / `CreateProcess` 原语，不会启动 `/bin/sh -c`，因此管道 `|`、重定向 `>` 和通配符 `*` 不会被展开；同时这也彻底消除了参数注入风险。
2. **记得销毁 `CmdOutput`（以及提前退出的 `Cmd`）**：`CmdOutput` 持有的 `stdout` / `stderr` 字节缓冲需要调用 `(move out).destroy()` 释放。另外，`output_checked()` 与 `status()` 会在错误路径自动帮你销毁 `CmdOutput`，而 `output()` 则会把 `CmdOutput` 原样交由调用方清理。
3. **被信号终止时的退出码换算**：在 `output_checked()` 和 `status()` 中，若子进程因信号终止且 `exit_code == 0`，标准库会按 POSIX 惯例换算为 `128 + signal_num`（Windows 平台通常以退出码直接反映异常终止）。
4. **参数含 NUL 字节与空目录错误**：向 `Cmd` 传入含 `0x00` 的参数、空 `cwd("")` 或负超时，都会在运行前被拦截并返回 `ProcessErr.NulByte` 或 `ProcessErr.InvalidArgument`。
