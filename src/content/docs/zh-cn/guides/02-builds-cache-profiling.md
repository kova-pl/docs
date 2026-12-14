---
title: "增量构建、共享 CAS 缓存与性能剖析指南"
description: "掌握 kova check 与 kova build 分层验证、模块摘要防火墙、全局内容寻址缓存（CAS）、--timings / --timings-chrome 编译剖析、fmt/lint/doc 工具链与 Sanitizers 排障。"
sidebar:
  label: "增量构建、CAS 缓存与剖析"
  order: 2
---

大型系统项目的开发效率取决于两项指标：**改完一行代码后多久拿到反馈**，以及**多分支并行时磁盘与内存开销是否可控**。本指南说明如何用好 Kova 的分层构建、模块摘要防火墙、全局 CAS 缓存、编译耗时剖析与质量/消毒工具链。

---

## 1. 分层开发循环：`kova check` vs `kova build`

不同开发阶段应选择不同粒度的命令，避免在改语法和修类型阶段反复触发后端代码生成与链接：

| 命令 | 执行阶段 | 典型耗时 | 适用场景 |
| --- | --- | --- | --- |
| `kova check` | 语法解析、类型推导、所有权检查、静态效应检查 | 毫秒～亚秒 | 编码期高频验证、修报错、AI Agent 迭代 |
| `kova build` | 前端检查 + Debug 后端编译 + 链接 | 秒级 | 需要运行二进制、单步调试、保留边界检查与调试信息 |
| `kova build --release` | 前端检查 + 完整 LLVM 优化 + 链接 + 拦截 `std.todo` | 最长 | 基准测试、性能剖析、生产交付 |

```bash
# 改代码期间只跑前端静态检查
kova check

# 需要运行调试时构建 Debug 产物
kova build

# 发布或压测前启用完整优化
kova build --release
```

:::caution[`--release` 对 `std.todo(...)` 的硬门禁]
在 `--release` 模式下，编译器不仅会开启完整优化，还会把源码中残留的任何未实现占位符 `std.todo(...)` 当作**编译硬错误**拦截，防止半成品逻辑流入生产环境。
:::

---

## 2. 模块摘要防火墙与增量缓存边界

Kova 在模块边界自动生成并缓存函数签名与结构体布局摘要（`.bmeta` 接口摘要防火墙），用来阻断不必要的级联重编：

- **命中防火墙（不触发下游重编）**：仅修改私有函数内部实现、局部变量或内部注释，未改动任何 `pub` 签名与结构体字段布局时，所有依赖该模块的下游单元直接复用缓存。
- **命中前端检查缓存**：连续两次 `kova check` 之间源码无变化时，直接返回缓存结果。
- **击穿防火墙（触发下游重编）**：修改 `pub fn` 参数/返回类型、更改 `pub struct` 字段顺序或类型、增删 `pub` 导出项。

**工程实践**：把稳定的对外接口收口在薄封装模块内，将频繁迭代的实现细节保留在私有函数中，可使大型仓库的日常增量编译稳定停留在单模块级别。

---

## 3. 跨 Worktree 共享：全局 CAS 缓存

Kova 支持全局内容寻址构建缓存（Global CAS Cache）：

- **按内容寻址**：以源码内容、目标平台（`--target`）和编译选项为键，相同构建单元的目标文件全局只保留一份。
- **多分支/多 Worktree 零冗余**：多个 Git Worktree 或并行 Agent 目录自动复用已编译模块，无需在每个工作目录复制数十 GB 的中间产物。
- **自动配额回收**：内置磁盘配额清理机制，防止长期开发撑爆本地硬盘。

---

## 4. 编译耗时剖析：`--timings` 与 `--timings-chrome`

当某个包或分支的编译速度异常变慢时，不要凭感觉猜，直接拉取编译器各阶段耗时报告：

```bash
# 1. 输出终端阶段耗时摘要（可叠加 --json 供 CI 或脚本采集）
kova build --timings
kova build --timings --json

# 2. 导出 Chrome Trace 时间线文件
kova build --timings-chrome trace.json
```

将生成的 `trace.json` 拖入浏览器的 `chrome://tracing` 或 [Perfetto](https://ui.perfetto.dev/)，即可按时间轴查看每个编译单元的并行度与阻塞点。

### 编译变慢诊断清单

| Trace / 报告现象 | 根因判断 | 优化动作 |
| --- | --- | --- |
| 大量下游模块缓存未命中 | 底层公共模块的 `pub` 签名或结构体布局被频繁改动 | 拆分稳定接口模块与易变实现模块，恢复摘要防火墙 |
| 耗时集中在后端代码生成与链接 | 在日常修改期误用 `kova build` / `--release` | 日常改错改用 `kova check`，仅在需要执行时 `build` |
| 并发度低、大量单元排队等待 | 受限于并发配额或存在单一巨型热点模块阻塞关键路径 | 拆解过大的单文件/单模块，释放多核并行编译能力 |
| 跨 Worktree 频繁全量重编 | 不同 Worktree 传入了不一致的编译选项或目标三元组 | 统一构建脚本中的 `--target` 与编译参数，提高 CAS 命中率 |

---

## 5. 质量门禁、文档与确定性测试工具链

Kova 将格式化、静态检查、文档生成与测试统一收口在 `kova` CLI 中，无需拼装第三方工具栈。

### 格式化：`kova fmt`

```bash
# 原地格式化：统一缩进、空格、换行，并对 import 去重排序（先 std.* 后项目包）
kova fmt .

# CI 检查模式（有差异时返回非零退出码）
kova fmt --check .
```

### 静态质量检查：`kova lint`

`kova lint` 捕获能通过类型检查但容易埋雷的模式（如忽略 `@must_use` 返回值、不必要的大值拷贝 `W1207` 等）：

```bash
kova lint .
kova lint --preset=agent --format=agent .
```

如某处确需豁免特定规则，必须附带可审计理由，禁止无理由静默屏蔽：

```kova
@allow(W1207, reason: "热路径边界按值传递固定 64 字节协议头以保持值语义")
pub fn handle_frame(hdr: FrameHeader) -> void { ... }
```

### API 文档生成与示例验证：`kova doc`

源码文档注释分为两类：
- `//!`：位于文件/模块顶部，描述模块整体职责与用法；
- `///`：位于 `pub fn`、`pub struct`、`pub enum` 等公开项之前，描述用途、参数与返回值。

```bash
# 生成静态 HTML 文档站点
kova doc src/ --html -o docs/api

# 导出 Markdown 或结构化 JSON（便于接入自定义文档系统）
kova doc src/ --format=markdown
kova doc src/ --json

# 编译并验证文档注释中的代码示例
kova test . --doc
```

### 单元测试与确定性仿真测试：`kova test`

单元测试由 `@test` 注解标记。对尚未实现的用例，可附加 `todo: "原因"`：失败时不阻断 CI，但一旦实现修复使该测试**通过**，`kova test` 会主动报错提醒删除过期的 `todo:` 标记，确保测试清单不会腐化。

```kova
@test("pending edge case", todo: "待实现负数边界处理")
fn test_negative_case() -> void {
    assert_eq(1 + 1, 3)
}
```

对涉及超时、重试与并发调度的逻辑，借助 `std.testing`（`@experimental`）中的 `TestDomain` 与 `ManualClock`，用 `clock.advance(delta_ns)` 在毫秒内推进虚拟时间，并通过固定随机种子实现 100% 确定性复现：

```bash
# 全量运行单元测试
kova test .

# 固定随机种子运行确定性仿真测试
kova test . --seed=42 --sim
```

---

## 6. 内存与并发消毒器（Sanitizers）

当代码库包含 `unsafe` 块或 C 语言 FFI 适配层时，在测试和 CI 中开启系统级消毒器，直接捕获编译器无法静态覆盖的底层内存与数据竞争缺陷：

```bash
# AddressSanitizer：检测堆/栈越界读写、释放后使用（UAF）与内存泄漏
kova test --sanitize=address

# ThreadSanitizer：检测跨线程或跨 FFI 边界的数据竞争
kova test --sanitize=thread
```

**推荐 CI 组合**：
1. 每次 PR 运行：`kova fmt --check .` + `kova check --ci-governance --base-ref origin/main .` + `kova lint --preset=agent --format=agent .` + `kova test .`
2. 涉及 `unsafe` / FFI 变更或每日 Nightly 运行：`kova test --sanitize=address` + `kova test --sanitize=thread` + `kova test . --doc` + `kova build --release`
