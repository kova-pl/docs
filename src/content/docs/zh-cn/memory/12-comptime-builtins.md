---
title: "编译期求值与元数据内建"
description: "掌握 comptime 沙箱求值、@cfg 条件编译、@annotation 自定义声明式元数据，以及 std.meta 与 builtin 的纯安全布局和类型转换原语。"
sidebar:
  order: 12
  label: "编译期与内建"
---

Kova 的编译期能力围绕**确定性与可验证性**构建：所有 `comptime` 计算都在受控的纯沙箱中执行，禁止 I/O、挂起和无限循环；声明式注解（`@annotation`）与类型布局反射（`std.meta`）让序列化、校验规则、FFI 布局对齐等样板代码在编译期一次性求值并验证完毕。

---

## 1. `comptime` 函数与常量块

使用 `comptime fn` 或 `comptime { ... }` 可以将计算前移到编译期。最常见的用途包括计算定长数组长度、预生成查找表以及执行编译期断言：

```kova
comptime fn packet_stride(header_bytes: i64, payload_bytes: i64) -> i64 {
    return header_bytes + payload_bytes
}

struct Frame {
    bytes: [64]u8,
}

fn main() -> i64 {
    let total = comptime { packet_stride(8, 56) }
    return total - 64
}
```

### 编译期沙箱护栏

为保证编译速度与构建可重现性（Reproducibility），`comptime` VM 强制执行严格的资源边界（违例触发 `E0813`）：

- **无副作用**：禁止网络/文件 I/O、禁止协程挂起。
- **有界递归与循环**：递归深度上限（如 64 层）与存储配额受限，除零、无限循环会在编译期直接报错。
- **确定性求值**：相同源码在任意宿主机器上产生完全一致的编译期结果。

---

## 2. 条件编译：`@cfg`

跨平台系统代码常常需要根据目标操作系统或 CPU 架构切换实现。Kova 使用 `@cfg(...)` 注解按目标平台裁剪包、函数、结构体、字段或测试：

```kova
@cfg(target_os: "macos", target_arch: "aarch64")
fn page_size_hint() -> i64 {
    return 16384
}

@cfg(target_os: "linux")
fn page_size_hint() -> i64 {
    return 4096
}
```

`@cfg` 可以直接贴在 `fn`、`struct`、`enum`、`trait`、`impl`、结构体字段（`field`）、枚举变体（`variant`）、`const`、`let` 或 `test` 上，未命中的分支不会进入目标平台的代码生成阶段。

---

## 3. 自定义注解：`@annotation` 与 `meta.fields`

Kova 允许开发者通过 `@annotation(...)` 声明强类型的自定义元数据结构体，并在 `comptime` 上下文中通过 `meta.fields(comptime T)` 进行零运行时开销的静态反射：

```kova
@annotation(targets: [.field])
struct Column {
    name: String,
    indexed: bool = false,
}

struct UserRow {
    @Column(name: "user_id", indexed: true)
    id: i64,
    @Column(name: "display_name")
    name: String,
}

comptime fn count_indexed_fields() -> i64 {
    let mut count = 0
    for f in meta.fields(comptime UserRow) {
        if let Some(col) = f.attr[Column]() {
            if col.indexed {
                count += 1
            }
        }
    }
    return count
}
```

通过 `targets` 可以精确限制注解只能用于 `.fn`、`.struct`、`.enum`、`.field`、`.variant` 等特定语法节点，并通过 `repeatable: true` 控制是否允许在同一目标上重复标注。注解参数在编译期即完成类型检查（错误参数类型直接报 `E0803`）。

---

## 4. 纯安全布局查询与 `builtin` 转换原语

在底层系统编程、共享内存协议和 FFI 边界，开发者经常需要精确掌握类型的大小、对齐与字段偏移，而无需诉诸 `unsafe` 指针算术：

### 编译期布局查询

- **`std.meta.size_of[T]()`**（及简写 `sizeof[T]()`）：返回具体类型 `T` 在目标平台上的字节大小。
- **`std.meta.align_of[T]()`**（及简写 `alignof[T]()`）：返回类型 `T` 的对齐字节数。
- **`meta.fields(comptime T)` 字段布局属性**：在遍历 `meta.fields(comptime T)` 时，每个字段描述符暴露 `.offset_bytes`、`.size_bytes` 和 `.align_bytes`，可在编译期纯安全地校验结构体偏移与填充（Padding）是否符合协议或 ABI 契约。

```kova
import std.meta.{size_of, align_of}

@repr(.c, align: 16)
struct AlignedHeader {
    magic: u32,
    flags: u32,
    length: u64,
}

const HEADER_SIZE: i64 = size_of[AlignedHeader]()
const HEADER_ALIGN: i64 = align_of[AlignedHeader]()
```

### `builtin` 显式数值与类型转换

Kova 拒绝隐式有损数值转换，所有跨宽度或有符号/无符号转换均通过 `builtin` 命名空间显式表达意图：

| 内建原语 | 语义 | 安全等级 |
| :--- | :--- | :--- |
| `builtin.to[Dst](val)` | 无损保值扩展转换（如 `u8 -> i64`） | 安全 |
| `builtin.lossy_to[Dst](val)` | 显式声明可能截断/饱和的转换（如 `usize -> i64`） | 安全（显式标记） |
| `builtin.truncate[Dst](val)` | 低位截断转换（如 `i64 -> u8`） | 安全（显式截断） |
| `builtin.bitcast[Dst](val)` | 等宽位模式重解释 | 安全（等宽约束） |
| `builtin.addr(ptr)` / `builtin.ptr_cast[Dst](ptr)` | 原始地址提取与指针类型转换 | 需在 `unsafe` 上下文内按契约使用 |

```kova
fn encode_byte(v: i64) -> u8 {
    return builtin.truncate[u8](v)
}

fn widen_u8(b: u8) -> u64 {
    return builtin.to[u64](b)
}
```

---

## 本篇小结

至此，我们已经走完了 Kova 的内存与元编程核心：从 `@unique` 线性所有权、三级内存模型、`std.err` 冷错误包，到 `comptime` 与 `std.meta` 布局查询。

- 下一篇进入 **Part IV · 并发、静态效应与系统底层**：[无染色并发与结构化任务](../../systems/13-uncolored-concurrency/)。
