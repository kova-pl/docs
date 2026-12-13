---
title: "std.hash：CRC32/CRC32C 与 XXH3 高速非加密哈希"
description: "Kova v0.5.0 标准库 std.hash 参考手册：CRC32-IEEE、CRC32C 硬件校验和以及 XXH3 64/128 位一次性与流式哈希状态机。"
sidebar:
  order: 32
---

`std.hash` 属于 Kova v0.5.0 **Tier 1 冻结核心标准库**，提供纯值状态机与一次性函数接口的高性能非加密哈希与校验和算法，包括标准网络/归档校验 **CRC32-IEEE**、存储与硬件加速常用 **CRC32C（Castagnoli）**，以及极速现代散列 **XXH3（64 位与 128 位）**。

## 模块定位与导入方式

```kova
import std.hash.{
    crc32_ieee,
    crc32c,
    Crc32IeeeState,
    Crc32cState,
    xxh3_64,
    xxh3_64_with_seed,
    xxh3_128,
    Xxh3State,
    Xxh3Hash128,
}
import std.encoding.{ByteString}
```

> 使用 `kova query std.hash --json` 查看状态机内部字段与测试辅助函数细节。

---

## 核心类型表

| 类型 | 定位 | 关键字段 / 状态 | 内存与所有权语义 |
| --- | --- | --- | --- |
| `Crc32IeeeState` | CRC32-IEEE 增量状态机 | 私有 `remainder: u32` | 栈上纯值类型，无需 `destroy` |
| `Crc32cState` | CRC32C（Castagnoli）增量状态机 | 私有 `remainder: u32` | 栈上纯值类型，无需 `destroy` |
| `Xxh3Hash128` | XXH3 128 位摘要结果 | `pub low: u64`, `pub high: u64` | 16 字节纯值结构 |
| `Xxh3State` | XXH3 流式增量哈希器 | 内联 `[8]u64`、`[192]u8`、`[256]u8` 等固定缓冲区 | 纯值栈上状态机，零堆分配，无需 `destroy` |

---

## 常用函数与方法速查表

### CRC32 校验和

| 签名 | 说明 |
| --- | --- |
| `crc32_ieee(input: ByteString) -> u32` | 一次性计算 `ByteString` 的 CRC32-IEEE 校验和 |
| `crc32c(input: ByteString) -> u32` | 一次性计算 `ByteString` 的 CRC32C 校验和 |
| `Crc32IeeeState.new() -> Crc32IeeeState` | 初始化 CRC32-IEEE 增量状态机 |
| `Crc32IeeeState.update(mut self, input: ByteString) -> void` | 增量喂入一段数据 |
| `Crc32IeeeState.digest(self) -> u32` | 读取当前校验和（不破坏内部状态，可继续 `update`） |
| `Crc32cState.new()` / `update(...)` / `digest()` | CRC32C 增量状态机对应方法 |

### XXH3 64 位与 128 位哈希

| 签名 | 说明 |
| --- | --- |
| `xxh3_64(input: ByteString) -> u64` | 一次性计算 64 位 XXH3 哈希 |
| `xxh3_64_with_seed(input: ByteString, seed: u64) -> u64` | 带显式 64 位种子的 XXH3-64 计算 |
| `xxh3_128(input: ByteString) -> Xxh3Hash128` | 一次性计算 128 位 XXH3 哈希（`low` / `high`） |
| `Xxh3State.new() -> Xxh3State` | 初始化无种子 XXH3 流式状态机 |
| `Xxh3State.with_seed(seed: u64) -> Xxh3State` | 初始化带种子的 XXH3 流式状态机 |
| `Xxh3State.update(mut self, input: ByteString) -> void` | 增量喂入分块数据 |
| `Xxh3State.digest64(self) -> u64` | 计算当前 64 位流式摘要 |
| `Xxh3State.digest128(self) -> Xxh3Hash128` | 计算当前 128 位流式摘要 |
| `Xxh3State.total_len(self) -> u64` | 返回已累计喂入的字节总长度 |

---

## 实战代码范例

### 范例 1：分块流式计算 XXH3-128 与 CRC32C

```kova
import std.hash.{Xxh3State, Xxh3Hash128, Crc32cState}
import std.encoding.{ByteString}

fn hash_chunks(head: String, tail: String) -> (Xxh3Hash128, u32) {
    let mut xxh = Xxh3State.with_seed(0x9E37_79B9_7F4A_7C15)
    let mut crc = Crc32cState.new()

    let b1 = ByteString.from_str(head)
    let b2 = ByteString.from_str(tail)

    xxh.update(b1)
    xxh.update(b2)

    crc.update(b1)
    crc.update(b2)

    return (xxh.digest128(), crc.digest())
}
```

---

## 工程注意事项与常见陷阱

1. **非加密散列禁止用于密码学或防恶意碰撞场景**：`CRC32` 与 `XXH3` 均面向数据完整性校验（抗随机位翻转）与内存索引/分片路由优化，不具备抗碰撞攻击能力；认证或口令场景请改用 `std.crypto` 中的 SHA-256 / BLAKE3 / HMAC-SHA256。
2. **输入接口统一采用 `ByteString`**：可通过 `ByteString.from_str(s)`、`ByteString.from_bytes(b)` 或 `ByteString.from_slice(slice)` 构造，零歧义承载含 `\0` 的二进制分片。
3. **`Xxh3State` 为较大值类型**：由于内含 `192` 字节密钥表与 `256` 字节环形缓冲，高频场景建议在同一函数内原地复用（`mut state`）而避免频繁按值拷贝传递。
