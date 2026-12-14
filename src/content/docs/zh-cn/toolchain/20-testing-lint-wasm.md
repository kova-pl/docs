---
title: "第 20 章：测试、工具链与 WebAssembly"
description: "学习如何在 Kova 中编写单元测试与确定性仿真测试，使用 kova fmt、kova lint、kova doc 生成文档，以及编译到 WebAssembly。"
sidebar:
  label: "20　测试、Lint 与 Wasm"
  order: 20
---

写完程序之后，我们还需要验证它是否正确、统一代码风格、生成 API 文档，有时还要把它编译到浏览器或边缘节点上运行。Kova 把这些工作全都收进了 `kova` 命令行工具里。

## 20.1 编写并运行测试

在 Kova 中，单元测试就是加上 **`@test`** 注解的普通函数。你可以把测试直接写在源码文件里，或者放在专门的测试模块中：

```kova
package example.math_test

@test("saturating addition clamps at i64 max")
fn test_saturating_add() -> void {
    let max: i64 = 9_223_372_036_854_775_807
    assert_eq(max.saturating_add(1), max)
}
```

运行项目里的所有测试：

```bash
kova test
```

### 标记暂未完成的测试：`todo:`

有时候你想先把测试写出来，等过两天再实现对应功能。可以在 `@test` 上加上 `todo: "原因"`：

```kova
@test("pending edge case", todo: "待实现负数边界处理")
fn test_negative_case() -> void {
    assert_eq(1 + 1, 3)
}
```

带 `todo:` 的测试在失败时不会阻断 CI 绿灯；而一旦你修复了功能使这个测试**通过**了，`kova test` 会专门报错提醒你把过时的 `todo:` 标记删掉，保证测试列表永远真实可信。

### 用确定性时钟快速测试超时逻辑

测试网络超时或重试逻辑时，真实 `sleep` 几秒钟会让测试套件非常慢。借助 `std.testing`（`@experimental`）里的 `TestDomain` 与 `ManualClock`，你可以用 `clock.advance(delta_ns)` 在 1 毫秒内把虚拟时间拨快 30 秒，而且固定随机种子 `--seed=42` 后每次都能稳定复现：

```bash
kova test . --seed=42 --sim
```

## 20.2 格式化、Lint 与文档生成

### 1. 自动格式化：`kova fmt`

```bash
kova fmt
```

`kova fmt` 会统一缩进、空格和换行，还会把文件顶部的 `import` 去重并按「先 `std.*` 后项目包」排好顺序。在 CI 中可以加 `--check` 参数检查格式是否合规范。

### 2. 静态质量检查：`kova lint`

`kova lint` 用来抓出虽能通过编译、但容易埋雷的写法（比如忘记检查 `@must_use` 返回值、不必要的拷贝或危险模式）。如果某处确实需要豁免一条规则，用 `@allow(<规则>, reason: "说明原因")` 写明理由即可，不能无理由屏蔽。

### 3. 从注释生成 API 文档：`kova doc`

在源码里，Kova 支持两种文档注释：

- **`//!`**：写在文件或模块顶部，用来说明整个模块的作用与示例；
- **`///`**：写在 `pub fn`、`pub struct`、`pub enum` 等公开项前面，用来说明该项的用途、参数和返回值。

写好注释后，直接运行 `kova doc` 就能提取注释并生成文档：

```bash
# 生成静态 HTML API 文档站点
kova doc src/ --html -o docs/api

# 或导出 Markdown / 结构化 JSON（便于集成到自定义文档站）
kova doc src/ --format=markdown
kova doc src/ --json
```

给文档注释里的代码示例跑一次编译验证，还可以执行 `kova test . --doc`。

## 20.3 内存与并发检查（Sanitizers）

如果项目中用到了 `unsafe` 或 C 语言 FFI，可以在测试或构建时开启系统级消毒器来抓越界、内存泄漏或数据竞争：

```bash
kova test --sanitize=address   # 检测越界读写与内存泄漏
kova test --sanitize=thread    # 检测多线程数据竞争
```

## 20.4 编译为 WebAssembly

Kova 支持直接把程序编译为轻量的 WebAssembly 模块，运行在浏览器或 WASI 服务端沙箱中：

```bash
# 编译为面向浏览器/无宿主环境的 wasm32 模块
kova build --target=wasm32-unknown-unknown --release

# 编译为支持标准文件与网络能力的 WASI Preview 2 组件
kova build --target=wasm32-wasip2 --release
```

对于平台相关的差异代码，配合第 16 章介绍的 `@cfg(target_family: "wasm")` 即可在同一份代码库里同时支持原生平台和 WebAssembly。
