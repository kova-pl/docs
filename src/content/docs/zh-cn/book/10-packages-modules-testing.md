---
title: "第 10 章：包、模块、可见性与内置测试工程"
description: "掌握 Kova 的 package 多文件共享规则、显式 import、mod.kova 清单、pub 作为增量编译防火墙，以及使用 @test 与 kova test 构建单元与集成测试。"
---

随着项目拆分为多个文件与模块，最常碰到的两类工程问题分别是：隐式传递导入让单个文件难以独立读懂，以及改动私有实现细节却触发下游模块大面积重编。Kova 用“包内共享、文件独立导入、`pub` 增量摘要防火墙”同时兼顾可读性与编译速度。

本章介绍 `package` 组织、显式 `import` 规则、`mod.kova` 清单、`pub` 可见性边界，以及内置 `@test` 单元测试与集成测试工程实践。

## 为什么限制隐式导出与依赖边界

多文件工程最容易在两个地方失控：
1. **读不懂单文件**：如果 `a.kova` 导入了十几个包并默认透传给同目录的 `b.kova`，或者写了 `import std.collections.*`，打开 `b.kova` 时根本不知道 `Map` 或 `parse` 来自哪个包；
2. **改一行等十秒**：你在底层解析模块里只修改了一个私有辅助函数的实现，外部签名和结构体公开布局纹丝不动，构建系统却把所有依赖模块全部推倒重编。

Kova 的模块系统把规则收敛到最小正交集，让**单文件可局部解析**，同时让**`pub` 边界天然成为增量编译防火墙**。

---

## `package`、`import` 与 `mod.kova`

### `package` 与同包多文件规则

每个 `.kova` 源文件的第一条非注释语句必须是 `package` 声明。同一个目录下声明相同 `package` 名称的多个 `.kova` 文件**共享同一个包作用域**：

```text
logaudit/
├── mod.kova
├── src/
│   ├── main.kova      // package logaudit
│   ├── cli.kova       // package logaudit（与 main.kova 同包，可直接互访私有项）
│   └── config/
│       └── parser.kova // package logaudit.config（独立子包，只能访问外部的 pub 项）
└── tests/
    └── audit_test.kova // package logaudit_test（集成测试包）
```

两条核心隔离纪律：
- **包内共享实现**：同包内不同文件中的非 `pub` 函数、结构体、私有字段彼此可见；
- **文件独立 `import`**：每个 `.kova` 文件必须独立声明自己的 `import`——`main.kova` 导入的 `std.fs` 绝不会隐式泄漏进 `cli.kova`。任何单个文件拿给人类或智能体审阅，都能在顶部 10 行内看清全部外部依赖。

### `import` 语法与排序

Kova 支持包限定导入与花括号选择性导入，**彻底禁止通配符导入（如 `import pkg.*`，报错 `E0152`）**与**循环包依赖（报错 `E0150`）**：

```kova
// 1. 包限定导入（推荐默认）与别名
import std.io
import logaudit.config as cfg

// 2. 选择性符号导入（支持重命名）
import std.collections.{Vec, CapacityRejected}
import logaudit.config.{AuditRule, ConfigErr as ParseError}
```

运行 `kova fmt` 时，编译器会自动去重并按两段稳定排序每个文件顶部的 `import`：
1. 标准库（`std` 与 `std.*`）按字典序排在前面；
2. 空一行后，项目内部包与 `x.*` 扩展包按字典序排在后面。

### 清单文件 `mod.kova` 与四层标准库边界

项目根目录的 `mod.kova` 声明项目元信息、版本约束、实验性标准库授权与能力审计清单：

```kova
Mod { name: "logaudit", edition: "0.5" }
kova_version = "0.5.0"
allow_experimental = ["std.testing"]

[capabilities]
fs = ["configs", "logs"]
```

- `allow_experimental`：按精确包名列明已授权的 `@experimental` 标准库（12 个实验包之一，如 `std.cli`、`std.testing`）；未授权导入会收到 `W0113` 告警。
- `[capabilities]`：允许 `fs`、`net`、`env`、`proc`、`ffi`、`unsafe` 键，用于静态架构治理与审计（v0.5.0 执行模式校验）。
- **四层边界提醒**：日常优先使用 23 个 **Tier 1 冻结核心包**（如 `std.fs`、`std.io`、`std.text`、`std.mem`、`std.collections`、`std.err`）与 13 个离线扩展包 `x.*`；内部包 `std.sys`、`std.contracts`、`std.internal`、`std.recipes` 严禁应用导入（触发 `E0925`）。完整分层目录见《语言参考 · 04 标准库契约》。

---

## 基本用法：可见性边界与内置测试

Kova 的可见性只有两档：**默认（包内私有）**与 **`pub`（跨包公开）**，正交作用于函数、类型、方法及结构体字段。

Kova v0.5.0 的单元测试与集成测试统一使用 **`@test("...") fn ...() -> void`** 注解声明（注意：早期 `test "..." { ... }` 块语法已在 v0.5.0 退役）。

```kova
// 文件：src/port_spec.kova
package netcfg.port

pub enum PortErr {
    ZeroPort,
}

pub struct ValidatedPort {
    raw: u16, // 私有字段：保护“端口非零”的不变量，也允许内部更改表示而不破坏外部
}

impl ValidatedPort {
    pub fn try_new(value: u16) -> Result[ValidatedPort, PortErr] {
        if value == 0 {
            return Err(PortErr.ZeroPort)
        }
        return Ok(ValidatedPort { raw: value })
    }

    pub fn value(self) -> u16 {
        return self.raw
    }
}

// 同包单元测试：可直接验证包内私有细节，也可按公开入口验证
@test("ValidatedPort rejects zero and preserves non-zero port")
fn test_port_invariant() -> void {
    assert_eq(ValidatedPort.try_new(0) == Err(PortErr.ZeroPort), true)
    let p = ValidatedPort.try_new(8080) catch {
        assert(false, "8080 should succeed")
        return
    }
    assert_eq(p.value(), 8080)
}
```

### 单元测试 vs 集成测试组织

- **单元测试**：直接写在 `src/*.kova` 同包内（或同目录 `*_test.kova` 且声明相同 `package`），可以测试包内私有函数；在 `kova build` 编译生产产物时不会把测试入口打包进可执行程序。
- **集成测试**：放在项目根目录 `tests/*.kova` 中，声明独立测试包（如 `package netcfg_test`），通过 `import netcfg.port.{ValidatedPort}` **只经由 `pub` API 测试对外契约**。

常用测试与文档校验命令：

```bash
kova test                  # 发现并运行全部 @test 函数
kova test --doc            # 校验 //! 与 /// 文档注释中的代码示例
kova check --format=agent  # 快速前端增量检查（跳过后端代码生成与链接）
```

如果某条边界测试暂时还没实现，可以加上 `todo:` 原因标记：

```kova
@test("ipv6 zone id parsing", todo: "待第 11 章补齐地址解析器")
fn test_ipv6_zone() -> void {
    assert_eq(1, 2)
}
```

带 `todo:` 的测试失败不会阻断测试集；**一旦后续代码修复使它意外通过，`kova test` 会主动报 `E0810`**，强制提醒你摘掉过时的 `todo:` 标记，避免测试状态失真。

---

## 编译器会拦截什么：跨包绕过私有构造（`E0212`）

在集成测试包 `tests/integration_test.kova` 中，如果试图绕过 `ValidatedPort.try_new` 直接用结构体字面量构造包含私有字段的 `ValidatedPort`：

```kova
package netcfg_test

import netcfg.port.{ValidatedPort}

@test("bypass invariant fails at compile time")
fn test_bypass() -> void {
    let illegal = ValidatedPort { raw: 0 }
    let _ = illegal.value()
}
```

运行 `kova test` 立即被编译器拒绝：

```text
error[E0212]: cannot construct struct `ValidatedPort` with private field `raw` from package `netcfg_test`
 --> tests/integration_test.kova:7:19
  |
7 |     let illegal = ValidatedPort { raw: 0 }
  |                   ^^^^^^^^^^^^^^^^^^^^^^^^ field `raw` is package-private to `netcfg.port`
```

运行 `kova explain E0212` 查看详情。修复方法就是通过公开构造器 `ValidatedPort.try_new(0)`，把不变量守卫彻底锁死在包边界内部。

---

## 增量编译原理：为什么 `pub` 是防火墙？

Kova 编译器在每个包边界维护一份**模块摘要（Module Summary）**，其中只记录两样东西：
1. 所有 `pub` 函数、方法、常量的签名与静态效应标注；
2. 所有 `pub` 结构体、枚举的字段可见性与内存布局摘要。

```text
修改 src/port_spec.kova 中的私有辅助函数 / 私有字段逻辑
        │
        ▼
重新计算 netcfg.port 的模块摘要 ──▶ 与上次缓存摘要完全一致！
        │
        ├──▶ 仅重编 netcfg.port 自身
        └──▶ 下游依赖 netcfg.port 的 20 个包与 tests/ 全部命中摘要缓存，0 次级联重编
```

只有当你修改了 `pub` 项的签名或公开布局，摘要指纹才会变化并向直接依赖方传播。这不仅让 `kova check` 维持亚秒级反馈，也让重构私有实现变得毫无心理负担。

### 透明重导出 vs 独立封装（Newtype）

当外层门面（Facade）包想对外暴露上游包的类型时，有两种截然不同的选择：
- **`pub type Port = upstream.Port`**：**透明重导出**，与原类型完全等价，消费者保留原类型全部字段与方法；
- **`pub struct ServicePort { inner: upstream.Port }`**：**独立新类型（Newtype）**，隐藏内部字段、拥有独立的规范类型身份，可用于隔离外部依赖变化（保护增量摘要稳定）。

---

## 实践建议

| 场景 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **跨文件导入** | 每个 `.kova` 独立显式 `import`，优先包限定 `io.eprintln` | 尝试写通配符 `import std.*`（`E0152`）或期待同包其他文件帮你导入 |
| **保护不变式与编译边界** | 字段保持包内私有，仅暴露经过校验的 `pub fn try_new` | 为了图方便把内部状态字段全标 `pub`，丧失不变量与摘要防火墙 |
| **消除循环包依赖** | 将共享领域错误与基础类型下沉到独立底层包（如 `app.types`） | 两个包互相 `import`（触发 `E0150`） |
| **验证公开 API 契约** | 在 `tests/` 建独立集成测试包，只调用 `pub` 接口 | 把所有测试塞在生产包里且大量依赖私有字段绕过校验 |
| **延后实现的测试** | 用 `@test("...", todo: "原因")` 记录明确理由 | 用空测试函数体或注释掉断言（受 CI 治理棘轮 `E1905` 拦截） |
