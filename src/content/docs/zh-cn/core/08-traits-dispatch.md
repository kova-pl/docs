---
title: 第 8 章：Trait、静态与动态派发
description: 理解 Kova 的 Trait 定义、关联类型、永久禁止默认方法体的核心铁律（E0723）、泛型静态派发、dyn Trait 胖指针动态派发以及 @derive。
sidebar:
  label: "08　Trait 与派发"
  order: 8
---

在大型系统软件中，抽象能力决定了代码是清晰解耦还是沦为隐晦的继承迷宫。Kova 不提供面向对象式的类继承，而是采用以 **Trait** 为核心的组合与多态机制——并且在此基础上引入了一条极其严格、专门服务于可审计性的核心铁律。

## 定义 Trait

Trait 声明了一组类型必须满足的方法契约，还可以包含关联类型（Associated Types）：

```kova
pub trait Scorer {
    fn score(self, bonus: i64) -> i64
    fn tag(self) -> i64
}

pub trait Iterator {
    type Item
    fn next(mut self) -> Option[Self.Item]
}
```

在 Trait 声明中，`Self` 指代实现该 Trait 的具体类型，`Self.Item` 指代该实现绑定的关联类型。

## 为类型实现 Trait：`impl Trait for Type`

```kova
struct Bot {
    base: i64,
    mult: i64,
}

impl Scorer for Bot {
    fn score(self, bonus: i64) -> i64 {
        return self.base * self.mult + bonus
    }

    fn tag(self) -> i64 {
        return 100
    }
}

struct Human {
    points: i64,
}

impl Scorer for Human {
    fn score(self, bonus: i64) -> i64 {
        return self.points + bonus * 2
    }

    fn tag(self) -> i64 {
        return 200
    }
}
```

### Kova 永久负不变量 #1：禁止 Trait 默认方法体

在许多语言里，Trait 或接口允许自带“默认方法实现”。但在实践中，默认方法很容易制造隐蔽的审计盲区：阅读一个 `impl Foo for Bar` 块时，你看不出它其实悄悄继承了远在另一个包里的默认实现，也容易在 Trait 新增默认方法时令下游类型不知不觉获得低效甚至语义错误的行为。

因此，**Kova 永久禁止在 `trait` 中书写默认方法体**：

- `trait` 中只能出现方法签名与关联类型声明；
- 每一个 `impl Trait for Type` 都必须**穷尽实现**该 Trait 声明的每一个方法；
- 漏掉任意方法会立即触发编译错误 **`E0723`**。

那么多个实现之间的公共逻辑应该怎么复用？答案极其直白——**写成独立的普通辅助函数，由各个 `impl` 显式调用**：

```kova
@pure
@no_alloc
fn default_weighted_score(raw: i64, bonus: i64) -> i64 {
    return raw + bonus * 2
}

impl Scorer for Human {
    fn score(self, bonus: i64) -> i64 {
        return default_weighted_score(self.points, bonus)
    }

    fn tag(self) -> i64 {
        return 200
    }
}
```

多写这两行显式转发换来的是巨大的长期收益：任何人类工程师或 AI 智能体打开 `impl Scorer for Human`，一眼就能看到 `Human` 行为的**全部真相**，没有任何隐藏继承链。

## 静态派发 vs 动态派发

有了 Trait 之后，调用方有两种方式编写多态代码：**泛型静态派发**与 **`dyn Trait` 动态派发**。

### 1. 泛型静态派发（零成本抽象）

通过类型参数约束 `[T: Scorer]`：

```kova
fn eval_static[T: Scorer](s: T, bonus: i64) -> i64 {
    return s.score(bonus) + s.tag()
}
```

编译器会为 `Bot` 和 `Human` 分别单态化生成特化代码：

- **优点**：零间接调用开销，编译器可以完全内联 `score` 和 `tag`，甚至在常量输入下直接折叠结果；
- **代价**：同一份容器不能直接混装 `Bot` 和 `Human`；每种实例化都会生成独立机器码。

### 2. `dyn Trait` 动态派发（胖指针与虚表）

使用 `dyn Scorer` 作为参数或变量类型，表示“在运行期擦除了具体类型、通过虚表（vtable）派发的 Trait 对象”：

```kova
fn eval_scorer(s: dyn Scorer, bonus: i64) -> i64 {
    return s.score(bonus) + s.tag()
}

pub fn main() -> i64 {
    let b = Bot { base: 7, mult: 3 }
    let h = Human { points: 50 }

    // 1. 栈上结构体值直接隐式转换为 `dyn Scorer` 胖指针
    let r1 = eval_scorer(b, 5)          // 126

    // 2. 显式绑定 `dyn Scorer` 变量并通过虚表派发
    let d: dyn Scorer = h
    let r2 = d.score(10)                // 70

    // 3. 托管堆引用 `new Human { ... }` 同样可直接转为 `dyn Scorer`（零额外分配）
    let heap_h = new Human { points: 30 }
    let r3 = eval_scorer(heap_h, 4)     // 238

    return 0
}
```

`dyn Trait` 在底层由一个双字（two-word）胖指针表示：**数据指针 + 虚表指针**。无论是栈上的结构体还是 `new T` 分配的托管引用，转为 `dyn Trait` 都无需额外装箱分配。

### 如何选择？

| 考量因素 | 选择 `[T: Trait]` 静态派发 | 选择 `dyn Trait` 动态派发 |
| --- | --- | --- |
| 热循环 / 细粒度算子（如 `Allocator`、`Hash`） | 首选（可完全内联） | 虚表跳转阻碍内联 |
| 插件、中间件、异构对象集合 | 不适用（需要同质类型或手写 enum） | 首选 |
| 编译速度与二进制体积 | 实例化过多时会膨胀 | 仅生成一份函数代码 |
| 接口边界（如跨包回调、日志 Sink） | 暴露泛型传染 | 边界干净，减少重编译 |

> **提示**：当可能的实现集合是**封闭且有限**的（例如 AST 节点、协议帧类型、领域错误），使用 `enum` + `match` 往往比 `dyn Trait` 更紧凑、更快，且享受穷尽性检查。

## 常见标准库 Trait 一览

Kova 标准库围绕少量正交的 Trait 组织核心抽象：

- **`std.io.Reader` / `std.io.Writer`**：无分配、面向切片 `[]mut u8` / `[]u8` 的字节流读写契约。
- **`std.err.ErrorDisplay`**：统一错误码 `error_code(self) -> String` 与消息 `error_message(self) -> String`。
- **`std.alloc.Allocator`**（`@experimental`）：底层字节分配与释放契约 `alloc(mut self, layout: Layout)` / `free(mut self, ptr: i64, layout: Layout)`。
- **`std.collections.BufferManager`**：为容器 `*_in(mgr)` 提供显式内存管理器的桥接契约。

## 使用 `@derive` 生成样板实现

对于结构机械、规则完全确定的常用能力，可以使用 18 个公开注解之一的 `@derive` 让编译器在编译期自动展开实现（可配合 `@json` 配置序列化选项）：

```kova
@derive(Eq, Hash)
pub struct CacheKey {
    pub tenant: i64,
    pub path: String,
}

@derive(Json)
pub struct HealthResponse {
    @json(name: "status")
    pub status: String,
    pub uptime_ms: i64,
}
```

与 Trait 默认方法体不同，`@derive` 生成的代码是针对具体类型字段结构的完全确定展开，并且可以通过编译器分析输出精确检查，不隐藏任何跨包隐式覆盖。第 16 章将深入讲解 `@derive`、编译期求值（`comptime`）与自定义 `@annotation`。

下一章，我们将学习如何将多个源文件和依赖组织成清晰可维护的包、模块与权限边界。
