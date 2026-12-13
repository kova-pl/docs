---
title: "std.obs：结构化日志、Span 追踪、指标导出与有界进度/窄权限能力"
description: "Kova v0.5.0 实验性标准库 std.obs 参考手册：Logger/LogFields/Span、W3C TraceParent/TraceState、MetricsRegistry 与 Prometheus/OTLP 导出、NarrowCap 因果重试预算以及 ProgressProvider 停滞熔断。"
sidebar:
  order: 35
---

`std.obs` 是 Kova v0.5.0 的可观测性与运行时韧性实验包，将结构化日志、W3C 分布式追踪上下文、多维指标注册表（Prometheus/OpenMetrics 与 OTLP 快照导出）、有界基数保护、任务进展停滞检测（`ProgressProvider`）以及因果重试预算（`SharedRetryBudget` / `CausalContext`）统一到显式内存预算模型下。

> **稳定性提示（`W0113`）**：`std.obs` 属于**实验性标准库（`STD_EXPERIMENTAL`）**。导入时会触发 `W0113`，可通过 `@allow(experimental, reason: "...")` 显式确认。

## 模块定位与导入方式

```kova
@allow(experimental, reason: "use std.obs structured logging, metrics, and trace context")
import std.obs.{
    Logger,
    LogLevel,
    LogFields,
    LogValue,
    Span,
    Counter,
    Gauge,
    Histogram,
    MetricsRegistry,
    MetricLabel,
    ObsErr,
    TraceParent,
    TraceState,
    parse_traceparent,
    format_traceparent,
    with_log_fields,
    SharedRetryBudget,
    CausalContext,
    ProgressProvider,
    BoundedCardinalityTable,
    SelfBoundedLogger,
}
// 高级管道化日志子包按需导入：
// import std.obs.logging.{BufferSink, StreamSink, QueuedStreamSink, JsonLayout, HumanLayout, LogfmtLayout, LogFilter, CallsiteRegistry}
```

> 使用 `kova query std.obs --json` 查看各指标与追踪子模块的完整定义。

---

## 核心类型与错误枚举

| 类型 / Trait / 枚举 | 定位 | 关键成员 / 变体 | 所有权与执行语义 |
| --- | --- | --- | --- |
| `Logger` / `LogFields` / `LogLevel` | 轻量结构化日志器与内联字段快照 | `Debug \| Info \| Warn \| Error`；`LogFields` 内联 8 个字段零堆分配 | `Logger.create(min)` 为纯值构造；`with_log_fields` 绑定词法作用域上下文 |
| `Span` | 请求追踪跨度 | `name`, `trace_id`, `span_id`, `parent_span_id` | `Span.start` 创建，`.child(...)` 派生子跨度，`.finish()` 返回耗时纳秒 |
| `TraceParent` / `TraceState` | W3C Trace Context 解析与格式化 | `trace_id_hi`, `trace_id_lo`, `span_id`, `flags` | `parse_traceparent` / `format_traceparent` 严格校验线格式 |
| `Counter` / `Gauge` / `Histogram` | 核心监控指标原语 | `inc()`, `add(delta)`, `set(v)`, `observe(v)` | 支持直接 `.render_prometheus()` 与 `.render_openmetrics()` |
| `MetricsRegistry` | 线程安全指标注册表 | 私有 `gate: CoMutex`, `max_series_per_family`（默认 `1024`） | `create()` 创建；`snapshot()` 产生独立 `OtlpMetrics`；使用后双方均须 `destroy(move self)` |
| `BoundedCardinalityTable` / `SelfBoundedLogger` | 防指标爆炸与 `@no_alloc` 日志环 | 超限标签折叠为 `OBS_OVERFLOW_LABEL`（`"__overflow__"`） | `@no_alloc @no_suspend`，保护热路径免受高基数标签 OOM |
| `SharedRetryBudget` / `CausalContext` | `@unique` 因果链重试预算句柄 | `limit`, `remaining`, `spent`；`try_debit()` / `prepare_rpc_retry()` | `@unique` 引用计数；持有者与派生的 `RetryBudgetHandle` 须各调用一次 `destroy(move self)` |
| `ProgressProvider` / `ProgressSnapshot` | 后台任务停滞看门狗 | `stall_streak`, `circuit_tripped`, `tripped_now` | `@no_alloc @no_suspend`；连续未推进超过阈值即触发熔断快照 |
| `ObsErr` | 指标与导出错误 | `InvalidMetricName`, `InvalidBuckets`, `InvalidLabels`, `ConflictingMetric`, `ExportFailed`, `NegativeValue`, `Overflow`, `SeriesLimitExceeded` | 拒绝非法 Prometheus 标签名或冲突指标类型 |

---

## 常用函数与方法速查表

### 1. 结构化日志与分布式追踪

| 签名 | 注解 | 说明 |
| --- | --- | --- |
| `Logger.create(minimum: LogLevel) -> Logger` | `@pure` | 创建按级别过滤的日志器 |
| `Logger.with_fields(self, fields: LogFields) -> Logger` / `with_span(self, span: Span)` | — | 附加基础字段或当前 Span 上下文 |
| `Logger.info(self, msg: String, fields: LogFields)`（另有 `debug` / `warn` / `error` / `*_msg`） | — | 发射结构化日志记录 |
| `LogFields.empty()` / `.str(k, v)` / `.int(k, v)` / `.bool_val(k, v)` | `@pure` | 流式构建不超过 8 个内联字段的属性集 |
| `with_log_fields[R](fields: LogFields, body: fn() -> R) -> R` | — | 在回调及其子调用期间绑定上下文日志字段 |
| `Span.start(name: String, trace_id: String, span_id: String) -> Span` | — | 开启根 Span，`.child(...)` 开启子 Span，`.finish()` 结束并计时 |
| `parse_traceparent(wire: String) -> Result[TraceParent, TraceContextErr]` | — | 解析 W3C `traceparent` HTTP 头 |
| `format_traceparent(parent: TraceParent) -> Result[String, TraceContextErr]` | — | 序列化标准 `traceparent` 头字符串 |

### 2. 指标注册表与韧性原语

| 签名 | 注解 | 说明 |
| --- | --- | --- |
| `MetricsRegistry.create() -> MetricsRegistry` | — | 创建默认单指标族上限 1024 序列的注册表（可自定义用 `create_with_series_limit`） |
| `MetricsRegistry.counter(self, name: String, help: String, mut labels: Vec[MetricLabel]) -> Result[Counter, ObsErr]` | — | 注册或获取带标签的 `Counter`（同类有 `gauge`、`histogram`） |
| `MetricsRegistry.render_prometheus(self) -> String` | — | 导出全部已注册指标的 Prometheus 文本 |
| `MetricsRegistry.snapshot(self) -> OtlpMetrics` | — | 生成独立于注册表的累积型 OTLP 快照（调用方负责 `destroy(move self)`） |
| `SharedRetryBudget.create(limit: i64) -> SharedRetryBudget` | — | 创建跨 RPC 因果树共享的有限重试配额池 |
| `CausalContext.prepare_rpc_retry(self) -> Option[RpcCausalContext]` | `@must_use @no_alloc @no_suspend` | 尝试扣减一次重试额度并返回跨进程传播的因果头 |
| `ProgressProvider.new(max_stall_streak: i64) -> ProgressProvider` | `@no_alloc @no_suspend` | 创建任务推进观察器，每次轮询调用 `observe(completed_seq, pending_work, oldest_age_ns)` |

---

## 实战代码范例

### 范例 1：结构化日志绑定 Span 与 W3C TraceParent

```kova
@allow(experimental, reason: "std.obs logging and traceparent")
import std.obs.{Logger, LogLevel, LogFields, Span, parse_traceparent, ObsErr}

fn handle_request(trace_hdr: String) -> void {
    let logger = Logger.create(LogLevel.Info)
    let span = Span.start("http.serve", "4bf92f3577b34da6a3ce929d0e0e4736", "00f067aa0ba902b7")

    let scoped_logger = logger.with_span(span)
    let fields = LogFields.empty().str("route", "/v1/orders").int("status", 200)
    scoped_logger.info("request completed", fields)

    let _parsed = parse_traceparent(trace_hdr)
    let _elapsed_ns = span.finish()
}
```

### 范例 2：带标签基数上限保护的指标注册与导出

```kova
@allow(experimental, reason: "std.obs metrics registry")
import std.obs.{MetricsRegistry, MetricLabel, ObsErr}
import std.collections.{Vec}

fn record_rpc_metric() -> Result[String, ObsErr] {
    let reg = MetricsRegistry.create()
    defer reg.destroy()

    let mut labels = Vec[MetricLabel].new()
    defer labels.destroy()
    labels.push(MetricLabel.create("method", "GET"))

    let mut reqs = reg.counter("rpc_requests_total", "Total RPC requests", labels)?
    let _ = reqs.inc()?
    return Ok(reg.render_prometheus())
}
```

---

## 工程注意事项与常见陷阱

1. **严控指标标签基数防止内存泄漏**：切勿把用户 ID、完整 URL 或随机请求 ID 直接作为 `MetricLabel` 传入 `MetricsRegistry`。默认每个指标族上限为 `1024` 条时间序列，超出将返回 `ObsErr.SeriesLimitExceeded`；高基数场景应先经过 `BoundedCardinalityTable.fold_label` 折叠长尾值。
2. **记得释放 `OtlpMetrics` 快照与 `@unique` 重试预算**：`reg.snapshot()` 返回的 `OtlpMetrics` 独立于注册表存活，导出或重试完成后须调用 `snap.destroy()`；`SharedRetryBudget` 和派生的每个 `RetryBudgetHandle` / `CausalContext` 同样遵循线性所有权，必须成对 `destroy(move self)`。
3. **`prepare_rpc_retry()` 带有 `@must_use`**：发起下游重试前必须检查其返回值是否为 `Some(rpc_ctx)`；返回 `None` 代表全局重试预算耗尽，应立即停止重试以防重试风暴（retry storm）。
4. **切勿在热路径中滥用 `std.obs.logging.LogFields` 溢出槽**：顶层 `std.obs.LogFields` 内联 8 个字段零堆分配；若使用子包 `std.obs.logging.LogFields` 且超过 8 个字段会溢出到 `HashMap`，此时务必调用 `.destroy()`。
