---
title: "std.math · 数值计算、位运算与大整数"
description: "std.math 参考：IEEE-754 FloatMath trait（f32/f64 完备数学函数与常量）、饱和与欧几里得整数算术、BitOps 位操作，以及 @experimental BigUint / BigInt 任意精度算术与常时间模幂。"
sidebar:
  order: 11
---

`std.math` 提供从硬件指令级位运算、IEEE-754 浮点数学函数、经过形式化验证的整数原语，到任意精度大整数 `BigUint` / `BigInt` 的完整数学计算基础设施。基础标量与浮点接口属于 Tier 1 核心稳定层；`BigInt` / `BigUint` 当前标记为 `@experimental`。

> **导入方式**：
> ```kova
> import std.math.{PI, TAU, E, EPSILON, FpCategory, FloatMath, BitOps}
> import std.math.{abs, checked_abs, saturating_abs, min, max, clamp, gcd, lcm, ilog2, isqrt, div_ceil, div_euclid, rem_euclid, midpoint}
> // 大整数（@experimental）
> import std.math.{BigInt, BigUint, BigIntErr}
> ```
> 速查命令：`kova query std.math --json`

---

## 核心常量、类型与 Trait

| 名称 | 种类 | 关键内容 | 说明 |
| --- | --- | --- | --- |
| `PI` / `TAU` / `FRAC_PI_2` / `FRAC_PI_4` / `E` / `LN_2` / `LN_10` / `SQRT_2` / `EPSILON` | `const f64` | 对应 `f32` 版为 `PI_F32`、...、`EPSILON_F32` | 数学常数与机器精度常量；另有 `INFINITY_BITS`、`NEG_INFINITY_BITS`、`NAN_BITS`（及 `*_F32`）。 |
| `FpCategory` | `enum` | `Zero`、`Subnormal`、`Normal`、`Infinite`、`NaN` | IEEE-754 浮点数分类枚举。 |
| `FloatMath` | `trait` | 为 `f64` 与 `f32` 实现全部 `@pure @no_alloc` 数学方法 | 覆盖位转换、分类、三角/反三角/双曲函数、指数对数、取整、欧几里得除法、FMA、线性插值 `lerp` 与近似比较 `is_close`。 |
| `BitOps` | `trait` | 为 `u32`、`i32`、`u64`、`i64` 实现 `@pure @no_alloc` 位原语 | `leading_zeros`、`trailing_zeros`、`count_ones`、`reverse_bits`、`swap_bytes`。 |
| `BigUint` / `BigInt` | `struct` | `BigInt` 标记 `@experimental`；内置 `[4]u32` 内联短存储 | 任意精度无符号/有符号大整数；小整数免堆分配，大数扩展到堆并须显式 `release(self)`。 |
| `BigIntErr` | `enum` | `InvalidSyntax`、`Underflow`、`DivisionByZero`、`OutOfMemory` | 大整数解析、减法下溢或除零错误。 |

---

## 常用函数与方法速查

### 1. `FloatMath`（`f64` 与 `f32`，全部 `@pure @no_alloc`）

| 分类 | 代表方法签名 | 说明 |
| --- | --- | --- |
| 位表示与特殊值 | `to_bits(self) -> Bits`、`from_bits(bits: Bits) -> Self`、`infinity()`、`neg_infinity()`、`nan()` | 零开销位模式互转与 IEEE-754 特殊值构造。 |
| 分类与比较 | `classify(self) -> FpCategory`、`is_nan()`、`is_infinite()`、`is_finite()`、`is_normal()`、`is_subnormal()`、`is_sign_negative()`、`total_cmp(self, other) -> i64` | `total_cmp` 提供全序比较（确定性排序 `-NaN < -Inf < ... < -0.0 < +0.0 < ... < +Inf < +NaN`）。 |
| 取整与符号 | `floor()`、`ceil()`、`trunc()`、`round()`、`abs()`、`signum()`、`copysign(self, sign)` | 基础舍入与符号操作。 |
| 三角与双曲 | `sin` / `cos` / `tan` / `asin` / `acos` / `atan` / `atan2(self, x)`、`sinh` / `cosh` / `tanh` / `asinh` / `acosh` / `atanh` | 标准初等超越函数。 |
| 指数、对数与幂 | `exp` / `exp2` / `expm1`、`ln` / `log` / `log2` / `log10` / `log1p`、`sqrt` / `cbrt` / `pow` / `powf` / `hypot` / `fma(m, a)` | 包含精确小值偏移函数（`expm1`/`log1p`）与硬件融合乘加 `fma`。 |
| 区间与插值 | `min` / `min_num` / `max` / `max_num`、`clamp(lower, upper)`、`lerp(other, t)`、`midpoint(other)`、`is_close(other, rel_tol, abs_tol) -> bool` | `min_num`/`max_num` 在一侧为 `NaN` 时返回另一侧有效数字；另有 `next_up`/`next_down`/`nextafter`/`frexp`/`ldexp`/`scalbn`/`div_euclid`/`rem_euclid`。 |

> 同时提供独立函数：`abs_f64`、`min_f64`、`max_f64`、`is_nan`、`is_inf`、`total_cmp_f64`（均标注 `@pure @no_alloc`）。

### 2. 整数算术与 `BitOps`（全部 `@pure @no_alloc`）

| 签名 | 说明 |
| --- | --- |
| `abs_i64(v: i64)` / `abs(v: i64)` / `saturating_abs(v: i64) -> i64` | 饱和绝对值：对 `i64::MIN` 返回 `i64::MAX`（`9223372036854775807`）而不会溢出陷阱。 |
| `checked_abs(v: i64) -> Option[i64]` / `unsigned_abs(v: i64) -> u64` | 检查溢出版与无损转 `u64` 绝对值。 |
| `min_i64` / `max_i64` / `clamp_i64`（及别名 `min`、`max`、`clamp`） | 经 `@proves` 证明的总序上下界与区间投影。 |
| `gcd_i64` / `gcd(a: i64, b: i64) -> u64`、`lcm(a: i64, b: i64) -> Option[u64]` | 欧几里得最大公约数与溢出检查最小公倍数。 |
| `ilog2(value: u64) -> Option[u32]` / `isqrt(value: u64) -> u64` | 整数以 2 为底对数（`0` 返回 `None`）与向下取整平方根。 |
| `div_ceil(a: i64, b: i64)` / `div_euclid(a: i64, b: i64)` / `rem_euclid(a: i64, b: i64)` / `midpoint(a: i64, b: i64)` | 向上整除、欧几里得带余除法（余数恒非负）与无溢出中点计算。 |
| `x.leading_zeros()` / `trailing_zeros()` / `count_ones()` / `reverse_bits()` / `swap_bytes()` | `BitOps` trait 方法，覆盖 `u32`、`i32`、`u64`、`i64`。 |

### 3. `BigUint` 与 `BigInt`（`@experimental`）

| 签名 | 效应与所有权说明 |
| --- | --- |
| `BigUint.new(v: u64)` / `zero()` / `one()` / `from_u64(v: u64)`<br/>`BigInt.new(v: i64)` / `from_u64(v: u64)` / `from_i64(v: i64)` | 全部 `@no_alloc`（直接落入 `[4]u32` 内联小缓冲）。 |
| `from_str(text: String)` / `from_hex(text: String) -> Result[Self, BigIntErr]` | 解析十进制或十六进制字符串；输出用 `to_str(self)` / `to_hex(self)`。 |
| `clone(self)` / `release(self) -> void` | 显式深拷贝与释放堆上大数存储（小整数内联时 `release` 安全空转）。 |
| `add` / `sub` / `mul` / `div_rem` / `mod` / `shl` / `shr` / `bit_and` / `bit_or` / `bit_xor` / `bit_not` | 完整四则与位运算（`BigUint.sub` 在被减数小于减数时返回 `Err(BigIntErr.Underflow)`，除数为 0 返回 `DivisionByZero`）。 |
| `mod_pow(exponent, modulus)` / `mod_pow_ct(exponent: []u32, modulus)` | 普通模幂与**常时间（Constant-time）蒙哥马利/滑窗模幂**（适合密码学防侧信道场景）。 |

---

## 实战代码范例

### 范例 1：`total_cmp` 确定性浮点排序与饱和整数计算

```kova
package demo.math_scalar

import std.collections.{Vec}
import std.math.{FloatMath, div_ceil, midpoint}

pub fn sort_and_summarize(mut samples: Vec[f64], bucket_count: i64, total_items: i64) -> i64 {
    // 使用 IEEE-754 全序 total_cmp 安全排序（即使包含 -0.0 或 NaN 也确定性收敛）
    samples.sort_by_no_suspend(|a, b| a.total_cmp(b) < 0)

    let per_bucket = div_ceil(total_items, bucket_count)
    return midpoint(per_bucket, total_items)
}
```

### 范例 2：使用 `BigInt` 执行大数模幂并安全释放

```kova
@allow(experimental, reason: "使用 std.math.BigInt 执行大整数模幂")
package demo.math_bigint

import std.math.{BigInt, BigIntErr, BigUint}

pub fn rsa_toy_modexp(base_str: String, exp_u64: u64, mod_str: String) -> Result[String, BigIntErr] {
    let base = BigUint.from_str(base_str)?
    defer base.release()
    let exp = BigUint.from_u64(exp_u64)
    defer exp.release()
    let modulus = BigUint.from_str(mod_str)?
    defer modulus.release()

    let res = base.mod_pow(exp, modulus)?
    defer res.release()
    return Ok(res.to_str())
}
```

---

## 工程注意事项与常见陷阱

1. **`BigInt` / `BigUint` 的释放方法名是 `release(self)`**：不同于容器的 `destroy(move self)`，大整数使用 `release(self)`；超过 128 位（4 个 `u32` limb）的大数会分配堆存储，请务必配对 `defer x.release()`。
2. **浮点 `min`/`max` 与 `min_num`/`max_num` 的差异**：按 IEEE-754-2019，`min`/`max` 会传播 `NaN`；若希望跳过 `NaN` 保留有效数值，请使用 `min_num` / `max_num`。
3. **带符号最小值的绝对值**：`abs_i64(i64::MIN)` 饱和返回 `i64::MAX`；如果你的算法不能容忍饱和精度损失，请改用 `checked_abs(v)`（对 `MIN` 返回 `None`）或 `unsigned_abs(v) -> u64`。
