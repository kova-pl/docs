---
title: "第 15 章：静态效应与注解"
description: "用平实易懂的方式理解 Kova 的静态效应约束（@pure、@no_alloc、@no_suspend、@io）以及为什么 Kova 将公开注解限制在 18 个。"
sidebar:
  label: "15　静态效应与注解"
  order: 15
---

写系统程序时，有些承诺单靠“注释里写一句”是不够的：

- *“这个解析函数绝不会在热路径上偷偷分配堆内存。”*
- *“这个校验函数是纯计算，绝对不会读写文件或打印日志。”*
- *“这个回调在锁内运行，绝不能中途挂起。”*

如果只是写在注释里，半年后某位同事（或者 AI 工具）在深层辅助函数里顺手加了一句 `Vec.push` 或 `println`，承诺就悄悄失效了。

Kova 的做法是把这四类关键约束做成**编译器会逐层核对的静态效应注解**。

## 15.1 四个最常用的效应注解

| 注解 | 写在谁身上 | 它向调用方保证什么 |
| --- | --- | --- |
| `@pure` | 函数、函数类型 | 纯计算：不做 I/O，不依赖或修改外部可变状态 |
| `@no_alloc` | 函数、函数类型 | 零堆分配：函数自身及它调用的所有函数都不会触发堆分配 |
| `@no_suspend` | 函数、函数类型 | 不挂起：函数自身及它调用的所有函数都不会等待通道、锁或阻塞 I/O |
| `@io` | 函数 | 显式声明这个函数会执行外部 I/O（与 `@pure` 互斥） |

来看一个在热路径上很常见的例子：

```kova
@pure
@no_alloc
@no_suspend
pub fn crc32_step(acc: u32, byte: u8) -> u32 {
    let mut x = acc ^ builtin.to[u32](byte)
    for _ in 0..8 {
        let mask = 0u32.wrapping_sub(x & 1)
        x = (x >> 1) ^ (0xEDB88320 & mask)
    }
    return x
}
```

### 编译器会沿着调用链检查到底

这四个注解不是简单的语法标签，编译器会检查完整的调用链：

- 如果标注了 `@no_alloc` 的函数 `A` 调用了 `B`，而 `B` 内部调用了会扩容的 `Vec.push`，编译会直接失败，并把 `A -> B -> Vec.push` 这条违规链指出来给你看。
- 它们也可以写在**回调参数的类型**上。例如 `fn parse_stream(on_token: @no_alloc fn(Token) -> void)`，就能保证任何传进来的匿名闭包都不会在解析循环里偷偷分配内存。

当你运行 `kova fmt` 时，格式化工具会自动把效应注解整理成统一顺序：`@pure` → `@no_alloc` → `@no_suspend` → `@io`。

## 15.2 用 `@must_use` 防止忘记检查返回值

除了效应注解，日常开发中另一个非常实用的是 **`@must_use`**。给返回 `Result`、令牌或关键状态的函数/类型加上它之后，如果调用方既没检查也没用 `let _ = ...` 显式忽略，编译器就会发出警告：

```kova
@must_use
pub fn commit_tx() -> Result[void, TxErr] {
    ...
}
```

## 15.3 为什么 Kova 只有 18 个公开注解？

很多语言用着用着会积累上百个属性和宏，读代码时像在读一门全新方言。Kova 刻意把应用代码能用的内置 `@` 注解数量冻结在 **18 个**：

- **效应与安全**：`@pure`、`@io`、`@no_alloc`、`@no_suspend`、`@unique`、`@must_use`
- **构建与派生**：`@derive`、`@json`、`@repr`、`@cfg`、`@test`、`@hot`、`@deprecated`
- **Lint 与 FFI/扩展**：`@allow`、`@expect`、`@deny`、`@export`、`@annotation`

数量少的好处是：任何人（和 AI 编码工具）花十分钟就能记住全部公开注解，不会遇到“不知道这个奇怪注解是从哪个框架冒出来的”情况。如果你确实需要为业务框架或路由配置定义自己的元信息，可以通过 `@annotation` 声明类型安全的自定义注解。

全部 18 个注解的详细参数和错误码，可以随时查阅[附录 B：公开注解参考](/preview/zh-cn/docs/reference/appendix-b-annotations/)。
