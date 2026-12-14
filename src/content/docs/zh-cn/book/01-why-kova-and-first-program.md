---
title: "第 1 章：为什么是 Kova？与第一个可验证程序"
description: "理解 Kova 的六大工程支柱，安装单文件工具链，在第一天跑通 kova init / check / run / test，并用 kova explain 与 kova query 建立零幻觉工作流。"
---

## 契约导言

- **工程矛盾**：系统编程长期困在三角拉扯里——追求无 GC 停顿就得承受手写内存管理或复杂生命周期标注；追求并发吞吐就得接受 `async`/`await` 函数染色；追求团队与 AI 协作可靠，却受限于隐式异常、隐式类型转换与漂移的文档。
- **前置依赖**：无。只需一台装有 macOS、Linux 或 Windows 的开发机。
- **本章不变量**：读完本章后，你写下的第一份 Kova 代码不仅能运行，而且其副作用边界与断言结果都经过 `kova check` 和 `kova test` 的静态与运行期双重验证。

---

## 痛点现场

假设你接手了一个命令行工具，代码审查时看到这样一段伪代码：

```text
fn parse_port(raw):
    port = to_int(raw)
    log_to_disk("parsed " + raw)   // 暗藏磁盘 I/O
    return port                    // 失败时悄悄返回 -1 或抛未声明异常
```

三个隐患全部藏在函数体深处：调用方从签名看不出它会写磁盘、看不出它会失败、也无法在不通读全部下游依赖的前提下信任它。当代码库扩大到十万行——或交由自动化代理修改时——这类隐式契约就是事故源头。

Kova 的解法是**六大工程支柱**：

1. **无 GC 且无显式生命周期标注**：普通数据按值传递；拥有堆内存或句柄的资源通过 `@unique` 线性所有权与词法作用域借用静态防泄漏，无需手写 `'a`。
2. **无染色协作并发**：普通函数默认可挂起，不存在 `async`/`await` 分裂；仅对禁止挂起的临界区标注 `@no_suspend`。
3. **显式静态效应**：`@pure`、`@no_alloc`、`@no_suspend`、`@io` 沿调用链静态核验，签名即契约。
4. **显式失败与显式转换**：没有隐藏异常与 `null`，没有静默有损强转；一切失败和截断都在类型与表达式上可见。
5. **严格收敛的语法预算**：v0.5.0 将公开 `@` 注解冻结在 18 个，模板字符串仅保留 `f"..."`，消除方言分裂。
6. **机器可查的单二进制工具链**：编译、静态检查、格式化、测试、签名查询（`kova query`）与错误解释（`kova explain`）全部内置于单个 `kova` 可执行文件。

---

## 最小可运行真相

### 1. 安装与自检

从 [Kova Releases](https://github.com/kova-pl/kova/releases) 下载对应平台的 `kova-v0.5.0` 归档包，将解压后的 `bin` 目录加入系统 `PATH`，随后执行：

```bash
kova --version
kova query std.text.trim --json
```

第一条确认编译器版本为 `0.5.0`；第二条直接从编译器索引查询标准库符号签名，从第一天就用权威索引替代记忆猜测。

### 2. 初始化项目并运行测试

```bash
kova init hello_kova
cd hello_kova
```

`kova init` 生成极简骨架：

```text
hello_kova/
├── mod.kova       # 包名、依赖与构建配置
└── src/
    └── main.kova  # 入口源码
```

将 `src/main.kova` 替换为下面这份包含入口函数与单元测试的完整程序：

```kova
package hello_kova

@pure
fn clamp_port(port: i64) -> i64 {
    if port < 1 {
        return 1
    }
    if port > 65535 {
        return 65535
    }
    return port
}

@io
pub fn main() -> i64 {
    let port = clamp_port(8080)
    println(f"ready on port {port}")
    return 0
}

@test("clamp_port keeps valid port and clamps boundaries")
fn test_clamp_port() -> void {
    assert_eq(clamp_port(0), 1)
    assert_eq(clamp_port(8080), 8080)
    assert_eq(clamp_port(90000), 65535)
}
```

依次执行日常四件套：

```bash
kova check   # 亚秒级静态检查：语法、类型、所有权与效应契约
kova test    # 自动发现并执行所有 @test 函数
kova run     # 编译并运行 main，输出 ready on port 8080
```

这里有四条从第一行代码就成立的事实：

- 每个 `.kova` 文件以 `package <name>` 开头，语句末尾**不需要分号**。
- `main` 必须标注 `pub`，返回 `i64` 作为进程退出码（`0` 表示正常退出）。
- `clamp_port` 标注了 `@pure`，编译器静态担保它绝不执行 I/O 或修改外部状态；`main` 调用了 `println`，因此标注 `@io`。
- 单元测试就是带 `@test("...")` 注解的普通函数，无需额外测试框架即可由 `kova test` 发现并执行。

---

## 故意触发一次编译器拒绝

把 `println` 偷偷放进 `@pure` 函数里，验证静态效应契约不是注释而是硬检查：

```kova
@pure
fn clamp_port(port: i64) -> i64 {
    println(f"debug: {port}")
    return port
}
```

运行 `kova check`，编译器立刻阻断编译并报告 **`E0209`**（违反 `@pure` 契约）。此时不要靠猜，直接询问编译器：

```bash
kova explain --diagnostic E0209
```

`kova explain` 会给出该错误码的精确触发条件与修复路径：要么移除 `println` 保持函数纯粹，要么去掉 `@pure` 并在签名上承认 `@io`。如果你在大型调用链中看不清是哪一层引入了副作用，还可以加上 `--format=agent --explain-trace=E0209` 展开完整传播路径。

---

## 心智模型与机制边界

把 `kova` 工具链理解为一个**四阶段验证闭环**，而不是“写完再编译看看”的黑盒：

| 命令 | 职责 | 典型耗时与使用时机 |
| --- | --- | --- |
| `kova query <symbol> --json` | 查询标准库或当前项目的权威签名、效应与所有权契约 | 写代码**前**查接口，拒绝靠记忆编造 API |
| `kova check` | 执行语法、类型、所有权与静态效应检查，不落盘二进制 | 每次编辑**后**高频运行，最快暴露契约冲突 |
| `kova explain --diagnostic <code>` | 输出任意 `E0xxx` / `Wxxxx` 诊断码的规范说明与改法 | 遇到编译器拒绝时**立即**查询 |
| `kova test` / `kova run` | 运行 `@test` 用例或编译执行 `main` | 静态检查通过后验证运行期行为 |

需要明确一个边界：以 **`E`** 开头的诊断码（如 `E0209`）是硬编译错误，**不可**被任何抑制注解豁免；以 **`W`** 开头的诊断码是 Lint 或迁移警告，可按工程策略治理。

---

## 权衡与惯用写法

| 推荐（Do） | 避免（Avoid） |
| --- | --- |
| 写代码前先 `kova query <symbol>` 核对签名，再落笔 | 凭其他语言经验猜测标准库函数名与参数顺序 |
| 给纯计算辅助函数主动标注 `@pure`，让编译器锁死副作用边界 | 把所有逻辑堆进一个 `@io` 的 `main` 函数里 |
| 每次小改动先跑 `kova check` 与 `kova test` | 攒几百行改动再一次性 `kova run` 排查报错 |
| 单元测试直接用 `@test("清晰描述")` 紧邻被测函数编写 | 只靠手动 `println` 肉眼核对输出 |

---

## 小结与微验证

- **核心结论**：Kova 的第一生产力不是语法糖，而是把副作用（`@pure`/`@io`）、测试发现（`@test`）、接口查询（`kova query`）与错误解释（`kova explain`）统一进同一套静态可验证工作流。

**微验证题**：

1. 将本节 `main` 函数上的 `@io` 改为 `@pure` 并运行 `kova check`，会触发哪个错误码？运行 `kova explain --diagnostic <CODE>` 验证你的判断。
2. 在终端执行 `kova query std.text.starts_with --json`，确认它的参数类型与返回类型分别是什么。
