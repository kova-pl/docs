---
title: "std.cli — 声明式命令行解析、帮助、补全与终端交互"
description: "Kova v0.5.0 std.cli 标准库参考：Command/Opt/Arg 声明式构造、Matches 值查询与环境回退、Pretty 帮助与错误渲染、Shell 补全及 Ansi/Prompt/ProgressBar/Spinner 终端辅助。"
sidebar:
  order: 19
---

`std.cli` 提供从命令行参数声明、POSIX/pflag 风格解析、环境变量回退、约束校验、对齐帮助文本与诊断建议渲染，到 Bash/Zsh/Fish/PowerShell 动态补全脚本生成和终端交互控件（ANSI 样式、提示确认、进度条、旋转指示器）的完整工具集。

- **包路径**：`std.cli`
- **常用导入**：
  ```kova
  import std.cli.{
      Command, Opt, Arg, Matches, ParseResult, CommandError, CommandErrKind,
      OptKind, ValueSource, Shell, FromCliValue,
      Ansi, Prompt, ProgressBar, Spinner,
  }
  ```
- **API 速查**：`kova query std.cli --json`

---

## 核心类型与枚举

| 类型 | 变体 / 字段 / 作用 | 说明 |
| --- | --- | --- |
| `Command` | 声明式命令构造器 | 封装 `CliCommandSpec`，提供流式配置与 `parse_argv()` 等解析入口 |
| `Opt` | 选项构造器 | 支持 `flag`、`bool_negatable`、`count`、`str`、`int`、`float`、`multi_str`、`multi_int`、`choice` |
| `Arg` | 位置参数构造器 | 支持 `required`、`optional`、`variadic`、`required_variadic` |
| `OptKind` | `Flag`、`BoolNegatable`、`Count`、`Str`、`Int`、`Float`、`Choice`、`MultiStr`、`MultiInt` | 选项值解析形态 |
| `ValueSource` | `Cli`、`Env`、`Default`、`CliArg`、`Subcommand` | 标识值的来源优先级（argv > env > default） |
| `ParseResult` | `Matched(Matches)`、`ExitText(String)` | 解析成功或触发 `--help` / `--version` 时输出文本退出 |
| `Matches` | 绑定结果与子命令匹配树 | 提供类型化 getter、位置参数、尾随 `--` 后参数及递归子命令匹配 |
| `MatchSlot` | `pub name: String`、`pub source: Option[ValueSource]` 等 | 索引化槽位元数据，支持 `raw()`、`occurrences()`、`i64_value()`、`bool_value()`、`raw_values()` |
| `CommandError` | `kind: CommandErrKind`、`message`、`arg`、`suggestion`、`usage` | 结构化解析错误，提供 `render_pretty()` 与 `exit_code()` |
| `Shell` | `Bash`、`Zsh`、`Fish`、`PowerShell` | 目标补全脚本 Shell 类型 |
| `FromCliValue` | `fn from_cli_value(raw: String) -> Result[Self, String]` | 自定义类型解析 Trait（内置 `String`、`i64`、`f64`、`bool` 实现） |
| `CliCommandSpec` / `CliFieldSpec` / `CliGroupSpec` | 底层静态描述表 | 供静态代码生成或无builder声明直接构建命令树，支持 `validate()` 静态校验 |

---

## 常用函数与方法速查

### `Command`、`Opt` 与 `Arg` 构造

| 方法 | 签名 | 说明 |
| --- | --- | --- |
| `Command.new` | `pub fn new(name: String) -> Command` | 创建根命令或子命令 |
| `about` / `version` / `alias` | `pub fn about(mut self, value: String) -> Command` 等 | 设置简介、版本号与别名 |
| `opt` / `global_opt` | `pub fn opt(mut self, value: Opt) -> Command`<br/>`pub fn global_opt(mut self, value: Opt) -> Command` | 添加局部选项或**全局继承选项**（可在子命令前后出现） |
| `arg` / `subcommand` | `pub fn arg(mut self, value: Arg) -> Command`<br/>`pub fn subcommand(mut self, value: Command) -> Command` | 添加位置参数或嵌套子命令 |
| `conflicts` / `requires` / `example` | `pub fn conflicts(mut self, a: String, b: String) -> Command` 等 | 声明参数互斥、依赖关系与帮助示例 |
| `completion_cmd` | `pub fn completion_cmd() -> Command` | 生成内置 `completion` 补全子命令 |
| `complete_with` / `completion_script` | `pub fn complete_with(mut self, callback: CliCompleter) -> Command`<br/>`pub fn completion_script(self, shell: Shell) -> String` | 注册动态补全回调（`@no_suspend fn(CompletionCtx) -> []CompletionCandidate`）并导出补全脚本 |
| `usage_line` / `render_help` | `pub fn usage_line(self) -> String`<br/>`pub fn render_help(self) -> String` | 渲染单行用法或完整帮助页 |
| `parse_argv` / `parse` / `parse_slice` | `pub fn parse_argv(self) -> Result[ParseResult, CommandError]` 等 | 从宿主 `argv`、给定 `Vec[String]` 或 `[]String` 解析 |
| `parse_with_env` | `pub fn parse_with_env(self, args: Vec[String], env_lookup: CliEnvLookup) -> Result[ParseResult, CommandError]` | 使用自定义 `@no_suspend fn(String) -> Option[String]` 环境查询器解析（适合隔离单元测试） |

`Opt` 常用链式修饰：`short(s)`、`help(s)`、`default_val(s)`、`env(key)`、`required()`、`hidden()`、`deprecated(msg)`、`value_name(name)`、`delimiter(sep)`、`range(min, max)`。

### `Matches` 查询方法

| 方法 | 签名 | 说明 |
| --- | --- | --- |
| `has_flag` / `get_bool` / `get_bool_or` | `pub fn has_flag(self, name: String) -> bool` 等 | 查询布尔标志或可否定标志（`--no-xxx`） |
| `get_count` | `pub fn get_count(self, name: String) -> i64` | 获取计数标志出现次数（如 `-vvv` 返回 `3`） |
| `get_str` / `get_str_or` / `get_all_str` | `pub fn get_str(self, name: String) -> Option[String]` 等 | 读取字符串选项（含单值与多值） |
| `get_i64` / `get_i64_or` / `get_all_i64` | `pub fn get_i64(self, name: String) -> Option[i64]` 等 | 读取整数选项 |
| `get_f64` / `get_f64_or` | `pub fn get_f64(self, name: String) -> Option[f64]` 等 | 读取浮点数选项 |
| `get_arg` / `get_arg_or` / `get_arg_all` | `pub fn get_arg(self, name: String) -> Option[String]` 等 | 读取命名位置参数 |
| `get_as[T: FromCliValue]` | `pub fn get_as[T: FromCliValue](self, name: String) -> Result[Option[T], CommandError]` | 通过 `FromCliValue` trait 解析为强类型值 |
| `value_source` | `pub fn value_source(self, name: String) -> Option[ValueSource]` | 查询字段值来源（`Cli`、`Env`、`Default` 等） |
| `subcommand_name` / `subcommand_path` / `subcommand_matches` | `pub fn subcommand_matches(self) -> Option[Matches]` 等 | 检视命中的子命令名称、路径与子匹配结果 |
| `positionals` / `trailing` | `pub fn positionals(self) -> Vec[String]`<br/>`pub fn trailing(self) -> Vec[String]` | 获取位置参数列表与 `--` 之后的透传参数 |

### 终端交互辅助（`Ansi`、`Prompt`、`ProgressBar`、`Spinner`）

| 工具类型 | 主要方法 | 说明 |
| --- | --- | --- |
| `Ansi` | `enabled() -> bool`、`styled(text, code, force_color)`、`bold`、`dim`、`red`、`green`、`yellow`、`blue`、`cyan` | 自动尊重终端颜色开关的 ANSI 样式包装 |
| `Prompt` | `confirm(q, default_yes)`、`input(q, default_val)`、`select_one(q, items)` | 交互式确认、输入与单选（并提供纯函数 `parse_confirm_answer` / `parse_select_answer` 便于单测） |
| `ProgressBar` | `render(current, total, width) -> String`、`print_update(current, total, width) -> void` | 渲染或原地刷新百分比进度条 |
| `Spinner` | `frame(tick) -> String`、`print_update(tick) -> void` | 渲染或刷新旋转等待帧 |

---

## 实战代码范例

### 范例 1：带子命令、全局标志、范围约束与环境回退的 CLI

```kova
package example.cli_server

import std.cli.{Arg, Command, Opt, ParseResult}
import std.io.{eprintln}
import std.process.{exit}

pub fn run_cli() -> void {
    let serve_cmd = Command.new("serve")
        .about("启动 HTTP 服务")
        .opt(Opt.int("port").short("p").range(1, 65535).env("APP_PORT").default_val("8080").help("监听端口"))
        .opt(Opt.bool_negatable("tls").default_val("false").help("启用 TLS"))
        .arg(Arg.optional("config").default_val("kova.toml").help("配置文件路径"))

    let root = Command.new("myctl")
        .about("服务管理命令行工具")
        .version("0.5.0")
        .global_opt(Opt.count("verbose").short("v").help("增加日志详细程度"))
        .subcommand(serve_cmd)
        .subcommand(Command.completion_cmd())

    match root.parse_argv() {
        Ok(ParseResult.Matched(matches)) => {
            let verbosity = matches.get_count("verbose")
            if let Some(sub) = matches.subcommand_matches() {
                if matches.subcommand_name() == "serve" {
                    let port = sub.get_i64_or("port", 8080)
                    let tls = sub.get_bool_or("tls", false)
                    let cfg = sub.get_arg_or("config", "kova.toml")
                    eprintln(f"serve port={port} tls={tls} cfg={cfg} v={verbosity}")
                }
            }
        },
        Ok(ParseResult.ExitText(text)) => {
            eprintln(text)
        },
        Err(err) => {
            eprintln(err.render_pretty())
            exit(err.exit_code())
        },
    }
}
```

### 范例 2：使用 `parse_with_env` 做确定性单元测试

```kova
package example.cli_test

import std.cli.{Command, Opt, ParseResult, ValueSource}

@no_suspend
fn fake_env(key: String) -> Option[String] {
    if key == "TOKEN" { return Some("secret-123") }
    return None
}

@test("CLI resolves option from fake env lookup")
fn test_env_fallback() -> void {
    let cmd = Command.new("tool").opt(Opt.str("token").env("TOKEN").required())
    let args = ["tool"].to_vec()
    defer (move args).destroy()

    let res = cmd.parse_with_env(args, fake_env) catch { return }
    if let ParseResult.Matched(m) = res {
        let _ = (m.get_str("token"), m.value_source("token")) // (Some("secret-123"), Some(ValueSource.Env))
    }
}
```

---

## 工程注意事项与常见陷阱

1. **`ParseResult.ExitText` 不是错误**：用户传入 `--help`、`-h` 或 `--version` 时，解析器返回 `Ok(ParseResult.ExitText(text))`，应用只需打印该文本并以 `0` 退出，不应将其视作异常。
2. **短选项聚类与 `--` 透传语义**：解析器遵循 POSIX/pflag 规则：支持 `--flag=val`、`-nVALUE`、`-vvv` 与 `-vp8080` 聚类写法；负数参数可正常被 `Int`/`Float` 选项接收；遇到独立 `--` 后，剩余全部实参进入 `Matches.trailing()`。
3. **`value_source` 与 `MatchSlot.source` 的名称差异**：调用命名查询 `Matches.value_source("name")` 时，来自命令行的参数返回 `ValueSource.Cli`；而在底层索引访问 `MatchSlot.source` 中返回 `ValueSource.CliArg`。
4. **回调签名必须带 `@no_suspend`**：传递给 `complete_with` 的 `CliCompleter` 与传递给 `parse_with_env` 的 `CliEnvLookup` 均要求 `@no_suspend`，不得在其中发起网络或通道挂起调用。
