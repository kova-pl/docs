---
title: "所有权、移动语义与 @unique"
description: "理解 Kova 的值语义默认模型、@unique 线性所有权、ref/ref mut/ref frozen 借用视角，以及复合与仿射析构规则。"
sidebar:
  order: 9
  label: "所有权与 @unique"
---

大多数系统语言在“默认可变共享”与“万物皆须线性追踪”之间二选一。Kova 采取了不同的分层策略：**普通数据默认遵循可复制的值语义（Pure Values），只有真正代表独占资源或状态机令牌的类型才标记为 `@unique`**。这一设计让日常业务代码保持简洁，同时在需要严格所有权保证的边界提供零妥协的编译期约束。

---

## 1. 纯值语义 vs `@unique` 线性类型

在 Kova 中，普通的 `struct` 和 `enum`（未标注 `@unique`）默认是**可复制的值**：赋值、传参或返回时按值传递语义工作，不存在隐式别名带来的数据竞争。

```kova
struct Point {
    x: i64,
    y: i64,
}

fn translate(p: Point, dx: i64, dy: i64) -> Point {
    return Point { x: p.x + dx, y: p.y + dy }
}

fn main() -> i64 {
    let origin = Point { x: 0, y: 0 }
    let moved = translate(origin, 3, 4)
    // origin 依然有效，因为 Point 是普通值类型
    return origin.x + moved.y
}
```

当一个类型封装了**不可重复释放的底层句柄、锁守卫（Guard）、通道端点或线性状态令牌**时，隐式复制会导致双重释放（Double Free）或协议违约。此时应使用 `@unique` 标注该结构体或枚举：

```kova
@unique
struct FileDescriptor {
    fd: i32,
}

impl FileDescriptor {
    pub fn close(move self) -> void {
        // 消费所有权并关闭底层描述符
        let _ = self.fd
    }
}
```

一旦类型被标注为 `@unique`，编译器会强制执行以下规则：

1. **禁止隐式复制**：将 `@unique` 值赋给新变量或按值传给函数，必须显式使用 `move`，否则触发编译错误（如 `E0713`）。
2. **移动后失效**：被 `move` 走的值在原作用域内立即失效，后续读取或再次 `move` 均会被编译器拦截。
3. **结构体/枚举传染性**：包含 `@unique` 字段的复合类型也必须遵循移动语义，不能被隐式复制。

```kova
fn take_fd(move handle: FileDescriptor) -> void {
    handle.close()
}

fn example() -> void {
    let fd = FileDescriptor { fd: 3 }
    take_fd(move fd)
    // 此处再访问 fd 将被编译器拒绝
}
```

:::tip[什么时候该加 `@unique`？]
经验法则：**“拥有唯一清理义务或一次性的状态转移”才加 `@unique`**。例如 `TaskScope`、`RwLock` 的 `WriteGuard`、`SendPermit`；`Channel` 是可共享的普通句柄，由拥有者显式销毁；而轻量句柄或只读配置快照（如 `ArenaMgr`、`Point`）保持普通值语义，配合 `with (mem: ...)` 或借用使用会更符合人体工程学。
:::

---

## 2. 三种借用视角：`ref`、`ref mut` 与 `ref frozen`

当不想转移所有权，仅需临时访问数据时，Kova 提供三种明确的借用形式：

| 借用写法 | 含义 | 可写性 | 典型用途 |
| :--- | :--- | :--- | :--- |
| `ref T` | 共享只读借用 | 只读 | 检查状态、读取配置、并发读 |
| `ref mut T` | 独占可变借用 | 可读可写 | 原地修改容器、状态机推进 |
| `ref frozen T` | 冻结只读视图 | 严格只读（含深层字段） | 跨线程/跨阶段只读快照、不可变视图投影 |

```kova
struct Counter {
    value: i64,
}

fn inspect(c: ref Counter) -> i64 {
    return c.value
}

fn increment(c: ref mut Counter, delta: i64) -> void {
    c.value += delta
}
```

### `ref frozen` 的视角投影规则

`ref frozen` 不仅禁止通过该引用写入顶层字段，还会**递归冻结内部嵌套字段与索引元素**，防止通过内部路径绕过只读承诺：

```kova
struct Inner {
    count: i64,
}

struct Outer {
    inner: Inner,
}

fn read_nested(o: ref frozen Outer) -> i64 {
    // 合法：读取冻结视图中的字段
    return o.inner.count
}
```

在 `ref frozen` 视角下，任何试图将内部子对象按所有权消费或进行可变借用的操作都会被拒绝。同时，编译器会检查借用不得逃逸出被借用值的生命周期（如不允许将局部变量的 `ref` 存入生命周期更长的容器）。

---

## 3. 方法接收者与生命周期表达

在 `impl` 块中，方法通过接收者声明表达对 `self` 的所有权诉求：

- `fn len(self) -> i64`：按值或只读接收，不消费 `@unique` 以外的普通值；
- `fn push(mut self, move value: T) -> void`：可变接收者，允许原地修改 `self`；
- `fn destroy(move self) -> void` / `fn into_inner(move self) -> File`：消费接收者，调用后原变量不再可用。

```kova
import std.collections.{Vec}

fn build_numbers() -> Vec[i64] {
    let mut items = Vec[i64].new()
    items.push(10)
    items.push(20)
    return items
}
```

:::note[容器中的移动语义]
注意 `Vec.push(mut self, move value: T)` 的参数标记了 `move`：向容器存入元素时，所有权会干净地转移进容器内部，避免深拷贝开销，也使得 `@unique` 元素可以安全存放在 `Vec` 等集合中。
:::

---

## 4. 复合与仿射析构（Affine Drop）

Kova 不依赖全局隐式 GC，也不采用隐藏控制流的隐式异常栈展开。对于持有外部资源（堆内存、文件句柄、同步原语、冷错误包）的类型，标准库约定统一的清理方法：

- **`drop` / `destroy(move self)`**：消费所有权并释放底层资源。
- **仿射（Affine）保证**：如果一个 `@unique` 值在路径结束前已经被 `move` 给其他函数或通过 `destroy(move self)` 显式消费，则作用域退出时**不会**重复执行清理；若仍有分支未消费，编译器结合 `defer` 规则确保每条路径最多清理一次，绝不重复释放。

当结构体包含多个需要清理的字段时，外层类型的 `destroy(move self)` 负责按字段语义依次释放内部成员，或者通过 `into_inner(move self)` 将核心资源解包移交回调用方：

```kova
import std.fs.{BufFileReader, File}

fn read_header(move reader: BufFileReader) -> File {
    // 消费 BufFileReader 包装层，取回底层 File 所有权
    let file = reader.into_inner()
    return file
}
```

这种显式、可预测的仿射所有权模型，使开发者在阅读函数签名时就能一眼判断：**谁拥有资源、何时发生转移、以及在哪里完成释放**。

---

## 下一步

- 下一章：[清理契约与三级内存模型](../10-cleanup-allocators/) —— 深入 `defer` / `errdefer`、`ArenaMgr` 与 `with (mem: ...)` 作用域，以及 `std.alloc` 底层分配器。
