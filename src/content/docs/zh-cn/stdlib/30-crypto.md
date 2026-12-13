---
title: "std.crypto：密码学原语、AEAD、密钥派生、签名与安全零化"
description: "Kova v0.5.0 实验性标准库 std.crypto 参考手册：CSPRNG、SHA-256/384/512、BLAKE3、HMAC/HKDF、AES-256-GCM AEAD、X25519、Ed25519、P-256、HS256 JWT、常量时间比较与内存零化。"
sidebar:
  order: 31
---

`std.crypto` 提供应用级现代密码学构建块，涵盖密码学安全随机数、摘要与消息认证码、HKDF 密钥派生、AES-256-GCM 认证加密、X25519 密钥协商、Ed25519 与 P-256 数字签名、HS256 JWT 验签以及敏感数据零化包装 `SecretBytes`。

> **稳定性提示（`W0113`）**：`std.crypto` 在 v0.5.0 中属于**实验性标准库（`STD_EXPERIMENTAL`）**。导入时会触发 `W0113`，可通过 `@allow(experimental, reason: "...")` 显式确认。

## 模块定位与导入方式

```kova
@allow(experimental, reason: "use std.crypto primitives")
import std.crypto.{
    CryptoErr,
    SecretBytes,
    KeyPair,
    random_bytes,
    random_hex,
    sha256_hex,
    blake3_hex,
    hmac_sha256_hex,
    hkdf_sha256,
    aes256_gcm_seal,
    aes256_gcm_open,
    x25519_public_key,
    x25519_shared_secret,
    generate_keypair,
    sign,
    verify,
    ct_eq,
    zeroize,
    zeroize_bytes,
}
```

> 使用 `kova query std.crypto --json` 查看每个原语对密钥/Nonce 长度与编码的严格要求。

---

## 核心类型与错误枚举

| 类型 / 枚举 | 定位 | 关键字段 / 变体 | 所有权与安全语义 |
| --- | --- | --- | --- |
| `SecretBytes` | `@unique` 敏感字节容器 | 私有 `value: Option[Bytes]` | 线性所有权；调用 `destroy(move self)` 自动安全覆写并释放内存 |
| `KeyPair` | Ed25519 密钥对 | 私有 `seed: Bytes`, `verification_key: Bytes` | 持有私钥种子；使用后必须调用 `destroy(move self)` 清零销毁 |
| `CryptoErr` | 密码学错误枚举 | `InvalidArgument`, `System`, `BackendUnavailable`, `AuthenticationFailed`, `InvalidToken`, `UnsupportedAlgorithm`, `Expired`, `NotYetValid` | AEAD 验签失败返回 `AuthenticationFailed`；JWT 过期返回 `Expired` |

---

## 常用函数与方法速查表

### 1. 随机数、零化与常量时间比较

| 签名 | 说明 |
| --- | --- |
| `random_bytes(count: i64) -> Result[Bytes, CryptoErr]` | 从系统 CSPRNG 生成指定长度安全随机字节 |
| `random_hex(byte_count: i64) -> Result[String, CryptoErr]` | 生成 `byte_count` 字节对应的十六进制随机令牌串 |
| `ct_eq(a: String, b: String) -> bool` | 常量时间字符串比较，防止时序侧信道泄露 |
| `zeroize(buf: []mut u8) -> void` | 对可变切片执行不会被编译器优化消除的内存清零 |
| `zeroize_bytes(mut buf: Bytes) -> void` | 原地安全覆写 `Bytes` 缓冲区内容 |
| `SecretBytes.new(value: String) -> SecretBytes` / `from_bytes(value: ByteString)` | 构造受保护的秘密副本；通过 `to_bytes()` 导出独立拷贝，结束时 `destroy(move self)` |

### 2. 哈希、MAC、KDF 与 AEAD

| 签名 | 说明 |
| --- | --- |
| `sha256_hex(input: String) -> String` / `sha256_hex_bytes` / `sha256_hex_bytes_buf` | 计算 SHA-256 小写十六进制摘要 |
| `sha384(input: []u8) -> Result[Bytes, CryptoErr]` / `sha512(input: []u8)` | 计算 SHA-384 / SHA-512 原始摘要字节 |
| `blake3_hex(input: String) -> String` / `blake3_hex_bytes` / `blake3_hex_bytes_buf` | 计算 BLAKE3 十六进制摘要 |
| `hmac_sha256_hex(key: String, msg: String) -> String`（另有 `_bytes` / `_bytes_buf`） | 计算 HMAC-SHA256 认证标签 |
| `hkdf_sha256(mut salt: Bytes, mut ikm: Bytes, mut info: Bytes, length: i64) -> Result[Bytes, CryptoErr]` | RFC 5869 HKDF-SHA256 密钥派生（可单独调用 `hkdf_sha256_extract` / `hkdf_sha256_expand`） |
| `aes256_gcm_seal(key: []u8, nonce: []u8, aad: []u8, plaintext: []u8) -> Result[Bytes, CryptoErr]` | AES-256-GCM 认证加密（别名 `seal`；要求 32 字节密钥、12 字节唯一 Nonce） |
| `aes256_gcm_open(key: []u8, nonce: []u8, aad: []u8, ciphertext_with_tag: []u8) -> Result[Bytes, CryptoErr]` | AES-256-GCM 解密并验证认证标签（别名 `open`） |

### 3. 密钥协商、数字签名与 JWT

| 签名 | 说明 |
| --- | --- |
| `x25519_public_key(mut private_key: Bytes) -> Result[Bytes, CryptoErr]` | 从 32 字节私钥派生 X25519 公钥 |
| `x25519_shared_secret(mut private_key: Bytes, mut peer_public_key: Bytes) -> Result[Bytes, CryptoErr]` | 计算原始 X25519 共享秘密（务必经 HKDF 派生会话密钥） |
| `generate_keypair() -> Result[KeyPair, CryptoErr]` / `keypair_from_seed(mut seed: Bytes)` | 生成或导入 Ed25519 密钥对 |
| `KeyPair.sign(self, message: Bytes) -> Result[Bytes, CryptoErr]` / `KeyPair.public_key(self)` | 使用密钥对签名或导出公钥 |
| `verify(public_key: Bytes, message: Bytes, signature: Bytes) -> bool` | 验证 Ed25519 签名（另有独立函数 `sign`、`public_key_from_seed`、`verify_parts`） |
| `p256_public_key` / `p256_sign_sha256` / `p256_verify_sha256` | NIST P-256 ECDSA 公钥派生（65 字节非压缩 SEC 1）与 SHA-256 摘要签名验签 |
| `jwt_sign_hs256(payload_json: String, secret: String) -> Result[String, CryptoErr]` | 签发 HS256 JWT |
| `jwt_verify_hs256(token: String, secret: String, now_unix_secs: i64) -> Result[String, CryptoErr]` | 验签并校验 `exp`/`nbf` 时间戳，返回载荷 JSON |

---

## 实战代码范例

### 范例 1：AES-256-GCM 认证加密与密钥安全清零

```kova
@allow(experimental, reason: "std.crypto aes-gcm and zeroize")
import std.crypto.{CryptoErr, random_bytes, aes256_gcm_seal, aes256_gcm_open, zeroize_bytes}

fn encrypt_and_verify(aad: []u8, plaintext: []u8) -> Result[i64, CryptoErr] {
    let mut key = random_bytes(32)?
    defer zeroize_bytes(key)
    defer key.destroy()

    let mut nonce = random_bytes(12)?
    defer nonce.destroy()

    let mut ct = aes256_gcm_seal(key.as_slice(), nonce.as_slice(), aad, plaintext)?
    defer ct.destroy()

    let mut pt = aes256_gcm_open(key.as_slice(), nonce.as_slice(), aad, ct.as_slice())?
    defer zeroize_bytes(pt)
    defer pt.destroy()

    return Ok(pt.len())
}
```

### 范例 2：Ed25519 密钥生成、签名与验签

```kova
@allow(experimental, reason: "std.crypto ed25519")
import std.crypto.{CryptoErr, generate_keypair, verify}
import std.bytes.{Bytes}

fn ed25519_demo() -> Result[bool, CryptoErr] {
    let kp = generate_keypair()?
    defer kp.destroy()

    let mut msg = Bytes.from_str("kova-v0.5.0-signed-payload") catch {
        return Err(CryptoErr.System)
    }
    defer msg.destroy()

    let mut pk = kp.public_key()?
    defer pk.destroy()

    let mut sig = kp.sign(msg)?
    defer sig.destroy()

    return Ok(verify(pk, msg, sig))
}
```

---

## 工程注意事项与常见陷阱

1. **严格零化临时密钥与明文缓冲区**：`zeroize_bytes(buf)` 仅覆写字节内容而不释放容量，仍需配合 `buf.destroy()` 释放底层内存；使用 `SecretBytes`（`@unique`）时，其 `destroy(move self)` 会同时执行清零与释放。注意 `SecretBytes.to_bytes()` 返回的是独立拷贝，调用方须自行对拷贝执行清零和销毁。
2. **严禁在同一 AES-256-GCM 密钥下复用 Nonce**：每次调用 `aes256_gcm_seal` 必须提供全新的 12 字节 `nonce`（如随机生成或单调计数器）。Nonce 复用会直接破坏 GCM 的机密性与完整性。
3. **验证 HMAC / 签名摘要务必使用 `ct_eq`**：比较十六进制 MAC 字符串（如 `hmac_sha256_hex` 输出）时必须调用 `ct_eq(expected, actual)`，不要使用普通 `==`，以免暴露时序侧信道。
4. **X25519 共享秘密不可直接当对称密钥使用**：`x25519_shared_secret` 输出的原始椭圆曲线点字节可能带有可预测分布，必须送入 `hkdf_sha256` 派生具体的加密和认证子密钥。
