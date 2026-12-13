---
title: 第 10 章：所有权、@unique 与借用视图
description: 深入理解 Kova 的值语义默认模型、@unique 线性资源、显式 move 转移、ref / ref mut / ref frozen 借用视图，以及无手写生命周期标注的内存安全机制。
sidebar:
  label: "10　所有权与借用视图"
  order: 10
---

内存安全与开发体验之间的张力，是过去四十年系统语言设计的核心难题：C/C++ 将全部心智负担压给开发者；带全局 GC 的语言牺牲了延迟确定性；Rust 用精细的显式生命周期参数 `'a` 换取编译期安全，但在复杂结构体与跨层重构时带来了较高的标注摩擦。

Kova 选择了第四条路：**纯值默认按值传递 + 资源使用 `@unique` 线性所有权 + 作用域借用视图（`ref` / `ref mut` / `ref frozen`）+ 作用域内存管理器**。你不需要在函数签名上书写生命周期参数 `'a` 或复杂的四维参数注解，但依然能获得编译期强制的无悬垂指针、无双重释放与无数据竞争保证。

## 两类数据：纯值 vs `@unique` 线性资源

理解 Kova 所有权体系的第一步，是把程序中的一切数据清晰地分成两类：

| 维度 | 普通纯值类型（默认） | `@unique` 线性资源类型 |
| --- | --- | --- |
| 典型代表 | `i64`, `bool`, `String`, `Point`, `Money`, `Summary` | `Vec[T]`, `HashMap[K, V]`, `Bytes`, `AnyError`, `LocalGcMgr`, 文件句柄 |
| 传递与赋值语义 | 可按值复制，语义纯粹 | **只移不拷（Move-only）**，任意时刻严格唯一所有者 |
| 释放义务 | 离开作用域自动失效，无外部资源需清理 | 必须被显式消费（转移给调用方或调用 `destroy(move self)`） |
| 是否承载资源权限 | **否**（即便字段私有也不承载权限） | **是**（由授权签发方构造，不可通过拷贝伪造） |

### 为什么普通结构体默认可复制？

在业务与系统逻辑中，坐标、配置快照、价格、统计摘要等绝大多数数据结构只是纯粹的数据快照。让它们默认按值传递，可以大幅减少借用检查的噪音；需要保护其数值不变量时，将字段设为私有并通过校验构造器创建即可。

## `@unique`：编译期强制的线性所有权

一旦一个结构体拥有堆内存、操作系统句柄、锁令牌、未提交事务或任何“必须且只能释放一次”的外部资源，就应当为其加上公开注解 **`@unique`**：

```kova
@unique
pub struct FileHandle {
    fd: i32,
}

impl FileHandle {
    pub fn close(move self) -> void {
        let FileHandle { fd } = move self
        // 将 fd 交还操作系统
        os_close(fd)
    }
}
```

`@unique` 类型受到编译器三项铁律约束：

1. **禁止隐式复制**：把一个 `@unique` 值赋给另一个变量或传入接收所有权的函数后，原绑定立即失效；再次使用原绑定会被编译器拒绝（Use-after-move 错误）。
2. **所有权传递显式可见**：接收或转移线性资源使用 `move` 关键字，读代码时一眼就能看到所有权在哪里交接。
3. **禁止静默丢弃**：一个尚未移走的 `@unique` 局部变量不能在函数结束时无声无息地消失，必须通过 `return`、传入消费函数或调用 `destroy(move self)` 终结其生命周期。

> **结构体包含 `@unique` 字段时的传染性**：如果外层结构体持有某个 `@unique` 字段（例如 `struct BufferPool { items: Vec[u8] }`），外层结构体同样是资源拥有者，应当声明为 `@unique` 并提供对应的 `destroy(move self)` 清理其内部字段。

## 显式 `move` 与可变变量重初始化

Kova 鼓励在转移所有权的关键点显式书写 `move`：

```kova
import std.collections.{Vec}

@unique
struct Job {
    id: i64,
    payload: Vec[u8],
}

impl Job {
    pub fn destroy(move self) -> void {
        self.payload.destroy()
    }
}

fn enqueue(mut queue: Vec[Job], move job: Job) -> Vec[Job] {
    queue.push(move job)
    return move queue
}
```

如果一个**可变绑定**（`let mut`）的值被 `move` 走了，原绑定进入“未初始化”状态，此时不能读取它，但允许重新赋予一个新值让其恢复有效：

```kova
let mut current = OrderNode { id: 2, amount: 30 }
let transferred = move current
// 此时读取 `current` 是编译错误

// 重新初始化后可继续使用
current = OrderNode { id: 3, amount: 40 }
assert_eq(current.amount, 40)
```

在析构方法内部，拆解 `@unique` 结构体自身以取出底层原始字段时，使用**解构移动**：

```kova
pub fn destroy(move self) -> void {
    let LocalGcMgr { handle } = move self
    unsafe { keel_local_gc_destroy(handle) }
}
```

这一行把 `self` 的唯一所有权彻底拆解为局部变量 `handle`，编译器据此证明 `self` 已被完全消费、不会再有任何残留资源泄漏。

## 三种借用视图：`ref`、`ref mut`、`ref frozen`

如果每次观察对象都要转移所有权再传回来，代码会非常繁琐。Kova 提供三种清晰、无生命周期参数的借用引用类型，用于在调用作用域内安全地访问对象：

| 语法 | 权限 | 别名规则 | 典型场景 |
| --- | --- | --- | --- |
| `ref T` | 共享只读借用 | 允许同时存在多个只读借用 | 查询、检查、序列化、读取结构体字段 |
| `ref mut T` | 独占可变借用 | 同一时刻至多存在一个，且与所有只读借用互斥 | 原地修改数据结构、写入缓冲区 |
| `ref frozen T` | 深度不可变冻结视图 | 传递性不可变（跨所有嵌套字段与索引） | 跨并发任务共享只读快照、冻结岛（Frozen Island）读取 |

函数签名示例：

```kova
fn inspect(a: ref Config, b: ref mut Metrics, snapshot: ref frozen RouteTable) -> i64 {
    b.queries += 1
    return a.timeout_ms + snapshot.version
}
```

### 视点适应（Viewpoint Adaptation）与 `ref frozen` 保护

`ref frozen T` 提供的不仅仅是“顶层字段不能赋值”，而是**传递性的深度只读与防抽离保证**：

- 通过 `ref frozen Outer` 访问到的任何嵌套字段 `value.inner`、解引用 `(*value).child`、数组/切片元素 `value.items[0]` 或枚举载荷，全部自动继承 `frozen` 只读视点；
- 编译器会拒绝任何试图从 `ref frozen` 视图中偷走内部 `@unique` 资源所有权或升级为可变引用的操作（报 **`E0902`**）。

这使得多个并发任务可以零拷贝、零锁竞争地同时读取同一份冻结数据结构（例如路由表、配置树、AST 快照），而无需担心任何一方在后台偷偷篡改或释放内部节点。

### Kova 永久负不变量 #3：拒绝手写四维参数注解

在设计静态分析系统时，一些研究型语言曾尝试让程序员在每个函数参数上手动标注多维别名/效应/区域标签。Kova 永久禁止这类繁琐的**手写四维参数注解**：

- 开发者只需书写自然的类型、所有权修饰（`ref` / `ref mut` / `ref frozen` / `move`）和能力签名；
- 编译器内部的静态分析器（CPA / 区域与别名分析）会自动推导所需的精细属性，保证公共接口永远简洁易读。

## 非复制元素的容器访问纪律

当容器（例如 `Vec[T]` 或 `HashMap[K, V]`）存储的是 `@unique` 资源类型 `T` 时，Kova 标准库严格执行统一的所有权访问纪律，**绝不隐式拷出元素**：

| 想要做的事 | 规范操作 | 所有权结果 |
| --- | --- | --- |
| 只读查看 | `get(...)` / `as_slice()` | 借用（容器保留所有权） |
| 原地修改 | `get_mut(...)` / `as_mut_slice()` | 独占可变借用（容器保留所有权） |
| 移出所有权 | `take(...)` / `pop()` / `swap_remove(...)` | **转移所有权**给调用方（`swap_remove` 允许 O(1) 调整顺序） |
| 原地替换 | `replace(idx, move new_val)` | 容器接管 `new_val`，**返回旧所有者**给调用方清理 |

一旦借用了容器的切片或元素引用，必须在对该容器执行扩容、插入、删除或 `destroy()` 之前结束借用。

---

理解了“谁拥有资源”之后，下一个同样重要的问题是：**当控制流在成功、失败、提前返回与异常取消之间穿梭时，资源如何被万无一失地清理？** 这正是第 11 章的主题。
