---
title: "从 v0.4.7 升级到 v0.5.0 迁移指南"
description: "Kova v0.4.7 到 v0.5.0 单次破坏性切面（Option A Cutover）工程迁移手册：定长数组 [N]T、后缀 ?、容器动词统一、标签模板退役、18 项注解冻结、标准库四层路径迁移、Deadline/I/O 契约与自动化验证流水线。"
sidebar:
  label: "从 v0.4.7 迁移到 v0.5.0"
  order: 5
---

Kova v0.5.0 是从 v0.4.7 直接跨越的**单次破坏性收敛切面（Option A Cutover，跳过 v0.4.8）**。本次发布一次性收敛了核心语法、容器容量与析构契约、18 项公开注解边界以及标准库四层结构，以确保整个 `0.5.x` 生命周期内核心公开契约保持向后兼容。

请按以下 7 份变更清单逐项完成替换，最后运行第 8 节的自动化收口流水线。

---

## 1. 定长数组：`[T; N]` → `[N]T`

v0.5.0 统一采用前缀长度写法 `[N]T`，与切片 `[]T` 保持视觉一致（从左向右读作「N 个 T」）。

| v0.4.7（旧） | v0.5.0（新） |
| --- | --- |
| `let header: [u8; 16]` | `let header: [16]u8` |
| `struct Matrix { rows: [[f64; 4]; 4] }` | `struct Matrix { rows: [4][4]f64 }` |
| `const NAMES: [String; 3] = [...]` | `const NAMES: [3]String = [...]` |

---

## 2. 错误传播：前缀 `try` → 后缀 `?`

v0.5.0 正式退役前缀 `try expr`（继续使用会触发 `W0114` 迁移告警），统一切换为**后缀 `?`**，并与 `?.`、`??`、`orelse`、`catch` 组成统一表达式链：

```kova
// v0.4.7（旧）
let raw = try read_file(path)
let cfg = try parse_config(raw)

// v0.5.0（新）
let raw = read_file(path)?
let cfg = parse_config(raw)?

// 链式组合无需额外括号嵌套
let port = parse_config(read_file(path)?)?.port ?? 8080
let fallback = load_cache(key) catch { default_entry() }
```

更早期的错误联合写法 `T ! E` 已彻底移除（直接报 `E0121`），全部使用 `Result[T, E]`。

---

## 3. 容器构造、容量动词与析构器统一

v0.5.0 彻底消除 `.create()` / `.release()` / `.dispose()` 历史命名分裂，并统一所有标准容器的**容量语义**与**失败所有权归还契约**。

### 构造与析构统一

| 场景 | v0.4.7（旧） | v0.5.0（新） |
| --- | --- | --- |
| 零分配空构造 | `Vec.create()` / `HashMap.create()` / `Channel.create(n)` | `Vec[T].new()` / `HashMap[K, V].new()` / `Channel[T].new(n)` |
| 预分配构造 | 语义不统一的 `with_capacity` | `with_capacity(cap)`（失败快速中止）或 `try_with_capacity(cap)`（返回 `Result`） |
| 显式内存管理器 | 零散助手函数 | `*_in(mgr)`（管理器生命周期覆盖容器） |
| 唯一规范析构器 | `.release()` / `.dispose()` / 按值 `destroy(self)` | 统一为 **`destroy(move self)`** |

### 容量预留双动词：增量 `reserve` vs 总量 `reserve_total`

| 方法 | 成功后保证的最小可用逻辑元素容量 |
| --- | --- |
| `reserve(additional)` / `try_reserve(additional)` | 溢出检查后的 `len + additional` |
| `reserve_total(capacity)` / `try_reserve_total(capacity)` | `max(len, capacity)` |

> 示例：当 `len == 3, cap == 4` 时，`reserve(4)` 保证至少 `7` 个逻辑元素容量；`reserve_total(4)` 则无需扩容。两者均不改变长度、顺序与元素值，也不缩容。旧版把 `Vec.reserve` 当总量请求或调用 `reserve_additional` 的代码，分别迁移至 `reserve_total` 与 `try_reserve`。

### 失败绝不丢所有权：`Result[void, CapacityRejected[T]]`

有界或可失败插入不再返回裸 `bool` 或丢弃已移入元素，而是返回 **`Result[void, CapacityRejected[T]]`**：失败时保持容器逻辑状态不变，并将失败原因与完整未消费值 `T`（Map 含键值、优先队列含优先级）原样归还给调用方。

对 `@unique` 元素，推荐两阶段模式：先调用 `try_reserve*`，成功后再执行不分配的 `*_reserved` 插入。

### 10 种标准容器逐项迁移表

| 容器 | v0.5.0 迁移重点 |
| --- | --- |
| `Vec[T]` | 原总量语义 `reserve`/`try_reserve` 迁往 `reserve_total`/`try_reserve_total`；增量用 `reserve`/`try_reserve`；析构统一 `destroy(move self)` |
| `Bytes` | 可失败预分配迁移至 `try_with_capacity`；保留借用 `append` 与 OOM 错误；析构统一 `destroy(move self)` |
| `HashMap[K, V]` | 补齐容量双动词；预留插入失败返回含键值载荷的拒绝错误；析构统一 `destroy(move self)` |
| `IndexMap[K, V]` | 新增有序容量预留与键值对拒绝错误；析构统一 `destroy(move self)` |
| `Deque[T]` | 保留 `push_front_reserved` / `push_back_reserved` 拒绝归还 `T`；析构统一 `destroy(move self)` |
| `SlotMap[T]` | 预留优先计入可复用槽位；`insert_reserved` 成功返回 `SlotKey`、失败归还 `T`；析构统一 `destroy(move self)` |
| `PriorityQueue[T]` | 优先级/序号/值同步预留；`push_reserved` 失败归还 `PriorityItem`；析构统一 `destroy(move self)` |
| `ArrayVec[T, N]` | 固定容量 `N`；`try_push` 与 `insert` 失败改为归还载荷 `T`；析构统一 `destroy(move self)` |
| `SmallVec[T, N]` | 超 `N` 溢出至堆；`insert` 改为载荷拒绝错误；析构统一 `destroy(move self)` |
| `RingBuf[T]` | 原 `new(capacity)` 迁移为 `with_capacity(capacity)`；退役返回 `bool` 的 `try_push_front/back`，统一归还载荷或用 `push_overwrite` 返回被逐出元素；析构统一 `destroy(move self)` |

---

## 4. 标签模板字符串退役：`sql""` / `cmd""` / `log""`

v0.5.0 **仅保留 `f"..."` 一种标签模板字符串**。其余历史模板正式退役：

| 已退役写法 | v0.5.0 替代方案 |
| --- | --- |
| `sql"SELECT * FROM users WHERE id = {id}"` | 使用数据库驱动的显式参数化查询接口（显式绑定占位符与参数列表） |
| `cmd"git status --short"` | 使用 `std.process.Cmd.new("git")?.args([...]).output()?` 显式构造命令与参数数组 |
| `log"request failed id={id}"` | 使用 `std.obs` 结构化观测/日志接口或 `f"..."` 格式化文本 |

---

## 5. 注解语法收口与 18/18 冻结

1. **命名参数统一使用冒号 `:`**：将 `@allow(W1201, reason = "...")`、`@cfg(target_os = "linux")`、`@repr(align = 64)` 全部改为 `reason: "..."`、`target_os: "linux"`、`align: 64`。
2. **`@export` 使用位置字符串**：将 `@export(symbol = "foo")` 或 `@export(name = "foo")` 改为 `@export("foo")`。
3. **测试声明改用 `@test` 注解**：
   ```kova
   // v0.5.0（新）：替代旧版 test "case name" { ... }
   @test("case name")
   fn case_name() -> void { ... }
   ```
4. **移除已退役注解**：
   - 删除 `@value`（`E0700`）、`@context_value`（`E0702`）、`@may_suspend`（`E0725`）；
   - 将 `@any_bit_pattern`（`E0946`）替换为 `@repr(.c)` + `@derive(BitwiseCopy, AnyBitPattern, NoPadding)`；
   - 将 `@todo`（`E0801`）替换为 `std.todo("...")` 或 `@test("...", todo: "...")`。
5. **禁止应用代码使用内部注解**：`@experimental`、`@internal`、`@thread_local`、`@no_sanitize` 等仅限官方分发包，在应用源码中使用会报 `E0920` / `E0928`。

---

## 6. 标准库四层拆分与包路径迁移

v0.5.0 将原有 55 个历史包键重构为清晰四层：

### 1. Tier 1 冻结核心标准库（`std.*`，23 个包，整个 `0.5.x` 稳定）

`std.bytes`、`std.collections`、`std.encoding`、`std.err`、`std.fmt`、`std.fs`、`std.hash`、`std.io`、`std.iter`、`std.json`、`std.math`、`std.mem`、`std.net`、`std.os`、`std.path`、`std.process`、`std.rand`、`std.regex`、`std.sync`、`std.task`、`std.text`、`std.time`、`std.url`。

### 2. 实验性标准库（`STD_EXPERIMENTAL`，12 个包，导入触发 `W0113`）

`std.alloc`、`std.cli`、`std.compress`、`std.crypto`、`std.http`、`std.meta`、`std.obs`、`std.signal`、`std.testing`、`std.tls`、`std.unicode`、`std.uuid`。

> 导入上述包时编译器会发出 `W0113`（`experimental`）提示。确认接受实验性接口后，可在包头或对应作用域添加 `@allow(experimental, reason: "...")`。

### 3. 迁出至同仓离线扩展层 `x.*`（13 个包）

全部 13 个包仍随主仓离线分发，仅需更新 `import` 前缀：

| v0.4.7 原导入 | v0.5.0 新导入 |
| --- | --- |
| `std.archive` | `x.archive` |
| `std.cache` | `x.cache` |
| `std.config` / `x.config` | `x.config`（合并入 `x.config`） |
| `std.csv` | `x.csv` |
| `std.decimal` | `x.decimal` |
| `std.diag` | `x.diag` |
| `std.dotenv` | `x.dotenv` |
| `std.resilience` | `x.resilience` |
| `std.schema` | `x.schema` |
| `std.semver` | `x.semver` |
| `std.toml` / `x.toml` | `x.toml` |
| `std.validate` | `x.validate` |
| `std.yaml` / `x.yaml` | `x.yaml` |

### 4. 内部包封锁与删除/合并项

- **禁止外部导入内部包（`E0925`）**：`std.sys`、`std.contracts`、`std.internal`、`std.recipes` 对应用代码完全封闭。
- **删除与合并**：
  - `std.wasm` 与 `std.web` 已移除；
  - `std.config` 已并入 `x.config`；
  - `std.extract` 中的 `BitpackReader` 移入实验性子模块 `std.bytes.bitpack`。

---

## 7. I/O 边界与 `Deadline` 契约更新

1. **统一借用式 `Reader` / `Writer`**：
   - `Reader::read(mut self, dst: []mut u8)` 返回可失败的已读字节数（仅初始化返回前缀；非空请求返回 `0` 表示 `EOF`）。
   - `Writer::write(mut self, src: []u8)` 返回可失败的已写字节数；两者只借用调用方切片，绝不扩容或持有调用方缓冲。
   - 完整读写统一改用 `io.read_exact(reader, dst)` 与 `io.write_all(writer, src)`，在多次短读写重试中保持同一个**绝对单调 `Deadline`**，遇过早 EOF 或零进展时报错并保留原始错误类型。
2. **OOM 与 I/O 错误严格分离**：
   - 移除旧版 `*_owned_bytes` 接口；`TcpStream` 与 `TlsStream` 的 `recv_bytes` 在内存不足时于读取数据前直接返回 `OutOfMemory`，与 `IoFailed`、`EOF`、`Timeout`、`Canceled` 严格分离。

---

## 8. 自动化迁移与收口验证流水线

完成代码替换后，按顺序执行以下五步收口验证：

```bash
# 1. 统一代码格式、import 排序与效应注解顺序
kova fmt .

# 2. 用 Agent 紧凑模式快速暴露全部语法、类型、效应与包边界错误（如 E0121/E0920/E0925/E0946）
kova check --format=agent .

# 3. 扫清遗留迁移告警（W0113/W0114）与规范门禁
kova lint --preset=agent --format=agent .

# 4. 对不确定的 v0.5.0 符号核对最新签名与替换项
kova query <symbol> --json --schema=3

# 5. 全量运行测试并验证 CI 防退化棘轮
kova test .
kova check --ci-governance --base-ref origin/main .
```
