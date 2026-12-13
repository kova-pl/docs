---
title: "std.rand 与 std.uuid：随机数生成、UUID v4/v7 与 ULID"
description: "Kova v0.5.0 标准库 std.rand（Tier 1）与实验性包 std.uuid 参考手册：Csprng、确定性 Rng、ChaCha8、Fisher-Yates 洗牌、UUID v4/v7 与 ULID。"
sidebar:
  order: 34
---

本页汇总 Kova v0.5.0 的两大标识与随机性模块：
- **`std.rand`**（**Tier 1 冻结核心标准库**）：涵盖操作系统安全随机 `Csprng`、快速可复现 `Rng`、可寻址密码学流 `ChaCha8` 及泛型洗牌 `shuffle`；
- **`std.uuid`**（**实验性标准库 `STD_EXPERIMENTAL`**）：涵盖时间序 **UUID v7**、随机 **UUID v4**、**ULID** 编解码与解析比较。

> **稳定性提示（`W0113`）**：`std.rand` 为 Tier 1 稳定核心包，无需注解即可导入；`std.uuid` 属于实验性标准库，导入时会触发 `W0113`，可通过 `@allow(experimental, reason: "...")` 显式确认。

## 模块定位与导入方式

```kova
import std.rand.{Csprng, Rng, ChaCha8, RandErr, shuffle}

@allow(experimental, reason: "use std.uuid for UUID v7 and ULID")
import std.uuid.{Uuid, Ulid, UuidErr}
```

> 使用 `kova query std.rand --json` 与 `kova query std.uuid --json` 查看全部方法签名。

---

## 核心类型与错误枚举

### `std.rand`

| 类型 / 枚举 | 定位 | 关键成员 / 变体 | 语义特征 |
| --- | --- | --- | --- |
| `Csprng` | 操作系统安全随机数命名空间 | `bytes`, `fill`, `next_u64`, `next_i64`, `token_hex` | 每次调用直接向 OS 熵源请求安全随机字节 |
| `Rng` | 256 位状态快速伪随机数生成器 | `s0..s3: u64` | 适用于仿真、测试、采样与非密码学洗牌；支持确定性 `.seeded(seed)` |
| `ChaCha8` | 8 轮 ChaCha 流密码确定性 PRNG | 256 位密钥种子 + 计数器 | 高统计质量确定性流，支持无偏范围采样 |
| `RandErr` | 随机数错误枚举 | `InvalidRange`, `EmptyCollection`, `SystemEntropy` | 参数范围非法或系统熵读取失败时返回 |

### `std.uuid`

| 类型 / 枚举 | 定位 | 关键成员 / 变体 | 语义特征 |
| --- | --- | --- | --- |
| `Uuid` | 128 位通用唯一标识符 | `pub hi: u64`, `pub lo: u64` | 16 字节纯值结构；支持 v4 随机与 v7 毫秒时间戳排序 |
| `Ulid` | 128 位字典序可排序标识（Crockford Base32） | `pub hi: u64`, `pub lo: u64` | 26 字符文本表示，按时间戳单调有序 |
| `UuidErr` | 解析与生成错误 | `InvalidLength`, `InvalidHex`, `InvalidFormat`, `EntropyFailed` | 字符串格式非法或系统熵源失败时返回 |

---

## 常用函数与方法速查表

### 1. `std.rand`

| 签名 | 说明 |
| --- | --- |
| `Csprng.bytes(len: i64) -> Result[Bytes, RandErr]` / `Csprng.fill(mut buf: Bytes)` | 生成或填充系统安全随机字节 |
| `Csprng.token_hex(num_bytes: i64) -> Result[String, RandErr]` | 生成十六进制随机安全令牌 |
| `Csprng.next_u64() -> Result[u64, RandErr]` / `next_i64()` | 生成单个安全随机整数 |
| `Rng.new() -> Result[Rng, RandErr]` / `Rng.from_os()` | 使用系统熵初始化 `Rng` |
| `Rng.seeded(seed: u64) -> Rng` | 使用固定 64 位种子构造可复现 `Rng` |
| `Rng.next_u64(mut self)` / `next_i64` / `next_bool` / `next_f64` | 生成各类型伪随机值 |
| `Rng.range_i64(mut self, min_inclusive: i64, max_exclusive: i64) -> Result[i64, RandErr]` | 无偏半开区间 `[min, max)` 整数采样 |
| `Rng.choose_index(mut self, len: i64) -> Result[i64, RandErr]` | 从 `[0, len)` 中等概率抽取下标 |
| `shuffle[T](mut rng: Rng, mut items: Vec[T]) -> void` | 无偏 Fisher-Yates 原地洗牌 |
| `ChaCha8.new(s0: u32, ..., s7: u32) -> ChaCha8` / `from_seed(...)` | 从 8 个 `u32` 种子构造 ChaCha8 生成器（提供 `next_u32` / `next_u64` / `next_range`） |

### 2. `std.uuid`

| 签名 | 说明 |
| --- | --- |
| `Uuid.nil() -> Uuid` / `Uuid.max() -> Uuid` | 全零与全一哨兵 UUID |
| `Uuid.v4() -> Result[Uuid, UuidErr]` | 使用系统熵生成标准随机 UUID v4 |
| `Uuid.v4_seeded(seed: u64) -> Uuid` / `Uuid.v4_with_rng(mut rng: Rng) -> (Uuid, Rng)` | 使用确定性种子或外部 `Rng` 生成测试用 UUID v4 |
| `Uuid.v7() -> Result[Uuid, UuidErr]` | 基于当前毫秒时间戳生成单调可排序 UUID v7 |
| `Uuid.v7_at(unix_ms: i64, rand_a: u64, rand_b: u64) -> Uuid` | 给定毫秒时间戳与随机位确定性构造 UUID v7 |
| `Uuid.parse(text: String) -> Result[Uuid, UuidErr]` | 解析标准 8-4-4-4-12 格式 UUID |
| `Uuid.to_string(self) -> String` / `to_simple(self) -> String` | 格式化为带连字符或 32 位连续十六进制文本 |
| `Uuid.version(self)` / `variant(self)` / `timestamp_ms(self)` / `eq` / `cmp` | 元数据检查与字典序比较 |
| `Ulid.generate() -> Result[Ulid, UuidErr]` | 生成 26 位 Base32 ULID（另有 `from_parts`、`parse`、`to_string`、`timestamp_ms`、`eq`、`cmp`） |

---

## 实战代码范例

### 范例 1：确定性测试抽样与数据库主键 UUID v7 / ULID 生成

```kova
import std.rand.{Rng, RandErr, shuffle}
import std.collections.{Vec}

@allow(experimental, reason: "std.uuid id generation")
import std.uuid.{Uuid, Ulid, UuidErr}

fn deterministic_pick_demo() -> Result[i64, RandErr] {
    let mut rng = Rng.seeded(42)
    let mut items = Vec[i64].new()
    defer items.destroy()
    items.push(10)
    items.push(20)
    items.push(30)

    shuffle(rng, items)
    let idx = rng.choose_index(items.len())?
    return Ok(items.get(idx) ?? 0)
}

fn new_record_ids() -> Result[(String, String), UuidErr] {
    let id_v7 = Uuid.v7()?
    let ulid = Ulid.generate()?
    return Ok((id_v7.to_string(), ulid.to_string()))
}
```

---

## 工程注意事项与常见陷阱

1. **令牌与密钥生成一律用 `Csprng`，禁止用 `Rng.seeded`**：`Rng` 与 `ChaCha8` 适用于仿真、单元测试与洗牌；生成会话令牌、API Key、加密盐值或正式身份标识时必须调用 `Csprng` 或 `Uuid.v4()` / `Uuid.v7()`。
2. **注意 `Uuid.v4_with_rng` 的所有权流转**：`v4_with_rng(mut rng: Rng)` 返回 `(Uuid, Rng)` 元组，将推进状态后的 `Rng` 交还给调用方，连续生成时别忘了更新绑定变量。
3. **高吞吐数据库主键优先选择 `Uuid.v7()` 或 `Ulid.generate()`**：v7 与 ULID 的高位嵌入了 48 位毫秒时间戳，相比纯随机 v4 能显著降低 B-Tree 索引页分裂。
