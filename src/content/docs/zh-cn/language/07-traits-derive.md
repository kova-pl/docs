---
title: "Trait、静态分派与派生"
description: "掌握 Kova 的 Trait 接口抽象、静态单态化分派与 dyn Trait 动态分派，以及 @derive 编译期布局派生。"
sidebar:
  order: 7
  label: "07 · Trait、静态分派与派生"
---

Kova 使用 `trait` 表达跨类型共享的行为契约。与面向对象继承树不同，Trait 支持组合式抽象，并允许你在**零开销静态分派**与**运行时多态动态分派**之间按需选择。

## 定义与实现 Trait

使用 `trait` 声明方法签名集合，使用 `impl Trait for Type` 为具体类型提供实现：

```kova
package demo.traits

pub trait Shape {
    fn area(self) -> i64
    fn scaled_area(self, factor: i64) -> i64
}

pub struct Rect {
    pub w: i64,
    pub h: i64,
}

impl Shape for Rect {
    fn area(self) -> i64 {
        return self.w * self.h
    }

    fn scaled_area(self, factor: i64) -> i64 {
        return self.w * self.h * factor
    }
}
```

标准库中大量核心抽象都以 Trait 形式定义，例如：

- `std.io.Reader` 与 `std.io.Writer`：统一文件、网络流与内存缓冲区的读写接口。
- `std.err.ErrorDisplay`：提供 `error_code(self) -> String` 与 `error_message(self) -> String`。
- `std.alloc.Allocator`：统一自定义内存分配器契约。

## 静态分派 vs `dyn Trait` 动态分派

### 静态分派（默认推荐）

通过泛型约束 `[T: Shape]` 编写函数时，编译器会为每个具体类型生成独立版本，方法调用可直接内联：

```kova
fn total_area[T: Shape](a: T, b: T) -> i64 {
    return a.area() + b.area()
}
```

### 动态分派（`dyn Trait`）

当集合需要容纳不同具体类型，或需要隐藏实现类型以缩短编译依赖链时，使用 `dyn Trait` 胖指针（携带数据指针与多槽位虚函数表 vtable）：

```kova
fn measure(s: dyn Shape, k: i64) -> i64 {
    return s.area() + s.scaled_area(k)
}
```

:::note[如何选择？]
热点计算、I/O 编解码循环优先用泛型静态分派；插件注册表、UI 组件树或状态机集合等异构容器场景使用 `dyn Trait`。
:::

## 编译期见证与 `@derive`

Kova 反对黑盒式运行时反射，而是通过 `@derive(...)` 在编译期静态验证并生成零开销的布局与按位语义见证（Witness）：

- `BitwiseCopy`：证明类型可按位安全复制，不含需要线性清理的 `@unique` 句柄。
- `NoPadding`：证明结构体内存布局不存在未初始化的填充字节（Padding）。
- `AnyBitPattern`：配合 `@repr(.c)` 使用，证明任意比特模式都是该 C 布局结构体的合法值（常用于零拷贝网络协议头与二进制解码）。

```kova
@repr(.c)
@derive(BitwiseCopy, AnyBitPattern, NoPadding)
pub struct FrameHeader {
    pub magic: u32,
    pub length: u32,
}
```

如果 `FrameHeader` 意外引入了导致对齐空洞的字段，编译器会直接拒绝派生 `NoPadding` 与 `AnyBitPattern` 并给出精确的布局诊断，从根源上防止未定义行为或信息泄露。

此外，对于数据交换格式，Kova 提供 `@json` 注解直接为结构体或枚举生成编译期 JSON 序列化与反序列化支持。
