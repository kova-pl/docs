---
title: 第 2 章：安装与开发环境
description: 安装 Kova v0.5.0 工具链、配置环境变量与 CI、验证 kova CLI 命令并搭建高效本地开发体验。
sidebar:
  label: "02　安装与开发环境"
  order: 2
---

Kova 工具链以单个自包含二进制 `kova` 为核心，集成了编译器、检查器、格式化工具、Linter、测试运行器、文档生成器、LSP 语言服务器以及符号查询工具 `kova query`。这意味着安装完成后，你不需要额外拼装十几个第三方工具即可开始完整开发。

## 安装 Kova 工具链

### 方式一：下载官方预编译包（推荐）

前往 [Kova Releases](https://github.com/kova-pl/kova/releases) 下载适合你操作系统的 v0.5.0 预编译归档包：

- **macOS (Apple Silicon / ARM64)**：`kova-v0.5.0-aarch64-apple-darwin.tar.gz`
- **Linux (x86_64)**：`kova-v0.5.0-x86_64-unknown-linux-gnu.tar.gz`
- **Windows (x86_64)**：`kova-v0.5.0-x86_64-pc-windows-msvc.zip`

以 macOS / Linux 为例，解压后将 `bin` 目录加入 `PATH`：

```bash
mkdir -p ~/.local/kova
tar -xzf kova-v0.5.0-*.tar.gz -C ~/.local/kova --strip-components=1

# 添加到 ~/.zshrc 或 ~/.bashrc
export PATH="$HOME/.local/kova/bin:$PATH"
```

在 Windows（PowerShell）中，解压归档后将解压目录下的 `bin` 路径添加到用户环境变量 `Path` 即可。

### 方式二：在 GitHub Actions 中安装

在 CI 工作流中，推荐使用官方维护的 [`kova-pl/setup-kova`](https://github.com/kova-pl/setup-kova) Action，它会自动处理下载、校验与工具链缓存：

```yaml
- uses: kova-pl/setup-kova@v1
  with:
    version: '0.5.0'
```

### 方式三：从源码构建

如果你正在参与编译器或标准库开发，也可以从 [kova-pl/kova](https://github.com/kova-pl/kova) 源码仓库直接构建自举工具链。构建产物通常位于 `./build/kova`，在未全局安装 `kova` 时，文中所有命令都可以直接替换为 `./build/kova`。

## 验证安装

打开一个新的终端窗口并运行：

```bash
kova --version
```

确认输出包含 `0.5.0`。接着测试标准库符号查询功能是否正常：

```bash
kova query std.collections.Vec --json
```

如果能返回包含 `Vec` 签名、构造函数 `new()` / `with_capacity()` 与析构方法 `destroy(move self)` 的 JSON 卡片，说明编译器与随包分发的标准库元数据均已正确就位。

## 认识 `kova` CLI 常用子命令

`kova` 的所有核心研发动作都通过统一子命令完成：

| 命令 | 用途 | 典型调用 |
| --- | --- | --- |
| `kova init` | 初始化新项目目录与 `mod.kova` 清单 | `kova init my_app` |
| `kova check` | 快速类型检查、效果与所有权验证（不生成最终代码） | `kova check` / `kova check main.kova` |
| `kova build` | 编译生成原生可执行文件或库（支持 `--release`） | `kova build` / `kova build --release` |
| `kova run` | 编译并直接运行入口程序 | `kova run -- --arg1` |
| `kova test` | 发现并执行所有 `@test` 标记的测试函数 | `kova test` |
| `kova fmt` | 按规范格式自动排版代码并排序 `import` | `kova fmt` |
| `kova lint` | 执行静态质量、性能与安全检查 | `kova lint` |
| `kova query` | 查询标准库或项目符号卡片（支持 `--json`） | `kova query Vec.try_reserve --json` |
| `kova explain` | 查看诊断码（如 `E0723`、`E0920`）的详细解释与修复建议 | `kova explain E0920` |
| `kova doc` | 为当前包生成 API 文档 | `kova doc` |
| `kova tidy` | 清理或迁移导入声明与限定调用 | `kova tidy --fix --check` |
| `kova lsp` | 启动 Language Server Protocol 服务供编辑器连接 | 由编辑器自动拉起 |

> **小贴士**：在日常编码中，优先使用 `kova check` 做高频验证。它跳过后端优化与链接，能够在极短时间内给出完整的类型、所有权、借用与效果诊断。

## 创建你的第一个项目

运行以下命令创建一个名为 `hello_kova` 的项目：

```bash
kova init hello_kova
cd hello_kova
```

一个最小 Kova 项目只需要两个文件：

```text
hello_kova/
├── mod.kova
└── src/
    └── main.kova
```

其中 `mod.kova` 是包清单文件，声明包名、语言版次（Edition）及可选的最低编译器版本与实验包授权：

```kova
Mod { name: "hello_kova", edition: "0.5" }
kova_version = "0.5.0"
```

`src/main.kova` 是程序入口：

```kova
package hello_kova

fn main() {
    println("Hello, Kova v0.5.0!")
}
```

> **提示**：入口函数 `fn main()` 默认返回退出码 `0`，无需书写 `pub`、`@io` 或 `-> i64`；只有在需要返回自定义退出码时，才写成 `fn main() -> i64`。

现在依次运行检查、格式化与执行：

```bash
kova check
kova fmt
kova run
```

如果终端打印出：

```text
Hello, Kova v0.5.0!
```

说明你的本地开发环境已经完全就绪。

## 编辑器与 LSP 配置

Kova 内置了语言服务器 `kova lsp`，支持：

- 实时诊断与快速修复提示；
- 悬停查看推导类型、效果集合（`@pure` / `@no_alloc` / `@no_suspend` / `@io`）与文档注释；
- 跳转定义、查找引用与保存时调用 `kova fmt`。

在支持通用 LSP 的编辑器（如 VS Code、Neovim、Zed、Helix）中，将 `.kova` 文件关联至命令 `kova lsp` 即可启用基础语言服务。

## 磁盘缓存与构建产物管理

Kova 的开发构建设计非常重视低磁盘占用。默认情况下，中间产物与构建缓存会集中在受控的缓存目录中，你可以通过以下命令查看或清理缓存：

```bash
kova cache status
kova cache prune
```

若需要在多项目间共享全局缓存，可通过 `--global-cache-dir <dir>` 显式指定路径，并通过 `--dev-cache-max-bytes` 控制开发缓存上限。第 18 章将深入介绍 Kova 的增量编译与缓存架构。

下一章，我们将动手编写一个麻雀虽小五脏俱全的实战程序，在 5 分钟内直观感受 Kova 的语法风格、错误处理与资源管理。
