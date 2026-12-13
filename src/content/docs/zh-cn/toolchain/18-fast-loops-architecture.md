---
title: "第 18 章：极速闭环架构：编译快、内存省、写盘少"
description: "深入 Kova 编译器的工程架构：函数级 .bmeta 摘要防火墙、CGU 早截断与确定性生命周期、零 .ll 落盘内存直传 LLVM 23、全局 CAS 缓存与 2 GiB 滑动配额、编译内存预算门禁，以及与 Rust / Go 的客观对比。"
sidebar:
  label: "18　增量构建与资源开销"
  order: 18
---

在 AI Agent 高频迭代、多 Worktree 并行构建的时代，编译器不再只是「发版前跑一次的离线黑盒」，而是决定研发吞吐上限的核心内环。

许多团队在大型系统项目上都经历过相似的痛点：改一行私有函数体触发整棵依赖树重编；十几个并发任务同时构建直接把开发机内存吃爆（OOM Killer 登场）；几个 Git Worktree 各自维护几十 GB 的 `target/` 目录，把 SSD 空间和写入寿命迅速耗干。

Kova 从自举编译器第一天起，就把**「编译快、内存省、写盘少」**当作一等架构约束来设计，而非事后打补丁。本章拆解支撑这一极速闭环的五根工程支柱，并给出与 Rust、Go 编译器的客观架构对照。

---

## 18.1 函数级 `.bmeta` 摘要防火墙与直通式 `check`

增量编译快不快，首先取决于**失效半径（Blast Radius）**有多小。

### 传统单模块接口 vs. 函数级 `.bmeta` 摘要

在许多语言中，只要某个上游模块文件的时间戳变了，所有依赖它的下游模块都必须重新解析和类型检查。Kova 的二进制元数据文件 `.bmeta` 充当了**细粒度摘要防火墙（Summary Firewall）**：

- **签名与布局指纹分离**：`.bmeta` 独立记录每个公开声明的接口签名、`semantic_facts`（静态效应掩码、纯度、无分配、不可挂起、锁守卫事实）、`embedded_layout_fingerprint`（内嵌结构体布局摘要），以及细粒度的**函数体词法指纹**（`bmeta_body_digest_record` / `bmeta_shared_body_digest`）。
- **私有函数体修改零级联**：当你修改了一个模块里的私有函数实现，只要公开签名、效应摘要与布局指纹不变，依赖该模块的所有下游包都会命中防火墙，实现**零重编（`TRAJ_PRIVATE_BODY_EDIT` 仅重编当前单元）**。
- **反查与负查找感知**：缓存键同时追踪负查找变化（例如新增同名覆盖文件），确保增量命中在语义上与全量冷编完全等价，永不出现「删缓存才修好」的幽灵状态。

### 零中间文本落盘的直通式 `kova check`

当你只需要类型与效应检查而不需要生成机器码时（例如编辑器保存、LSP 实时反馈或 Agent 修改后的快速验证），`kova check` 走的是**无全模块文本物化路径**：

- 语义分析与降低（lowering）合并执行，直接向后置验证器（可达性剪枝、闭包转换契约、清理插入契约、跨挂起借用检查 `E0912`）推送内存指令行，**完全跳过整模块 KIR / LLVM IR 文本缓冲的分配与落盘**。
- 完整的检查结果与 JSON 诊断信封直接存入前端检查缓存（`check cache`），相同输入的重复 `kova check` 直接记为 `check_cache_hits`，零解析、零 `comptime`、零语义遍历，毫秒级返回。

---

## 18.2 零 `.ll` 落盘内存直传 LLVM 23 与 CGU 早截断

在后端代码生成阶段，传统基于 LLVM 的自研编译器常见两种浪费：一是先在磁盘上写出几百 MB 的 `.ll` 文本文件再起子进程调用 `clang`/`opt`/`llc` 读回来解析；二是把所有代码塞进一个巨型 LLVM `Module`，哪怕改了一行也要重跑全量优化。

Kova v0.5.0 采用 **LLVM 23 内存直传桥接（In-Memory LLVM Bridge）** 配合 **CGU（Codegen Unit）早截断**：

```text
  .kova 源码
      │
      ▼
  Stage-1 前端（词法 / 语法 / ComptimeVM / Sema / 效应检查）
      │  ──► 生成 .bmeta 摘要防火墙 + 内存 KIR
      ▼
  CGU 分区器（按哈希切分独立编译单元）
      │
      ├─► [命中全局 CAS] ──► 直接复用 .o（早截断：跳过 LLVM 加载与优化）
      │
      └─► [未命中] ──► 内存字节缓冲直传 keel_llvm_bridge_cgu_load_ir(...)
                          │   （零 .ll 临时文件写盘！）
                          ▼
                      LLVM 23 优化 + 生成目标文件 .o
                          │
                          ▼
                      defer 立即销毁 Context / Module / DIBuilder（0 字节残留）
                          │
                          ▼
                      写入全局 CAS ──► 链接可执行文件 / --shared / Wasm
```

### 1. 零 `.ll` 落盘

在 `compiler/llvm_lower_cgu.kova` 中，Kova 通过 C ABI 桥接直接把内存中的 IR 缓冲区传给内嵌的 LLVM 23 后端（`keel_llvm_bridge_cgu_load_ir` → `keel_llvm_bridge_cgu_optimize_sanitized` → `keel_llvm_bridge_cgu_emit_object`）。除非用户显式传入 `--emit-llvm` 调试，整个编译过程**不向磁盘写入任何 `.ll` 文本文件**，大幅削减磁盘 I/O 与解析 CPU 消耗。

### 2. CGU 确定性生命周期与早截断

每一个 CGU 在进入 LLVM 后端前，都会先用确定性指纹（源码语义 + 目标三元组 + 优化级别 + 消毒器选项）查询 CGU 缓存：

- **早截断（Early Cutoff）**：命中时直接复用对象文件，根本不初始化 LLVM `LLVMContext`、`Module` 或 `DIBuilder`。
- **四路退场零泄漏**：未命中时，通过 `r1_with_llvm_cgu` 配合 `defer` 保证无论是成功（`SUCCESS`）、缓存命中（`CACHE_HIT`）、取消（`CANCELLED`）还是报错失败（`FAILED`），LLVM 的 `Context`、`Module` 和 `DIBuilder` 都会在退出瞬间释放至 **0 字节残留**。
- **有界 `TargetMachine` 复用**：基于 `triple + cpu + features + opt_level + reloc_pic + debug_emission_kind` 计算配置指纹，在预算上限内复用昂贵的 `TargetMachine` 实例，超限时按配额驱逐。

---

## 18.3 编译内存预算门禁与反压调度

多核机器上最容易把开发者逼疯的，是编译器和链接器各自盲目开满线程导致峰值内存（Peak RSS）飙升。

Kova 编译器把**同时刻进程树内存预算**（Simultaneous Process-Tree RSS/PSS）纳入了运行时调度与 CI 性能基线：

1. **统一共享内存/CPU 许可（`SharedGrantBudgetView`）**：LLVM CGU 工作线程和最终的链接器任务**从同一个共享配额池申请预算**，而不是各自为战。如果同时存在高内存的 LTO/链接任务与多个 CGU 编译任务，准入控制器（`r1_check_cgu_admission_and_backpressure`）会主动让出槽位，避免内存尖峰叠加。
2. **待处理 IR 队列反压（`queued_ir_bytes`）**：在把 LLVM `Module` 物化到内存之前，调度器先检查当前排队等待优化的 IR 总字节数是否超过上限；超限时立即施加反压（`CGU_BACKPRESSURE_QUEUED_IR`），防止前端产出速度远快于后端消费速度时把堆内存撑爆。
3. **可复用有界发射缓冲（`EmitByteBuf`）**：HIR / KIR / `.bmeta` 序列化使用有界可复用字节缓冲，避免反复拼接巨型字符串造成内存碎片。
4. **轨迹化性能遥测**：借助 `kova build --timings --json` 或导出 Chrome Trace（`--timings-chrome trace.json`），你可以按编译轨迹（`cold_clean`、`hot_noop`、`private_body_edit`、`public_contract_edit`、`layout_edit`、`parallel_worktree`）与原因码（`HIT_VERIFIED`、`INPUT_CHANGED`、`BUDGET_WAIT` 等）精准定位每一毫秒和每一兆内存的去向。

---

## 18.4 全局 CAS 缓存、跨 Worktree 共享与极速热修

### 内容寻址全局缓存（Global CAS）

Kova 默认把前端检查结果、`.bmeta` 摘要、CGU 对象文件和动作记录统一存放在全局内容寻址缓存 `~/.cache/kova` 中（优先级：`KOVA_CACHE_DIR` > `KEEL_CACHE_DIR` > `KEEL_GLOBAL_CACHE_DIR` > 默认 `~/.cache/kova`，也可通过 `--global-cache-dir <dir>` 覆盖）。

这意味着什么？

- **多 Git Worktree 零重复编译**：即使你同时签出 5 个分支并行运行多个 AI Agent，只要某个依赖或未修改的 CGU 在任一 Worktree 中编过一次，其余 4 个 Worktree 都会瞬间命中同一份物理对象文件，且物理磁盘占用按 `(device, inode)` 去重统计。
- **2 GiB 滑动配额与动作根原子回收**：全局缓存默认维护 2 GiB 滑动配额，并细分六类账本（`shared_persistent`、`index_journal`、`scratch`、`prefetch_unpack`、`runtime_old_code`、`toolchain_pin`）。GC 以**动作根（action root）**为回收单位，并尊重 `locks/` 下的活跃 Worktree 租约，绝不会在并发构建中途误删正在使用的对象文件。

常用缓存管理命令：

```sh
# 查看全局 CAS 统计与配额分布（支持 JSON）
kova cache info --format=json

# 执行垃圾回收并输出保留清单
kova cache gc --json

# 跟踪单次构建的每一步缓存命中 / 未命中原因
KOVA_CACHE_TRACE=1 kova build src/main.kova --timings
```

### 面向开发内环的进阶加速

- **精简磁盘模式（`--compiler-dev=lean-disk` / `fast` / `canary`）**：`lean-disk` 将 `comptime` 后的 KIR 存入不可变帧式缓存文件并在支持的宿主机上零拷贝映射读取；`canary` 还会对 5% 的分层 Wasm 缓存命中做独立重编字节比对，自动修复污染项。
- **只读原生镜像（`KOVA_CAS_MIRROR`）**：CI 或局域网可挂载只读制品镜像，本地构建在比较 `KOVA_CAS_MIRROR_RTT_MS` 与本地链接耗时后智能决定是直接拉取 BLAKE3 校验过的二进制包还是本地链接。
- **macOS ARM64 原生可执行文件热修（`--hotpatch`）**：在 `kova build src/main.kova -o ./app --hotpatch` 下，针对同尺寸指令的小改动能复用基线链接布局、增量更新 Mach-O 代码签名脏页（4 KiB / 16 KiB）并原子替换；搭配 `--hotpatch-sock=./dev.sock` 还可通过两阶段 `KLHP` 协议把新镜像热推送给正在运行的本地守护进程。

---

## 18.5 与 Rust、Go 编译架构的客观对比

每种系统语言的编译速度与资源占用，本质上都是其语言语义与工程取舍的直接映射。下表从架构维度给出 Kova、Rust 与 Go 的客观对照：

| 架构维度 | Kova v0.5.0 | Rust (`rustc` + Cargo) | Go (`gc`) |
| --- | --- | --- | --- |
| **后端与代码质量** | LLVM 23 内存直传桥接（同时保留 `--backend=direct` 快速路径） | LLVM（Release 极致优化，支持 ThinLTO/FatLTO） | 自研 SSA 后端（编译极快，峰值优化略逊于 LLVM） |
| **元编程对编译的影响** | 拒绝过程宏；受控 `ComptimeVM` + 确定性 `@derive`，零外挂动态库编译 | 过程宏（`proc-macro`）需先编成宿主动态库再加载，显著拖慢冷编与增量图 | `go generate` 离线生成，编译期无宏展开开销 |
| **增量失效防火墙** | 函数级 `.bmeta` 摘要 + 效应/布局指纹分离，私有体改动零级联 | Crate 级边界 + 细粒度 Query 系统，但跨 Crate 泛型/单态化易放大重编 | 包级导出数据（export data），非内联函数体改动不触发下游重编 |
| **多 Worktree 磁盘占用** | 全局共享 CAS（2 GiB 滑动配额 + inode 去重），跨 Worktree 共享 | 默认每个 Worktree 独立 `target/`（常见 5–30 GB/个），需外配 `sccache` | 全局共享构建缓存（`GOCACHE`），跨工作区复用良好 |
| **编译内存控制** | 进程树级共享配额（CGU 与链接器共用预算）+ IR 队列反压 + 4 路退出立即释放 | 高并行 CGU + 宏展开 + 借用检查在大型 Crate 容易产生高 RSS 峰值 | 自研后端内存占用普遍克制，单包编译轻量 |
| **运行时与内存模型代价** | 无 GC、无染色并发、确定性 `ArenaMgr` / `destroy(move self)` | 无 GC、零成本抽象，但 `async` 染色 + 生命周期求解增加前端复杂度 | 依赖并发三色 GC，换取极低前端静态检查成本 |

概括而言：**Kova 的架构目标是把 Go 级别的增量快感和全局共享缓存体验，带入 LLVM 23 级别的无 GC 系统编程世界中**——而实现这一点的关键，正是从语言设计源头就砍掉了过程宏黑盒、复杂全局生命周期求解和无界中间文件写盘。

---

## 本章小结

- 函数级 `.bmeta` 摘要防火墙与直通式 `kova check` 缓存，让日常修改与类型检查停留在毫秒级。
- 零 `.ll` 落盘内存直传 LLVM 23、CGU 早截断与四路退场零泄漏释放，同时解决了「慢」和「爆内存」两个顽疾。
- 统一 2 GiB 滑动配额的全局 CAS 让多 Worktree 与多 Agent 并行开发不再把磁盘塞满。
- 下一章，我们将聚焦 Kova 最具辨识度的工具链设计：**Agent 原生工程工作流**。
