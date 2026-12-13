---
title: "std.time — 单调时钟、Deadline、公历时间与 IANA 时区库"
description: "Kova v0.5.0 std.time 标准库参考：Duration 与 PAL 下限钳位、Instant 单调时刻、Deadline 绝对截止时间、std.time.civil（Timestamp/CivilDateTime/RFC3339）与 std.time.tzdb。"
sidebar:
  order: 23
---

`std.time` 将**单调时钟**（用于耗时测量、退避与绝对截止时间）与**挂钟/公历时间**（用于时间戳解析、RFC 3339 格式化和时区转换）严格隔离。主包 `std.time` 提供 `Duration`、`Instant` 与 `Deadline`；子包 `std.time.civil` 提供纳秒级公历与固定偏移时间运算；子包 `std.time.tzdb` 提供完整 64 位 IANA TZif 时区数据库编译与本地时间消歧（处理夏令时跳空 `Gap` 与重叠 `Fold`）。

- **主包与子包**：
  - `std.time`：`Duration`、`Instant`、`Deadline`、`unix_now_secs`、`unix_now_ms`
  - `std.time.civil`：`CheckedDuration`、`Timestamp`、`UtcOffset`、`CivilDate`、`CivilTime`、`CivilDateTime`、`OffsetDateTime`、`Rfc3339Text`、`CivilTimeErr`
  - `std.time.tzdb`：`Tzdb`（`@experimental`）、`Zone`、`ZoneView`、`TzifInput`、`ZoneLink`、`OffsetInfo`、`Transition`、`LocalResolution`、`GapInfo`、`FoldInfo`、`TzdbErr`
- **常用导入**：
  ```kova
  import std.time.{Duration, Instant, Deadline, unix_now_secs, unix_now_ms}
  import std.time.civil.{CheckedDuration, Timestamp, UtcOffset, CivilDate, CivilTime, CivilDateTime, OffsetDateTime, CivilTimeErr}
  import std.time.tzdb.{Tzdb, TzifInput, ZoneLink, LocalResolution, TzdbErr, compile_tzdb}
  ```
- **API 速查**：`kova query std.time --json`、`kova query std.time.civil --json`、`kova query std.time.tzdb --json`

---

## 核心类型与错误枚举

### `std.time`：单调时钟与时长

| 类型 | 字段 / 表示 | 语义与特性 |
| --- | --- | --- |
| `Duration` | `pub nanos: i64` | 强类型时长；构造与算术全部 `@no_alloc @no_suspend`，内置 OS PAL 最小 1-tick 下限钳位助手（防止 `500ns -> 0ms` 引发 `epoll_wait(0)` 空转死锁） |
| `Instant` | 单调时钟纳秒刻度 | 提供经形式化验证的溢出检查加减法（`checked_add_ns`、`checked_sub_ns`）与饱和差值 |
| `Deadline` | `@repr(.transparent)` 绝对单调截止时间 | `ticks == 0` 保留表示「无截止限制（`Deadline.none()`）」；在 API 边界计算一次后应原样透传给重试逻辑 |

### `std.time.civil`：无堆分配公历与 RFC 3339

| 类型 | 变体 / 字段 | 说明 |
| --- | --- | --- |
| `CivilTimeErr` | `Overflow`、`InvalidSyntax`、`InvalidDate`、`InvalidTime`、`InvalidOffset`、`UnknownOffset`、`UtcOutOfRange` | 溢出、非法日期/时间或 RFC 3339 语法错误 |
| `CheckedDuration` | 私有 `nanos: i64` | 带显式溢出检查的算术时长（`from_ms`/`from_secs`/`add`/`sub`/`mul` 均返回 `Result`） |
| `Timestamp` | `epoch_s: i64`、`subsec_ns: i32` | Unix 纪元纳秒时间戳，支持 `@no_alloc` RFC 3339 解析与格式化 |
| `UtcOffset` | 私有 `seconds: i32` | 固定 UTC 偏移（无需时区数据库），`UtcOffset.utc()` 构造零偏移 |
| `CivilDate` / `CivilTime` / `CivilDateTime` | 年月日 / 时分秒纳秒 | 校验闰年与有效时间范围，无隐式时区含义 |
| `OffsetDateTime` | `civil` + `offset` + `unknown_offset` | 带固定偏移的公历日期时间，支持双向转换 `Timestamp` 与 RFC 3339 编解码 |
| `Rfc3339Text` | `pub bytes: [RFC3339_MAX_LEN]u8`（`35`）、`pub len: i64` | 栈上定长 RFC 3339 格式化输出，全程 `@no_alloc` |

### `std.time.tzdb`：IANA TZif 时区库

| 类型 | 注解 / 变体 | 说明 |
| --- | --- | --- |
| `TzdbErr` | `InvalidVersion`、`EmptyDatabase`、`MalformedTzif`、`UnsupportedTzifVersion`、`DuplicateZone`、`InvalidZoneName`、`DuplicateLink`、`InvalidLink`、`InvalidFooter`、`LimitExceeded`、`UnknownZone`、`InvalidCivilTime`、`TimeOverflow`、`OutOfMemory` | TZif 解析、编译与查询错误 |
| `Tzdb` | `@experimental` | 编译后的版本化时区数据库（含 SHA-256 摘要、时区表与别名链接表），必须调用 `destroy(move self)` 释放 |
| `Zone` / `ZoneView` | 单个时区的跳变表与 POSIX 远期规则 | `ZoneView` 是借用自 `Tzdb` 的只读视图，在 `Tzdb` 销毁前有效 |
| `LocalResolution` | `Unique(ResolvedLocal)`、`Gap(GapInfo)`、`Fold(FoldInfo)` | 本地时间到 Unix 秒的精确消歧结果 |

---

## 常用函数与方法速查

### `Duration`、`Instant` 与 `Deadline`（`std.time`）

| 方法 / 函数 | 签名 | 效应注解 | 说明 |
| --- | --- | --- | --- |
| `Duration.from_ns` / `from_micros` / `from_ms` / `from_secs` | `pub fn from_ms(millis: i64) -> Duration` 等 | `@no_alloc` `@no_suspend` | 从各时间单位构造（另有 `from_nanos`、`from_millis`、`zero`） |
| `Duration.add` / `sub` / `mul` | `pub fn add(self, other: Duration) -> Duration` 等 | `@no_alloc` `@no_suspend` | 时长算术 |
| `Duration.as_ns` / `as_micros` / `as_ms` / `as_secs` / `as_secs_f64` | `pub fn as_ms(self) -> i64` 等 | `@no_alloc` `@no_suspend` | 单位换算 |
| `Instant.now` | `pub fn now() -> Instant` | — | 读取当前单调时刻（别名 `new`） |
| `Instant.elapsed_ns` | `pub fn elapsed_ns(self) -> i64` | — | 距 `self` 已流逝的纳秒数 |
| `Instant.checked_add_ns` / `checked_sub_ns` | `pub fn checked_add_ns(self, nanos: u64) -> Option[Instant]` | — | 精确检测 `i64` 溢出/下溢的时刻平移 |
| `Instant.clamp_monotonic` | `pub fn clamp_monotonic(self, floor: Instant) -> (Instant, bool)` | `@no_alloc` `@no_suspend` | 钳位到不低于 `floor`，返回修正后时刻与是否发生了钳位 |
| `Instant.saturating_duration_since` / `remaining_until` | `pub fn remaining_until(self, deadline: Instant) -> Duration` | `@no_alloc` `@no_suspend` | 计算单调间隔或距截止时刻剩余时长（负值饱和为 0） |
| `Deadline.none` / `after` / `new` / `at_ns` | `pub fn after(duration: Duration) -> Deadline` 等 | `none`/`at_ns` `@no_alloc @no_suspend` | 构造绝对截止时间 |
| `Deadline.expired` / `as_ns` | `pub fn expired(self) -> bool` | `@no_suspend` | 判断是否已过期（`Deadline.none()` 永不过期） |
| `unix_now_secs` / `unix_now_ms` | `pub fn unix_now_secs() -> i64` 等 | — | 读取宿主挂钟 Unix 时间 |

### `std.time.civil` 与 `std.time.tzdb` 核心操作

| 符号 | 签名 | 说明 |
| --- | --- | --- |
| `Timestamp.parse_rfc3339` / `format_rfc3339` | `pub fn parse_rfc3339(text: String) -> Result[Timestamp, CivilTimeErr]`<br/>`pub fn format_rfc3339(self) -> Result[Rfc3339Text, CivilTimeErr]` | `@no_alloc` 解析与格式化 UTC RFC 3339 文本 |
| `OffsetDateTime.parse_rfc3339` / `format_rfc3339` | `pub fn parse_rfc3339(text: String) -> Result[OffsetDateTime, CivilTimeErr]` | 支持保留源文本偏移（包括 `-00:00` 未知偏移标记 `has_unknown_offset()`） |
| `OffsetDateTime.from_timestamp` / `to_timestamp` | `pub fn from_timestamp(timestamp: Timestamp, offset: UtcOffset) -> Result[OffsetDateTime, CivilTimeErr]` | 在 `Timestamp` 与固定偏移公历时间间转换 |
| `parse_zone` | `pub fn parse_zone(name: String, data: ByteString) -> Result[Zone, TzdbErr]` | 解析单个 IANA TZif 二进制块（使用后需 `zone.destroy()`） |
| `compile_tzdb` | `pub fn compile_tzdb(tzdb_version: String, mut inputs: Vec[TzifInput], mut links_input: Vec[ZoneLink]) -> Result[Tzdb, TzdbErr]` | 编译版本化时区库并生成一致性摘要 |
| `Tzdb.offset_at` | `pub fn offset_at(self, zone: String, unix_secs: i64) -> Result[OffsetInfo, TzdbErr]` | 查询指定 Unix 秒在目标时区的偏移、夏令时标记与缩写 |
| `Tzdb.resolve_local` | `pub fn resolve_local(self, zone: String, civil_dt: CivilDateTime) -> Result[LocalResolution, TzdbErr]` | 将本地公历时间消歧为 `Unique`、`Gap` 或 `Fold` |

---

## 实战代码范例

### 范例 1：在重试循环中穿透传递单一 `Deadline` 防止超时漂移

```kova
package example.time_retry

import std.time.{Deadline, Duration, Instant}

pub fn measure_and_budget() -> (Duration, Deadline) {
    let start = Instant.now()
    // 在请求边界一次性计算绝对截止时间；所有下游重试均复用同一 budget，绝不重置
    let budget = Deadline.after(Duration.from_ms(250))

    let mut attempts = 0
    while !budget.expired() && attempts < 3 {
        attempts += 1
    }

    let elapsed = Instant.now().saturating_duration_since(start)
    return (elapsed, budget)
}
```

### 范例 2：零分配解析 RFC 3339 并转为目标固定偏移展示

```kova
package example.time_civil

import std.time.civil.{CivilTimeErr, OffsetDateTime, Rfc3339Text, Timestamp, UtcOffset}

@no_alloc
pub fn format_beijing_rfc3339(input: String) -> Result[Rfc3339Text, CivilTimeErr] {
    let ts = Timestamp.parse_rfc3339(input)?
    let plus8 = UtcOffset.new(8 * 3600)?
    let dt = OffsetDateTime.from_timestamp(ts, plus8)?
    return dt.format_rfc3339()
}
```

---

## 工程注意事项与常见陷阱

1. **禁止用挂钟时间测量耗时或计算超时**：`unix_now_secs()` / `unix_now_ms()` 受 NTP 校时与系统时间跳变影响，可能回退或前跳；超时、速率限制和耗时统计必须使用 `Instant` 与单调 `Deadline`。
2. **禁止在重试内部每次重新构造 `Deadline.after(...)`**：在循环内重新调用 `Deadline.after` 会造成总超时随重试次数成倍漂移（timeout drift）；正确做法是在入口处计算一次 `Deadline`，将其传入子函数、通道 `reserve_until` 或 `TaskScope.new`。
3. **`Duration` 的亚毫秒下限钳位**：在基于 `epoll_pwait`（毫秒级）等传统 PAL 后端的平台，`Duration` 的 `to_pal_*_clamped` 保证非零正时长至少钳位为 1 tick（不会把 `500ns` 截断成 `0ms` 导致 `100% CPU` 忙轮询空转）。
4. **本地时间夏令时 `Gap` 与 `Fold` 处理**：使用 `std.time.tzdb` 将用户输入或计划任务的 `CivilDateTime` 转为 `unix_secs` 时，切勿假设每个本地时刻都唯一存在：`Gap` 表示春季拨快时钟时被跳过的无效本地时间，`Fold` 表示秋季拨慢时钟时先后出现两次（夏令时/标准时）的歧义时间，业务必须显式匹配 `LocalResolution` 处理这两种边界。
