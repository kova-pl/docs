---
title: "第 20 章：测试、Lint、消毒器与 WebAssembly"
description: "掌握 Kova 的原生 @test 与 todo: 预期失败契约、std.testing 确定性测试域、kova fmt/lint/doc/lsp 开发工具、Address/Thread/Memory 消毒器，以及 wasm32/wasip2/wasm64 与 --wasm-split-plan 分层构建。"
sidebar:
  label: "20　测试、Lint 与 Wasm"
  order: 20
---

一门成熟的工程语言，其标准工具链必须在开箱即用的前提下覆盖「编写 → 格式化 → 静态审计 → 单元/仿真测试 → 内存与并发消毒 → 文档与多端交付」的完整生命周期。Kova 将这些能力全部收拢进单一 `kova` 二进制中，不要求项目拼凑十几个版本互相冲突的第三方插件。

---

## 20.1 测试：`@test`、`todo:` 与确定性仿真测试

### `@test` 函数与 `todo:` 预期失败契约

在 Kova v0.5.0 中，单元测试就是标注了 `@test` 的普通函数（旧版独立 `test "..." { ... }` 块语法已退役）：

```kova
package example.math_test

@test("saturating addition clamps at i64 max")
fn test_saturating_add() -> void {
    let max: i64 = 9_223_372_036_854_775_807
    assert_eq(max.saturating_add(1), max)
}

@test("pending RFC-042 corner case", todo: "KOV-1812 implement subnormal rounding")
fn test_pending_rounding() -> void {
    assert_eq(1 + 1, 3)
}
```

Kova 对待未完成测试与未完成生产代码的态度泾渭分明：

1. **测试中的 `todo: "原因"`**：
   - `todo:` 只能用在 `@test` 上（用在其他注解上或为空字符串会报 `E0803`；独立 `@todo` 注解不存在，误写报 `E0801`）。
   - `kova test` 会在**隔离子进程**中运行带 `todo:` 的测试：如果该测试按预期失败，报告为 `TODO/XFAIL` 且不阻断绿灯；一旦你修复了功能使该测试**通过**，测试运行器反而会以 `E0810` 报错，强制你移除过期的 `todo:` 标记，确保测试套永远真实反映当前状态！
2. **生产代码中的 `std.todo(...) -> !`**：
   - 开发期占位使用发散函数 `std.todo("reason")`，它在 Debug/检查阶段允许通过类型检查；但在 `--release` 发布构建中会被编译器以 `E1906` 硬拦截，杜绝未实现分支流入生产环境。

### 行为规范与纯 Kova `spec_*` Oracle

Kova 的语言负向不变量拒绝外部 YAML 测试规格 DSL：复杂算法的行为规范直接写成纯 Kova 的 `spec_*` 谓词函数，在 `@test` 中结合边界值与随机种子进行验证。

### `std.testing`：`TestDomain` 与 `ManualClock`

为了在单机上 100% 复现并发与超时 bug，`std.testing`（目前为 `@experimental` 包）提供了确定性测试基础设施：

- **`TestDomain.new(seed)`**：绑定固定随机种子，提供 `next_u64()`、借用的手动时钟 `domain.clock()`、以及静默后的资源审计 `domain.audit()` / `domain.audit_json()`。
- **`ManualClock.new(start_ns)`**：无需真实 `sleep`，调用 `clock.advance(delta_ns)` 瞬间推进虚拟单调时间并触发到期定时器，把原本需要跑 30 秒的超时重连测试压缩到 1 毫秒。

常用 `kova test` 命令行选项：

```sh
# 运行项目全部测试（支持 --batch 批处理与 --workspace / -p <pkg>）
kova test .

# 固定随机种子并启用确定性仿真与失败用例最小化缩减
kova test . --seed=42 --sim --shrink

# 运行文档注释中的可编译代码示例测试
kova test . --doc

# 跟踪指定分类的内存分配行为
kova test . --track-alloc=request_buf
```

---

## 20.2 `kova fmt`、`kova lint`、`kova doc` 与 `kova lsp`

### 1. 零配置规范格式化：`kova fmt`

```sh
kova fmt src/              # 原地格式化
kova fmt --check .         # CI 检查模式（有差异返回非零）
kova fmt --diff src/       # 输出统一 diff
kova fmt --stdin           # 从标准输入读取并输出到标准输出
```

`kova fmt` 会自动执行全仓统一的风格规范，包括：
- 将 `import` 分组排序（`std` / `std.*` 置顶，空一行后接外部与本地包，自动去重并保留前导注释）；
- 强制按 `@pure` → `@no_alloc` → `@no_suspend` → `@io` 规范顺序排列函数效应注解。

### 2. 分级静态审计与基线管理：`kova lint`

Kova 的 Lint 引擎支持 4 档内置预设（`--preset=minimal|default|strict|agent`），也可在 `mod.kova` 中配置项目级策略：

```sh
# 日常默认检查（或仅检查 Git 变更文件）
kova lint --changed
kova lint --since=origin/main

# AI Agent 严格档（将 W0105/W0109/W1001/W1105/W1210/W1211 升级为硬阻断）
kova lint --preset=agent --format=agent .

# 启用性能/尾延迟提示与 AI 优化建议（如识别 @pure / @no_alloc 候选函数）
kova lint --perf-hints --ai-hints .

# 自动应用机器可安全修复的规则（如 W0101/W0102/W0103/W1101/W1104）
kova lint --fix src/

# 将警告视为错误（CI 常用）
kova lint --deny-warnings .
```

对于存量大型项目的渐进式治理，`kova lint` 内置了**结构化基线（`kova.baseline.json`）**机制：

- `--update-baseline`：记录当前已知存量告警指纹，后续只拦截新增问题。
- `--ack <finding_id> --reason "原因"`：对单条告警做带理由的审计签核；若旧基线项对应的代码已被修复，引擎会报 `W1206`（`W_STALE_BASELINE_ENTRY`）提示清理陈旧豁免。
- `--no-baseline`：忽略基线，展示全量告警。

### 3. 文档生成与语言服务器：`kova doc` 与 `kova lsp`

- **`kova doc`**：从源码的 `//!` 模块文档与 `///` 项注释生成文档，支持 Markdown（`--format=markdown`）、JSON（`--json`）以及静态 HTML 站点（`kova doc src/ --html -o docs/api`）。
- **`kova lsp`**：内置 Language Server Protocol 服务器，直接对接 VS Code、Neovim、Zed、Helix 等编辑器。LSP 内部与 CLI 共享增量语义缓存与零拷贝 `ComptimeVM` 细粒度记忆化，确保补全、跳转与诊断实时一致。

---

## 20.3 消毒器：`--sanitize=address|thread|mem|mem,quarantine`

尽管 Kova 的所有权系统与静态效应能在编译期消灭绝大多数内存与并发缺陷，但在涉及 `unsafe`、C FFI 或自研低层数据结构时，运行期消毒器（Sanitizer）依然是不可或缺的最后一道防线。

Kova 区分两类消毒器模式：

### 1. 原生 LLVM 编译器消毒器：`address`（ASan）与 `thread`（TSan）

用于在原生 LLVM 后端下插桩检测越界访问、堆释放后使用（UAF）与底层跨线程数据竞争：

```sh
# 产出带 AddressSanitizer 插桩的目标文件，再由对应 Clang sanitizer 运行时链接
kova build src/ffi_test.kova --emit-obj --sanitize=address -o build/ffi_test.o

# 产出带 ThreadSanitizer 插桩的目标文件
kova build src/lockfree.kova --emit-obj --sanitize=thread -o build/lockfree.o

# 也可仅验证带消毒器插桩的 LLVM IR
kova check src/ffi_test.kova --emit-llvm --sanitize=address
```

:::note[约束说明]
`--sanitize=address` 与 `--sanitize=thread` 仅适用于原生（非 Wasm）LLVM 后端的 `build --emit-obj` 或 `check --emit-llvm`，生成的目标文件需搭配匹配的 Clang sanitizer 运行时完成最终链接。
:::

### 2. 运行时内存消毒与隔离区：`mem` 与 `mem,quarantine`

针对日常 `kova run` 与 `kova test`，Kova 运行时内置了开箱即用、无需外部 Clang 链接步骤的内存消毒器：

```sh
# 在运行或测试中开启内存审计（检测悬垂句柄、泄漏、双重释放与越界哨兵）
kova run src/main.kova --sanitize=mem
kova test . --sanitize=mem

# 在测试中额外开启延迟回收隔离区（quarantine），专门捕杀释放后重用（UAF）
kova test . --sanitize=mem,quarantine
```

---

## 20.4 WebAssembly：`wasm32`、`wasip2`、`wasm64` 与分层构建

Kova 将 WebAssembly 作为一等编译目标，支持三大目标三元组：

| 目标三元组 | 定位与典型场景 |
| --- | --- |
| `wasm32-unknown-unknown` | 浏览器前端、边缘 Worker、独立嵌入式沙箱（支持单包与分层构建） |
| `wasm32-wasip2`（或 `wasm32-unknown-wasip2`） | WASI Preview 2 组件模型运行时（如 Wasmtime、Spin、云端多租户插件） |
| `wasm64-unknown-unknown` | 需要突破 4 GiB 线性内存上限的大内存 Wasm 计算引擎 |

:::note[执行方式]
WebAssembly 目标只支持 `kova build`（与 `kova check`），不支持 `kova run`、`kova test` 或 `--shared`——产物需交由浏览器、Node.js 或 Wasmtime 等 Wasm 宿主运行。
:::

### 1. 单体构建与调试

```sh
# 编译为紧凑的 wasm32 二进制（推荐 -Oz / -Os 优化体积）
kova build src/app.kova \
  --target=wasm32-unknown-unknown \
  -Oz \
  --wasm-bridge=none \
  -o dist/app.wasm

# 编译为 WASI Preview 2 目标
kova build src/plugin.kova --target=wasm32-wasip2 -O2 -o dist/plugin.wasm

# 开启 Wasm 调试符号或采集首屏调用轨迹（用于指导分层拆分）
kova build src/app.kova \
  --target=wasm32-unknown-unknown \
  --wasm-debug \
  --wasm-trace \
  -o dist/app_trace.wasm
```

### 2. 分层构建与 `--wasm-split-plan`（冷热包按需加载）

大型 Web 应用若把整个标准库与业务模块打成一个 5 MB 的单体 `.wasm`，会严重拖慢首屏加载时间（TTI）。Kova 在 `wasm32-unknown-unknown` 上内置了**基于包图与运行轨迹的分层拆分流水线（Layered Wasm）**：

```sh
# 1. 打包可跨应用复用的底层基础层（keel_rt_core + std_core）
kova wasm pack-base --target=wasm32-unknown-unknown --out dist/base

# 2. 按分层模式构建，结合拆分计划与静态清单输出 CDN 友好的 chunk
kova build src/app.kova \
  --target=wasm32-unknown-unknown \
  --wasm-chunks=layered \
  --wasm-split-plan=wasm-split.json \
  --apply-plan \
  --wasm-static-manifest=dist/manifest.json \
  --wasm-base-url=https://cdn.example.com/wasm/ \
  -Oz \
  -o dist/app.wasm
```

拆分流水线的关键特性：

- **`--wasm-chunks=layered`**：按静态包依赖与 `lazy import` 自动划分为基础运行时层（`keel_rt_core`）、核心标准库层（`std_core`）与业务懒加载 chunk。
- **`--wasm-split-plan=<path>` + `--dry-run` / `--apply-plan`**：先用 `--dry-run` 预览拆分方案对每个 chunk 体积与归属函数的影响，确认后再用 `--apply-plan` 正式产出。
- **`--wasm-static-manifest=<path>` + `--wasm-base-url=<url>`**：自动生成含内容哈希的静态加载清单，浏览器宿主可直接按清单并发预取与长期强缓存不可变基础层。

---

## 本章小结

- `@test` 与带 `E0810` 转正护栏的 `todo:` 标记、`std.todo` 发布门禁（`E1906`）以及 `TestDomain` / `ManualClock`，让测试既诚实又极快。
- `kova fmt`、`kova lint`（4 档预设 + 基线审计）、`kova doc` 与 `kova lsp` 构成了零碎片的原生工程体验。
- `--sanitize=address|thread` 与 `--sanitize=mem[,quarantine]` 兼顾底层 FFI 安全性与日常开发零门槛内存审计。
- 从单体 `wasm32`/`wasip2`/`wasm64` 到带 `--wasm-split-plan` 的分层 WebAssembly，Kova 让同一套系统代码平滑延伸到浏览器与边缘计算环境。
- 接下来进入第六部分「语言与迁移参考手册」（附录 A–E），方便随时速查。
