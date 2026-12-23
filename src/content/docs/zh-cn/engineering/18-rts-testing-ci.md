---
title: "增量测试、仿真与 CI"
description: "掌握 Kova 的函数级回归测试选择（RTS/TIA）、确定性仿真框架 std.testing.sim、内存 Sanitizer 与三层 Agent CI 架构。"
sidebar:
  order: 18
  label: "增量测试、仿真与 CI"
---

构建速度只是工程效率的一半；另一半在于**如何在每次改动后快速、可信地完成验证**。Kova 将测试影响分析（Test Impact Analysis, TIA）、确定性离散事件仿真与多层 CI 门禁直接内建于工具链和标准库中。

## 函数级回归测试选择（RTS / TIA）

在大型代码库中，修改一个内部辅助函数却重跑全量测试套件会造成巨大的算力浪费。Kova 的回归测试选择（Regression Test Selection, RTS）将分析粒度从“包级”下沉到**函数级**：

1. **Tarjan 强连通分量与 `H_trans` 传递图**：编译器在分析调用图与依赖边时，利用 Tarjan 算法按依赖顺序划分强连通分量（SCC），构建函数级传递影响图 `H_trans`，精确追踪每个 `@test` 函数实际可达的被测函数集合。
2. **文件读取清单 `IoReadManifest`**：对于在测试期间读取外部配置文件或夹具（fixture）的用例，运行时会记录读取清单 `IoReadManifest`。当夹具文件发生变化时，对应的测试同样会被精确召回。
3. **健全性自检 `--verify-rts`**：在需要绝对把握的合入或夜间构建中，可通过 `--verify-rts` 同时执行“RTS 预测子集”与“全量对照”，一旦发现漏选（false negative）立即报错，确保增量筛选算法本身的零漏报。

```sh
# 仅运行受当前工作区变更影响的测试，并输出 Agent 紧凑报告
kova test . --batch --format=agent
```

## 确定性仿真测试：`std.testing.sim`

并发、网络分区、时钟漂移与节点崩溃是最难通过传统单元测试稳定复现的缺陷。标准库 `std.testing.sim` 提供了可完全重现的离散事件仿真环境 `SimUniverse` 与决策日志 `DecisionLog`：

- **统一确定性源**：给定相同的 `seed` 与最大时钟漂移 `max_drift_ns`，`SimUniverse` 每次运行的调度顺序、网络延迟与随机数序列（`next_u64`）完全一致。
- **故障注入原语**：支持直接模拟网络分区（`partition`）、链路丢包率（`set_drop_rate`）、消息延迟与抖动（`send`），以及节点崩溃和重启（`crash` / `reboot`）。
- **状态哈希与反例缩减**：运行结束后可通过 `trace_hash()` 校验执行轨迹，并结合 `kova test --sim --seed=N --shrink` 自动将触发失败的复杂事件序列缩减为最小反例。

```kova
import std.testing.sim.{SimUniverse, DecisionLog}
import std.time.{Duration}

@test
fn test_network_partition_recovery() {
    let sim = SimUniverse.new(42, Duration.from_millis(5_000))

    let log = DecisionLog.new()
    defer log.destroy()

    let Some(n1) = sim.spawn_node() else { return }
    let Some(n2) = sim.spawn_node() else { return }

    // 注入单向丢包与网络分区，再恢复连通并推进至空闲
    let _ = sim.set_drop_rate(n1, n2, 100_000)
    let _ = sim.partition(n1, n2, true)
    let _ = sim.run_until_idle()

    let _ = sim.partition(n1, n2, false)
    let _ = sim.run_until_idle()

    let _hash = sim.trace_hash()
}
```

在命令行中直接驱动仿真与自动缩减：

```sh
kova test tests/cluster_sim_test.kova --sim --seed=42 --shrink --json
```

## 内存追踪与 Sanitizer

除了常规的编译期所有权检查，Kova 为测试与底层 `unsafe` / FFI 代码提供了细粒度的运行时内存检测手段：

| 选项 | 适用命令 | 能力说明 |
| :--- | :--- | :--- |
| `--sanitize=mem` | `run` / `test` | 启用内存安全检测 |
| `--sanitize=mem,quarantine` | `test` | 在内存检测基础上启用隔离区（quarantine），捕获释放后使用（UAF） |
| `--track-alloc=<category>` | `test` | 按类别追踪分配：`all`、`chunk`、`island`、`iobuf`、`cold_err`、`heap`、`pin` |
| `--sanitize=address\|thread` | `build` | 生成与 Clang ASan / TSan 兼容的原生目标文件 |

:::tip[按类别定位内存增长]
在排查缓冲区或协程内存占用异常时，优先使用 `--track-alloc=iobuf` 或 `--track-alloc=island`，可以直接看到对应分类的精确分配计数，无需盲目排查整棵堆树。
:::

## 三层 Agent CI 架构

为了兼顾 PR 提交频率与多平台发布质量，Kova 项目推荐采用**三层递进式 CI 流水线**：

1. **Tier 1 · Fast Linux PR（秒级至分钟级）**：
   - 借助 Global CAS 与 `kova daemon`，运行增量类型检查、L1 语法/风格检查与 RTS 筛选后的测试子集；
   - 使用 `--format=agent` 输出紧凑结果，供编码 Agent 在本地或 PR 评论中即时修复。
2. **Tier 2 · 3-OS Merge Queue（合并队列）**：
   - 在合入主干前，于 Linux、macOS、Windows 三平台并行执行全量构建、跨平台 FFI 布局校验（`kova emit-header --emit-layout-asserts --check`）与完整单元测试套件。
3. **Tier 3 · Nightly（夜间深度回归）**：
   - 运行 `--verify-rts` 验证增量测试选择引擎的完整性；
   - 执行长周期随机种子仿真（`--sim --seed=...`）、`--sanitize=mem,quarantine` 压力测试以及带 PMU 硬件计数器的性能基准（`kova bench --pmu --baseline ...`），及时拦截隐蔽的并发竞态与尾延迟退化。

掌握了快速验证与 CI 门禁后，下一章我们将把这些工具串联成一套高效的 [Agent 原生工程流](../19-agent-workflow/)。
