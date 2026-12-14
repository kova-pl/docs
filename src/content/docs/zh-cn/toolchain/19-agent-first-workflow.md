---
title: "第 19 章：AI Agent 与团队协作工作流"
description: "学习如何在人机协作和自动化工具链中使用 kova query、--format=agent 紧凑诊断、kova explain 与 AGENTS.md。"
sidebar:
  label: "19　Agent 工程工作流"
  order: 19
---

不管是人写代码还是让 AI Agent 帮忙改代码，遇到卡壳最常见的原因通常就两件：

1. **记错了标准库 API 名字**：凭记忆把 `Vec.new()` 猜成 `Vec.create()`，或者不清楚失败时所有权归谁，反复编译试错好几轮；
2. **报错信息太长**：一个语法小错引出一百行级联错误，把上下文窗口塞满，反而看不清真正该改哪一行。

Kova 在命令行工具里直接内置了查表、精简诊断和错误解释命令，让人类开发者和 AI 编程助手都能少走弯路。

## 19.1 写代码前先查一下：`kova query`

不确定标准库某个类型有哪些方法、需要什么 `import`、会不会分配内存时，不用去翻几十个文档网页，直接在终端运行 `kova query`：

```bash
# 查询 Vec 的签名、构造器、清理方法与示例
kova query Vec

# 输出结构化 JSON 卡片（推荐给 AI Agent 使用）
kova query Vec.try_push --json --schema=3

# 用自然语言描述你的需求，检索标准库或配方
kova query --how "bounded channel send without losing ownership" --json
kova query --recipe read_exact --json
```

`kova query` 直接读取随编译器一起分发的索引文件，几毫秒就能返回准确签名、所有权要求（例如失败时如何归还 `@unique` 值）和可编译示例，不靠猜、不产生幻觉。

## 19.2 给自动化工具看的精简报错：`--format=agent`

给人看终端报错时，我们喜欢彩色高亮和前后五行源码上下文；但把几百行彩色输出喂给 AI Agent 既浪费 Token 又容易分散注意力。

为 `check`、`build`、`test`、`lint` 加上 `--format=agent`：

```bash
kova check src/server.kova --format=agent
```

它会把输出严格压缩在精简预算内：
- 优先显示最根本的语法或类型错误，抑制后续连带产生的次生报错；
- 相同文件和相同错误码自动折叠去重，直接给出行号列表；
- 当确实需要查看完整调用栈时，再按需运行 `kova check --explain-trace=<错误码>` 展开细节。

## 19.3 看不懂错误码时：`kova explain`

遇到没见过的错误码（比如 `E0723` 或 `E0920`），直接让命令行给你解释为什么会报错以及怎么改：

```bash
kova explain E0723
```

## 19.4 在项目根目录写一份清晰的 `AGENTS.md`

如果你的团队使用 AI 编码助手协作开发 Kova 项目，在仓库根目录放一份简短的 `AGENTS.md`，通常只需要写明四条就能大幅提升成功率：

1. 调用任何不熟悉的 `std.*` API 前，先执行 `kova query <符号> --json` 确认签名；
2. 每次修改代码后，用 `kova check --format=agent` 快速验证，不要直接跳过检查；
3. 遇到 `@unique` 类型，按就近原则补上 `defer x.destroy()` 或 `errdefer x.destroy()`；
4. 提交前运行 `kova fmt`、`kova lint` 与 `kova test`。
