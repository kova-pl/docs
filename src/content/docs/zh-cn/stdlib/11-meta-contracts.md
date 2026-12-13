---
title: "std.meta 与 std.contracts · 编译期反射与形式化契约"
description: "std.meta (@experimental) 编译期反射与 WireShape 线协议内省，以及 std.contracts 形式化规约注解、SMT 证明规格函数与仿真能力原语参考。"
sidebar:
  order: 12
---

`std.meta` 与 `std.contracts` 共同支撑 Kova「**编译期透明确定性**」与「**静态可证明契约**」两大工程支柱：
- **`std.meta`**（`@experimental`）：向用户代码与通用编解码库（如 `x.toml`、`x.yaml`、`x.csv`、`x.config`）开放零过程宏黑盒的编译期类型布局查询、字段反射循环数据源与方向化线协议视图 `WireShape`。
- **`std.contracts`**：定义 `@requires`、`@ensures`、`@loop_invariant`、`@decreases`、`@model_invariant`、`@proves`、`@assumes`、`@observes`、`@complexity`、`@trusted` 十大规约注解模式，承载标准库纯数学/字节/容器证明谓词，并提供仿真硬件能力原语 `std.contracts.sim_caps`。

> **导入与访问边界提示**：
> - `std.meta` 属于 `@experimental` 模块（触发 `W0113`，可用 `@allow(experimental, reason: "...")` 确认）：
>   ```kova
>   import std.meta
>   import std.meta.{WireShape}
>   ```
> - `std.contracts` 属于编译器/标准库契约底层包，普通应用代码直接导入内部契约包会触发 `E0925`；常规开发应直接使用语言内置注解（如 `@requires` / `@ensures` / `@complexity`）与 `kova inspect wire-shape` 工具。
> - 速查命令：`kova query std.meta --json`

---

## 一、`std.meta`：编译期反射与 `WireShape`

### 1. 核心类型

```kova
pub struct WireShape {
    pub direction: String,    // "serialize" 或 "deserialize"
    pub type_name: String,    // 类型名称
    pub kind: String,         // 如 "object"、"transparent"、"tagged_array"
    pub member_count: i64,    // 参与该方向线协议的公开成员数
    pub json: String,         // 完整契约 JSON（含 has_unreflected_members 等元数据）
}
```

### 2. 编译器内建反射查询原语（均在编译期求值）

| 查询原语 | 返回 / 行为 | 说明与约束 |
| --- | --- | --- |
| `meta.size_of[T]()` / `meta.align_of[T]()` | `i64`（字节） | 查询目标平台（含交叉编译目标）上具体类型 `T` 的精确大小与对齐。 |
| `meta.is_repr_c[T]()` / `meta.is_bitwise_copy_sound[T]()` / `meta.is_any_bit_pattern_sound[T]()` / `meta.has_no_padding[T]()` | `bool` | 编译期判定类型是否满足 C ABI 表示、按位复制、全位模式合法与零填充字节约束。 |
| `meta.fields(comptime T)` | 编译期循环数据源 | 只能用于 `comptime for` 或 `for` 编译期展开；必须显式写 `comptime T`（缺失报 `E0915`）。每个字段描述符暴露 `index`、`name`、`is_pub`、`offset_bytes`、`size_bytes`、`align_bytes`、`has_default`、`default_value`（跨包访问仅暴露 `pub` 字段）。 |
| `meta.serialize_shape[T]()` / `meta.deserialize_shape[T]()` | `WireShape` | 返回针对序列化（写）或反序列化（读）方向的线协议结构；`WireShape` 本身亦可直接作为 `comptime for` 迭代源，展开 `wire_name`、`aliases_json`、`sensitive`、`required`、`skipped`、`skip_serializing`、`flatten`、`omit_none`、`optional`、`custom_decoder`、`has_default`、`default_value`、`arity` 等只读成员属性。 |

### 3. 实战范例：编译期校验结构体布局与 JSON 线协议契约

```kova
@allow(experimental, reason: "使用 std.meta 在编译期校验二进制布局与线协议")
package demo.meta_inspect

import std.meta
import std.meta.{WireShape}

@repr(.c)
@derive(BitwiseCopy, AnyBitPattern, NoPadding)
pub struct FrameHeader {
    pub magic: u32,
    pub flags: u16,
    pub length: u16,
}

@derive(Json)
pub struct ServiceConfig {
    @json(rename: "listen_port", aliases: ["port"])
    pub port: i64 = 8080,
    @sensitive
    pub api_secret: String,
}

comptime fn check_header_layout() -> bool {
    return meta.size_of[FrameHeader]() == 8 &&
        meta.align_of[FrameHeader]() == 4 &&
        meta.has_no_padding[FrameHeader]()
}

comptime fn check_wire_contract() -> bool {
    let shape: WireShape = meta.deserialize_shape[ServiceConfig]()
    if shape.kind != "object" || shape.member_count != 2 { return false }
    for member in shape {
        if member.name == "api_secret" && !member.sensitive { return false }
    }
    return true
}

const LAYOUT_OK: bool = check_header_layout()
const WIRE_OK: bool = check_wire_contract()
```

---

## 二、`std.contracts`：形式化规约注解与验证底座

`std.contracts` 分为四个子模块，支撑编译器契约解析、SMT 验证义务提取以及仿真测试运行时的确定性能力注入。

### 1. 规约与验证注解（`std.contracts.math`）

| 注解 | 允许目标 | 字段 | 语义 |
| --- | --- | --- | --- |
| `@requires` | `.fn`（可重复） | `expr: String` | 函数前置条件表达式。 |
| `@ensures` | `.fn`（可重复） | `expr: String` | 函数后置条件表达式（支持 `result` 与 `old(...)`）。 |
| `@loop_invariant` | `.stmt`, `.fn`（可重复） | `expr: String` | 循环不变式断言。 |
| `@decreases` | `.stmt`, `.fn` | `measure: String` | 循环或递归的良基终止度量表达式。 |
| `@model_invariant` | `.struct`, `.fn`（可重复） | `expr: String` | 数据类型或模型状态不变式。 |
| `@proves` / `@assumes` | `.fn`, `.struct`, `.package`（可重复） | `fact: String` | 声明已证明的形式化事实或显式假设边界。 |
| `@observes` | `.fn`, `.struct`, `.package`（可重复） | `obligation: String` | 运行期/观测层面需监控的预算义务（如探测链长度或通道水位）。 |
| `@complexity` | `.fn` | `steps: String`、`max_allocs: i64 = 0` | 声明时间复杂度（如 `"O(1)"`）与单次调用最大允许堆分配次数。 |
| `@trusted` | `.fn` | `reason: String = ""` | 显式标记经人工审计受信任的边界函数。 |

### 2. 标准库纯规约谓词子包

- **`std.contracts.math`**：`spec_abs_i64_post`、`spec_min_i64_post`、`spec_max_i64_post`、`spec_min_f64_post`、`spec_max_f64_post`、`spec_min_f32_post`、`spec_max_f32_post`。
- **`std.contracts.bytes`**：`spec_bytes_slice_requires` / `ensures`、`spec_bytes_reserve_ensures`、`spec_wire_frame_range_valid`、`spec_bump_alloc_advance`、`spec_hpack_varint_accumulate`、`spec_utf8_canonical_scalar`、`spec_ipv4_canonical_idempotent`。
- **`std.contracts.collections`**：覆盖 `Vec` / `ArrayVec` / `SmallVec` 容量不变量、`SlotMap` 防 ABA 代际演进、`HashMap` 探测与 Rehash 双射、`RingBuf` 环形索引、`BTree` 节点分裂、并发锁/信号量/通道/协程帧回收以及 `KeyDependencies`（`ImmutableValue`、`MutableStorage`、`ExternalState`）和等价/哈希/全序代数律。

### 3. 仿真能力与 OOB 不变式快照（`std.contracts.sim_caps`）

| 名称 | 种类 | 核心成员 / 效应 | 说明 |
| --- | --- | --- | --- |
| `ClockCap` | `@repr(.transparent)` `struct` | `live()`、`from_sim_chaos(addr)`、`now_mono_ns(self) -> i64` | 单调时钟能力句柄（全方法 `@no_alloc @no_suspend`），支持在确定性仿真中注入可控时钟漂移。 |
| `RngCap` | `@repr(.transparent)` `struct` | `live()`、`from_sim_chaos(addr)`、`next_u64(self) -> u64` | 确定性随机数能力句柄（全方法 `@no_alloc @no_suspend`）。 |
| `InvariantFatalSnapshotV1` | `@repr(.c)` `struct` | `triggered`、`active_site_id`、`build_id_fold32`、`chaos_seed`、`transcript_hash`、`lhs_val`、`rhs_val` | 标量不变式违例时的零分配带外（OOB）共享内存故障快照。 |
| `check_scalar_invariant_oob` / `enforce_scalar_invariant_fatal` | `fn` | `@no_alloc @no_suspend` | 热路径标量不变式检测（单次比较 + 冷分支零堆分配）。 |

---

## 工程注意事项与常见陷阱

1. **避免在 `meta.fields(...)` 中遗漏 `comptime`**：编译器要求写为 `std.meta.fields(comptime MyStruct)`，省略 `comptime` 关键字会直接触发 `E0915`。
2. **用 `kova inspect wire-shape` 审计线协议变更**：对于标注 `@derive(Json)` 的公共数据结构，无需编写额外测试运行代码，直接在 CI 中运行 `kova inspect wire-shape src/config.kova --json` 即可导出完整的 `WireShape` 契约进行兼容比对。
3. **不要在应用源码中直接导入 `std.contracts`**：应用代码若 `import std.contracts.*` 会被编译器按内部包隔离规则拦截（`E0925`）；请在函数或结构体上直接使用语言已导出的 `@requires` / `@ensures` / `@complexity` 等注解，并通过 `kova check` 提取验证。
