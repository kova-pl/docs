---
title: "第 9 章：定长数组、切片与 ArenaMgr 内存管理"
description: "掌握 [N]T 定长数组、[]T/[]mut T 切片视图、容器显式容量契约与失败归还所有权，以及 ArenaMgr 的 O(1) 作用域批量分配与防逃逸规则。"
---

> **契约导言**
> - **工程矛盾**：按对象逐个 `malloc`/`destroy` 在高频解析与请求处理路径上会产生大量碎片与释放样板；而无限制使用动态容器隐式扩容，又会导致热路径尾延迟不可控，并在插入失败时意外丢弃 `@unique` 资源。Kova 通过 `[N]T`、借用切片 `[]T`/`[]mut T`、显式容量契约与作用域 `ArenaMgr` 将内存成本压平并静态锁定生命周期边界。
> - **前置依赖**：第 4 章仿射所有权与四态借用、第 7 章 `Result`/`?`、第 8 章 `defer`/`errdefer`/`destroy`。
> - **本章不变量**：定长数组前缀记法 `[N]T`；切片是不拥有内存的借用视图；`container.new()` 绝对 0 次分配；失败的可转移插入必须通过 `CapacityRejected[T]` 归还所有权；`ArenaMgr` 分配的对象与视图禁止逃逸出其作用域（`E0707`）。

---

## 1. 痛点现场：高频解析里的碎片化堆分配

设想一个服务每收到一次请求，就要解析几十行文本、生成十几个中间节点并做字节校验。如果全部用默认堆容器逐个申请、逐个 `destroy()`：
1. 每次小对象分配都走全局堆锁，推高尾延迟（Lint `W1201` `W_TAIL_ALLOC_IN_LOOP` 会专门警告循环内的无托管堆分配）；
2. `try_push(move unique_item)` 一旦在满容队列中只返回 `bool` 或错误码，调用方交出的 `@unique` 资源就地丢失；
3. 若为了省事把局部缓冲区引用传出请求函数，一旦底层的内存区销毁，外部立刻得到悬垂指针。

Kova 将内存组织成清晰的三层模型，让同一套上层算法在“零堆分配栈存储”“`ArenaMgr` 批量区”和“动态堆容器”之间自由切换。

---

## 2. 定长数组 `[N]T` 与切片视图 `[]T` / `[]mut T`

### 2.1 `[N]T`：长度在前的内联连续存储

Kova v0.5.0 定长数组写作 **`[N]T`**——长度 `N` 位于类型 `T` 之前（与切片 `[]T` 统一，**不是** Rust 的 `[T; N]`）。它直接内联在栈帧或外层结构体中，编译期已知大小，**零堆分配**：

```kova
let magic: [4]u8 = [0x4B, 0x4F, 0x56, 0x41]
let mut scratch: [256]u8 = [builtin.truncate[u8](0); 256]
let matrix: [2][3]f64 = [
    [1.0, 0.0, 0.0],
    [0.0, 1.0, 0.0],
]

let n = magic.len() // 4
scratch[0] = builtin.truncate[u8](0xFF)
```

所有下标访问 `arr[i]` 默认执行边界检查，防止静默越界读写。

### 2.2 `[]T` 与 `[]mut T`：零拷贝胖指针视图

切片是 `(ptr, len)` 胖指针视图。它**不拥有底层内存**，也不触发堆分配，仅在当前借用期间观察或原地修改一段连续内存：

```kova
let data: [6]i64 = [10, 20, 30, 40, 50, 60]
let head: []i64 = data[0..3]         // [10, 20, 30]
let all: []i64 = data[0..data.len()]
```

所有连续存储容器（`Vec[T]`、`ArrayVec[T, N]`、`SmallVec[T, N]`、`Bytes`）都暴露同一对零分配视图方法：
- `.as_slice() -> []T`：只读视图；
- `.as_mut_slice() -> []mut T`：独占可变视图。

**借用铁律**：当切片视图 `s` 仍处于活跃状态时，禁止对原容器执行会重新分配或释放内存的操作（如 `push`、`reserve`、`clear`、`destroy`）——否则底层缓冲搬迁会使 `s` 悬空，编译器会在编译期直接拒绝。

---

## 3. 最小可运行真相：三层策略、`ArenaMgr` 与两阶段零丢弃写入

下面这段完整测试代码串联了本章三项核心机制：
1. `ArenaMgr.new(budget)` + `with (mem: arena)` + `Vec.with_capacity_in(..., arena)` 的 **O(1) 批量回收**（注意先创建 `arena` 并登记 `defer arena.destroy()`，再创建绑定到它的 `Vec` 并登记 `defer scratch.destroy()`，由 LIFO 保证先拆容器再毁 Arena）；
2. `try_reserve` + `push_reserved` 两阶段模式：先预留逻辑容量，再执行零分配写入；
3. `CapacityRejected[T]` 在满容时把未消费的 `@unique` 元素完整退回调用方。

```kova
package demo.mem_arena

import std.collections.{CapacityRejected, CollectionErrorKind, Vec}
import std.collections.inline_vec.{ArrayVec}
import std.mem.{ArenaMgr}

struct ParsedLine {
    line_no: i64,
    byte_len: i64,
}

@unique
struct AuditToken {
    id: i64,
}

impl AuditToken {
    pub fn destroy(move self) -> void { }
}

// 1. ArenaMgr：单次请求/单文件作用域批量分配，结束时整块 O(1) 释放
fn sum_in_scoped_arena(count: i64) -> i64 {
    let arena = ArenaMgr.new(64 * 1024)
    defer arena.destroy() // 先登记：LIFO 保证最后才销毁 arena

    let mut scratch = Vec[i64].with_capacity_in(count, arena)
    defer scratch.destroy() // 后登记：先销毁 scratch，再销毁 arena

    let total = with (mem: arena) {
        let header = new ParsedLine { line_no: 1, byte_len: 12 }
        let mut i: i64 = 0
        while i < count {
            scratch.push(i + header.line_no)
            i += 1
        }
        let mut acc: i64 = 0
        for item in scratch.as_slice() {
            acc += item
        }
        acc
    }
    return total
}

// 2. 两阶段预留 + 满容归还 @unique 所有权
fn push_or_destroy(mut dst: Vec[AuditToken], move tok: AuditToken) -> bool {
    dst.try_push(move tok) catch rejected {
        // rejected.value 完整归还了未被消费的 tok，绝不会在失败时静默泄漏
        let CapacityRejected { kind: _, value } = move rejected
        value.destroy()
        return false
    }
    return true
}

@test("ArenaMgr computes sum and ArrayVec returns CapacityRejected on full")
fn test_arena_and_inline_capacity() -> void {
    assert_eq(sum_in_scoped_arena(4), 10)

    let mut top = ArrayVec[AuditToken, 2].new()
    defer top.destroy()

    let _ = top.try_push(AuditToken { id: 1 })
    let _ = top.try_push(AuditToken { id: 2 })
    // 第 3 次插入超出固定容量 2：失败并原样退回第 3 个 AuditToken
    let res = top.try_push(AuditToken { id: 3 })
    let overflowed = match res {
        Ok(_) => false,
        Err(rejected) => {
            let CapacityRejected { kind: _, value } = move rejected
            value.destroy()
            true
        },
    }
    assert_eq(overflowed, true)
    assert_eq(top.len(), 2)
}
```

> 注：`let res = top.try_push(AuditToken { id: 3 })` 在真实代码中请用 `match res { Ok(_) => {}, Err(rejected) => { rejected.value.destroy() } }` 精确消费 `CapacityRejected[AuditToken]`。当只需要确认“是否溢出”且容器元素是纯值时，`ArrayVec[i64, 2]` 同样直接返回 `Err(CapacityRejected[i64])`。

---

## 4. 故意触发一次编译器拒绝：`E0707`

`ArenaMgr` 的速度来自于“整个区域在退出作用域时统一作废”，因此**任何指向 `ArenaMgr` 内对象的引用、切片或绑定容器，绝不允许逃逸到 `arena` 的作用域之外**。尝试把局部 Arena 分配的切片或 `ArenaRef` 返回给外层调用方：

```kova
import std.collections.{Vec}
import std.mem.{ArenaMgr}

fn leak_arena_slice() -> []i64 {
    let arena = ArenaMgr.new(4096)
    defer arena.destroy()

    let mut v = Vec[i64].with_capacity_in(4, arena)
    defer v.destroy()
    v.push(42)

    return v.as_slice() // 错误！试图把属于局部 arena / v 的视图返回到函数外部
}
```

编译器在检查阶段直接拒绝，报 **`E0707`**：

```text
error[E0707]: borrowed view or arena reference escapes the lifetime of `v` / `arena`
 --> src/main.kova:11:12
  |
11 |     return v.as_slice()
  |            ^^^^^^^^^^^^ cannot return slice tied to local `ArenaMgr` scope
```

运行 `kova explain E0707` 可查看完整作用域逃逸规则。修复方式只有两条正交路径：
1. **返回拥有所有权的纯值或独立容器**：在函数内归约为纯值（如上面的 `sum_in_scoped_arena -> i64`），或拷贝至调用方传入的目标缓冲区；
2. **由调用方持有并传入 `ArenaMgr`**：把 `arena: ArenaMgr` 作为参数传入，让调用方的 `defer arena.destroy()` 覆盖结果的完整生命周期。

---

## 5. 心智模型与机制边界

### 5.1 三层内存选型矩阵

| 层级 | 代表工具 | 分配成本 | 典型适用场景 |
| --- | --- | --- | --- |
| **栈与内联定长** | `[N]T`、`ArrayVec[T, const N: usize]`、`SmallVec[T, const N: usize]` | **0 次堆分配**（`SmallVec` 仅超 `N` 时溢出到堆） | 协议固定头、短列表 Top-K、热路径 `@no_alloc` 缓冲（常量泛型 `const N` 详见第 12 章） |
| **作用域管理器 (`std.mem`)** | `ArenaMgr`、`BudgetArenaMgr`、`PoolMgr` | 指针碰撞分配 + **O(1) 整块销毁** | 单次请求解析、单文件扫描、AST/IR 构建（受配额硬限制保护） |
| **动态堆容器 (`std.collections` / `std.bytes`)** | `Vec[T]`、`HashMap[K, V]`、`Bytes` | 按需增长，可绑定 `*_in(mgr)` | 跨函数长期存活、大小完全未知的集合 |

### 5.2 标准容器容量契约（v0.5.0 统一规范）

Kova v0.5.0 要求所有标准库容器遵循同一组容量动词（完整容器矩阵与所有权归还结构请查阅《语言参考 · 04 标准库契约》）：

| 方法 | 后置保证（以逻辑元素计，非哈希桶数） | 失败行为 |
| --- | --- | --- |
| `new()` | 创建空容器，**绝对 0 次堆分配** | 永不失败 |
| `with_capacity(cap)` / `try_with_capacity(cap)` | 预留至少 `cap` 个逻辑元素空间 | 前者快速中止；后者返回 `Result[Self, CollectionErrorKind]` |
| `reserve(add)` / `try_reserve(add)` | 增量预留：`cap >= checked(len + add)` | 不缩容、不改变 `len` 与元素顺序 |
| `reserve_total(cap)` / `try_reserve_total(cap)` | 绝对总量：`cap >= max(len, cap)` | 不缩容、不改变 `len` 与元素顺序 |
| `push_reserved(move v)` | 在已预留额度内写入（`@no_alloc`） | 越额返回 `Err(CapacityRejected[T])` 归还 `v` |

> **关键区分**：当 `Vec` 当前 `len == 3, cap == 4` 时，`reserve(4)` 会把容量扩到至少 `3 + 4 = 7`；而 `reserve_total(4)` 发现容量已足 `4` 则什么都不做。

### 5.3 `ArenaMgr` 的两个静态治理红线

Static Lint 会主动守卫两条 `ArenaMgr` 常见误用（在 `--preset=agent` 下直接阻断编译）：
1. **`W1210`（`unbounded_arena_literal`）**：禁止给 `ArenaMgr.new(...)` 传入 `i64.MAX` 这类无界字面量，必须设定明确的字节配额预算（如 `64 * 1024`）。
2. **`W1211`（`loop_accumulated_arena`）**：禁止在循环外部创建 `ArenaMgr` 却在循环体每次迭代中不断向其分配累积（导致内存随迭代次数线性上涨直到循环结束）。正确做法是**把 `ArenaMgr` 下沉到循环单次迭代内部**，让每次迭代结束时的 `defer arena.destroy()` 即时回收该次迭代的临时内存。

---

## 6. 权衡与惯用写法（Do / Avoid）

| 场景 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **单轮循环处理大量临时文本** | 把 `let arena = ArenaMgr.new(64 * 1024); defer arena.destroy()` 放进循环体内部 | 在循环外建一个总 `ArenaMgr` 跑完几万个文件才释放（触发 `W1211`） |
| **容器绑定 `ArenaMgr`** | 先 `let arena = ...; defer arena.destroy()`，再 `let v = Vec.new_in(arena); defer v.destroy()` | 先登记 `defer v.destroy()` 后登记 `defer arena.destroy()`（销毁顺序反了） |
| **循环内写入 `@unique` 元素** | 先 `dst.try_reserve(batch.len())?`，再在循环内调用 `push_reserved` | 每次循环都放任隐式扩容且不检查容量上限 |
| **有界队列/栈容器满容** | 接住 `CapacityRejected[T]` 后重试、降级或 `value.destroy()` | 忽略失败归还的 `value` 导致 `@unique` 泄漏（`E0709`） |
| **需要返回可增长数据给上层** | 使用调用方传入的缓冲区/`ArenaMgr`，或返回拥有所有权的 `Vec`/`Bytes` | 试图从局部 `ArenaMgr` 返回 `[]T` 切片或 `ArenaRef`（`E0707`） |

---

## 7. 小结与微验证题

### 核心小结
1. `[N]T` 是编译期定长内联数组，`[]T` / `[]mut T` 是零开销借用切片；切片存活期间原容器禁止扩容或销毁。
2. 标准容器统一遵循 `.new()` 零分配、增量 `reserve` vs 总量 `reserve_total` 区分，以及失败时通过 `CapacityRejected[T]` 归还 `@unique` 所有权。
3. `ArenaMgr` 让短生命周期批量对象以指针碰撞方式分配并在作用域退出时 **O(1)** 整块释放；编译器通过 `E0707` 静态杜绝引用逃逸，Lint 通过 `W1210`/`W1211` 防止预算失控。

### 微验证题
1. **容量语义计算**：一个 `Vec[u8]` 当前 `len == 5`、`capacity == 8`。分别调用 `vec.try_reserve(5)` 与 `vec.try_reserve_total(5)` 后，各自最低保证的逻辑容量是多少？哪一个会触发扩容？
2. **动手排查**：写出一个 `for` 循环遍历 100 批数据，把 `let arena = ArenaMgr.new(32 * 1024); defer arena.destroy()` 放在循环内部，并用 `Vec[i64].with_capacity_in(64, arena)` 记录每批中间值，用 `kova lint --preset=agent` 验证没有任何 `W1210`/`W1211` 告警。
