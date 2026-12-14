---
title: "第 18 章：实战项目 II — 可验证并发任务引擎"
description: "综合运用 TaskMgr、TaskScope、Channel、select、Deadline、@pure/@no_alloc 纯核心与 @io 外壳隔离、每帧 ArenaMgr 回收、并发超时测试与 --timings 编译剖析，构建可验证并发任务引擎。"
sidebar:
  label: "18　实战项目 II：并发引擎"
  order: 18
---

## 18.1 契约导言

前面六章分别建立了泛型单态化、Trait 派发、静态效应传播、无染色并发、编译期求值与安全布局边界。本章把它们焊接成一个完整的生产级骨架——**可验证并发任务引擎（Verifiable Concurrent Task Engine）**，并由编译器静态守住四条架构契约：

1. **核心算子静态纯洁**：任务评分、优先级判定与分片校验全部封装在 `@pure @no_alloc @no_suspend` 内核中。
2. **每帧/每批 Arena 确定性清零**：临时批次缓冲在单帧词法块内创建 `ArenaMgr` 并在帧尾 `defer destroy()` 整块收回，绝不跨帧累积内存。
3. **无染色结构化并发 + 绝对预算**：`TaskMgr` + `TaskScope` + `Channel` + `select` + `Deadline` 保证所有 Worker 在截止时间前有序排干。
4. **超时可测、构建可剖析**：通过 `@test` 验证正常与超时取消路径，并用 `kova build --timings` 定位编译耗时瓶颈。

---

## 18.2 痛点现场与架构蓝图

普通并发任务引擎在长期运行后常出现三类隐蔽故障：一是在 Worker 循环里不断往外层内存池分配临时切片，运行数小时后内存缓慢爬升；二是把日志打印或堆分配悄悄写进调度核心，导致尾延迟毛刺；三是任务超时只覆盖单次重试，取消发生后后台 Worker 仍在空转。

为此，我们将引擎严格切分为“**纯静态内核**”与“**`ArenaMgr` + 并发外壳**”两层：

```text
  ┌─────────────────────────── @io 并发外壳 ───────────────────────────┐
  │ TaskMgr.isolated ──▶ TaskScope(Deadline)                            │
  │    ├── Worker 1..K: recv(job_ch) ─▶ evaluate_job [纯内核] ─▶ out_ch │
  │    └── Frame Loop : { let frame_arena = ArenaMgr.new(64KiB) ... }   │
  └────────────────────────────────────────────────────────────────────┘
                                  │ 调用（静态效应单向隔离）
                                  ▼
  ┌─────────────── @pure @no_alloc @no_suspend 核心内核 ───────────────┐
  │  evaluate_job(packet: JobPacket) -> JobVerdict                      │
  │  （零堆分配 · 无锁 · 不挂起 · 可被编译器折叠与严格审计）               │
  └────────────────────────────────────────────────────────────────────┘
```

---

## 18.3 完整可运行核心实现

下面代码是一个可直接通过 `kova check`、`kova test` 与 `kova run` 验证的完整引擎模块：

```kova
package engine.verifiable_runner

import std.collections.{Vec}
import std.fmt.{println}
import std.mem.{ArenaMgr}
import std.sync.{Channel, Mutex}
import std.task.{SpawnErr, TaskMgr, TaskScope, is_canceled}
import std.time.{Deadline, Duration}

@derive(Eq, Debug)
pub struct JobPacket {
    pub id: i64,
    pub weight: i64,
    pub payload_bytes: i64,
    pub work_ms: i64,
}

@derive(Eq, Debug)
pub enum JobTier {
    Fast,
    Heavy,
    Rejected,
}

@must_use("must record or propagate job verdict")
@derive(Eq, Debug)
pub struct JobVerdict {
    pub job_id: i64,
    pub tier: JobTier,
    pub score: i64,
}

@derive(Debug)
pub struct EngineReport {
    pub completed: usize,
    pub fast_count: i64,
    pub heavy_count: i64,
    pub total_score: i64,
}

// ============================================================================
// 1. 纯计算内核：@pure @no_alloc @no_suspend
//    编译器保证此处及所有被调子函数零堆分配、零 I/O、零挂起
// ============================================================================
@pure
@no_alloc
@no_suspend
fn classify_tier(weight: i64, payload_bytes: i64) -> JobTier {
    if weight <= 0 || payload_bytes <= 0 {
        return JobTier.Rejected
    }
    if weight * payload_bytes > 4096 {
        return JobTier.Heavy
    }
    return JobTier.Fast
}

@pure
@no_alloc
@no_suspend
pub fn evaluate_job(pkt: JobPacket) -> JobVerdict {
    let tier = classify_tier(pkt.weight, pkt.payload_bytes)
    let score = match tier {
        JobTier.Fast => pkt.weight * 10 + pkt.payload_bytes,
        JobTier.Heavy => pkt.weight * 25 + pkt.payload_bytes,
        JobTier.Rejected => 0,
    }
    return JobVerdict {
        job_id: pkt.id,
        tier: tier,
        score: score,
    }
}

// ============================================================================
// 2. 每帧 ArenaMgr 临时批次汇总：单帧创建、帧尾整块回收（绝不跨帧累积）
// ============================================================================
fn summarize_frame_into(
    batch: []JobVerdict,
    mut fast_acc: i64,
    mut heavy_acc: i64,
    mut score_acc: i64,
) -> (i64, i64, i64) {
    // 严格把 ArenaMgr 作用域下沉到单帧内部，避免 W1211 (loop_accumulated_arena)
    let frame_arena = ArenaMgr.new(64 * 1024)
    defer frame_arena.destroy()

    let mut frame_scores = Vec[i64].with_capacity_in(batch.len(), frame_arena)
    defer frame_scores.destroy()

    for v in batch {
        match v.tier {
            JobTier.Fast => fast_acc += 1,
            JobTier.Heavy => heavy_acc += 1,
            JobTier.Rejected => {},
        }
        frame_scores.push(v.score)
    }

    for s in frame_scores.as_slice() {
        score_acc += s
    }
    return (fast_acc, heavy_acc, score_acc)
}

// ============================================================================
// 3. 结构化并发调度外壳：TaskMgr + TaskScope + Channel + select + Deadline
// ============================================================================
pub fn run_engine(
    mgr: TaskMgr,
    jobs: []JobPacket,
    workers: usize,
    budget_ms: i64,
) -> Result[EngineReport, SpawnErr] {
    let in_ch = Channel[Option[JobPacket]].new(jobs.len() + workers + 1)
    defer in_ch.destroy()

    let out_ch = Channel[JobVerdict].new(jobs.len() + 1)
    defer out_ch.destroy()

    let active_workers = Mutex[usize].new(workers)
    defer active_workers.destroy()

    // 预填充待处理作业，并为每个 Worker 投递一个 None 哨兵作为优雅退出信号
    for job in jobs {
        in_ch.send(Some(job)) catch {
            return Err(SpawnErr.Other)
        }
    }
    let mut s: usize = 0
    while s < workers {
        in_ch.send(None) catch {
            return Err(SpawnErr.Other)
        }
        s += 1
    }

    // 边界一次性设定绝对单调截止时间，贯穿整个 TaskScope
    let deadline = Deadline.after(Duration.from_ms(budget_ms))
    let scope = TaskScope.new(mgr, deadline)
    defer scope.destroy()

    let mut w: usize = 0
    while w < workers {
        let rx = in_ch
        let tx = out_ch
        let guard_count = active_workers
        scope.spawn(move || {
            while !is_canceled() {
                let maybe_opt = rx.recv() catch {
                    break
                }
                let maybe_job = match maybe_opt {
                    Some(j) => j,
                    None => break,
                }
                // 模拟受控耗时以便测试超时边界（响应 canceled 立即唤醒退出）
                if maybe_job.work_ms > 0 {
                    select {
                        tick_ns(maybe_job.work_ms * 1_000_000) => {},
                        canceled => break,
                    }
                }
                if is_canceled() {
                    break
                }
                let verdict = evaluate_job(maybe_job)
                let _ = tx.send(verdict)
            }
            guard_count.with_lock(|mut n| -> void {
                if n > 0 {
                    n -= 1
                }
            })
        })?
        w += 1
    }

    // 帧循环收集结果：每次收满一小帧（最多 4 条）即用局部 ArenaMgr 归并并重置
    let mut frame_buf = Vec[JobVerdict].try_with_capacity(4) catch {
        return Err(SpawnErr.Other)
    }
    defer frame_buf.destroy()

    let mut completed: usize = 0
    let mut fast_total: i64 = 0
    let mut heavy_total: i64 = 0
    let mut score_total: i64 = 0

    while completed < jobs.len() {
        if deadline.expired() {
            scope.cancel()
            return Err(SpawnErr.TimedOut)
        }
        select {
            res = recv(out_ch) => {
                match res {
                    Ok(v) => {
                        frame_buf.push(v)
                        completed += 1
                        if frame_buf.len() >= 4 || completed == jobs.len() {
                            let (f, h, s) = summarize_frame_into(
                                frame_buf.as_slice(),
                                fast_total,
                                heavy_total,
                                score_total,
                            )
                            fast_total = f
                            heavy_total = h
                            score_total = s
                            frame_buf.clear()
                        }
                    },
                    Err(_) => break,
                }
            },
            tick_ns(5_000_000) => {
                // 每 5ms 巡检一次工作池状态并排干缓冲，避免无意义自旋
                let left = active_workers.with_lock(|n| -> usize { return n })
                match out_ch.try_recv() {
                    Some(v) => {
                        frame_buf.push(v)
                        completed += 1
                    },
                    None => {
                        if left == 0 {
                            break
                        }
                    },
                }
            },
            canceled => {
                scope.cancel()
                return Err(SpawnErr.Canceled)
            },
        }
    }

    if frame_buf.len() > 0 {
        let (f, h, s) = summarize_frame_into(
            frame_buf.as_slice(),
            fast_total,
            heavy_total,
            score_total,
        )
        fast_total = f
        heavy_total = h
        score_total = s
    }

    scope.join()?
    return Ok(EngineReport {
        completed: completed,
        fast_count: fast_total,
        heavy_count: heavy_total,
        total_score: score_total,
    })
}

@io
pub fn main() -> i64 {
    let mgr = TaskMgr.isolated(2, 32)
    defer mgr.destroy()

    let jobs: [5]JobPacket = [
        JobPacket { id: 1, weight: 4, payload_bytes: 128, work_ms: 0 },
        JobPacket { id: 2, weight: 16, payload_bytes: 512, work_ms: 0 },
        JobPacket { id: 3, weight: 2, payload_bytes: 64, work_ms: 0 },
        JobPacket { id: 4, weight: 8, payload_bytes: 1024, work_ms: 0 },
        JobPacket { id: 5, weight: 0, payload_bytes: 32, work_ms: 0 },
    ]

    let report = run_engine(mgr, jobs[0..5], 2, 1000) catch err {
        println(f"engine error: {err:?}")
        return 1
    }

    println(f"report={report:?}")
    return 0
}
```

---

## 18.4 故意触发编译器拒绝：`E0219` / `W1211` 与 `kova explain`

在组合这套引擎时，两个最容易破坏“可验证性”的错误写法都会被编译器或 `--preset=agent` 静态门禁直接拦住：

### 1. 纯内核越界分配（`E0219`）

如果有人图省事，在 `evaluate_job` 里构造一个临时 `Vec[i64].with_capacity(4)` 来算分，编译器立即沿效应图拒绝：

```text
error[E0219]: `@no_alloc` function `evaluate_job` may allocate on the heap
  --> src/engine.kova:48:18
   |
48 |     let mut tmp = Vec[i64].with_capacity(4)
   |                   ^^^^^^^^^^^^^^^^^^^^^^^^^ heap allocation violates `@no_alloc`
```

### 2. 把 `ArenaMgr` 提至帧循环外（`W1211`）

如果把 `let frame_arena = ArenaMgr.new(64 * 1024)` 放在 `while completed < jobs.len()` 外层，并在循环内部不断 `Vec.with_capacity_in(..., frame_arena)`，就会触发 **`W1211`（`loop_accumulated_arena`）**——在 `--preset=agent` 下直接阻断构建，提示你将 `ArenaMgr` 作用域下沉到单次帧迭代内。

使用以下命令立即排查并修复：

```sh
kova explain E0219
kova lint --preset=agent --format=agent src/engine.kova
```

---

## 18.5 心智模型与边界：资源生命周期与每帧 Arena 重置

梳理整套引擎的 `defer` 栈序是理解 Kova 确定性内存模型的关键：

```text
run_engine 栈帧退出时（LIFO 逆序销毁）:
  1. defer frame_buf.destroy()      ◀── 先释放结果切片缓冲
  2. defer scope.destroy()          ◀── 取消并排干全部仍在飞的 Worker
  3. defer active_workers.destroy() ◀── 所有 Worker 已退出，安全销毁 Mutex
  4. defer out_ch.destroy()         ◀── 销毁输出通道
  5. defer in_ch.destroy()          ◀── 销毁输入通道
main 栈帧退出时:
  6. defer mgr.destroy()            ◀── 最后销毁线程池管理器
```

同时，在帧循环内部：
- 每攒够一帧调用 `summarize_frame_into`，函数内部先 `defer frame_arena.destroy()`，再 `defer frame_scores.destroy()`。
- 函数返回时，`frame_scores` 先清理，随后 `frame_arena` 整块释放归零；下一帧重新以干净预算启动，峰值内存严格受限于 `64 KiB`（且不要传 `i64.MAX` 触发 `W1210`）。

---

## 18.6 工程权衡与 `--timings` 编译剖析

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **效应分层** | 核心算子保持 `@pure @no_alloc @no_suspend`，调度外壳负责 I/O 与锁 | 把 `Channel`、`Mutex` 或 `println` 混入核心判定逻辑破坏可验证性 |
| **帧缓冲清理** | 将 `ArenaMgr` 放在单帧函数/块作用域内按帧销毁重置 | 把单个 `ArenaMgr` 挂在主循环外让长驻服务越跑越占内存（`W1211`） |
| **并发测试池** | 用 `TaskMgr.isolated(workers, max)` 测试有界并发与背压 | 对 `TaskMgr.local` 从外部直接调阻塞 `scope` 造成单线程自锁 |
| **编译性能审计** | 每次重大重构后跑一次 `--timings` 确认增量缓存与热点 | 盲目引入深层嵌套泛型导致 LLVM 代码生成变慢却不察觉 |

### 使用 `--timings` 检查构建与缓存命中

开发与优化引擎时，用以下命令检查前端验证、模块摘要缓存和 LLVM 后端耗时：

```sh
# 1. 快速静态检查（跳过后端代码生成，Agent 紧凑诊断）
kova check src/engine.kova --format=agent

# 2. 查看各编译阶段耗时与缓存命中率
kova build src/engine.kova --timings

# 3. 导出 Chrome Trace 时间线（可用 Perfetto 或 chrome://tracing 打开）
kova build src/engine.kova --timings-chrome build_trace.json
```

由于我们将无副作用内核与并发外壳拆分清晰，只修改 `evaluate_job` 内部实现而不改动其 `pub fn` 签名和 `struct` 布局时，外部调用模块会直接命中模块摘要缓存，不会触发级联重编。

---

## 18.7 并发超时测试与微验证题

在同一个包或测试文件中加入 `@test` 用例，覆盖**正常完成**与**`Deadline` 超时取消**两条路径：

```kova
@test("engine completes all jobs and classifies pure core accurately")
fn test_engine_normal_run() -> void {
    let mgr = TaskMgr.isolated(2, 16)
    defer mgr.destroy()

    let jobs: [4]JobPacket = [
        JobPacket { id: 1, weight: 4, payload_bytes: 100, work_ms: 0 },
        JobPacket { id: 2, weight: 20, payload_bytes: 512, work_ms: 0 },
        JobPacket { id: 3, weight: 1, payload_bytes: 10, work_ms: 0 },
        JobPacket { id: 4, weight: 0, payload_bytes: 10, work_ms: 0 },
    ]

    let res = run_engine(mgr, jobs[0..4], 2, 1000)
    assert(res.is_ok(), "normal engine run should succeed")
    let report = res catch { return }
    assert_eq(report.completed, 4)
    assert_eq(report.fast_count, 2)
    assert_eq(report.heavy_count, 1)
}

@test("engine aborts cleanly under tight Deadline without leaking workers")
fn test_engine_timeout_abort() -> void {
    let mgr = TaskMgr.isolated(2, 16)
    defer mgr.destroy()

    let slow_jobs: [2]JobPacket = [
        JobPacket { id: 10, weight: 5, payload_bytes: 64, work_ms: 150 },
        JobPacket { id: 11, weight: 5, payload_bytes: 64, work_ms: 150 },
    ]

    let res = run_engine(mgr, slow_jobs[0..2], 2, 15)
    assert(res.is_err(), "tight 15ms deadline must reject 150ms jobs")
}
```

完整工程验收流水线：

```sh
kova fmt --check src/engine.kova
kova lint --preset=agent --format=agent src/engine.kova
kova test src/engine.kova --sanitize=thread
kova build src/engine.kova --release --timings
```

**微验证题**

1. 在 `test_engine_timeout_abort` 触发 `Err(SpawnErr.TimedOut)` 提前返回时，为什么仍在休眠或准备发送的 Worker 不会变成孤儿任务并访问已经销毁的 `in_ch` / `out_ch`？
2. 如果在 `run_engine` 的工作闭包内把 `guard_count.with_lock(...)` 换成手动获取 `MutexGuard` 后在持有期间调用 `tx.send(verdict)`，编译器会报出什么诊断码？

<details>
<summary>参考解答要点</summary>

1. `run_engine` 中的 `defer` 严格按 LIFO 逆序执行：`defer scope.destroy()` 排在 `out_ch.destroy()` 与 `in_ch.destroy()` 之前。函数返回 `Err(SpawnErr.TimedOut)` 时，`scope.destroy()` 会先广播取消并等待全部 Worker 退出排干，之后才销毁两条通道与 `active_workers`。
2. 编译器会在静态检查阶段报出 `E0975`（持锁区间禁止调用可挂起函数 `tx.send`），要求将锁操作收缩到释放后再通信。

</details>
