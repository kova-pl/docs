---
title: "第 19 章：Agent 原生工程工作流"
description: "掌握 Kova 为 AI Agent 与人类协作打造的工具链原语：kova query --json 零幻觉 API 卡片、--format=agent 极简诊断预算、--diagnostic-page 分页、--explain-trace 效应调用链展开、--emit-analysis 静态导出、--ci-governance 验证棘轮，以及高命中率 AGENTS.md 编写实践。"
sidebar:
  label: "19　Agent 工程工作流"
  order: 19
---

Kova 的标语是：**「The systems language designed for agents — Explicit · Deterministic · Native-fast.」**

这并不是一句营销口号。在真实的大模型编码实践中，AI Agent 写系统语言代码时失败的前三大原因，往往不是「算法不会写」，而是：

1. **API 幻觉**：凭训练记忆瞎猜标准库方法名（比如把 `Vec.new()` 猜成 `Vec.create()`，把 `reserve_total` 猜成 `ensure_cap`），白白浪费 3–5 轮编译报错才试对。
2. **诊断洪水污染上下文**：一个语法错误引发 200 行级联类型报错，瞬间吃掉上万 token，导致 Agent 抓不住根因，开始胡乱改代码。
3. **静默偷懒与测试退化**：在多轮修复压力下，Agent 容易删掉难过的测试、悄悄收窄 `@cfg`、把变红的测试标记为跳过，或者随手塞一个 `unsafe` / 空 `catch {}` 蒙混过关。

Kova v0.5.0 在编译器和 CLI 层面直接针对这三大痛点设计了一套**一等原语（First-Class Agent Primitives）**。本章逐一讲解它们的用法与工程组合。

---

## 19.1 `kova query <symbol> --json`：零幻觉 API 卡片

不要让 Agent（或人类自己）靠 `grep` 翻遍整个 `std/` 源码来猜一个函数怎么调、会不会分配、失败时所有权归谁。**在写任何标准库调用之前，先问 `kova query`。**

### 核心用法

```sh
# 1. 按符号精确或前缀查询（输出机器友好的 JSON 卡片）
kova query Vec --json
kova query Vec.try_reserve Channel.reserve_deadline --json

# 2. 使用 v3 结构化契约（含稳定性、效应、失败所有权与迁移替换）
kova query Vec.try_push --json --schema=3

# 3. 按意图 / 问题检索与查询标准配方（Recipe）
kova query --how "bounded channel send unique without losing ownership" --json
kova query --recipe read_exact --json

# 4. 紧凑单行模式与分层检索（节省 token）
kova query std.io.read_exact --format=agent --layer=l0
kova std std.sync --compact
```

### 为什么它极快且零幻觉？

- **O(log N) 索引查表**：`kova query` 直接读取随编译器一起校验指纹发布的排序 ASCII 索引文件（带 FNV-1a 校验和验证），无需重新解析标准库源码，单次查询耗时仅数毫秒。
- **结构化契约卡片**：
  - **v2 卡片**：返回权威导入路径（`import`）、完整签名（`signature`）、构造器（`constructor`）、清理方法（`cleanup`）、可编译示例（`example`）与源码位置。
  - **v3 卡片（`--schema=3`）**：进一步结构化暴露稳定性层级（`std` 稳定 / `@experimental` / `x.*`）、内存与复杂度成本、静态效应（`@no_alloc` / `@no_suspend`）、**失败时的所有权去向**（如 `Result[void, CapacityRejected[T]]` 归还 `T`）、迁移替代项，以及 `reserve`/`rejection`/`read_exact`/`write_all` 的完整可编译配方。

:::tip[先查卡片再编码]
把「调用 `std/` API 前先运行 `kova query <symbol> --json`」写进项目的 `AGENTS.md`，能把 Agent 因 API 幻觉导致的编译返工率降低一个数量级。
:::

---

## 19.2 `--format=agent`、`--diagnostic-page` 与 `--explain-trace`

当编译、检查、测试或 Lint 失败时，人类终端里漂亮的彩色多行源码框选对 AI Agent 而言其实是巨大的 token 浪费。Kova 为 `check`、`build`、`test` 与 `lint` 统一内置了 `--format=agent` 模式。

### 1. 硬预算压缩：`kova.agent/1`（≤ 1024 字节）

```sh
kova check src/server.kova --format=agent
```

`--format=agent` 的核心设计原则是**「第一轮永远不超过 1024 字节（`AGENT_BYTES = 1024`），只给最关键的根因」**：

- **语法错误优先、抑制级联噪音**：一旦某个文件存在语法错误（`E0001` / `E0101`），该文件后续的派生类型错误会自动标记为 `cascade` 并降权排后，绝不抢占宝贵的展示位。
- **按 `(file, code)` 分组去重**：每个 `(文件, 错误码)` 组合最多展示 2 条代表性记录（全局首轮最多展示 5 条），其余同类错误压缩为 `suppressed` 计数与 `more_lines` 行号数组。
- **单行极简 NDJSON + 修复建议**：每条诊断包含 `code`、`loc`、`msg`（截断至 ≤ 96 字节 UTF-8 安全边界），并自动附加 `callee`（效应违规首跳被调函数）与 `hint`（可操作修复指引）。最后一行输出统一汇总：

```json
{"code":"E0220","loc":"src/server.kova:48:9","msg":"@no_suspend function calls suspendable function","callee":"Channel.send","hint":"Move suspension outside @no_suspend or remove @no_suspend"}
{"code":"E0975","loc":"src/server.kova:71:13","msg":"cannot suspend while `@sync_lock_guard` `g` is live","suppressed":2,"more_lines":[74,79]}
{"schema":"kova.agent/1","ok":false,"total_errors":4,"shown":2,"suppressed":2,"next_page":2}
```

### 2. 按需分页展开：`--diagnostic-page=N`

如果首轮输出中 `next_page` 大于 0，且 Agent 确实需要查看被折叠的其余完整诊断，可按页拉取，依然保持每页 ≤ 1024 字节（单条超长记录自动按 UTF-8 字节安全切分为带 `record`/`offset`/`fragment`/`last` 字段的连续片段）：

```sh
kova check src/server.kova --format=agent --diagnostic-page=2
```

### 3. 按需展开完整效应调用链：`--explain-trace=E-code`

面对深层效应违规（如 `E0209` `@pure`、`E0219` `@no_alloc`、`E0220` `@no_suspend`、`E0238` 或 `E0975` 持锁挂起），首轮 `--format=agent` 只给出关键被调节点；若需看清完整传播路径，调用 `--explain-trace`（与 `--diagnostic-page` 互斥，且两者均要求配合 `--format=agent`）：

```sh
kova check src/server.kova --format=agent --explain-trace=E0220
```

返回 `kova.agent-trace/1` 结构化调用链：

```json
{"schema":"kova.agent-trace/1","code":"E0220","traces":[{"loc":"src/server.kova:48:9","trace":"handle_frame -> dispatch_ack -> Channel.send"}]}
```

### 4. 单条诊断与符号解释：`kova explain`

想快速弄懂某个陌生错误码的原理与修法，或者查看某个符号的语义元数据：

```sh
kova explain --diagnostic E0975
kova explain handle_frame analysis.json
```

---

## 19.3 静态分析导出与效应 Diff：`--emit-analysis`、`inspect` 与 `diff effects`

除了诊断输出，Kova 还能把编译器前端推导出的完整程序图景导出为结构化 JSON，供评审机器人、架构审计或 Agent 做跨重构影响评估。

### 导出语义分析快照

```sh
# 导出全量静态分析结果（符号、调用图、推导效应、内存管理器图等）
kova check src/server.kova --emit-analysis build/server.analysis.json

# 按过滤器只导出关心的子集
kova check src/server.kova \
  --emit-analysis build/server.analysis.json \
  --analysis-filter "effects,call_graph"
```

### 一键对比重构前后的静态效应变化：`kova diff effects`

这是 Code Review 与 Agent 自检的利器——重构前后分别导出 `before.analysis.json` 和 `after.analysis.json`，然后对比：

```sh
kova diff effects before.analysis.json after.analysis.json
```

它会立刻暴露：哪些原本是 `@no_alloc` 的函数在本次改写中悄悄引入了堆分配？哪些原本不会挂起的路径变成了可挂起？有没有新增未知效应节点（支持 `--top-unknowns` 定位最大的效应盲区）？

### 极简 AI 上下文提取：`kova inspect ai-context`

当 Agent 只需要理解某个大文件的公开轮廓或单一符号的签名/契约而不想读完上千行实现体时：

```sh
kova inspect ai-context src/engine.kova --symbol Engine.step --format=json --slim
```

---

## 19.4 `--ci-governance`：反偷懒验证棘轮（`E1905`）

在自动化代理高频提交 PR 的工程体系里，仅靠「测试全绿」已经不够了——**如果一个 Agent 顺手删掉了 3 个最难修的测试，CI 依然全绿！**

Kova 把防退化治理直接做进了编译器命令 `kova check --ci-governance` 中：

```sh
# 对比当前工作区与基线分支（如 origin/main）
kova check --ci-governance --base-ref origin/main .
```

### 验证棘轮拦截的 5 类回归（`E1905`）

一旦检测到以下任一退化，`--ci-governance` 立即以 `E1905` 失败：

1. **删除或重命名测试**：基线中存在的 `@test` 函数（及历史遗留测试块）在当前版本消失。
2. **收窄 `@cfg` 测试覆盖**：基线中的每个测试目标平台变体，在当前版本必须存在具有相同或更少 `@cfg` 限制的对应测试（允许扩大覆盖，禁止悄悄加上 `@cfg(target_os: "linux")` 跳过 macOS/Windows）。
3. **已变绿的测试倒退为 `todo:`**：允许新增带 `todo:` 的预期失败测试，也允许把 `todo:` 测试转正变绿，但**严禁**把原本正常的绿灯测试降级为 `@test("...", todo: "...")`。
4. **契约谓词丢失**：删除或弱化既有声明上的契约谓词（只允许保持原样或以合取 `&&` 加强约束）。
5. **逃生舱净增长**：未获批准的 `unsafe` 或跳过检查的逃生舱数量净增加。

### 合法变更的人工签核流程

如果某次重构确实需要正当删减过时测试或引入新的底层 `unsafe` 边界，负责评审的人类工程师可以在对应变更源文件中添加一条**全新的**治理签核注释：

```kova
// @governance-ack: @alice KOV-2041 remove legacy v0.4 parser test after cutover
```

注意两条防绕过安全机制：
- 基线修订版中**已经存在**的旧 `@governance-ack` 注释不能授权新的变更；
- 若涉及删除整个文件或汇总逃生舱计数，需通过 `--governance-evidence <path>` 提供覆盖受追踪 diff 摘要的可信签核凭证，且不会被未追踪文件冒充。

---

## 19.5 编写高命中率 `AGENTS.md` 的最佳实践

如果你正在维护一个 Kova 仓库，建议在仓库根目录放置一份精炼的 `AGENTS.md`，将工具链契约直接注入每个编码 Agent 的初始上下文。下面是一份经过实战验证的模板结构：

```markdown
## Kova v0.5.0 Agent 工作协议

1. **先查后写（零 API 幻觉）**：
   - 使用任何 `std.*` 或 `x.*` API 前，先运行 `kova query <symbol> --json --schema=3`（或 `--how "<意图>"`）。
   - 严禁凭记忆编造 v0.4 风格方法名（如 `.create()`、`.release()`、前缀 `try`、`[T; N]`）。

2. **用 Agent 诊断格式做最小闭环**：
   - 编译检查：`kova check --format=agent <target>`
   - 需要更多错误：`kova check --format=agent --diagnostic-page=2 <target>`
   - 排查效应违规链：`kova check --format=agent --explain-trace=E0220 <target>`
   - 代码风格与 AI 规范门禁：`kova lint --preset=agent --format=agent --changed`

3. **编码与所有权红线**：
   - 固定数组统一写 `[N]T`；错误传播统一用后缀 `?` / `catch` / `orelse` / `??`。
   - 所有容器用 `new()` / `with_capacity` / `try_with_capacity` / `reserve` / `reserve_total` / `destroy(move self)`。
   - 严禁删测试、降级绿灯测试为 `todo:`、或引入无 `reason:` 的 `@allow`。

4. **提交前必跑门禁**：
   - `kova fmt --check .`
   - `kova test --format=agent .`
   - `kova check --ci-governance --base-ref origin/main .`
```

---

## 本章小结

- `kova query --json`（v2/v3 卡片）让 Agent 与开发者以毫秒级成本获得权威 API 签名、效应与失败所有权契约，彻底根除 API 幻觉。
- `--format=agent`、`--diagnostic-page=N` 与 `--explain-trace=E-code` 将编译诊断严格控制在 1024 字节增量预算内，按需展开而不淹没上下文。
- `--emit-analysis`、`kova diff effects` 与 `kova check --ci-governance` 为高频自动化开发装上了客观的静态效应比对器与防退化棘轮（`E1905`）。
- 下一章，我们将把视角收拢到日常质量保证与多平台交付：测试框架、Lint、消毒器与 WebAssembly 分层构建。
