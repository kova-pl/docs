---
title: "系统、文件与配置"
description: "详解 std.io、std.fs、std.path、std.os、std.process、std.signal、std.time、std.cli、std.dotenv、std.config 与 x.config。"
sidebar:
  order: 24
  label: "系统、文件与配置"
---

本章涵盖操作系统交互、文件系统、时间处理、命令行解析以及分层配置管理相关的模块。所有系统调用均返回显式 `Result`，并通过能力边界或严格的资源清理契约保证安全。

## `std.io` 与 `std.fs`：I/O 抽象与文件系统

### `std.io`（`stable`）

定义流式读写的统一契约与通用传输辅助函数：
- **`Reader` trait**：`read(mut self, dst: []mut u8) -> Result[usize, IoErr]`
- **`Writer` trait**：`write(mut self, src: []u8) -> Result[usize, IoErr]`、`flush(mut self) -> Result[void, IoErr]`
- **传输函数与缓冲**：`read_exact`、`write_all`、`MemoryReader`、`Reactor`、`eprintln`。

### `std.fs`（`stable`）

提供带缓冲的文件读写、元数据查询以及受控文件系统抽象：
- **核心类型**：`File`、`OpenOptions`、`Metadata`、`DirEntry`、`FileKind`、`FsError`。
- **`BufFileReader` / `BufFileWriter`**：缓冲文件读写器（需 `defer .drop()`）。
  - `BufFileReader.new(move file: File, capacity: i64) -> BufFileReader`
  - 方法：`read(mut self, dst: []mut u8)`、`read_byte(mut self)`、`read_exact(mut self, count: i64)`、`read_all(mut self, limit: ByteSize)`、`into_inner(move self) -> File`。
- **子包**：
  - `std.fs.capability`：基于目录句柄的能力受限文件系统访问，防止路径穿越越权。
  - `std.fs.mem`：纯内存文件系统实现，便于单元测试隔离。
  - `std.fs.embed`：编译期静态资源嵌入支持。

## `std.path`：跨平台路径组件

`std.path`（子包 `std.path.components`）提供不依赖全局状态的纯路径解析与构造：
- 核心类型：`PathView`（只读视图）、`PathBuf`（可变路径缓冲）、`PathStyle`、`Prefix`、`Component`、`Components`。

## `std.os`、`std.process` 与 `std.signal`

- **`std.os`（`stable`）**：进程环境查询与退出控制，包含 `args()`、`env_get(...)`、`cwd()`、`home_dir()`、`cpu_count()`、`pid()`、`exit(...)` 与 `OsErr`。
- **`std.process`（`stable`）**：子进程派生与管道采集。
  - 核心类型：`Cmd`、`CmdOutput`、`ProcessErr`，以及当前进程辅助函数 `current_pid`、`current_args`、`current_dir`。
- **`std.signal`（`experimental`）**：POSIX 信号枚举与优雅停机支持。
  - 核心类型：`Signal`、`ShutdownSignal`、`SignalErr`，以及 `signal_from_num`、`signal_to_num`、`signal_name`。

## `std.time`：单调时钟、截止时间与时区

`std.time`（`stable`）严格区分**单调时间间隔（用于超时与调度）**和**日历时间（用于展示与协议）**：
- **核心类型**：`Duration`、`CheckedDuration`（防溢出算术）、`Deadline`（供 `TaskScope` 与通道 `recv_until` 使用的绝对截止时间）、`Timestamp`。
- **子包**：
  - `std.time.civil`：公历日期与时间计算（`CivilDate`、`UtcOffset`、`RFC3339_MAX_LEN`、`CivilTimeErr`）。
  - `std.time.tzdb`：内嵌/可加载的 IANA 时区数据库支持。

## `std.cli`：命令行解析与终端交互

`std.cli`（`experimental`）用于构建带有帮助生成、补全脚本与彩色输出的 CLI 工具：
- **声明与解析**：`Arg`（`required`、`optional`、`required_variadic`、`default_val`、`help`）、`Args` trait、`Matches`、`MatchSlot`、`CliGroupMatch`。
- **环境与补全**：`CliEnvLookup`、`CompletionCtx`、`CompletionCandidate`。
- **终端样式**：`Ansi` 提供 `enabled()`（自动检测 TTY / `NO_COLOR`）及 `bold`、`dim`、`cyan`、`blue` 等样式包装。

## `std.dotenv`、`std.config` 与 `x.config`：多层配置体系

Kova 将环境变量、`.env` 文件与结构化配置文件统一抽象为 `ConfigLayer` 栈：

1. **`std.dotenv`**：解析 `.env` 文件为 `DotenvDoc` / `DotenvEntry`，支持 `DotenvOptions`、`DotenvError`，并提供 `dotenv_is_likely_secret_key` 辅助识别敏感键名以防止日志泄露。
2. **`std.config`**：定义核心配置模型 `Config`、`ConfigLayer`、`ConfigEntry`、`ConfigValue`、`ConfigSource`，以及禁止在普通日志中明文打印的 `SecretString`。
3. **`x.config`（`x`）**：将 `x.toml`、`x.yaml`、`std.dotenv` 与环境变量组合为确定性的分层覆盖管线（命令行/环境变量 > `.env` > 配置文件 > 默认值），并保留每个配置项的来源追踪（`ConfigSource`），方便排错与审计。
