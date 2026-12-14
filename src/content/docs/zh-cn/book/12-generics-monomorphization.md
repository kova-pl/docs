---
title: "第 12 章：泛型与单态化"
description: "掌握 Kova 的方括号泛型语法 [T]、const N: usize 常量泛型、Trait 约束边界，以及编译期单态化对二进制体积与编译速度的精确影响。"
sidebar:
  label: "12　泛型与单态化"
  order: 12
---

## 12.1 契约导言

泛型让一份算法或数据结构代码在编译期安全地适配多种具体类型，而无需运行期装箱、类型擦除或动态派发开销。Kova 统一使用方括号 `[...]` 声明与实例化泛型参数，并支持基于 `const N: usize` 的编译期常量泛型：每个被实际调用的具体类型组合都在编译期**单态化（Monomorphization）**为独立机器码，以可控的代码体积换取零间接跳转、可内联、可 `@no_alloc` 的系统级执行效率。

---

## 12.2 痛点现场：复制粘贴与失控的堆分配

在缺少参数化抽象的底层代码里，开发者往往陷入两种低效境地：

1. **按类型复制粘贴**：为 `i64`、`u32` 和 `PacketHeader` 各写一套几乎相同的环形队列或交换逻辑；一处边界条件修复漏改了另外两份，埋下越界漏洞。
2. **用运行期多态或统一堆分配兜底**：把所有元素强行转为通用指针并塞进堆容器，结果一个简单的定长栈缓冲也被迫引入堆分配，无法通过热路径的 `@no_alloc` 审查。

你需要的是**编译期参数化**，并且连缓冲区长度 `N` 也能作为类型签名的一部分在栈上静态锁定。

---

## 12.3 最小可运行真相

Kova 将类型参数、Trait 约束与常量参数统一放在方括号 `[...]` 中，彻底消除尖括号 `<...>` 与比较运算符的词法歧义：

```kova
package example.generics_ring

import std.fmt.{println}

// 1. 泛型结构体 + 常量泛型：完全内联在栈上，零堆分配
pub struct FixedRing[T, const N: usize] {
    slots: [N]T,
    head: usize,
    count: usize,
}

impl[T, const N: usize] FixedRing[T, N] {
    @pure
    @no_alloc
    @no_suspend
    pub fn from_fill(seed: T) -> FixedRing[T, N] {
        return FixedRing[T, N] {
            slots: [seed; N],
            head: 0,
            count: 0,
        }
    }

    @no_alloc
    @no_suspend
    pub fn push_overwrite(mut self, val: T) -> void {
        if N == 0 {
            return
        }
        let idx = (self.head + self.count) % N
        if self.count < N {
            self.slots[idx] = val
            self.count += 1
        } else {
            self.slots[self.head] = val
            self.head = (self.head + 1) % N
        }
    }

    @pure
    @no_alloc
    @no_suspend
    pub fn capacity(self) -> usize {
        return N
    }
}

// 2. 泛型自由函数：支持实参类型推导与显式 [T] 实例化
@pure
@no_alloc
@no_suspend
pub fn pick_first[T](a: T, _b: T) -> T {
    return a
}

@io
pub fn main() -> i64 {
    let mut ring = FixedRing[i64, 4].from_fill(0)
    ring.push_overwrite(10)
    ring.push_overwrite(20)

    let inferred = pick_first("kova", "rust")
    let explicit = pick_first[u32](7, 9)
    println(f"cap={ring.capacity()} first={inferred} explicit={explicit}")
    return 0
}
```

关键语法规则一览：
- **定长数组长度在前**：`[N]T`（如 `[4]u8`、`[N]T`），与切片 `[]T` / `[]mut T` 共享前缀风格。
- **`impl` 头重复声明形参**：`impl[T, const N: usize] FixedRing[T, N]`，先在 `impl[...]` 引入形参，再应用到目标类型。
- **无需 Turbofish**：显式指定类型参数直接写 `pick_first[u32](7, 9)`，与数组下标根据上下文文法清晰区分。

---

## 12.4 故意触发编译器拒绝：`E0870` / `E0913` 与 `kova explain`

泛型不是无约束的模板文本替换。Kova 在泛型**定义处**立即检查语法与契约，而不是等到某个调用方实例化时才爆出几十层展开错误。例如，当我们试图把一个运行期变量传给 `const N: usize` 位置，或缺少 Trait 约束时：

```kova
package example.generic_reject

pub fn make_buffer[const N: usize]() -> [N]u8 {
    return [builtin.truncate[u8](0); N]
}

pub fn bad_call(runtime_len: usize) -> void {
    // 错误：const N: usize 必须是编译期常量表达式
    let _buf = make_buffer[runtime_len]()
}
```

编译器在定义检查阶段直接拒绝：

```text
error[E0870]: const generic argument must be a compile-time constant expression
 --> src/main.kova:9:28
  |
9 |     let _buf = make_buffer[runtime_len]()
  |                            ^^^^^^^^^^^ runtime variable cannot satisfy `const N: usize`
```

同时，如果泛型函数内部对类型 `T` 调用了未在约束中声明的方法（如直接调用 `x.score()` 而未写 `[T: Scoreable]`），则会触发 `E0913`（泛型参数未满足 Trait 约束）。遇到诊断码时，直接运行：

```sh
kova explain E0870
kova explain E0913
```

修复方式非常明确：常量泛型参数必须来自字面量、`const` 常量、其他 `const N` 形参或 `comptime fn` 返回值；若长度仅在运行期可知，请改用切片 `[]u8` 或 `Vec[u8]`（搭配 `ArenaMgr`）。

---

## 12.5 心智模型与边界：单态化与二进制体积

理解 Kova 泛型性能与编译开销的钥匙是**单态化流水线**：

```text
源代码: fn sort[T: Ord](dst: []mut T)
          │
          ├──▶ 调用 sort[i64](...)    ──▶ 生成机器码 sort__i64    (完全内联比较指令)
          ├──▶ 调用 sort[u32](...)    ──▶ 生成机器码 sort__u32    (完全内联比较指令)
          └──▶ 调用 sort[Order](...)  ──▶ 生成机器码 sort__Order  (各自特化栈帧布局)
```

每出现一组新的 `(T, const N)` 实例，编译器后端就会为其生成一份独立代码与符号：

1. **为什么快**：单态化消除了一切参数类型不确定性——编译器知道 `T` 的精确字节大小、对齐方式与字段偏移，能够把泛型容器展开为紧凑的连续寄存器与栈操作，并在 `@no_alloc` / `@no_suspend` 分析中逐一精确验证每个实例。
2. **体积与编译期边界**：如果一个包含 200 行复杂逻辑的函数带有 `[A, B, C, const N: usize]` 四个泛型参数，并在工程中被 30 种不同组合调用，后端就需要优化并输出 30 份机器码，这会显著拉长 LLVM 代码生成时间并扩大指令缓存（I-Cache）压力。
3. **跨模块与单态化瘦身技巧**：把**不依赖具体类型 `T` 的重逻辑**（例如基于字节偏移、切片长度、状态机流转的代码）抽成非泛型辅助函数，只让外层极薄的泛型壳负责类型转换与边界转发——这正是标准库 `Vec[T]` 与 `ArrayVec[T, N]` 保持轻量编译时间的核心手法。

---

## 12.6 权衡：Do vs Avoid

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **热路径定长缓冲** | 用 `FixedRing[T, const N: usize]` 或 `ArrayVec[T, N]` 在栈上锁定容量上限 | 把固定小上限强行放到堆分配容器里，丧失 `@no_alloc` 资格 |
| **多常量配置** | 只把影响内存布局或循环边界的维度设为 `const N: usize` | 为每个微小数值差异（如 `N=1..100`）实例化重型泛型函数导致代码膨胀 |
| **泛型体瘦身** | 将与 `T` 无关的逻辑下沉为非泛型内部函数，外层泛型只做薄包装 | 把数百行协议解析/日志逻辑全塞进大泛型函数体内 |
| **Trait 约束** | 在 `[T: Trait]` 上只写最小必要约束，保持接口清晰 | 过度堆砌无关约束，或指望“不写约束也能鸭子类型调用” |
| **异构集合** | 需要混合存储多种具体类型时改用下一章的 `dyn Trait` 或 `enum` | 强行用嵌套泛型组合去模拟异构列表 |

---

## 12.7 极简小结与微验证题

- Kova 使用方括号 `[T, const N: usize]` 统一表达类型泛型与常量泛型；定长数组写作 `[N]T`。
- 泛型在定义点完成契约检查，在实例化点单态化为零开销特化代码；分离泛型薄壳与非泛型内核可有效控制二进制体积与编译耗时。

**微验证题**

1. 为什么在 Kova 中 `FixedRing[u8, 64]` 与 `FixedRing[u8, 128]` 属于两个完全不同的类型，且不能直接互相赋值？
2. 当一个泛型函数同时有类型参数 `T` 和常量参数 `const N: usize`，在哪些场景下应该用 `[]T` 切片参数替代 `const N` 以防止单态化膨胀？

<details>
<summary>参考解答要点</summary>

1. `const N: usize` 参与类型签名与单态化展开，二者的内存布局（`[64]u8` vs `[128]u8`）大小不同，属于独立的静态类型。
2. 当函数逻辑只关心元素长度而不依赖栈内联定长布局时（例如求和、校验、序列化遍历），接收 `[]T` 或 `[]mut T` 切片只需按 `T` 单态化一次，不会随数组长度 `N` 爆炸产生多份机器码。

</details>
