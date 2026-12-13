---
title: "std.testing：断言上下文、确定性仿真、基准测试、属性测试与快照"
description: "Kova v0.5.0 实验性标准库 std.testing 参考手册：@test 注解、TestContext 断言、TestDomain 与 ManualClock、SimUniverse 分布式故障注入与 ScheduleShrinker 调度收缩、属性测试以及 JSON/文本快照测试。"
sidebar:
  order: 36
---

`std.testing` 是 Kova v0.5.0 的全功能测试与验证实验包，集成单元测试上下文 `TestContext`、确定性时间与内存审计域 `TestDomain`/`ManualClock`、微基准测试 `bench`/`bench_adaptive`、分布式故障注入仿真引擎 `SimUniverse` 与 `ScheduleShrinker`、基于记录重放的属性测试 `std.testing.snapshot.prop`，以及支持敏感字段脱敏的文本/JSON 快照校验。

> **稳定性提示（`W0113`）**：`std.testing` 属于**实验性标准库（`STD_EXPERIMENTAL`）**。在普通应用代码中导入会触发 `W0113`，可通过 `@allow(experimental, reason: "...")` 显式确认。注意 Kova v0.5.0 测试函数统一使用 `@test("case name") fn ...()` 注解声明，不再使用旧版 `test "..." { ... }` 语法。

## 模块定位与导入方式

```kova
@allow(experimental, reason: "use std.testing harness")
import std.testing.{
    TestContext,
    TestDomain,
    ManualClock,
    SimUniverse,
    DecisionLog,
    ScheduleShrinker,
    BenchResult,
    black_box_i64,
    bench,
    bench_adaptive,
    prop_check_i64,
}
// 快照与属性测试子包按需导入：
// import std.testing.snapshot.{expect_snapshot, expect_json_snapshot, expect_json_snapshot_redacted, JsonRedactions, SnapshotOptions}
// import std.testing.snapshot.prop.{PropCtx, check_property, record_property, replay_property}
```

> 使用 `kova query std.testing --json` 查看所有测试辅助结构与环境变量控制说明。

---

## 核心类型与枚举

| 类型 / 枚举 | 定位 | 关键方法 / 字段 | 所有权与释放语义 |
| --- | --- | --- | --- |
| `TestContext` | 批量断言收集器 | `expect_true`, `expect_eq_i64`, `expect_eq_str`, `expect_ok`, `expect_some`, `assert_all_passed` | 持有 `Vec[TestFailure]`；结束前须 `destroy(move self)` |
| `TestDomain` | 确定性测试域（含时钟、RNG 与分配追踪） | `next_u64()`, `clock() -> ManualClock`, `track_alloc(cat)`, `audit()` | 持有运行时测试域句柄；结束时调用 `destroy(self)` |
| `ManualClock` | 可控手动虚拟时钟 | `now_ns()`, `advance(delta_ns)`, `schedule_timer(delay_ns)`, `cancel(timer)` | 独立创建时须 `destroy(self)`（由 `TestDomain.clock()` 借出的无需销毁） |
| `SimUniverse` | 确定性离散事件网络/节点仿真器 | `spawn_node()`, `send(...)`, `partition(...)`, `set_drop_rate(...)`, `crash(n)`, `reboot(n)`, `run_until_idle()`, `trace_hash()` | 持有仿真内核句柄；结束时调用 `destroy(self)` |
| `DecisionLog` / `ScheduleShrinker` | 仿真决策录制与最小反例收缩器 | `push(...)`, `transcript_hash()`, `format_json()`, `ScheduleShrinker.shrink(...)` | 收缩出最小触发失败序列；须 `destroy(self)` |
| `PropCtx` / `PropReplay` | 基于决策重放的属性测试上下文 | `gen_int_range`, `gen_bool`, `gen_bytes`, `gen_ascii`, `gen_pick`; `check_property(...)` | `PropReplay` 支持序列化保存与跨进程复现 |
| `SnapshotOptions` / `JsonRedactions` | 快照输出目录、行排序与 JSON 脱敏配置 | `add_path`, `add_field`, `add_unordered_path`, `with_redactions` | 均持有配置列表；使用后须 `destroy(move self)` |
| `BenchResult` / `BenchMeasurement` | 基准测试计量结果 | `iterations`, `total_ns`, `ns_per_op`, `bytes_per_op`, `mb_per_second()` | 纯值报告结构 |

---

## 常用函数与方法速查表

### 1. 单元测试、虚拟时钟与基准测试

| 签名 | 说明 |
| --- | --- |
| `TestContext.new(suite: String) -> TestContext` | 创建测试断言上下文 |
| `TestContext.expect_eq_i64(mut self, actual: i64, expected: i64, label: String) -> bool` | 记录整型相等断言（另有 `expect_eq_str`、`expect_eq_bool`、`expect_near_f64`、`expect_contains`、`expect_ok`、`expect_err`、`expect_some`、`expect_none`） |
| `TestContext.assert_all_passed(self) -> void` | 若存在任何失败断言则打印完整 `report()` 并中止当前测试 |
| `TestDomain.new(seed: u64) -> TestDomain` | 创建隔离随机数、虚拟时钟和内存分配审计域 |
| `ManualClock.new(start_ns: i64) -> ManualClock` | 创建独立手动时钟，通过 `.advance(delta_ns)` 推进时间 |
| `bench(name: String, iterations: i64, work: fn() -> void) -> BenchResult` | 执行精确迭代次数的基准测试（建议在循环内配合 `black_box_i64` 防止死代码消除） |
| `bench_adaptive(name: String, min_iterations: i64, warmup: i64, work: ...)` | 自适应预热并延长批次至稳定时长（至少 1 ms） |

### 2. 确定性仿真与快照 / 属性测试

| 签名 | 说明 |
| --- | --- |
| `SimUniverse.new(seed: u64, max_drift_ns: i64) -> SimUniverse` | 以固定随机种子与最大时钟漂移构造仿真宇宙 |
| `SimUniverse.send(self, src: i64, dst: i64, latency_ns: i64, jitter_ns: i64, payload: i64) -> bool` | 投递受抖动和丢包率策略控制的仿真消息 |
| `SimUniverse.partition(self, src: i64, dst: i64, blocked: bool) -> bool` | 注入或解除单向/双向网络分区 |
| `SimUniverse.run_until_idle(self) -> i64` | 推进离散事件调度器直到无待处理事件，返回步数 |
| `SimUniverse.trace_hash(self) -> u64` | 计算整次仿真轨迹哈希，用于验证跨次运行 100% 确定性一致 |
| `expect_snapshot(name: String, actual: String) -> Result[SnapshotOutcome, SnapshotFailure]` | 校验文本输出与基线快照文件是否匹配 |
| `expect_json_snapshot(name: String, actual: String) -> Result[SnapshotOutcome, SnapshotFailure]` | 规范化并应用标准脱敏后比对 JSON 快照 |
| `expect_json_snapshot_redacted(name: String, actual: String, mut redactions: JsonRedactions)` | 使用自定义路径/字段脱敏与无序数组路径规则比对 JSON 快照 |

---

## 实战代码范例

### 范例 1：使用 `@test` 注解、`TestContext` 与 `SimUniverse` 验证确定性故障注入

```kova
@allow(experimental, reason: "std.testing unit and simulation tests")
import std.testing.{TestContext, SimUniverse}

@test("sim universe deterministic trace under partition")
fn test_sim_partition_determinism() -> void {
    let mut ctx = TestContext.new("sim-suite")
    defer ctx.destroy()

    let sim_a = SimUniverse.new(202612, 1_000_000)
    defer sim_a.destroy()
    let sim_b = SimUniverse.new(202612, 1_000_000)
    defer sim_b.destroy()

    let n1 = sim_a.spawn_node() ?? -1
    let n2 = sim_a.spawn_node() ?? -1
    let _ = sim_a.partition(n1, n2, true)
    let _ = sim_a.send(n1, n2, 500, 100, 42)
    let _ = sim_a.run_until_idle()

    let m1 = sim_b.spawn_node() ?? -1
    let m2 = sim_b.spawn_node() ?? -1
    let _ = sim_b.partition(m1, m2, true)
    let _ = sim_b.send(m1, m2, 500, 100, 42)
    let _ = sim_b.run_until_idle()

    ctx.expect_eq_i64(
        builtin.lossy_to[i64](sim_a.trace_hash()),
        builtin.lossy_to[i64](sim_b.trace_hash()),
        "identical seed and fault schedule produce identical trace hash",
    )
    ctx.assert_all_passed()
}
```

### 范例 2：带敏感字段脱敏的 JSON 快照断言

```kova
@allow(experimental, reason: "std.testing json snapshot")
import std.testing.snapshot.{JsonRedactions, expect_json_snapshot_redacted}

@test("api response json snapshot")
fn test_api_json_snapshot() -> void {
    let mut redactions = JsonRedactions.standard()
        .add_field("request_id", "[REQ_ID]")
        .add_unordered_path("$.roles")
    defer redactions.destroy()

    let actual = "{\"request_id\":\"abc-999\",\"roles\":[\"admin\",\"reader\"]}"
    let res = expect_json_snapshot_redacted("api_user_v1", actual, mut redactions)
    assert(res.is_ok(), "snapshot mismatch")
}
```

---

## 工程注意事项与常见陷阱

1. **避免在 `@test` 函数中忽略 `ctx.assert_all_passed()`**：`TestContext.expect_*` 仅将失败记录收集进 `failures` 列表并返回 `bool`，不会自动触发测试失败；函数末尾务必调用 `ctx.assert_all_passed()` 并在前面挂好 `defer ctx.destroy()`。
2. **确保 `SimUniverse` 确定性的三大纪律**：在仿真测试内禁止直接读取系统真实挂钟（`std.time` 系统时钟）或 OS 熵源（`Csprng`），所有随机决策与时间推进必须来自 `sim.next_u64()`、`sim.node_clock_ns()` 或 `TestDomain.clock()`，这样才能用 `trace_hash()` 和 `ScheduleShrinker` 稳定复现故障。
3. **`SnapshotOptions` / `JsonRedactions` 链式构造的所有权**：`with_suite`、`add_path`、`add_field` 等构建器方法均采用 `move self` 返回新值；在最后一步赋值后只需对最终变量执行一次 `defer ...destroy()`。
4. **使用 `black_box_i64` 保护基准测试**：在 `bench` 闭包的纯计算场景下，将结果传入 `black_box_i64(...)`，防止 LLVM 优化器把整段待测计算在编译期折叠消除。
