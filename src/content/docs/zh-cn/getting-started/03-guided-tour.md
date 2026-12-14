---
title: 第 3 章：动手写一个配置解析小程序
description: 通过从零构建一个命令行端口与延迟解析小工具，一步步体验变量、Option/Result、模式匹配、Vec、defer 与单元测试。
sidebar:
  label: "03　快速导览"
  order: 3
---

光看概念很容易迷糊，最好的入门方式是一起动手写一个真实的小程序。

这一章我们不堆砌高级特性，而是分四步写一个**端口配置解析器**：它接收几行文本配置（比如 `"8080"`、`" # 注释 "`、`"bad"`），把合法端口号解析出来存入列表，跳过空行和注释，并在遇到错误时给出明确原因。

## 第一步：从单个字符串解析端口号

先新建一个项目：

```bash
kova init port_parser
cd port_parser
```

打开 `src/main.kova`，我们先写一个只解析单行文本的函数：

```kova
package port_parser

import std.text.{parse_u64, trim}

fn parse_port(raw: String) -> Option[u64] {
    let text = trim(raw)
    if text == "" {
        return None
    }
    return parse_u64(text)
}

@io
pub fn main() -> i64 {
    match parse_port(" 8080 ") {
        Some(port) => println(f"解析成功，端口为: {port}"),
        None => println("不是有效的端口号"),
    }
    return 0
}
```

运行 `kova run`，终端会打印 `解析成功，端口为: 8080`。

这里发生了三件事：

1. `import std.text.{parse_u64, trim}` 从标准库引入了去空白函数 `trim` 和无符号整数解析函数 `parse_u64`。
2. `parse_port` 的返回类型是 `Option[u64]`：因为输入可能是空字符串或非数字，它可能“没有结果”（`None`），也可能“有一个结果”（`Some(port)`）。
3. `match` 强制你同时处理 `Some` 和 `None` 两种情况——你不可能忘记检查空值而崩溃。

## 第二步：加上端口范围校验与 `Result`

`Option` 只告诉调用者“有还是没有”，但写配置工具时，我们通常还想知道**具体为什么错了**（比如是空行、非数字，还是端口号超出了 `1..=65535`）。

这时用 `enum` 定义一个错误类型，并把返回值换成 `Result[u64, PortErr]`：

```kova
pub enum PortErr {
    Empty,
    InvalidNumber,
    OutOfRange(u64),
}

fn check_port(raw: String) -> Result[u64, PortErr] {
    let text = trim(raw)
    if text == "" {
        return Err(PortErr.Empty)
    }

    // let ... else：如果解析返回 None，直接提前返回 Err
    let Some(port) = parse_u64(text) else {
        return Err(PortErr.InvalidNumber)
    }

    if port == 0 || port > 65535 {
        return Err(PortErr.OutOfRange(port))
    }

    return Ok(port)
}
```

注意 `let Some(port) = parse_u64(text) else { ... }` 这个写法：当 `parse_u64` 成功时，解包出来的 `port` 直接进入后续作用域；失败时立刻执行 `else` 块提前返回，不用把正常逻辑包进层层嵌套的 `if` 里。

## 第三步：用 `Vec` 收集多行结果，并用 `defer` 释放内存

现在我们来解析一组配置行，把合法端口收集到一个动态数组 `Vec[u64]` 中。因为 Kova 没有垃圾回收器，动态申请了内存的容器需要在离开函数前释放：

```kova
import std.collections.{Vec}
import std.text.{parse_u64, starts_with, trim}

pub fn collect_ports(lines: []String) -> Result[u64, PortErr] {
    let mut ports = Vec[u64].new()
    // 无论后面是正常返回还是遇到错误提前退出，离开函数时都会执行 destroy()
    defer ports.destroy()

    for line in lines {
        let trimmed = trim(line)
        if trimmed == "" || starts_with(trimmed, "#") {
            continue
        }
        // 后缀 `?`：如果 check_port 返回 Err，立刻把错误向上返回
        let port = check_port(trimmed)?
        ports.try_push(port) catch {
            return Err(PortErr.InvalidNumber)
        }
    }

    return Ok(builtin.to[u64](ports.len()))
}
```

这段代码里有两个 Kova 非常核心的习惯：

- **`let mut ports`**：`let` 变量默认不可变；因为后面要往 `ports` 里 `try_push`，所以必须显式写上 `mut`。
- **`defer ports.destroy()`**：把清理语句紧挨着创建语句写在一起。不管函数从哪个 `return` 或 `?` 退出，编译器都会保证在退出前执行 `ports.destroy()`，既没有泄漏，也不用翻到函数结尾才猜有没有释放。

## 第四步：写一个单元测试验证它

在 Kova 里，测试直接写在普通函数上，加上 `@test` 注解即可：

```kova
@test("collect_ports ignores comments and counts valid ports")
fn test_collect_ports() -> void {
    let sample: [4]String = [
        "# web service",
        "8080",
        "  ",
        "443",
    ]
    let res = collect_ports(sample[0..4])
    assert_eq(res == Ok(2), true)
}

@test("check_port rejects port 0")
fn test_reject_zero() -> void {
    let res = check_port("0")
    assert_eq(res == Err(PortErr.OutOfRange(0)), true)
}
```

运行测试：

```bash
kova test
```

你会看到两个测试全部通过。

---

至此，你已经亲手用到了 Kova 最核心的一组积木：`let` / `mut`、`Option` / `Result`、`enum`、`match`、`?`、`Vec`、`defer` 和 `@test`。从下一章开始，我们逐一展开这些概念的细节与边界条件。
