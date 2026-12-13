---
title: 第 3 章：Kova 快速导览
description: 通过一个完整的日志统计小程序，一次性体验 Kova v0.5.0 的类型、模式匹配、容器、错误处理、defer/errdefer 与测试。
sidebar:
  label: "03　快速导览"
  order: 3
---

在逐章深入语法细节之前，最好的学习方式是直接看一段**真实、惯用、具备生产级防御意识**的 Kova v0.5.0 代码。

本章我们将编写一个小型日志延迟统计模块：它解析一组请求耗时文本，忽略注释与空行，过滤异常值，用定长与动态容器记录统计结果，通过显式错误传播处理非法输入，并附带纯函数规格检查与单元测试。

## 完整示例：请求延迟统计器

把下面这段代码保存为 `latency_tour.kova`：

```kova
package tour.latency

import std.collections.{Vec}
import std.text.{starts_with, trim}

/// 解析或统计阶段可能出现的领域错误
pub enum ParseErr {
    EmptyInput,
    InvalidNumber(i64),
    NegativeLatency(i64),
    CapacityFull,
}

/// 不可变值类型：聚合后的统计摘要
pub struct Summary {
    pub count: i64,
    pub total_ms: i64,
    pub max_ms: i64,
}

impl Summary {
    /// 纯计算方法：不分配内存、不挂起、无副作用
    @pure
    @no_alloc
    @no_suspend
    pub fn avg_ms(self) -> i64 {
        if self.count == 0 {
            return 0
        }
        return self.total_ms / self.count
    }
}

/// 将十进制文本解析为非负整数；遇到非法字符返回 None
@pure
@no_alloc
fn parse_positive_i64(raw: String) -> Option[i64] {
    let text = trim(raw)
    if text == "" {
        return None
    }
    let mut acc: i64 = 0
    let mut i: i64 = 0
    while i < text.len() {
        let ch = text.byte_at(i)
        if ch < 48 || ch > 57 {
            return None
        }
        let digit = ch - 48
        let Some(next) = acc.checked_mul(10) else { return None }
        let Some(sum) = next.checked_add(digit) else { return None }
        acc = sum
        i += 1
    }
    return Some(acc)
}

/// 解析多行样本，返回聚合后的 Summary
pub fn analyze_samples(lines: []String) -> Result[Summary, ParseErr] {
    let mut samples = Vec[i64].new()
    // 无论正常返回还是提前 Err 返回，函数退出时必然释放 samples
    defer samples.destroy()

    // 预分配容量，避免循环内反复扩容
    samples.try_reserve(builtin.try_to[usize](lines.len()) ?? 0) catch {
        return Err(ParseErr.CapacityFull)
    }

    let mut line_no: i64 = 0
    for line in lines {
        line_no += 1
        let trimmed = trim(line)
        if trimmed == "" || starts_with(trimmed, "#") {
            continue
        }
        if starts_with(trimmed, "-") {
            return Err(ParseErr.NegativeLatency(line_no))
        }
        let Some(ms) = parse_positive_i64(trimmed) else {
            return Err(ParseErr.InvalidNumber(line_no))
        }
        samples.push_reserved(ms) catch {
            return Err(ParseErr.CapacityFull)
        }
    }

    if samples.is_empty() {
        return Err(ParseErr.EmptyInput)
    }

    let mut total: i64 = 0
    let mut max_val: i64 = 0
    for ms in samples.as_slice() {
        total += ms
        if ms > max_val {
            max_val = ms
        }
    }

    return Ok(Summary {
        count: samples.len(),
        total_ms: total,
        max_ms: max_val,
    })
}

/// 辅助包装：使用后缀 `?` 向上传播错误并格式化报告
pub fn format_report(lines: []String) -> Result[String, ParseErr] {
    let summary = analyze_samples(lines)?
    let avg = summary.avg_ms()
    return Ok(f"samples={summary.count}, avg={avg}ms, max={summary.max_ms}ms")
}

fn main() {
    let raw: [5]String = [
        "# api gateway latency (ms)",
        "12",
        "45",
        "",
        "18",
    ]
    let report = format_report(raw[0..5]) catch err {
        match err {
            ParseErr.EmptyInput => "错误：没有有效样本",
            ParseErr.InvalidNumber(line) => f"错误：第 {line} 行不是合法数字",
            ParseErr.NegativeLatency(line) => f"错误：第 {line} 行延迟为负值",
            ParseErr.CapacityFull => "错误：样本缓冲区容量不足",
        }
    }
    println(report)
}

@test("valid latency samples compute summary")
fn test_valid_samples() -> void {
    let input: [3]String = ["10", "20", "30"]
    let result = analyze_samples(input[0..3]) catch {
        assert_msg(false, "expected valid summary")
        return
    }
    assert_eq(result.count, 3)
    assert_eq(result.avg_ms(), 20)
    assert_eq(result.max_ms, 30)
}
```

运行它：

```bash
kova run latency_tour.kova
# 输出: samples=3, avg=20ms, max=30ms

kova test latency_tour.kova
# 输出: 1 passed
```

## 逐段拆解你刚刚看到的 Kova 特性

短短一百行代码已经浓缩了 Kova v0.5.0 最核心的八个设计习惯：

### 1. 显式包声明与限定导入

```kova
package tour.latency

import std.collections.{Vec}
import std.text.{starts_with, trim}
```

每个源文件都以 `package` 开头，导入清晰地列出依赖包与需要的公开符号，不支持会污染命名空间的通配符导入（`*`）。

### 2. 方括号泛型与定长数组 `[N]T`

- 泛型容器与通用代数类型一律使用方括号：`Vec[i64]`、`Option[i64]`、`Result[Summary, ParseErr]`。
- 定长数组写作 `[5]String`（长度在前、元素类型在后），切片写作 `[]String`。这种从左到右阅读的方式非常自然：`[5]String` 读作“5 个 `String` 组成的数组”，`[]String` 读作“`String` 的切片”。

### 3. 值语义与可控可变性

变量默认不可变（`let text = trim(raw)`），只有显式标注 `let mut` 的绑定才允许重新赋值或原地修改。同样，结构体方法默认以只读方式接收 `self`，需要修改内部状态的方法必须声明 `mut self`。

### 4. `let ... else`、`??`、后缀 `?` 与 `catch`

Kova 用四把顺手的小工具覆盖了日常 99% 的可选值与错误流：

- **`let Some(x) = expr else { ... }`**：当 `Option[T]` 为 `None` 时提前退出当前块或函数，避免层层嵌套 `if`/`match`。
- **`expr ?? fallback`**：当 `Option[T]` 为 `None` 时直接取右侧默认值。
- **`expr?`（后缀传播）**：在返回 `Result` 的函数中，若表达式为 `Err(e)` 则立即向上传播 `Err(e)`，否则解包出 `Ok` 内的值。
- **`expr catch err { ... }`**：就地处理错误并恢复出一个替代值，或执行提前返回。

### 5. 两阶段容量预留与零分配写入

注意 `analyze_samples` 中这段极具 Kova 特色的写法：

```kova
let mut samples = Vec[i64].new()
defer samples.destroy()

samples.try_reserve(builtin.try_to[usize](lines.len()) ?? 0) catch {
    return Err(ParseErr.CapacityFull)
}
// ...
samples.push_reserved(ms) catch { ... }
```

- `Vec[i64].new()` 是**绝对零分配、绝不失败**的空容器构造；
- `try_reserve(additional)` 提前申请可容纳增量元素的空间；
- 之后循环内调用 `push_reserved(ms)` 带有 `@no_alloc` 保证，绝不会在热循环中偷偷触发堆分配。

### 6. `defer` 驱动的确定性清理

Kova 不依赖隐式析构触发时机。创建了拥有堆内存的 `samples` 后，紧接着在下一行写上 `defer samples.destroy()`。无论函数在后面的哪一行通过 `return Err(...)` 提前返回，还是顺利走到结尾，编译器都会在退出当前词法作用域时按后进先出（LIFO）顺序准确执行清理。

### 7. 静态效果注解

示例中的函数带有 `@pure`、`@no_alloc` 和 `@no_suspend`（完整效应集还包括用于显式声明 I/O 边界的 `@io`）：

- 编译器会**静态验证**标注了 `@pure` 或 `@no_alloc` 的函数体内确实没有调用带副作用或堆分配的函数；
- 这些注解不是“仅供参考的注释”，而是编译器与调用方共同遵守的强契约；
- 入口函数 `fn main()` 默认返回退出码 `0` 且无需标注 `pub` 或 `@io`，只有在需要返回自定义退出码时才写成 `fn main() -> i64`。

### 8. `f"..."` 字符串插值与一等 `@test`

- 字符串格式化统一采用 `f"samples={summary.count}, avg={avg}ms"`，支持在花括号内直接写表达式以及格式说明符（如 `{val:x}`、`{ratio:.2}`）。
- 测试无需单独的外部测试框架：给任意无参函数加上 `@test("描述")` 即可被 `kova test` 自动发现并执行。

---

至此，你已经对 Kova 的整体面貌有了清晰直觉。从下一部分（第 4 章）开始，我们将逐一系统剖析 Kova 语言的核心基石。
