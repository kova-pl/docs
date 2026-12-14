---
title: 第 11 章：资源清理：defer、errdefer 与 destroy
description: 理解为什么 Kova 不隐藏析构调用，并学会使用 defer、errdefer 与 destroy(move self) 写出零泄漏的资源清理代码。
sidebar:
  label: "11　资源清理与析构"
  order: 11
---

上一章我们看到，每一个 `@unique` 资源在生命周期结束时都必须被显式消费或释放。

你可能会问：*“C++ 和 Rust 在变量离开作用域的 `}` 时自动调用析构函数，为什么 Kova 还要我手写清理呢？”*

原因很简单：**自动隐藏的析构调用，往往让你看不见函数退出时到底发生了多少工作。** 写代码时省了一次敲键盘，但在排查性能抖动、锁释放顺序或者“创建到一半失败怎么回滚”时，隐式析构反而会掩盖真相。

Kova 选择把清理动作摆在明面上：用 **`defer`**、**`errdefer`** 和 **`destroy(move self)`** 三样工具，让资源创建与释放在代码里成对出现。

## `defer`：离开作用域前必定执行

假设你写了一个读取配置的函数，中途有两个可能提前返回的分支：

```kova
fn process_bad(path: String) -> Result[i64, IoErr] {
    let mut buf = Vec[u8].with_capacity(1024)
    if path == "" {
        return Err(IoErr.InvalidPath)  // 糟了！忘了释放 buf
    }
    let count = load_bytes(path, mut buf)?  // 如果 ? 失败返回，buf 也泄漏了！
    buf.destroy()
    return Ok(count)
}
```

每次新增一个 `return` 或 `?`，都要记得在前面补一次 `buf.destroy()`，非常容易漏掉。

把清理动作交给 `defer`，问题就解决了：

```kova
fn process_good(path: String) -> Result[i64, IoErr] {
    let mut buf = Vec[u8].with_capacity(1024)
    defer buf.destroy()   // 紧跟在创建之后登记清理动作

    if path == "" {
        return Err(IoErr.InvalidPath)
    }
    let count = load_bytes(path, mut buf)?
    return Ok(count)
}
```

不管这个函数是从正常的 `return Ok(count)` 结束，还是从 `if` 分支提前 `return`，甚至是在 `?` 处出错退出，编译器都会保证在离开函数前自动执行 `buf.destroy()`。

### 使用 `defer` 的三个实用规则

1. **后进先出（LIFO）**：如果你先创建了 `a`（`defer a.destroy()`），再创建了依赖它的 `b`（`defer b.destroy()`），退出时会**先清理 `b`，再清理 `a`**。这恰好符合依赖释放的正确顺序。
2. **只执行已经走到的 `defer`**：如果在到达某条 `defer` 之前函数就已经返回，那条还没登记的 `defer` 不会执行。
3. **作用域是当前 `{ ... }` 代码块，而不是整个函数**：在 `for` 循环内部写的 `defer`，会在**每一次循环结束时**立刻执行，不会把所有连接或文件句柄囤积到函数末尾才关闭：

```kova
for path in paths {
    let f = open_file(path)?
    defer f.destroy()    // 每次迭代结束立即关闭当前文件
    process_file(f)?
}
```

## `errdefer`：只在出错时回滚

`defer` 无论成功还是失败都会运行。但写**构造函数**或**初始化流程**时，我们需要的是另一半语义：

- 中途任何一步失败了：把前面已经申请好的半成品全部销毁；
- 全部步骤都成功了：把这些资源打包返回给调用方，**千万不要销毁它们**！

这正是 **`errdefer`** 的用途——它只在当前作用域通过 `Err(...)` 提前返回时才执行：

```kova
@unique
pub struct IndexBundle {
    pub keys: Vec[String],
    pub offsets: Vec[i64],
}

impl IndexBundle {
    pub fn build(count: usize) -> Result[IndexBundle, CollectionErrorKind] {
        let mut keys = Vec[String].try_with_capacity(count)?
        errdefer keys.destroy()     // 若后面任意一步返回 Err，自动释放 keys

        let mut offsets = Vec[i64].try_with_capacity(count)?
        errdefer offsets.destroy()  // 若 populate_index 失败，自动释放 offsets 和 keys

        populate_index(mut keys, mut offsets)?

        // 走到这里一切成功：两条 errdefer 都不会执行，所有权安全交给调用方
        return Ok(IndexBundle {
            keys: move keys,
            offsets: move offsets,
        })
    }
}
```

有了 `errdefer`，两阶段、三阶段的资源初始化代码既平铺直叙，又绝对不会在半路出错时泄漏内存。

## 自定义清理方法：`destroy(move self)`

当你自己编写一个拥有 `@unique` 字段（或者底层系统句柄）的结构体时，按照标准库惯例，为它实现 `pub fn destroy(move self) -> void`：

```kova
impl IndexBundle {
    pub fn destroy(move self) -> void {
        self.offsets.destroy()
        self.keys.destroy()
    }
}
```

为什么参数一定要写成 **`move self`**？
因为 `destroy` 意味着对象生命周期的终结。接收 `move self` 后，调用方再也不能继续使用已经销毁的对象；而在 `destroy` 函数内部，你可以逐个销毁它的 `@unique` 字段（或者用 `let Foo { fd } = move self` 拆解出底层句柄并释放），编译器据此确认该资源已经彻底清理完毕。

---

理解了单个对象的所有权与清理之后，下一章我们看看：如果有成百上千个临时对象（比如解析一次 HTTP 请求时创建的节点），怎样用作用域内存管理器 `ArenaMgr` 把它们成批申请、一次性释放。
