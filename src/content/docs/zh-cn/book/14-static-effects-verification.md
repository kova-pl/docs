---
title: "第 14 章：静态效应与渐进式验证"
description: "掌握 Kova 的渐进式验证路径：从单元测试与 @must_use，到 @pure/@no_alloc/@no_suspend/@io 静态效应沿调用链传播，再到前置/后置契约规约。"
sidebar:
  label: "14　静态效应与渐进式验证"
  order: 14
---

## 14.1 契约导言

Kova 遵循**渐进式验证（Progressive Verification）**哲学：原型阶段你可以像写普通脚本一样只写 `fn` 与 `@test`，不背任何形式化包袱；一旦模块进入热路径或关键核心，便能逐级收紧静态担保——先用 `@must_use` 堵住返回值忽略，再用 `@pure`、`@no_alloc`、`@no_suspend`、`@io` 锁定调用链效应边界，最后在关键算法上叠加 `@requires` / `@ensures` 等契约规约。所有约束均由编译器沿调用图逐层静态证明，而不是停留在过时的注释里。

---

## 14.2 痛点现场：注释里的承诺如何腐烂

假设团队有一条核心承诺：“数据包校验函数 `verify_frame` 绝对不会在热路径分配堆内存，也不会打印日志或挂起”。半年后，某位同事或 AI 助手在它调用的第三层辅助函数里顺手加了一句 `Vec.push` 或 `println`。因为承诺只写在文档注释里，代码照常通过编译，直到压测或线上尾延迟毛刺爆发才被发现。

问题的本质是：**没有机器可验证的效应传播边界，局部修改就会悄悄破坏全局不变量。**

---

## 14.3 最小可运行真相：三层渐进收紧

下面展示一个校验模块如何从基础核心一步步收紧为可静态审计的纯计算内核与 `@io` 外壳：

```kova
package example.effects_verify

import std.fmt.{println}

// 第一层：@must_use 确保调用方不可静默忽略校验结果（否则触发 W0109）
@must_use("must inspect frame verification result")
pub enum FrameStatus {
    Valid,
    BadChecksum,
}

// 第二层：纯核心内核 —— 编译器沿全部被调函数静态证明无副作用、无堆分配、不挂起
@pure
@no_alloc
@no_suspend
@requires(expr: "bytes.len() >= 4")
pub fn verify_xor_checksum(bytes: []u8) -> FrameStatus {
    if bytes.len() < 4 {
        return FrameStatus.BadChecksum
    }
    let mut acc: u8 = 0
    for b in bytes {
        acc = acc ^ b
    }
    if acc == 0 {
        return FrameStatus.Valid
    }
    return FrameStatus.BadChecksum
}

// 高阶回调也能携带效应约束：保证传入的访问器在迭代期间绝不分配堆内存
@no_alloc
@no_suspend
pub fn scan_chunks(data: []u8, on_byte: @no_alloc @no_suspend fn(u8) -> void) -> void {
    for b in data {
        on_byte(b)
    }
}

// 第三层：显式声明 I/O 边界的外壳函数（与 @pure 互斥）
@io
fn report_frame(status: FrameStatus) -> void {
    match status {
        FrameStatus.Valid => println("frame valid"),
        FrameStatus.BadChecksum => println("frame rejected"),
    }
}

fn main() {
    let frame: [4]u8 = [0x10, 0x20, 0x30, 0x00]
    let status = verify_xor_checksum(frame[0..4])
    report_frame(status)
}
```

运行 `kova fmt` 时，编译器会自动把函数上的效应注解规范化为固定顺序：**`@pure` → `@no_alloc` → `@no_suspend` → `@io`**。

---

## 14.4 故意触发编译器拒绝：`E0219` 与 `kova explain`

一旦在 `@no_alloc`（或 `@pure`）调用链深处不小心引入堆分配或副作用，编译器不会容忍它溜过构建。例如，在 `@no_alloc` 辅助链中偷偷调用了会申请堆内存的 `Vec[u8].with_capacity`：

```kova
package example.effect_reject

import std.collections.{Vec}

fn alloc_scratch(n: usize) -> usize {
    let mut v = Vec[u8].with_capacity(n)
    defer v.destroy()
    return v.len()
}

@no_alloc
@no_suspend
pub fn fast_digest(len: usize) -> usize {
    return alloc_scratch(len)
}
```

编译器沿调用图穿透检查后，精准给出违反链路：

```text
error[E0219]: `@no_alloc` function `fast_digest` may allocate on the heap
  --> src/main.kova:13:12
   |
13 |     return alloc_scratch(len)
   |            ^^^^^^^^^^^^^^^^^^ calls `alloc_scratch` which performs heap allocation via `Vec.with_capacity`
```

在命令行或 Agent 工作流中，你可以直接用 `kova explain` 与追踪标志定位整条传播链：

```sh
kova explain E0219
kova check src/main.kova --format=agent --explain-trace=E0219
```

类似地：
- 在 `@pure` 函数中执行外部 I/O 或可变全局副作用会报 **`E0209`**（同时写 `@pure` 与 `@io` 注解则报 **`E0802`**）。
- 在 `@no_suspend` 函数中调用可能挂起让出的操作（如等待 `Channel` 或阻塞网络读）会报 **`E0220`**。
- 忽略 `@must_use` 返回值会触发 **`W0109`**（在 `--preset=agent` 中默认升级为编译阻断错误）。

---

## 14.5 心智模型与边界：效应格与渐进验证阶梯

### 渐进式验证的四级阶梯

| 阶梯 | 投入成本 | 工具 / 注解 | 静态担保的内容 |
| --- | --- | --- | --- |
| **L1：快速原型** | 零注解 | `@test("...")` + `Result` `?` | 基本逻辑正确性与显式错误路径 |
| **L2：调用方纪律** | 局部标注 | `@must_use("...")`、`@deny(must_use)` | 关键状态/令牌返回值不被静默丢弃 |
| **L3：效应防火墙** | 边界标注 | `@pure`、`@no_alloc`、`@no_suspend`、`@io` | 沿调用图传递证明：热路径零分配、纯内核无 I/O、持锁区不挂起 |
| **L4：契约与规约** | 算法关键点 | `@requires`、`@ensures`、`@loop_invariant`、`@complexity` | 数学前置/后置条件与时间/分配复杂度边界 |

### 效应传播规则

```text
调用方标注了效应约束 ──▶ 被调函数必须满足“至少同样严格”的契约
  @pure       禁止调用 @io 或修改外部状态（E0209）
  @no_alloc   禁止调用任何可能分配堆内存的函数（E0219）
  @no_suspend 禁止调用任何可能协作挂起的函数（E0220）
```

注意两条关键设计边界：
1. **默认态是务实的**：不写注解的普通 `fn` 允许分配内存、允许挂起，避免在业务编排层强行铺满注解噪音；只有“需要被证明绝对不越界”的内核函数与回调类型才标注 `@pure` / `@no_alloc` / `@no_suspend`。
2. **18 个公开注解的严格预算**：Kova 将应用源码可用的内置 `@` 注解严格冻结在恰好 **18 个**，防止语言演变成黑盒注解迷宫。完整 18 个公开注解的合法目标、参数语法与冲突矩阵，请参阅 [权威参考：全部 18 个公开 @ 注解](../reference/02-annotations/)；若需要清理旧版或治理告警，使用 `@allow(<rule>, reason: "...")`（缺 `reason:` 报 `E0805`）或 `@expect(<rule>, reason: "...")`。

---

## 14.6 权衡：Do vs Avoid

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **架构分层** | 将业务拆为 `@pure @no_alloc` 计算内核 + `@io` 外壳调度 | 把打印日志、读文件与核心状态转移混写在同一个大函数里 |
| **高阶回调** | 热路径回调参数显式写 `@no_alloc fn(...)` 或 `@no_suspend fn(...)` | 用无约束 `fn(...)` 接收回调，导致调用链无法向上推导 `@no_alloc` |
| **告警治理** | 确需豁免告警时写 `@expect(rule, reason: "...")` 自动防陈旧 | 无差别全局屏蔽 Lint，或尝试用 `@allow` 豁免硬错误 `E0xxx`（报 `E0807`） |
| **逐步收紧** | 利用 `kova lint` 提示的 `W1203` / `W1204` 顺手给叶子函数补 `@pure` / `@no_alloc` | 在第一天写原型时就强行给每个业务胶水函数标满契约注解 |

---

## 14.7 极简小结与微验证题

- Kova 用 `@pure`、`@no_alloc`、`@no_suspend`、`@io` 将口头架构承诺转为编译器沿调用链静态核验的硬契约（`E0209` / `E0219` / `E0220`）。
- 渐进式验证让你先用 `@test` 和 `Result` 快速落地，再按需在关键路径加注 `@must_use`、静态效应与规约契约。

**微验证题**

1. 为什么在 Kova 中 `@pure` 与 `@io` 互斥（`E0802`），而 `@pure` 与 `@no_alloc` 可以共存？
2. 如果函数 `outer` 标注了 `@no_alloc`，它接收一个参数 `cb: fn(i64) -> i64` 并在函数体内调用 `cb(1)`，编译器会通过吗？为什么？

<details>
<summary>参考解答要点</summary>

1. `@pure` 保证函数无可观测副作用（不能做 I/O），而 `@io` 声明函数执行外部 I/O，二者语义直接矛盾（`E0802`）。`@no_alloc` 只限制堆内存分配，纯计算函数完全可以同时做到零堆分配，因此常组合为 `@pure @no_alloc @no_suspend`。
2. 不会通过（报 `E0219`）。普通函数类型 `fn(i64) -> i64` 允许调用方传入会分配堆内存的闭包；必须将形参类型显式收紧为 `cb: @no_alloc fn(i64) -> i64`。

</details>
