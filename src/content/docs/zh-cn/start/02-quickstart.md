---
title: "安装与快速开始"
description: "安装 Kova 工具链，使用 kova init 创建第一个项目，并掌握 check、run、test 与 query 的日常开发闭环。"
sidebar:
  order: 2
  label: "02 · 安装与快速开始"
---

本节带你完成 Kova 工具链的验证、项目初始化与基础开发命令，整个过程只需几分钟。

## 验证工具链安装

安装 Kova SDK 后，将 `<SDK>/bin` 加入系统 `PATH` 环境变量，并在终端验证编译器版本：

```bash
kova --version
```

输出类似如下信息即表示工具链就绪：

```text
kova 0.5.1 (stage1 self-hosted)
```

如果同时需要在编辑器中获得跳转、悬停提示与实时诊断，可以直接启动语言服务器或检查守护进程状态：

```bash
kova daemon status
```

## 创建第一个项目

使用 `kova init` 创建一个新的可执行项目：

```bash
kova init hello_kova
cd hello_kova
```

`kova init` 支持三种初始化模式：

- `kova init <dir>`（默认 `--bin`）：生成可执行应用项目。
- `kova init <dir> --lib`：生成库包项目（入口为 `src/lib.kova`）。
- `kova init <dir> --work`：生成多包工作区配置 `kova.work`。

生成的默认目录结构非常克制：

```text
hello_kova/
├── mod.kova            # 模块清单（纯静态数据，零代码执行）
├── src/
│   └── main.kova       # 程序入口
└── tests/
    └── main_test.kova  # 单元测试
```

### 清单文件 `mod.kova`

打开 `mod.kova`，可以看到项目元信息与能力声明：

```kova
Mod {
    name: "hello_kova",
    version: "0.1.0",
    fingerprint: 0x1a2b_3c4d_5e6f_7081,
    kova: "0.5.1",
    paths: ["src"],
    capabilities: [],
}
```

`mod.kova` 始终作为静态数据解析，构建系统不会在解析清单时执行任意脚本。

### 入口文件 `src/main.kova`

```kova
package hello_kova

@io
pub fn main() -> i64 {
    println("Hello from hello_kova!")
    return 0
}
```

这里有三个值得注意的细节：

1. 每个源文件顶部通过 `package` 声明所属包名。
2. `pub fn main() -> i64` 是可执行程序的入口，返回值即进程退出码（`0` 表示成功）。
3. `@io` 显式标注该函数会执行标准输出等 I/O 操作。

## 日常开发四步闭环

在项目根目录下，日常开发主要围绕以下四条命令展开：

```bash
# 1. 快速类型检查与静态效应验证（不生成最终二进制）
kova check

# 2. 编译并运行程序
kova run

# 3. 运行测试套件（tests/ 下的 @test 函数）
kova test

# 4. 统一格式化源码
kova fmt
```

打开 `tests/main_test.kova`，可以看到 Kova 内置的 `@test` 语法：

```kova
@test("arithmetic")
fn arithmetic() {
    assert_eq(2 + 2, 4)
}
```

运行 `kova test` 时，编译器会自动发现所有 `@test` 函数并生成隔离的测试报告。

## 随时查询标准库：`kova query`

编写代码时不需要翻找冗长的在线文档，Kova 编译器自带标准库索引查询命令 `kova query`。无论你还是 AI 编程助手，都可以直接向编译器询问任何符号的导入方式、构造器、清理约定和成员签名：

```bash
kova query std.io.Writer --json
```

它会在毫秒级返回精简的结构化卡片，包含 `import` 语句、`constructor`、`cleanup`（如 `defer .destroy()`）以及常用成员方法。

:::tip[养成使用 `--format=agent` 的习惯]
在自动化脚本或智能体工作流中，执行 `kova check --format=agent` 可以获得高度压缩、无 ANSI 颜色干扰的诊断信息，大幅降低上下文消耗。
:::

现在，让我们通过[语言导览：并发 URL 探针](../03-tour/)编写一个真正的多任务网络程序。
