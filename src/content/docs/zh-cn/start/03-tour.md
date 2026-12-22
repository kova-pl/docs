---
title: "语言导览：并发 URL 探针"
description: "通过一个真实的并发 HTTP URL 探针与延迟统计项目，直观体验 Kova 的结构化并发、Channel 通信、错误处理与资源确定性清理。"
sidebar:
  order: 3
  label: "03 · 导览：并发 URL 探针"
---

学习一门系统语言最快的方式是直接读并运行一个真实程序。本节将构建 **实战项目 #1：并发 URL 探针（URL Probe）**——它并发探测一组 HTTP 端点，记录每次请求的耗时与状态码，最后汇总成功数、失败数与平均延迟。

通过这个不到 90 行的程序，你将一次性看到 Kova 的包导入、结构体、联合错误 `Result`、确定性清理 `defer`、无染色并发 `TaskMgr`/`TaskScope` 以及有界通道 `Channel`。

## 完整代码：`src/main.kova`

创建一个新项目 `kova init url_probe`，将 `src/main.kova` 替换为以下内容：

```kova
package url_probe

import std.collections.{Vec}
import std.http.{HttpClient}
import std.sync.{Channel}
import std.task.{TaskMgr, TaskScope}
import std.time.{Deadline, Duration, Instant}

struct ProbeReport {
    url: String,
    status: i64,
    elapsed_ms: i64,
    ok: bool,
}

@io
fn probe_one(url: String) -> ProbeReport {
    let start = Instant.now()
    let resp = HttpClient.get_url(url) catch {
        let elapsed_ms = start.elapsed_ns() / 1_000_000
        return ProbeReport {
            url: url,
            status: 0,
            elapsed_ms: elapsed_ms,
            ok: false,
        }
    }
    let elapsed_ms = start.elapsed_ns() / 1_000_000
    return ProbeReport {
        url: url,
        status: resp.status,
        elapsed_ms: elapsed_ms,
        ok: resp.status >= 200 && resp.status < 400,
    }
}

@io
pub fn main() -> i64 {
    let mut targets = Vec[String].new()
    defer targets.drop()
    targets.push("http://127.0.0.1:8080/health")
    targets.push("http://127.0.0.1:8080/ready")
    targets.push("http://127.0.0.1:8080/metrics")

    let tasks = TaskMgr.new(4)
    defer tasks.destroy()

    let results = Channel[ProbeReport].new(8)
    defer results.destroy()

    let deadline = Deadline.after(Duration.from_secs(5))
    let scope = TaskScope.new(tasks, deadline)
    defer scope.destroy()

    for i in 0..targets.len() {
        let url = targets.index_get(i)
        let ch = results
        let _spawned = scope.spawn(move || {
            let report = probe_one(url)
            let _sent = ch.send(report)
        })
    }

    let _joined = scope.join()

    let mut total_ms: i64 = 0
    let mut ok_count: i64 = 0
    let count = targets.len()

    for _i in 0..count {
        match results.try_recv() {
            Some(r) => {
                total_ms += r.elapsed_ms
                if r.ok {
                    ok_count += 1
                    println("[OK]   " + r.url + " status=" + r.status.to_string() + " (" + r.elapsed_ms.to_string() + "ms)")
                } else {
                    println("[FAIL] " + r.url + " (" + r.elapsed_ms.to_string() + "ms)")
                }
            },
            None => {},
        }
    }

    let avg_ms = if count > 0 { total_ms / count } else { 0 }
    println("Summary: " + ok_count.to_string() + "/" + count.to_string() + " ok, avg=" + avg_ms.to_string() + "ms")
    return 0
}
```

## 逐段拆解核心概念

### 1. 显式导入与结构体

```kova
import std.collections.{Vec}
import std.http.{HttpClient}
```

Kova 使用花括号从标准库包中精确导入所需符号。`ProbeReport` 是一个纯值结构体（不持有堆句柄或系统资源），因此可以在任务与通道之间按值安全传递，无需手动编写析构函数。

### 2. 错误处理：`Result` 与 `catch`

`HttpClient.get_url(url)` 返回 `Result[HttpResponse, HttpErr]`。在 `probe_one` 中，我们没有让单个请求失败导致整个程序崩溃，而是用 `catch` 就地捕获错误分支：

```kova
let resp = HttpClient.get_url(url) catch {
    let elapsed_ms = start.elapsed_ns() / 1_000_000
    return ProbeReport { url: url, status: 0, elapsed_ms: elapsed_ms, ok: false }
}
```

当需要把错误继续向上层传播时，可以使用 `?` 操作符（详见[第 11 章 · 错误处理设计](../../memory/11-error-design/)）。

### 3. 确定性清理：`defer`

```kova
let mut targets = Vec[String].new()
defer targets.drop()

let tasks = TaskMgr.new(4)
defer tasks.destroy()
```

Kova 没有全局 GC，资源生命周期一目了然：在创建资源后紧接着写上 `defer .drop()` 或 `defer .destroy()`，无论函数从哪个分支返回，清理动作都会按**后进先出（LIFO）**顺序执行。编译器也会静态检查你是否遗漏了清理调用。

### 4. 无染色结构化并发：`TaskScope` 与 `Deadline`

```kova
let deadline = Deadline.after(Duration.from_secs(5))
let scope = TaskScope.new(tasks, deadline)
defer scope.destroy()
```

注意 `probe_one` 是一个普通的 `@io` 函数，既没有 `async` 关键字，也不需要两套 HTTP 客户端。`TaskScope` 为这批探测任务绑定了 5 秒的统一截止时间（`Deadline`），并通过 `scope.join()` 确保所有并发任务收敛后才进入汇总阶段。

### 5. `match` 模式匹配

在读取 `results.try_recv()` 返回的 `Option[ProbeReport]` 时，`match` 要求穷尽 `Some(r)` 与 `None` 两个分支，从语法层面杜绝空指针解引用。

:::note[下一步]
现在你已经对 Kova 的工程手感有了整体印象。接下来进入 **Part II · 语言核心与抽象**，从[第 4 章 · 值、类型与文本](../../language/04-values-types-text/)开始系统梳理语言基础。
:::
