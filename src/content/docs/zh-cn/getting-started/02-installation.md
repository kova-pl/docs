---
title: 第 2 章：安装与 Hello, World!
description: 安装 Kova 工具链，编写并运行你的第一个 Hello, World! 程序，并认识 kova init、kova check、kova run 与 kova build。
sidebar:
  label: "02　安装与 Hello, World!"
  order: 2
---

学习一门新语言的第一步，是把工具链装好并在终端里亲手跑通第一行代码。

Kova 把编译器、静态检查器、格式化工具、测试运行器、文档生成器和 LSP 语言服务器都打包进了单个 `kova` 可执行文件里，不需要额外配置复杂的构建脚本。

## 2.1 安装 `kova`

前往 [Kova Releases](https://github.com/kova-pl/kova/releases) 下载对应系统的预编译归档包：

- **macOS (Apple Silicon / ARM64)**：`kova-v0.5.0-aarch64-apple-darwin.tar.gz`
- **Linux (x86_64)**：`kova-v0.5.0-x86_64-unknown-linux-gnu.tar.gz`
- **Windows (x86_64)**：`kova-v0.5.0-x86_64-pc-windows-msvc.zip`

以 macOS / Linux 为例，解压并把 `bin` 目录加入 `PATH`：

```bash
mkdir -p ~/.local/kova
tar -xzf kova-v0.5.0-*.tar.gz -C ~/.local/kova --strip-components=1

# 添加到 ~/.zshrc 或 ~/.bashrc
export PATH="$HOME/.local/kova/bin:$PATH"
```

在 Windows 上，解压压缩包后将其中 `bin` 目录路径添加到系统环境变量 `Path` 即可。

在 GitHub Actions CI 中，也可以直接使用官方 Action：

```yaml
- uses: kova-pl/setup-kova@v1
  with:
    version: '0.5.0'
```

打开一个新的终端，运行下面两条命令确认安装成功：

```bash
kova --version
kova query std.collections.Vec --json
```

如果能正常输出 `0.5.0` 版本号与 `Vec` 的签名卡片，说明编译器与标准库索引都已经就位。

## 2.2 Hello, World!

我们先创建一个项目来运行第一段程序。在终端执行：

```bash
kova init hello_kova
cd hello_kova
```

`kova init` 会为你生成如下目录结构：

```text
hello_kova/
├── mod.kova       # 项目清单（包名、依赖、入口配置）
└── src/
    └── main.kova  # 程序入口源码
```

打开 `src/main.kova`，你会看到类似下面的代码：

```kova
package hello_kova

@io
pub fn main() -> i64 {
    println("Hello, Kova!")
    return 0
}
```

现在运行它：

```bash
kova run
```

终端会输出：

```text
Hello, Kova!
```

### 逐行拆解这个程序

这 7 行代码展示了 Kova 程序的几个基本骨架：

1. **`package hello_kova`**：每个 `.kova` 文件顶部都需要声明自己属于哪个包。同一个包里的文件共享包内私有定义，但每个文件各自管理自己的 `import`。
2. **`@io`**：因为 `println` 会向标准输出写入内容，而 `main` 调用了它，所以我们在 `main` 上标注 `@io`。这让读者在只看函数签名时就知道它会产生外部 I/O。
3. **`pub fn main() -> i64`**：`main` 是程序的入口函数，返回一个 `i64` 作为进程退出码（`0` 表示成功退出）。
4. **`println("Hello, Kova!")`**：在控制台打印一行字符串。注意 Kova 语句末尾**不需要分号**。

## 2.3 认识最常用的 `kova` 命令

在日常开发中，你最常打交道的是以下四个命令：

| 命令 | 做什么 | 什么时候用 |
| --- | --- | --- |
| `kova check` | 只做语法、类型、所有权与效应检查，不生成可执行文件 | **改完代码后高频使用**，通常亚秒级给出报错 |
| `kova run` | 编译并立即运行程序 | 本地调试、验证执行结果 |
| `kova build` | 编译生成二进制文件（加 `--release` 开启发布优化） | 准备交付或测试生产性能 |
| `kova test` | 自动发现并执行所有 `@test` 测试函数 | 运行单元测试 |

此外，你还会经常用到三个辅助命令：

- `kova fmt`：自动统一代码格式并整理 `import` 顺序；
- `kova query <符号>`：直接查询标准库或当前项目的函数签名、所有权规则与示例；
- `kova explain <错误码>`：查看某个编译错误码（例如 `kova explain E0723`）的详细原因和改法。

接下来，我们不急着背语法表，而是像学骑自行车一样——直接动手写一个完整的小程序，在实战中把 Kova 最核心的语法串起来。
