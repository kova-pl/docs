---
title: "AI Agent 原生开发与并行 Worktree 协作指南"
description: "使用 kova query --json、--format=agent 紧凑诊断、kova explain、标准化 AGENTS.md 模板与多 Worktree 共享缓存，构建确定性、低幻觉的 AI 辅助工程闭环。"
sidebar:
  label: "AI Agent 与并行 Worktree 协作"
  order: 1
---

AI 编程助手在系统级项目里最常见的失败原因不是推理能力不足，而是**信息通道失真**：凭记忆猜测标准库签名导致反复试错，或者被几百行级联报错和 ANSI 颜色码淹没上下文窗口。

Kova 将 Agent 协作所需的查表、压缩诊断、错误解释与多工作树共享缓存直接内置到 `kova` CLI 中。本指南给出可直接落地的操作命令、配置模板与并行协作规范。

---

## 核心工程闭环

在 Kova 仓库中，无论是人类开发者还是 AI Agent，标准迭代循环收敛为四步：

1. **写前查表**：用 `kova query --json` 获取准确签名与所有权契约，杜绝 API 幻觉。
2. **紧凑验证**：每次修改后运行 `kova check --format=agent`，在最小 Token 预算内锁定根因错误。
3. **精准排障**：遇到陌生错误码时运行 `kova explain <CODE>` 或 `--explain-trace=<CODE>`。
4. **门禁收口**：合并前执行 `kova fmt`、`kova lint`、`kova test` 与 `--ci-governance`。

---

## 1. 写前查表：`kova query`

不要翻网页文档，也不要凭记忆猜测 `Vec.create()` 还是 `Vec.new()`。`kova query` 直接读取随编译器分发的本地索引，在毫秒级返回权威签名、所需 `import`、是否分配内存、失败时 `@unique` 所有权归还规则与可编译示例。

```bash
# 人类可读：查看类型签名、构造器、析构方法与示例
kova query Vec

# Agent 推荐：输出稳定结构化 JSON 卡片（指定 schema=3）
kova query Vec.try_push --json --schema=3

# 按自然语言意图检索标准库 API
kova query --how "bounded channel send without losing ownership" --json

# 检索标准工程配方（Recipe）
kova query --recipe read_exact --json
```

**操作纪律**：
- 调用任何不确定的 `std.*` 或 `x.*` 符号前，先执行一次 `kova query <symbol> --json --schema=3`。
- 对容器插入、通道发送等涉及 `@unique` 值的 API，重点核对返回类型是否为 `Result[void, CapacityRejected[T]]` 或两阶段 `SendPermit[T]`，避免失败路径丢失所有权。

---

## 2. 紧凑诊断：`--format=agent` 与 `--explain-trace`

默认终端诊断面向人眼优化，包含彩色高亮和大量上下文行；将其直接喂给 Agent 会迅速耗尽上下文窗口。对 `check`、`build`、`test`、`lint` 统一附加 `--format=agent`：

```bash
kova check src/server.kova --format=agent
kova lint --preset=agent --format=agent .
kova test --format=agent .
```

`--format=agent` 的压缩机制：
- **根因优先**：优先输出最上游的语法、类型或所有权错误，抑制后续连带触发的次生报错。
- **自动折叠去重**：同一文件、同一错误码自动合并，仅输出紧凑行号列表。
- **按需展开调用栈**：当压缩诊断不足以定位深层传播链时，针对具体错误码单独展开：

```bash
kova check src/server.kova --explain-trace=E0912
```

---

## 3. 错误码解释：`kova explain`

遇到不熟悉的错误码时，直接查询编译器内置的权威成因与修复指引，不要盲目试改：

```bash
kova explain E0723
```

### Agent 高频错误码速查

| 错误码 | 触发原因 | 最小修复动作 |
| --- | --- | --- |
| `E0709` | `@unique` 资源既未销毁也未移交所有权 | 就近补上 `defer x.destroy()` 或 `errdefer x.destroy()`，或显式 `move` 移交 |
| `E0711` | `Result[T, E]` 返回值被静默忽略 | 使用 `?`、`catch` 或 `match` 显式观测结果 |
| `E0723` | `trait` 中编写了默认方法体 | 移除默认实现，改为普通辅助函数并由各 `impl` 显式调用 |
| `E0912` | 借用跨越了挂起点 | 缩小借用作用域，或在挂起前拷贝/提取所需值 |
| `E0920` / `E0928` | 在应用代码中使用了内部限定注解 | 移除 `@experimental`/`@internal`/`@thread_local`/`@no_sanitize` 等内部注解 |
| `E0925` | 导入了受封锁的内部标准库包 | 停止导入 `std.sys`/`std.contracts`/`std.internal`/`std.recipes` |
| `E0975` | 持有同步锁期间触发挂起 | 用 `{ ... }` 词法块收窄持锁区间，在释放锁后再执行可能挂起的调用 |
| `E1905` | `--ci-governance` 检测到未签核的 `unsafe` 增量 | 收窄或消除 `unsafe`，确有必要时由评审人添加 `// @governance-ack: <approver and reason>` |

---

## 4. 仓库根目录 `AGENTS.md` 标准模板

将以下模板直接放入仓库根目录的 `AGENTS.md`，可显著降低 AI 代理的编译返工次数：

```markdown
# AGENTS.md — Kova v0.5.0 工程协作规范

## 1. API 查证（禁止猜测）
- 调用任何不熟悉的 `std.*` / `x.*` API 前，必须先执行：
  `kova query <symbol> --json --schema=3`
- 需要按场景找接口时执行：`kova query --how "<需求>" --json`

## 2. 快速验证循环
- 每次编辑后立即运行 `kova check --format=agent`，禁止跳过检查直接堆砌改动。
- 遇到陌生错误码先运行 `kova explain <CODE>`；需要调用链时运行 `kova check --explain-trace=<CODE>`。

## 3. Kova v0.5.0 硬性约束
- 定长数组写作 `[N]T`，泛型写作 `Vec[T]`，错误传播使用后缀 `?`。
- 所有 `@unique` 资源创建后必须就近配套 `defer x.destroy()` 或 `errdefer x.destroy()`。
- 同步锁临界区必须用独立 `{ ... }` 块收窄，严禁持锁挂起（`E0975`）。
- 禁止在应用代码中引入内部注解（`E0920`）或导入 `std.sys` / `std.internal`（`E0925`）。
- 尽量避免新增 `unsafe`；如必须新增，需最小化块体积并等待评审签核（`E1905`）。

## 4. 提交前门禁（必须全部通过）
1. `kova fmt --check`（或先执行 `kova fmt .`）
2. `kova lint --preset=agent --format=agent .`
3. `kova test --format=agent .`
4. `kova check --ci-governance --base-ref origin/main .`
```

---

## 5. 多 Worktree 并行开发工作流

使用多个 AI Agent 或人类工程师在同一仓库并发推进不同任务时，推荐基于 `git worktree` 为每个任务分配独立工作目录，避免分支切换和文件锁冲突。

### 为什么 Kova 适合高密度多 Worktree 并行

传统构建系统在每个 Worktree 下都会复制一份完整的构建目录，开 5 个 Worktree 往往吃掉几十 GB 磁盘并重复编译相同依赖。

Kova 内置**全局内容寻址构建缓存（Global CAS Cache）**：
- 相同源码、目标平台与编译选项生成的目标文件在全局缓存中**只存一份**；
- 不同 Worktree 之间通常有 95% 以上的公共依赖与未改动模块，首次验证即可直接命中缓存；
- 缓存自带磁盘配额自动清理，无需手工维护清理脚本。

### 标准并行操作流程

```bash
# 1. 为不同任务 / Agent 分配隔离的 Worktree
git worktree add ../kova-feat-auth -b feat/auth
git worktree add ../kova-fix-timeout -b fix/timeout

# 2. 各 Worktree 独立运行亚秒级增量检查（自动共享全局 CAS 缓存）
(cd ../kova-feat-auth && kova check --format=agent .)
(cd ../kova-fix-timeout && kova check --format=agent .)

# 3. 任务收口前执行完整门禁
(cd ../kova-feat-auth && kova fmt . && kova lint --preset=agent --format=agent . && kova test .)

# 4. 合并后清理 Worktree
git worktree remove ../kova-feat-auth
git worktree remove ../kova-fix-timeout
```

:::tip[并行冲突预防]
为每个 Agent 明确划定可修改的文件边界。即使在各自独立的 Worktree 中开发，合并阶段仍可能发生文本冲突；将接口变更与内部实现拆分在不同模块中，既能减少合并冲突，也能最大化命中模块摘要防火墙缓存。
:::
