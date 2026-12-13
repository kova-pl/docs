---
title: "标准库总览与设计原则"
description: "Kova v0.5.0 标准库全景索引：全部 37 个公开 std.* 模块分级目录、std.recipes 与 x.* 扩展包边界、std.internal 隔离规则，以及显式分配器、所有权、可失败构造与静态效应注解工作流。"
sidebar:
  order: 1
---

Kova v0.5.0 标准库采用**显式、分层、零隐藏开销**的工程设计。整个 `std` 体系围绕「可预测内存与成本」「失败不丢所有权」「编译期静态效应可证明」「AI 智能体零幻觉可查表」四大目标组织，并在 v0.5.0 中完成了向四层稳定边界的收敛。

> **零幻觉查表工作流**：编写或生成调用任何标准库 API 的代码前，始终先用 `kova query` 获取由编译器校验指纹发布的权威签名与契约卡片：
>
> ```sh
> kova query Vec.try_push --json --schema=3
> kova query --recipe read_exact --json
> ```

---

## v0.5.0 标准库四层全景（37 个公开 `std.*` 模块）

Kova v0.5.0 标准库共包含 **37 个 `std.*` 模块**（其中 **23 个 Tier 1 核心稳定模块**、**12 个 `@experimental` 实验性模块**、**2 个底层契约与系统原语模块**），外加同仓参考配方集 **`std.recipes`**、仅限编译器使用的 **`std.internal`**，以及 13 个随工具链离线分发的 **`x.*` 扩展包**。

### 1. Tier 1 冻结核心标准库（23 个模块）

整个 `0.5.x` 周期内保持公开 API 与语义兼容，无需额外开关即可直接导入使用。

| 模块 | 类别 | 核心职责与代表类型/能力 |
| --- | --- | --- |
| `std.bytes` | 内存与字节 | 仿射可变字节缓冲区 `Bytes`、`ByteSize`（`std.bytes.bytesize`）、编译期位流解包 `BitpackReader`（`std.bytes.bitpack`）、零拷贝线帧校验 `WireSliceView`（`std.bytes.wire`） |
| `std.collections` | 容器与数据结构 | `Vec`、`BoundedVec`、`HashMap`、`HashSet`、`Deque`、`SlotMap`、`TaggedSlotMap`、`EntityStore`、`PriorityQueue`、`ConcurrentMap`、`BitSet`，及子包 `btree`、`inline_vec`（`ArrayVec`/`SmallVec`/`IndexMap`）、`ring_buf`、`lru` |
| `std.encoding` | 编码与线协议 | Base64 / Hex 等二进制编解码与面向行的有界解析器（`EncodingErr`） |
| `std.err` | 错误与隔离 | 链式动态错误报告 `AnyError`、`ErrorDisplay`、`ServiceErrMgr` / `StrictErrMgr`、`TrapInfo`、`isolate` |
| `std.fmt` | 格式化 | 可增长文本接收器 `Buf`、有界写入器 `BoundedWriter`、`FormatWriter` trait 与无堆分配数字/调试格式化函数 |
| `std.fs` | 文件系统 | 基于目录能力根（Capability-rooted）的安全文件操作、`OpenOptions`、`Metadata`、`ReadDir`、`FsErr` |
| `std.hash` | 哈希校验 | 非加密确定性校验和（如 CRC-32），用于完整性校验与存储索引 |
| `std.io` | 输入输出 | 借用式 `Reader` / `Writer` trait、完整读写原语 `read_exact` / `write_all`、标准错误输出 |
| `std.iter` | 迭代与组合 | 统一 `Iterator` trait、`std.iter.generic` 零开销适配器与消费者、`IntIter` / `kmerge_sorted` 与实验性并行迭代器 `std.iter.par` |
| `std.json` | JSON 编解码 | 游标解析与序列化构造器、零歧义数字/UTF-8 校验 |
| `std.math` | 数值与大整数 | `FloatMath`（`f32`/`f64` IEEE-754 完备数学方法）、`BitOps`、饱和/欧几里得整数运算，以及 `BigUint` / `BigInt`（`@experimental`） |
| `std.mem` | 内存管理 | 作用域管理器 `ArenaMgr` / `BudgetArenaMgr` / `QuotaArenaMgr` / `PoolMgr` / `GenPool64Mgr`、`MutIsland` / `FrozenIsland`、`BufferBuilder` / `Block` / `SharedBuffer`、`FrozenVersionSlot`、字节序类型 `Le16`–`Be64` 与布局见证 trait |
| `std.net` | 网络通信 | TCP/UDP 套接字、IPv4/IPv6 地址解析（`std.net.address`）与非阻塞反应器 I/O |
| `std.os` | 操作系统 | 进程参数、环境变量、当前目录、PID 与关闭监听原语（`OsErr`） |
| `std.path` | 路径处理 | POSIX / Windows 跨平台路径规范化、拼接与分量拆解（`PathStyle`） |
| `std.process` | 子进程 | 命令构造器 `Cmd`、管道捕获、超时等待与退出状态处理 |
| `std.rand` | 随机数 | 操作系统密码学随机源（`Csprng`）与确定性 `xoshiro256**` 伪随机生成器 |
| `std.regex` | 正则表达式 | 基于 Thompson NFA 的线性时间正则编译与匹配引擎（天然免疫 ReDoS） |
| `std.sync` | 同步与通道 | 有界通道、字节配额通道、互斥锁 `Mutex`、读写锁、信号量与无染色协作同步原语 |
| `std.task` | 结构化并发 | 任务作用域、协程调度、取消令牌（Cancellation）、任务局部存储与单调时钟 |
| `std.text` | UTF-8 文本 | 字符串扫描/切分/解析原语、`ByteScanner` 与编译期确定性 DFA 词法扫描器 `compile_lexer` |
| `std.time` | 时间与期限 | 强类型 `Duration`（含 1-tick 防忙等下界钳位）、单调时间点与绝对 `Deadline` |
| `std.url` | URL 解析 | 符合 RFC 3986 的字节扫描、UTF-8 校验、百分号编解码与查询字符串转义 |

### 2. 实验性标准库（12 个 `@experimental` 模块）

以下模块仍处于接口演进期，导入时会触发编译告警 `W0113`（可在包头或对应项上使用 `@allow(experimental, reason: "...")` 显式确认）：

| 模块 | 类别 | 核心职责 |
| --- | --- | --- |
| `std.alloc` | 底层字节分配 | `@experimental` 原始字节分配器抽象 `Allocator`、`Layout`、`FixedBufferAllocator`、`SystemAllocator`、`FaultInjectAllocator` |
| `std.cli` | 命令行解析 | 类型化 `Command` / `Opt` / `Arg` 解析器、自动对齐帮助文本与 Shell 补全生成 |
| `std.compress` | 压缩解压 | 纯 Kova 实现的 Deflate 与 RFC 7932 Brotli 编解码及有界解压 |
| `std.crypto` | 密码学 | 密码学哈希、密钥派生与认证加密原语 |
| `std.http` | HTTP 客户端 | HTTP/1.1 与 HPACK、连接管理、URL 调度与内存测试客户端 |
| `std.meta` | 编译期反射 | 编译期布局查询（`size_of` / `align_of` / `fields`）与方向化线协议结构 `WireShape` |
| `std.obs` | 可观测性 | 结构化日志事件（`LogValue`）、指标与资源账本观测 |
| `std.signal` | 系统信号 | 基于 `std.os` 关停监视器的跨平台信号处理封装 |
| `std.testing` | 测试与仿真 | 确定性仿真运行时（`std.testing.sim`）、回放记录与属性测试 Shrinker |
| `std.tls` | 安全传输层 | 基于反应器驱动的 TLS 流（依赖宿主 OpenSSL 3 动态库） |
| `std.unicode` | Unicode 文本 | Unicode 16.0.0 字符属性表（`std.unicode.properties`）、有界 NFC/NFD 规范化与字素簇切分（`std.unicode.text`） |
| `std.uuid` | 全局唯一标识 | RFC 9562 UUID 与 Crockford Base32 ULID 生成与解析 |

### 3. 系统原语与形式化契约底层（2 个受限模块）

| 模块 | 访问边界 | 核心职责 |
| --- | --- | --- |
| `std.contracts` | 编译器/标准库契约层 | 提供 `@requires`、`@ensures`、`@proves`、`@assumes`、`@observes`、`@complexity` 等规范注解定义，以及供 SMT/契约验证使用的纯数学/字节/容器规格函数和仿真能力（`std.contracts.sim_caps`） |
| `std.sys` | 系统集成底层 | 宿主级原始状态分配、FFI 外部租约账本（`foreign_lease`）、只读页映射（`mmap`）与已校验列式帧（`verified_frame`） |

> **边界提示（`E0925`）**：`std.sys`、`std.contracts`、`std.internal` 与 `std.recipes` 默认不对普通应用源码开放导入；在应用包中直接导入内部包会触发 `E0925` 错误。`std.contracts` 中的形式化契约主要供工具链验证与注解文档参考。

---

## `std.recipes`、`std.internal` 与 `x.*` 扩展包边界

1. **`std.recipes`（可编译标准配方库）**：包含 15 个端到端惯用法示例（如 `bytes_try_with_capacity`、`collections_bounded_recover`、`err_anyerror_context`、`io_read_exact`、`sync_channel_select`、`task_scope_timeout` 等），直接支撑 `kova query --recipe <name> --json` 检索，不作为常规运行期依赖导入。
2. **`std.internal`（编译器与运行时私有边界）**：包含 `std.internal.allocation`、`std.internal.opaque`（`OpaqueHandle`）、`std.internal.rt`、`std.internal.sync`、`std.internal.task`、`std.internal.terminal`。仅允许标准库内部实现引用，应用代码严禁导入。
3. **`x.*` 扩展生态层（13 个随主仓分发的扩展包）**：v0.5.0 将面向应用层业务格式与架构模式的组件从 `std.*` 迁出至 `x.*`，保持核心语言与标准库精简：
   - 数据格式：`x.archive`、`x.csv`、`x.toml`、`x.yaml`、`x.dotenv`、`x.decimal`
   - 配置与校验：`x.config`、`x.schema`、`x.validate`、`x.semver`
   - 服务与诊断：`x.cache`、`x.resilience`、`x.diag`

---

## 统一设计约定

### 1. 显式分配器与作用域所有权

Kova 没有隐式全局垃圾回收器。标准库将内存分配分为三层：

- **栈/内联定长存储（零堆分配）**：定长数组 `[N]T`、内联向量 `ArrayVec[T, const N: usize]`、栈溢出缓冲 `SmallVec[T, const N: usize]`。
- **作用域内存管理器（`std.mem`）**：通过 `ArenaMgr.new(budget)` 创建区域分配器，使用 `with (mem: arena) { ... }` 绑定词法上下文，或用 `Vec[T].new_in(mgr)` / `Bytes.with_capacity_in(cap, mgr)` 显式注入。
- **底层字节分配器（`std.alloc`）**：面向需要手动控制偏移量、对齐与 OOM 注入测试的底层组件。

### 2. `@unique` 所有权、`move self` 与 `defer x.destroy()`

所有持有堆缓冲区、操作系统句柄或同步资源的类型均标注 `@unique`（仿射线性类型，禁止隐式浅拷贝）：

- **规范构造**：零分配空构造统一命名为 `.new()`；预分配构造为 `.with_capacity(cap)`（失败即快速中止）或 `.try_with_capacity(cap)`（返回 `Result`）。
- **规范析构**：统一收敛为 `destroy(move self) -> void`（少量值句柄型管理器如 `ArenaMgr`、`MutIsland` 为 `destroy(self)`；特定数值或写入器如 `BigInt.release(self)`、`BoundedWriter.close(self)` 除外）。
- **确定性释放**：构造资源后立即配对 `defer x.destroy()`，利用 LIFO 退栈顺序确保先销毁容器再销毁其绑定的 `ArenaMgr`。

### 3. 可失败构造、错误传播与零静默丢失

- **拒绝隐藏异常与静默丢弃**：所有可失败操作显式返回 `Result[T, E]` 或 `Option[T]`，配合后缀传播符 `?`、可选链 `?.`、空值合并 `??` 与内联捕获 `catch` 处理：

```kova
import std.bytes.{Bytes, BytesErr}

fn build_frame(payload: []u8) -> Result[Bytes, BytesErr] {
    let mut buf = Bytes.try_with_capacity(payload.len() + 4)?
    errdefer buf.destroy()
    buf.append_bytes(payload)?
    return Ok(move buf)
}
```

- **失败不丢 `@unique` 所有权**：在 `Vec`、`HashMap`、`Deque`、`SlotMap`、`PriorityQueue`、`RingBuf`、`ArrayVec` 等容器中，`try_push` / `push_reserved` / `insert_reserved` / `replace` 失败时，均通过 `CapacityRejected[T]`、`InsertRejected[T]` 或 `ReplaceRejected[T]` 把未消费的输入值 `value: T` 原样归还给调用方。

### 4. 静态效应注解与合约体系

标准库函数普遍标注细粒度静态效应与形式化契约注解，由编译器在检查阶段严格传递验证：

| 注解 | 静态保证 | 常见违例错误码 |
| --- | --- | --- |
| `@pure` | 无可见副作用、不读写可变全局状态或执行 I/O | `E0209` |
| `@no_alloc` | 整个调用子树绝不触发任何堆分配 | `E0219` |
| `@no_suspend` | 整个调用子树绝不挂起协程/调度器（可在持锁期间安全调用） | `E0220` / `E0975` |
| `@io` | 显式声明执行操作系统或外部 I/O 副作用 | `E0238` |
| `@requires` / `@ensures` / `@proves` | 来自 `std.contracts` 的前置/后置条件与静态证明义务标记 | — |

---

## 标准库查表与验证工作流

在日常开发或编写 AI Agent 协作规则（`AGENTS.md`）时，建议遵循以下四步：

```sh
# 1. 查询符号的精确导入路径、构造器、效应与失败所有权契约
kova query std.collections.HashMap.insert_reserved --json --schema=3

# 2. 按自然语言意图检索惯用配方
kova query --how "fixed capacity buffer without heap allocation" --json

# 3. 以极简 Agent 格式检查包边界、效应传递与语法
kova check src/ --format=agent

# 4. 运行 lint 检出未确认的实验性包告警 (W0113) 或内部包违规 (E0925)
kova lint --preset=agent --format=agent src/
```
