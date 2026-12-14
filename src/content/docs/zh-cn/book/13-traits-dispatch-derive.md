---
title: "第 13 章：Trait、派发模型与 @derive"
description: "理解 Kova 的 Trait 声明与关联类型、禁止默认方法体的可审计铁律（E0723）、[T: Trait] 静态派发与 dyn Trait 胖指针动态派发对比，以及 @derive 的确定性展开。"
sidebar:
  label: "13　Trait、派发与 @derive"
  order: 13
---

## 13.1 契约导言

Kova 没有面向对象类继承，而是通过 `trait` 表达行为契约，通过 `impl Trait for Type` 为具体类型绑定实现。与主流语言不同的是，Kova **永久禁止 `trait` 包含默认方法体（`E0723`）**：每一个实现块必须完整列出所有方法，让人类工程师与 AI Agent 打开一处 `impl` 即可看到该类型行为的全部真相；而对于结构机械的通用能力，则由 `@derive(...)` 在编译期确定性展开。

---

## 13.2 痛点现场：隐形继承链与“去哪找方法实现”

在允许接口或父类携带默认方法实现的语言里，大型代码库常出现以下阅读与维护黑洞：

- 你打开 `impl Codec for FrameV2`，里面只写了 1 个方法，另外 4 个方法继承自某个 `trait Codec` 的默认实现，而其中 1 个又回调了第 3 个被重写的钩子方法。
- 上游维护者某天顺手修改了 Trait 默认方法体的边界条件，所有“没显式覆盖该方法”的下游实现集体静默改变行为，代码审查与局部 Diff 根本看不出受影响面。

Kova 选择彻底切断这条隐式链路：**要么显式写出转发调用，要么由确定性 `@derive` 生成**。

---

## 13.3 最小可运行真相

下面示例展示了带关联类型的 `trait`、显式辅助函数复用、`[T: Trait]` 静态派发、`dyn Trait` 动态派发与 `@derive` 的协同工作：

```kova
package example.traits_dispatch

import std.fmt.{println}

pub trait Measurable {
    fn byte_cost(self) -> i64
    fn label(self) -> String
}

pub trait Decoder {
    type Output
    fn decode(self, raw: []u8) -> Option[Self.Output]
}

// 共享逻辑写成普通纯函数，而非隐藏在 trait 默认方法里
@pure
@no_alloc
@no_suspend
fn framed_cost(payload_bytes: i64, header_bytes: i64) -> i64 {
    return payload_bytes + header_bytes
}

@derive(Eq, Debug)
pub struct MetricPacket {
    pub id: i64,
    pub bytes: i64,
}

impl Measurable for MetricPacket {
    fn byte_cost(self) -> i64 {
        return framed_cost(self.bytes, 16)
    }

    fn label(self) -> String {
        return "metric"
    }
}

pub struct AlertEvent {
    pub code: i64,
}

impl Measurable for AlertEvent {
    fn byte_cost(self) -> i64 {
        return framed_cost(8, 16)
    }

    fn label(self) -> String {
        return "alert"
    }
}

// 静态派发：编译器按具体类型单态化，可完全内联
@no_alloc
fn cost_static[T: Measurable](item: T) -> i64 {
    return item.byte_cost()
}

// 动态派发：通过双字胖指针（数据指针 + vtable）擦除具体类型
fn cost_dynamic(item: dyn Measurable) -> i64 {
    return item.byte_cost()
}

@io
pub fn main() -> i64 {
    let p = MetricPacket { id: 1, bytes: 64 }
    let a = AlertEvent { code: 503 }

    let s = cost_static(p)
    let d1 = cost_dynamic(p)
    let d2 = cost_dynamic(a)
    println(f"static={s} dyn_p={d1} dyn_a={d2} pkt={p:?}")
    return 0
}
```

几点核心细节：
- `impl Decoder for ...` 必须显式绑定 `type Output = ...`，否则触发 `E0722`。
- 静态派发 `cost_static(p)` 无虚表开销；动态派发 `cost_dynamic(a)` 直接把栈值（或 `new` 出的托管引用）转为 `dyn Measurable` 胖指针，无需额外手动装箱。
- `@derive(Eq, Debug)` 自动生成结构相等比较与 `debug_str`（支撑 `f"{p:?}"` 插值）。

---

## 13.4 故意触发编译器拒绝：`E0723` 与 `kova explain`

如果你习惯其他语言，在 `trait` 中写了一个带大括号 `{ ... }` 的默认方法，或是在 `impl Trait for Type` 中漏写了其中一个方法：

```kova
package example.trait_reject

pub trait Encoder {
    fn encode_len(self) -> i64
    fn tag(self) -> i64
}

pub struct RawFrame {
    pub size: i64,
}

impl Encoder for RawFrame {
    fn encode_len(self) -> i64 {
        return self.size
    }
    // 漏写了 fn tag(self) -> i64
}
```

编译器立刻以 `E0723` 拦截：

```text
error[E0723]: missing required trait method `tag` in `impl Encoder for RawFrame`
  --> src/main.kova:12:1
   |
12 | impl Encoder for RawFrame {
   | ^^^^^^^^^^^^^^^^^^^^^^^^^ `tag` is declared in `Encoder` and must be implemented explicitly (Kova forbids default trait method bodies)
```

使用 `kova explain` 查看规则与相关约束：

```sh
kova explain E0723
```

除了禁止默认方法体（`E0723`），Kova 同样强制执行**孤儿规则（`E0720`）**：你不能为外部包定义的 Type 实现外部包定义的 Trait——必须在当前包拥有 `Type` 或拥有 `Trait` 二者之一，从而保证全工程 Trait 实现集合的全局一致性与零重叠冲突（`E0721`）。

---

## 13.5 心智模型与边界：静态派发、胖指针与核心 Trait

### 派发机制的底层对比

```text
静态派发 [T: Measurable]:
  调用方 ──(直接静态 call / 内联)──▶ MetricPacket.byte_cost()

动态派发 dyn Measurable (双字胖指针):
  [ data_ptr | vtable_ptr ]
       │            │
       │            └──▶ [ drop/size | byte_cost_fn | label_fn ]
       └────────────────▶ MetricPacket { id: 1, bytes: 64 }
```

- **`[T: Trait]` 静态派发**：零虚表开销，支持 `@no_alloc`、`@pure` 内联优化，但在容器或异构回调边界会产生多份实例化代码。
- **`dyn Trait` 动态派发**：编译期只生成一份函数体，支持把 `MetricPacket` 和 `AlertEvent` 统一传给同一个接口边界（如日志 Sink、插件句柄或 `std.mem.MemManager` 策略代理）。注意：`dyn Trait` 仅保留 Trait 声明的方法与关联类型契约，无法在运行期随意向下转型回未知具体类型。
- **封闭集合优先用 `enum` + `match`**：当实现类型是封闭且有限的（例如协议帧类型、领域错误），`enum` 比 `dyn Trait` 更紧凑、无间接跳转，并享受编译器穷尽性检查。

### 标准库核心 Trait 与 `@derive` 配方

| 类别 | 核心名称 | 用途与约束 |
| --- | --- | --- |
| **字节流 I/O** | `std.io.Reader` / `Writer` | 面向 `[]mut u8` / `[]u8` 切片的零分配流式契约 |
| **错误与并发** | `std.err.ErrorDisplay` / `std.task.TaskManager` | 统一错误展示与任务调度器抽象 |
| **内存契约** | `std.collections.BufferManager` / `std.mem.MemManager` | 为 `Vec.new_in(mgr)` 等容器注入作用域内存管理器 |
| **通用 `@derive`** | `Eq`、`Hash`、`Clone`、`Debug`、`Display`、`Json` | 确定性按字段生成方法；与手写同名方法冲突报 `E0825`，递归闭环报 `E0826` |
| **布局见证 `@derive`** | `BitwiseCopy`、`AnyBitPattern`、`NoPadding` | 编译期内存布局安全见证（`AnyBitPattern` 须配合 `@repr(.c)`，否则报 `E0946`） |

---

## 13.6 权衡：Do vs Avoid

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **复用默认行为** | 抽成独立的辅助函数，在各个 `impl` 里显式一行转发 | 期待语言支持“trait 默认方法体”隐式继承 |
| **热循环与细粒度算子** | 使用 `[T: Trait]` 静态派发，配合 `@no_alloc` 内联执行 | 在每字节解析或哈希热循环里使用 `dyn Trait` 阻止内联 |
| **跨模块接口与插件** | 使用 `dyn Trait` 隔离实现细节，防止泛型传染触发级联重编译 | 把底层实现类型作为泛型参数一路暴露到所有上层接口 |
| **有限多态分支** | 用 `enum` + `match` 穷尽分支 | 对 3 个已知内部变体硬套 `dyn Trait` 虚表 |
| **常规样板方法** | 用 `@derive(Eq, Hash, Debug)` 交由编译器确定性生成 | 手工复制冗长的逐字段相等/哈希比较逻辑 |

---

## 13.7 极简小结与微验证题

- `trait` 仅声明方法签名与 `type` 关联类型，禁止默认方法体（`E0723`）；所有实现均可在单个 `impl` 块内完整审计。
- 性能关键路径用 `[T: Trait]` 单态化，异构边界与减缓泛型膨胀用 `dyn Trait` 双字胖指针，封闭变体集合用 `enum`。
- `@derive(...)` 提供可审计的确定性代码生成，并与手写方法冲突检测（`E0825`）配合。

**微验证题**

1. 如果 5 个结构体都需要一个几乎一样的 `summary(self) -> String` 方法，Kova 禁止 `trait` 默认方法体后，推荐如何避免重复代码同时保持可读性？
2. 为什么在跨包日志回调或 `MemPolicy` 策略边界上使用 `dyn Trait` 比 `[T: Trait]` 更有利于增量编译速度？

<details>
<summary>参考解答要点</summary>

1. 提取一个普通辅助函数（例如 `format_summary(name: String, score: i64) -> String`），并在 5 个 `impl` 块内显式调用转发。读代码时一眼即可确定调用路径与传入字段，毫无隐藏继承。
2. `[T: Trait]` 会把泛型体暴露到调用方包并在每次新增具体类型时重新单态化；而 `dyn Trait` 固定了双字胖指针 ABI 边界，调用方只需针对统一接口编译一次，新增实现类型不会触发调用方重编译。

</details>
