---
title: "Agent 原生工程流"
description: "学习如何将 kova query、--format=agent、效应漂移审计 diff effects、--ci-governance 与 AGENTS.md 融入自动化开发闭环。"
sidebar:
  order: 19
  label: "Agent 原生工程流"
---

Kova 不仅在语言语义上追求显式与确定性，其整个命令行工具链也围绕“减少大模型上下文浪费、消除 API 幻觉、提供机器可验证契约”而设计。本章介绍一套标准化的 Agent 原生工程工作流。

## 零猜测的符号与标准库发现

编码 Agent 最常见的错误是凭记忆编造标准库函数名或参数顺序。在 Kova 中，所有符号元数据都可以以极低的 Token 成本直接从编译器查询：

- **`kova query <symbol>... --json`**：查询任意标准库包、结构体或函数的精确定义，包括导入路径、构造函数、清理约定（如 `defer .destroy()`）以及成员签名。支持 `--layer=l0|all`、`--full` 和 `--limit=N` 控制返回粒度。
- **`kova std <package> --compact`**：以紧凑格式列出指定标准库包的公开 API 索引，适合快速浏览陌生模块。
- **`kova inspect ai-context <file.kova> [--symbol <name>] --slim`**：抽取单个源码文件的精简语义上下文，避免把数千行无关实现直接塞入提示词。

```sh
# 查询 std.sync.ByteBoundedChannel 的构造与清理契约
kova query std.sync.ByteBoundedChannel --json

# 紧凑查看 std.resilience 暴露的公开符号
kova std std.resilience --compact
```

## 紧凑诊断协议：`--format=agent`

传统的编译器报错往往包含大段彩色源码高亮与冗长的修复建议，在批量修复错误时会迅速撑爆 Agent 的上下文窗口。Kova 为 `check`、`build`、`test` 与 `lint` 提供了专用的 `--format=agent` 模式：

- **硬性体积预算**：单次摘要输出严格控制在 **1024 字节以内**，只保留错误码、精确文件行列号、核心摘要与分页指针。
- **按需分页与因果追踪**：
  - 使用 `--diagnostic-page=N` 翻阅后续诊断条目；
  - 使用 `--explain-trace=<CODE>` 对特定错误码展开因果链（注意：`--diagnostic-page` 与 `--explain-trace` 互斥，且均需配合 `--format=agent` 使用）。
- **独立错误码百科**：随时通过 `kova explain --diagnostic <CODE>` 查看任意错误码的触发条件与最小修复范式。

```sh
# 获取 1024B 以内的紧凑诊断摘要
kova check src/main.kova --format=agent

# 翻看第 2 页诊断
kova check src/main.kova --format=agent --diagnostic-page=2

# 针对 E0975 展开因果追踪
kova check src/main.kova --format=agent --explain-trace=E0975
```

:::tip[诊断循环最佳实践]
让 Agent 默认使用 `kova check --format=agent` 作为每次修改后的快速反馈入口，仅在需要深入理解跨函数效应冲突或生命周期借用错误时，再按需调用 `--explain-trace`。
:::

## 静态分析与效应漂移审计

在重构并发代码或热路径模块时，一个微小的改动可能会意外引入堆分配或挂起操作，破坏原有的 `@pure`、`@no_alloc` 或 `@no_suspend` 保证。Kova 支持导出函数级静态分析快照，并在两个版本之间执行效应差异审计：

```sh
# 1. 重构前导出分析快照（可用 --analysis-filter 缩小范围）
kova check src/proxy.kova --emit-analysis before.analysis.json

# 2. 重构后导出分析快照
kova check src/proxy.kova --emit-analysis after.analysis.json

# 3. 审计效应与分配变化
kova diff effects before.analysis.json after.analysis.json
```

`kova diff effects` 会清晰标出哪些函数的 `may_allocate`、`may_suspend`、`has_side_effects` 或 `may_cold_err` 发生了新增或退化，帮助评审者或 CI 机器人一眼识别“静默的效应逃逸”。

## CI 治理门禁与 Lint 预设

在团队协作与多 Agent 并行提交的仓库中，可通过治理门禁统一守住代码质量底线：

- **`--ci-governance`（别名 `--ci`）**：在 `kova check` 中启用仓库治理校验，支持 `--base-ref <ref>` 指定对比基线，以及 `--governance-evidence=<path>` 输出可审计的治理证据。
- **`kova lint --preset=agent --format=agent`**：针对 Agent 生成代码常见问题（如未消费 `@must_use`、隐式大拷贝、冗余 `unsafe` 边界等）进行静态巡检，并支持 `--baseline` 增量基线管理。

## 编写仓库级 `AGENTS.md`

为了确保所有接入仓库的 AI 编码助手都遵循同一套工程纪律，建议在项目根目录维护一份简明的 `AGENTS.md`，明确以下四条核心契约：

1. **先查后写**：引用不熟悉的标准库或内部符号前，必须先执行 `kova query <symbol> --json`。
2. **紧凑闭环**：每次编辑后使用 `kova check --format=agent` 与 `kova test --batch --format=agent` 验证，禁止忽略警告或绕过类型检查。
3. **效应守护**：修改并发与热路径模块前后，运行 `--emit-analysis` 与 `kova diff effects` 确认无意外效应漂移。
4. **卫生边界**：严禁提交硬编码绝对路径、临时调试密钥或未经 `kova fmt --check` 校验的源码。

至此，我们完成了工具链与工程流的核心拼图。下一章将进入实战项目 #3，探索 [Kova UI 生态](../20-ecosystem-kova-ui/) 如何将这些语言与工具链优势应用到原生与 WebGPU 界面开发中。
