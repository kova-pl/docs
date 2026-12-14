---
title: "第 11 章：实战项目 I — 零冗余分配的 CLI 配置与日志审计器"
description: "综合第 4 至第 10 章全部核心能力，从零构建多文件 CLI 日志审计器 logaudit：所有权与借用、Result/? 与 AnyError、errdefer 回滚、ArenaMgr 每文件 O(1) 复位及 kova test 端到端验证。"
---

第 4 至第 10 章分别建立了所有权、错误处理、确定性清理、内存管理与模块测试的单个零件。本章将它们组合为一个完整的多文件 CLI 工具 `logaudit`，从零实现一个具备零泄漏回滚、每文件 O(1) 内存复位与脱敏错误链的日志配置审计器。

在阅读和动手实现过程中，可以重点关注四条贯穿始终的工程约束：
1. 规则解析构造器通过 `errdefer` 保证任一语法错误行 100% 零泄漏回滚；
2. 逐行扫描使用 `std.text.split` 游标与定长 `[3]u64` 计数器，核心循环**零额外堆向量分配**；
3. 临时命中记录托管在**每文件作用域内**的 `ArenaMgr`，单文件结束时 O(1) 整块回收（杜绝 `W1211` 跨文件累积）；
4. 领域包只暴露 `pub` 契约与具体 `enum` 错误，CLI 入口边界统一收口为脱敏 `std.err.AnyError`。

## 项目目标与多文件架构

写一个命令行工具 `logaudit`：它读取一份审计规则配置文件（格式为 `SEVERITY:KEYWORD:MIN_HITS`，例如 `ERROR:panic:1`），随后按路径扫描多个日志文件，统计各严重级别命中次数与超阈值规则数，并在出现错误时输出带上下文链的诊断。

项目拆分为四个职责清晰的文件（遵循第 10 章多包增量摘要防火墙）：

```text
logaudit/
├── mod.kova                // 项目清单、版次与目录能力声明
├── src/
│   ├── config.kova         // package logaudit.config：规则解析、ConfigErr 与 @unique RuleSet
│   ├── scanner.kova        // package logaudit.scanner：零冗余分配扫描、ArenaMgr 与 [3]u64 统计
│   └── main.kova           // package logaudit：CLI 参数、OsFs 沙箱与 AnyError 诊断收口
└── tests/
    └── audit_test.kova     // package logaudit_test：只经由 pub API 的端到端集成测试
```

跨包数据与所有权流向如下：

```text
main.kova (CLI 入口)
  ├── OsFs.open(".") + read_to_string ──▶ config.RuleSet.parse(raw, 128)
  │                                           └── 失败时 errdefer 自动销毁 items，返回 ConfigErr
  ├── 循环遍历每个日志文件：
  │     └── scanner.scan_log_chunk(rules /* ref 借用 */, log_raw, 64 * 1024)
  │           ├── 局部 ArenaMgr.new(64 * 1024) + defer destroy()
  │           ├── Vec[u64].with_capacity_in(..., arena) 记录每条规则命中次数
  │           ├── std.text.split 游标零分配按行扫描
  │           └── 返回纯值 AuditReport { counts: [3]u64, ... }（绝不逃逸 Arena）
  └── 任意 Err 统一包装为 @unique AnyError（with_field / with_sensitive_field），打印后 defer destroy()
```

---

## 多文件完整实现

### 清单文件：`mod.kova`

```kova
Mod { name: "logaudit", edition: "0.5" }
kova_version = "0.5.0"

[capabilities]
fs = ["."]
```

### 领域配置与 `errdefer` 回滚：`src/config.kova`

`RuleSet` 将内部动态数组 `items` 保持包内私有，使任何外部包都无法绕过 `RuleSet.parse` 构造空规则集（由第 10 章 `E0212` 守卫）：

```kova
package logaudit.config

import std.collections.{CollectionErrorKind, Vec}
import std.text.{parse_u64, split, split_once, starts_with, trim}

pub enum Severity {
    Info,
    Warn,
    Error,
}

impl Severity {
    pub fn index(self) -> i64 {
        return match self {
            Severity.Info => 0,
            Severity.Warn => 1,
            Severity.Error => 2,
        }
    }

    pub fn parse(raw: String) -> Option[Severity] {
        return match trim(raw) {
            "INFO" => Some(Severity.Info),
            "WARN" => Some(Severity.Warn),
            "ERROR" => Some(Severity.Error),
            _ => None,
        }
    }
}

pub enum ConfigErr {
    EmptyRules,
    InvalidLine(i64),
    InvalidSeverity(String),
    InvalidThreshold(i64),
    Capacity(CollectionErrorKind),
}

pub struct AuditRule {
    pub keyword: String,
    pub severity: Severity,
    pub min_hits: u64,
}

@unique
pub struct RuleSet {
    items: Vec[AuditRule],
}

impl RuleSet {
    pub fn parse(raw: String, max_rules: i64) -> Result[RuleSet, ConfigErr] {
        let mut items = Vec[AuditRule].try_with_capacity(16) catch err {
            return Err(ConfigErr.Capacity(err))
        }
        // 关键不变量：后续任意一步触发 `?` 或 `return Err(...)`，立即销毁已解析的规则切片
        errdefer items.destroy()

        let mut iter = split(raw, "\n")
        let mut line_no: i64 = 0
        while true {
            let Some(part) = iter.next() else { break }
            iter = part.rest
            line_no += 1

            let line = trim(part.value)
            if line == "" || starts_with(line, "#") {
                continue
            }

            let Some((raw_sev, rest)) = split_once(line, ":") else {
                return Err(ConfigErr.InvalidLine(line_no))
            }
            let Some((raw_kw, raw_min)) = split_once(rest, ":") else {
                return Err(ConfigErr.InvalidLine(line_no))
            }

            let Some(sev) = Severity.parse(raw_sev) else {
                return Err(ConfigErr.InvalidSeverity(trim(raw_sev)))
            }
            let keyword = trim(raw_kw)
            if keyword == "" {
                return Err(ConfigErr.InvalidLine(line_no))
            }
            let Some(min_hits) = parse_u64(trim(raw_min)) else {
                return Err(ConfigErr.InvalidThreshold(line_no))
            }

            if items.len() >= max_rules {
                return Err(ConfigErr.Capacity(CollectionErrorKind.CapacityExceeded))
            }
            items.try_push(AuditRule {
                keyword: keyword,
                severity: sev,
                min_hits: min_hits,
            }) catch rejected {
                return Err(ConfigErr.Capacity(rejected.kind))
            }
        }

        if items.len() == 0 {
            return Err(ConfigErr.EmptyRules)
        }
        // 成功路径：跳过 errdefer，线性所有权完整移交给调用方
        return Ok(RuleSet { items: move items })
    }

    pub fn as_slice(self) -> []AuditRule {
        return self.items.as_slice()
    }

    pub fn len(self) -> i64 {
        return self.items.len()
    }

    pub fn destroy(move self) -> void {
        self.items.destroy()
    }
}
```

### 零冗余分配扫描器与 `ArenaMgr`：`src/scanner.kova`

为了统计“每条规则是否达到 `min_hits` 阈值”，我们需要一个长度等于 `rules.len()` 的临时计数器列表；同时为了避免全局堆分配毛刺，我们在函数内部用受限 `ArenaMgr` 托管它，并在函数退出时 O(1) 销毁，只返回栈上的纯值结构 `AuditReport`（含 `[3]u64` 定长计数器）：

```kova
package logaudit.scanner

import std.collections.{CollectionErrorKind, Vec}
import std.mem.{ArenaMgr}
import std.text.{contains, split, trim}

import logaudit.config.{RuleSet}

pub struct AuditReport {
    pub lines_scanned: i64,
    pub counts: [3]u64,
    pub total_hits: u64,
    pub breached_rules: u64,
}

pub enum ScanErr {
    BudgetTooSmall,
    RuleBufferFailed(CollectionErrorKind),
}

pub fn scan_log_chunk(
    rules: ref RuleSet,
    log_text: String,
    arena_budget: i64,
) -> Result[AuditReport, ScanErr] {
    if arena_budget <= 0 {
        return Err(ScanErr.BudgetTooSmall)
    }

    // 每文件独立作用域 ArenaMgr：先登记 arena.destroy()，再登记派生容器的 destroy()
    let arena = ArenaMgr.new(arena_budget)
    defer arena.destroy()

    let rule_slice = rules.as_slice()
    let mut per_rule_hits = Vec[u64].with_capacity_in(rule_slice.len(), arena)
    defer per_rule_hits.destroy()

    let mut r_init: i64 = 0
    while r_init < rule_slice.len() {
        per_rule_hits.try_push(0) catch rejected {
            return Err(ScanErr.RuleBufferFailed(rejected.kind))
        }
        r_init += 1
    }

    let mut counts: [3]u64 = [0, 0, 0]
    let mut lines_scanned: i64 = 0
    let mut total_hits: u64 = 0

    // 使用 std.text.split 游标按行推进，0 次 Vec[String] 堆分配
    let mut iter = split(log_text, "\n")
    while true {
        let Some(part) = iter.next() else { break }
        iter = part.rest

        let line = trim(part.value)
        if line == "" {
            continue
        }
        lines_scanned += 1

        let hit_mut = per_rule_hits.as_mut_slice()
        let mut r_idx: i64 = 0
        while r_idx < rule_slice.len() {
            let rule = rule_slice[r_idx]
            if contains(line, rule.keyword) {
                let sev_idx = rule.severity.index()
                counts[sev_idx] += 1
                hit_mut[r_idx] += 1
                total_hits += 1
            }
            r_idx += 1
        }
    }

    let mut breached_rules: u64 = 0
    let hit_view = per_rule_hits.as_slice()
    let mut i: i64 = 0
    while i < rule_slice.len() {
        if hit_view[i] >= rule_slice[i].min_hits {
            breached_rules += 1
        }
        i += 1
    }

    // 返回纯值结构体：per_rule_hits 与 arena 借 LIFO 顺序安全析构，无任何引用逃逸
    return Ok(AuditReport {
        lines_scanned: lines_scanned,
        counts: counts,
        total_hits: total_hits,
        breached_rules: breached_rules,
    })
}
```

### CLI 入口与 `AnyError` 边界收口：`src/main.kova`

```kova
package logaudit

import std.err.{AnyError, bail, ensure}
import std.fs.{OsFs}
import std.io.{eprintln}
import std.os.{args}

import logaudit.config.{ConfigErr, RuleSet}
import logaudit.scanner.{AuditReport, ScanErr, scan_log_chunk}

fn wrap_config_err(err: ConfigErr, cfg_path: String, audit_token: String) -> AnyError {
    let msg = match err {
        ConfigErr.EmptyRules => "规则文件不含任何有效审计规则",
        ConfigErr.InvalidLine(n) => f"第 {n} 行格式无效，期望 SEVERITY:KEYWORD:MIN_HITS",
        ConfigErr.InvalidSeverity(s) => f"未知严重级别: {s}",
        ConfigErr.InvalidThreshold(n) => f"第 {n} 行 min_hits 不是合法非负整数",
        ConfigErr.Capacity(_) => "规则数量超出当前容器上限",
    }
    return bail("E_CONFIG_PARSE", msg)
        .context_coded("E_AUDIT_INIT", "加载审计配置失败")
        .with_field("config_path", cfg_path)
        .with_sensitive_field("audit_token", audit_token)
}

fn run_audit() -> Result[i64, AnyError] {
    let argv = args()
    defer (move argv).destroy()

    ensure(argv.len() >= 3, "E_USAGE", "用法: logaudit <rules.conf> <log1> [log2...]")?
    let arg_view = argv.as_slice()
    let cfg_path = arg_view[1]

    let fs = OsFs.open(".") catch _ {
        return Err(bail("E_FS_SANDBOX", "无法初始化当前工作目录沙箱"))
    }
    defer fs.destroy()

    let cfg_raw = fs.read_to_string(cfg_path, 64 * 1024) catch _ {
        return Err(
            bail("E_FS_READ", "读取规则文件失败")
                .with_field("config_path", cfg_path)
        )
    }

    let rules = RuleSet.parse(cfg_raw, 128) catch err {
        return Err(wrap_config_err(err, cfg_path, "tok-internal-audit"))
    }
    defer rules.destroy()

    let mut grand_counts: [3]u64 = [0, 0, 0]
    let mut total_breached: u64 = 0

    // 对每个日志文件路径逐个扫描：scan_log_chunk 内部每次独立创建并销毁 ArenaMgr
    for log_path in arg_view[2..arg_view.len()] {
        let log_raw = fs.read_to_string(log_path, 4 * 1024 * 1024) catch _ {
            return Err(
                bail("E_LOG_READ", "读取目标日志文件失败")
                    .context_coded("E_AUDIT_SCAN", "日志扫描中止")
                    .with_field("log_path", log_path)
            )
        }

        let report: AuditReport = scan_log_chunk(rules, log_raw, 64 * 1024) catch scan_err {
            let reason = match scan_err {
                ScanErr.BudgetTooSmall => "ArenaMgr 预算必须大于 0",
                ScanErr.RuleBufferFailed(_) => "每文件 Arena 规则计数缓冲不足",
            }
            return Err(bail("E_SCAN_MEM", reason).with_field("log_path", log_path))
        }

        grand_counts[0] += report.counts[0]
        grand_counts[1] += report.counts[1]
        grand_counts[2] += report.counts[2]
        total_breached += report.breached_rules
        println(
            f"[OK] {log_path}: lines={report.lines_scanned} hits={report.total_hits} breached={report.breached_rules}"
        )
    }

    println(
        f"SUMMARY INFO={grand_counts[0]} WARN={grand_counts[1]} ERROR={grand_counts[2]} BREACHED_RULES={total_breached}"
    )
    if total_breached > 0 {
        return Ok(2)
    }
    return Ok(0)
}

fn main() {
    let code = run_audit() catch err {
        defer err.destroy()
        eprintln(err.format_chain())
        return
    }
    if code != 0 {
        eprintln(f"audit breached with status {code}")
    }
}
```

---

## 常见编译错误与诊断工作流

开发过程中极易遇到两个典型失误，下面演示如何借助 Kova 工具链在秒级定位并修复。

### 场景 A：误把 `per_rule_hits` 构造放在错误判断之前却漏了 `defer`

假如在 `src/scanner.kova` 里把 `let mut per_rule_hits = Vec[u64].with_capacity_in(...)` 放在了 `if arena_budget <= 0` 之前，且把 `defer` 写在 `if` 之后，运行：

```bash
kova check --format=agent
```

编译器立即给出紧凑单点阻断诊断：

```text
error[E0709]: unconsumed `@unique` resource `per_rule_hits` at scope exit (src/scanner.kova:28:16)
```

此时直接执行：

```bash
kova explain E0709
kova query Vec.with_capacity_in --json --schema=3
```

`kova explain E0709` 指出提前返回的 `Err` 分支未消费 `@unique` 绑定；`kova query` 确认 `Vec.with_capacity_in` 绑定了外层 `ArenaMgr` 生命周期且需配合 `destroy(move self)`。把前置校验移到分配之前，并将 `defer per_rule_hits.destroy()` 紧贴在分配语句下一行即可消除。

### 场景 B：把 `ArenaMgr` 提升到 `main.kova` 循环外层

如果图省事把 `let arena = ArenaMgr.new(64 * 1024)` 移到 `for log_path in ...` 外面，运行静态检查：

```bash
kova lint --preset=agent --format=agent
```

会立刻收到阻断告警 **`W1211`（`loop_accumulated_arena`）**——编译器识别出循环每次迭代都在消耗外层同一个 `ArenaMgr` 的预算，当日志文件达到几十个时就会中途预算耗尽。保持现在的**每文件内层 `ArenaMgr`** 结构，单文件扫描完即刻 `O(1)` 复位，预算需求恒定与文件总数无关。

---

## 集成测试与端到端验证：`tests/audit_test.kova`

集成测试包 `logaudit_test` 位于 `tests/` 目录，**仅依赖 `logaudit.config` 与 `logaudit.scanner` 的 `pub` 契约**，完整验证规则回滚与扫描统计：

```kova
package logaudit_test

import logaudit.config.{ConfigErr, RuleSet}
import logaudit.scanner.{scan_log_chunk}

@test("RuleSet parses multi-line config and rejects malformed line without leak")
fn test_rule_parse_and_rollback() -> void {
    let valid_cfg = "# audit rules\nERROR:panic:1\nWARN:timeout:2\nINFO:started:1\n"
    let rules = RuleSet.parse(valid_cfg, 16) catch {
        assert(false, "valid config must parse")
        return
    }
    defer rules.destroy()
    assert_eq(rules.len(), 3)

    let bad_cfg = "ERROR:panic:1\nBROKEN_LINE_NO_COLON\n"
    let bad = RuleSet.parse(bad_cfg, 16)
    let is_line_2_err = bad == Err(ConfigErr.InvalidLine(2))
    assert_eq(is_line_2_err, true)
}

@test("scan_log_chunk aggregates [3]u64 severities and threshold breaches")
fn test_scanner_counts_and_breaches() -> void {
    let cfg = "ERROR:panic:2\nWARN:retry:2\nINFO:ready:1\n"
    let rules = RuleSet.parse(cfg, 16) catch {
        assert(false, "config must parse")
        return
    }
    defer rules.destroy()

    let sample_log = "2026-12-14 INFO ready\n2026-12-14 WARN retry 1\n2026-12-14 ERROR panic A\n2026-12-14 ERROR panic B\n"
    let report = scan_log_chunk(rules, sample_log, 32 * 1024) catch {
        assert(false, "scan must succeed")
        return
    }

    assert_eq(report.lines_scanned, 4)
    assert_eq(report.counts[0], 1) // INFO
    assert_eq(report.counts[1], 1) // WARN
    assert_eq(report.counts[2], 2) // ERROR
    assert_eq(report.total_hits, 4)
    // ERROR:panic 命中 2 >= 2，INFO:ready 命中 1 >= 1，WARN:retry 命中 1 < 2 => 共 2 条触发阈值
    assert_eq(report.breached_rules, 2)
}
```

依次运行格式化、快速检查、Agent 门禁 Lint 与全量测试完成闭环验收：

```bash
kova fmt .
kova check --format=agent .
kova lint --preset=agent --format=agent .
kova test .
```

---

## 架构取舍与实践建议

| 维度 | Do（本项目采用） | Avoid（工程隐患） |
| --- | --- | --- |
| **文本按行切分** | 用 `std.text.split` 游标步进零向量分配扫描 | 对几 MB 日志直接调用 `lines(log_raw)` 分配包含上万个 `String` 槽位的大 `Vec` |
| **规则数未知的临时计数** | 在单文件局部 `ArenaMgr` 内用 `Vec.with_capacity_in` 承载 | 在循环外复用无界全局堆或把外层 `ArenaMgr` 暴露给跨文件积累（`W1211`） |
| **跨包错误边界** | `config`/`scanner` 返回精确 `ConfigErr`/`ScanErr`，`main` 统一升格为脱敏 `AnyError` | 让底层领域包直接依赖 `AnyError`，导致调用方与测试失去精确匹配能力 |
| **借用与所有权分工** | `scan_log_chunk(rules: ref RuleSet, ...)` 只读借用规则集 | 每次扫描都把 `RuleSet` 克隆一份或来回 `move` 进出函数 |
| **构造中途出错** | 解析规则时 `errdefer items.destroy()` 自动回滚半成品 | 靠手工在每个 `return Err(...)` 前复制粘贴 `items.destroy()` |
