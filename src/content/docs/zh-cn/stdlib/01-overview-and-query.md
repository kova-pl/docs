---
title: "标准库总览与 kova query"
description: "全面认识 Kova 标准库（std.*）与扩展包（x.*）的模块布局、稳定性分级，以及如何使用 kova query 零幻觉检索 API。"
sidebar:
  order: 21
  label: "总览与 kova query"
---

Kova 标准库采用**显式、分层、零隐藏分配**的设计哲学。所有需要内存分配、系统调用或阻塞 I/O 的能力，都通过明确的类型、特征（`trait`）或静态效应（`@io`、`@pure`、`@no_alloc`、`@no_suspend`）体现在签名中，确保系统级代码的可预测性与可审计性。

## 模块布局全景

Kova 的内置包分为两个命名空间：

- **`std.*`（标准库）**：随编译器与 sysroot 一同分发的核心库。仓库内共包含 **52 个 `std/` 目录**，其中 **46 个为面向应用与系统开发的公开标准库模块树**（部分模块包含子包，如 `std.archive.tar`、`std.path.components`、`std.schema.json2020`、`std.semver.kernel`、`std.unicode.properties` 与 `std.unicode.text`），其余目录（`std.contracts`、`std.internal`、`std.sys`、`std.wasm`、`std.web` 等）承担形式化契约、运行时底层原语与 Wasm/Web 宿主运行时支撑职责。
- **`x.*`（扩展配置包）**：与标准库分离的格式解析与多层配置扩展，目前包含 3 个包：`x.config`、`x.toml` 与 `x.yaml`。

:::note[内部目录边界]
`std.internal.*` 与 `std.sys.*` 属于编译器及运行时内部实现细节，业务代码不应直接导入。`std.contracts.*` 用于编译器/标准库自身的前后置条件规约；`std.wasm` 与 `std.web` 提供面向 WebAssembly 与浏览器宿主的运行时加载与异步桥接脚本。
:::

## 稳定性分级

通过 `kova query` 查询符号时，每个条目都会标注其 `stability` 字段：

| 级别 | 含义 | 适用范围 |
| :--- | :--- | :--- |
| `stable` | API 签名、语义与内存布局已稳定，受向后兼容保障 | 核心内存、集合、I/O、并发、网络、格式化、错误处理等 |
| `experimental` | 功能可用但签名或错误枚举仍可能随版本演进 | `std.alloc`、`std.cli`、`std.compress`、`std.crypto`、`std.http`、`std.meta`、`std.obs`、`std.signal`、`std.testing`、`std.tls`、`std.uuid`、`std.validate` 等 |
| `x` | 官方维护的扩展生态包 | `x.config`、`x.toml`、`x.yaml` |

## 使用 `kova query` 探索标准库

Kova 将标准库元数据直接索引到编译器中。无论是人类开发者还是 AI Agent，在编写代码前都不应凭记忆猜测签名，而应通过 `kova query` 检索真实接口：

```sh
# 按模块列出核心公开符号
kova query std.mem --json

# 按精确符号查询（含导入语句、构造函数、清理方式与成员列表）
kova query std.sync.ByteBoundedChannel --json

# 按意图或问题检索
kova query --how "bounded channel backpressure" --json

# 紧凑查看整个包摘要
kova std std.collections --compact
```

`kova query <symbol> --json` 返回的结构化卡片（`card`）包含四个关键字段，直接决定了代码的正确写法：

```json
{
  "symbol": "std.fs.BufFileReader",
  "kind": "struct",
  "module": "std.fs",
  "stability": "stable",
  "card": {
    "import": "import std.fs.{BufFileReader}",
    "constructor": "BufFileReader.new(move file: File, capacity: i64) -> BufFileReader",
    "cleanup": "defer .drop()",
    "members": [
      "read(mut self, dst: []mut u8) -> Result[usize, IoErr]",
      "read_all(mut self, limit: ByteSize) -> Result[Bytes, IoErr]"
    ]
  }
}
```

:::tip[从 `cleanup` 字段判断资源释放方式]
- 若 `cleanup` 为 `defer .drop()`，表示该类型支持标准的 `.drop()` 清理（如 `Vec`、`AnyError`、`BufFileReader`、`JsonBuilder`）。
- 若 `cleanup` 为 `defer .destroy() (no using let)`，表示该类型是受控生命周期的管理器或句柄（如 `ArenaMgr`、`TaskScope`、`ByteBoundedChannel`、`SharedTlsClientConfig`），**必须**显式使用 `defer obj.destroy()` 或消费式销毁方法，且不可使用 `using let`。
:::

除了 `kova query`，工具链还提供以下命令辅助查阅：

- `kova doc <file|dir> [--html] [--json]`：从源码生成文档。
- `kova explain <symbol> [metadata.json]` / `kova explain --diagnostic <CODE>`：解释符号行为或诊断码约束。
- `kova inspect wire-shape <package|file> --json`：检查用于网络/存储序列化的类型线缆布局（`WireShape`）。

## 六大领域导航

本部分其余五章按工程领域组织，覆盖全部公开 `std.*` 模块与 `x.*` 扩展包：

| 章节 | 涵盖模块 | 核心主题 |
| :--- | :--- | :--- |
| [内存、字节与集合](../02-memory-bytes-collections/) | `std.mem`, `std.alloc`, `std.bytes`, `std.collections`, `std.iter`, `std.math`, `std.decimal`, `std.cache` | 三层内存、`Allocator`、`Bytes`、集合与迭代器、高精度十进制与缓存 |
| [文本、格式与校验](../03-text-formats-validation/) | `std.fmt`, `std.text`, `std.regex`, `std.unicode`, `std.encoding`, `std.json`, `std.csv`, `std.archive`, `std.compress`, `std.extract`, `std.schema`, `std.validate`, `std.semver`, `std.meta`, `x.toml`, `x.yaml` | 格式化、词法与正则、编解码、压缩归档、JSON Schema 与校验 |
| [系统、文件与配置](../04-system-fs-cli-config/) | `std.io`, `std.fs`, `std.path`, `std.os`, `std.process`, `std.signal`, `std.time`, `std.cli`, `std.dotenv`, `std.config`, `x.config` | 缓冲/能力文件系统、路径、进程与信号、时间/时区、CLI 与多层配置 |
| [并发、网络与 Web](../05-concurrency-net-web/) | `std.task`, `std.sync`, `std.net`, `std.tls`, `std.http`, `std.url`, `std.resilience`, `std.wasm`, `std.web` | `TaskScope`、有界背压通道、TCP/TLS/HTTP、熔断韧性与 Wasm/Web 运行时 |
| [安全、可观测与测试](../06-security-obs-testing/) | `std.crypto`, `std.hash`, `std.rand`, `std.uuid`, `std.err`, `std.obs`, `std.diag`, `std.testing` | 加密与秘密字节、哈希与 CSPRNG、错误链、结构化可观测与仿真测试 |
