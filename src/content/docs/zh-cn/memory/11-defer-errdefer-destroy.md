---
title: 第 11 章：defer、errdefer 与 destroy(move self)
description: 掌握 Kova 的显式确定性清理体系：defer 与 errdefer 的 LIFO 精确语义、唯一规范析构方法 destroy(move self)、部分初始化回滚模式与 @must_use。
sidebar:
  label: "11　资源清理与析构"
  order: 11
---

在 C++ 和 Rust 中，对象离开作用域时会自动调用隐藏的析构函数（`~T()` / `Drop::drop`）。这在简单场景下很方便，但也带来了两个系统工程痛点：

1. **清理动作不可见**：读到一个 `}` 时，如果不翻遍整个作用域里所有变量的类型定义，你无法一眼看出这里究竟会触发多少次堆释放、锁释放、文件刷盘或网络关闭；
2. **清理时无法自然表达“仅在失败时回滚”**，也难以在析构路径上显式传递自定义内存管理器。

Kova 选择了**显式、局部、确定**的资源生命周期管理模型：以 **`defer`**、**`errdefer`** 配合唯一规范析构方法 **`destroy(move self)`**，把每一次资源申请与释放并排写在相邻两行里。

## `defer`：无条件的作用域退出清理

`defer` 将一条语句或一个代码块注册到当前词法作用域的清理栈上。无论作用域以何种方式退出——执行到右花括号 `}`、命中 `return`、通过后缀 `?` 提前传播错误，还是在循环中遇到 `break` / `continue`——所有已注册的 `defer` 都会按**后进先出（LIFO）**顺序严格执行。

```kova
import std.collections.{Vec}
import std.mem.{ArenaMgr}

fn run_batch() -> Result[i64, AppErr] {
    let arena = ArenaMgr.new(64 * 1024)
    defer arena.destroy()          // 第 1 个注册 → 最后执行（第 2 个运行）

    let mut items = Vec[i64].with_capacity(128)
    defer items.destroy()          // 第 2 个注册 → 最先执行（第 1 个运行）

    load_into(mut items)?          // 若此处返回 Err，仍先销毁 items，再销毁 arena
    return Ok(items.len())
}
```

### `defer` 的三个核心细节

1. **先注册后执行（LIFO）**：这正好与资源依赖顺序相反——后创建的对象往往依赖先创建的对象（例如分配在 `arena` 里的缓冲依赖 `arena` 本身），因此后创建的先销毁天然安全。
2. **只执行已到达过的 `defer`**：如果函数在执行到某条 `defer` 之前就已经 `return`，那条尚未注册的 `defer` 不会被执行。
3. **块级作用域**：`defer` 绑定在它所在的**最内层 `{ ... }` 块**（包括循环体内部），而不是像 Go 那样推迟到整个函数结束！因此你可以在循环内部安全地写 `defer conn.close()` 而不会把所有句柄堆到函数结尾才释放：

```kova
for path in paths {
    let f = open_file(path)?
    defer f.destroy()    // 每次迭代结束立即关闭当前文件，而非积压到函数结束！
    process_file(f)?
}
```

## `errdefer`：仅在错误或取消路径上回滚

在编写构造函数、事务提交或两阶段初始化代码时，我们经常面临一个经典问题：

- 如果中途某一步失败了（返回 `Err(...)`、被任务取消或超时），必须销毁已经分配好的半成品资源，防止泄漏；
- 如果全部步骤都成功了，我们要把这些资源打包成最终对象 `return Ok(owner)` 交给调用方——此时**绝不能**销毁它们！

`errdefer` 正是为此而生：**它只在当前作用域通过错误/取消路径退出时执行；如果函数返回 `Ok(...)` 或正常完成，`errdefer` 会被静默跳过。**

```kova
@unique
pub struct IndexBundle {
    pub keys: Vec[String],
    pub offsets: Vec[i64],
}

impl IndexBundle {
    pub fn build(count: usize) -> Result[IndexBundle, CollectionErrorKind] {
        let mut keys = Vec[String].try_with_capacity(count)?
        errdefer keys.destroy()

        let mut offsets = Vec[i64].try_with_capacity(count)?
        errdefer offsets.destroy()

        populate_index(mut keys, mut offsets)?

        // 走到这里表示全部成功：两条 errdefer 均不执行，所有权干净移交给调用方
        return Ok(IndexBundle {
            keys: move keys,
            offsets: move offsets,
        })
    }

    pub fn destroy(move self) -> void {
        self.offsets.destroy()
        self.keys.destroy()
    }
}
```

看看上面这段 `IndexBundle.build`：

- 若 `keys` 分配失败：函数直接返回 `Err`，尚未注册任何 `errdefer`；
- 若 `offsets` 分配失败：`errdefer keys.destroy()` 执行，`keys` 被安全回收；
- 若 `populate_index` 失败：按 LIFO 顺序先执行 `offsets.destroy()`，再执行 `keys.destroy()`；
- 若全部成功：两条 `errdefer` 全部跳过，`keys` 与 `offsets` 的所有权完整转移进 `Ok(IndexBundle { ... })`。

### `defer` 与 `errdefer` 的交错顺序

当同一个作用域同时存在 `defer` 和 `errdefer` 时，它们共享同一条词法逆序（LIFO）栈，只是在正常退出时会过滤掉 `errdefer` 节点：

```kova
fn trace_order(fail: bool) -> Result[void, String] {
    defer println("1. defer (always, runs last)")
    errdefer println("2. errdefer (error only)")
    defer println("3. defer (always, runs first)")

    if fail {
        return Err("boom")
    }
    return Ok(void)
}
```

| 调用方式 | 实际执行输出（从先到后） |
| --- | --- |
| `trace_order(false)`（正常返回 `Ok`） | `3. defer` → `1. defer` |
| `trace_order(true)`（错误返回 `Err`） | `3. defer` → `2. errdefer` → `1. defer` |

这种交错 LIFO 语义也被编译器形式化验证模块直接建模，确保任何分支、取消信号或截止时间过期都不会破坏清理顺序。

## 唯一规范析构方法：`destroy(move self)`

在早期演进中，不同库曾混用过 `.destroy()`、`.release()` 和 `.dispose()`。**Kova v0.5.0 正式统一并冻结全生态的唯一规范析构签名**：

```kova
pub fn destroy(move self) -> void
```

> **v0.5.0 硬性规范**：
> - 标准库所有容器与线性资源（`Vec`, `Bytes`, `HashMap`, `IndexMap`, `Deque`, `SlotMap`, `PriorityQueue`, `ArrayVec`, `SmallVec`, `RingBuf`, `AnyError`, `LocalGcMgr` 等）一律使用 `destroy(move self)`；
> - `.release()` 与 `.dispose()` 已正式退役，请勿在新代码中定义或调用。

为什么必须是 `move self` 而不是 `self` 或 `mut self`？

因为 **`move self` 在类型系统层面终结了对象的所有权**。一旦你调用了 `buf.destroy()`，编译器立刻把 `buf` 标记为已消费；如果在后面的代码里不小心再次调用 `buf.len()` 或第二次调用 `buf.destroy()`，编译器会直接报错拦截——彻底从根源上消灭**释放后使用（Use-After-Free）**和**双重释放（Double-Free）**。

### 为自定义复合 `@unique` 结构体实现 `destroy(move self)`

当你封装了多个 `@unique` 子资源时，按依赖的逆序依次销毁每个字段即可：

```kova
@unique
pub struct Session {
    arena_buf: Vec[u8],
    pending: Vec[String],
}

impl Session {
    pub fn new() -> Session {
        return Session {
            arena_buf: Vec[u8].new(),
            pending: Vec[String].new(),
        }
    }

    pub fn destroy(move self) -> void {
        let Session { arena_buf, pending } = move self
        pending.destroy()
        arena_buf.destroy()
    }
}
```

如果容器里存放的是 `@unique` 元素，调用容器自身的 `vec.destroy()` 会按逆序对所有已初始化元素各执行一次析构，再一次性归还底层缓冲区——每个元素恰好销毁一次，既不泄漏也不重复释放。

## 用 `@must_use` 防止结果被静默忽略

除了 `@unique` 资源本身不可静默丢弃之外，许多返回纯值 `Result[void, E]`、状态码或权限校验结果的函数也绝不应该被调用方随手忽略。使用 18 个公开注解之一的 **`@must_use`** 标记函数或类型：

```kova
@must_use
pub fn commit_wal(log: ref mut Wal) -> Result[void, IoErr] {
    // ...
}
```

如果调用方写下裸调用 `commit_wal(log)` 而不检查返回值，编译器会发出诊断警告（配合 `@deny(must_use)` 可升级为编译错误）。只有在调用方明确知道可以丢弃时，才通过 `let _ = commit_wal(log)` 显式表态。

---

掌握了所有权与确定性清理后，下一章我们将走进 Kova 最具工程威力的领域之一：**作用域内存管理器（`std.mem` / `std.alloc`）与 v0.5.0 统一容器容量及所有权归还契约**。
