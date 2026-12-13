---
title: 第 9 章：包、模块与可见性
description: 掌握 Kova v0.5.0 的 package 与多文件组织、限定导入与选择性导入、pub 可见性边界、mod.kova 清单以及标准库四层包边界。
sidebar:
  label: "09　包、模块与可见性"
  order: 9
---

当代码从单文件脚本成长为多模块系统时，清晰的命名空间与边界规则至关重要。Kova 的模块系统刻意保持简单、可局部解析：看到任何一个标识符，你都能在当前文件顶部立刻追溯它的来源。

## `package` 与同包多文件

每个 `.kova` 源文件的第一条非注释语句是 `package` 声明：

```kova
package app.pricing
```

在同一个目录中声明相同 `package` 名称的多个 `.kova` 文件**共享同一个包作用域**：

```text
my_service/
├── mod.kova
└── src/
    ├── main.kova      // package app
    ├── model.kova     // package app
    └── pricing.kova   // package app
```

- 同一包内不同文件的所有声明（包括非 `pub` 的包内私有函数、结构体与私有字段）彼此可见；
- **每个源文件独立声明自己的 `import`**——不会因为 `model.kova` 导入了 `std.json` 就隐式把 `std.json` 暴露给 `pricing.kova`。

这种“包共享内部实现、文件显式声明外部依赖”的规则，使得任何单个文件都可以被人类或智能体独立读懂。

## `import` 导入语法

Kova 强制明确的命名导入，**完全禁止通配符导入（如 `import foo.*`）**。支持以下三种形式：

### 1. 包限定导入（推荐默认）

```kova
import std.io
import support.parser
import support.parser as input   // 使用 `as` 重命名限定符以消除冲突
```

导入后通过最后一段包名（或别名）限定访问：`parser.parse(...)`、`input.parse(...)`、`io.eprintln(...)`。

### 2. 选择性符号导入

对于高频使用的类型、Trait 或枚举构造器，可以使用花括号 `{ ... }` 选择性导入到当前文件作用域，并支持逐项别名：

```kova
import std.collections.{Vec, HashMap, CapacityRejected}
import support.model.{Node, Token.Word as Word}
```

### 3. 导入排序规范

运行 `kova fmt` 时，格式化工具会自动对每个文件顶部的 `import` 块去重并按两段稳定排序：

1. 标准库导入（`std` 与 `std.*`）按字典序排在前面；
2. 空一行后，项目内部包与外部/扩展包（如 `x.*`）按字典序排在后面。

如果你正在把老代码整理为规范限定调用，可以使用 `kova tidy --fix <path> --check` 预览修改，再去掉 `--check` 自动重写。

## 可见性与封装边界

Kova 的可见性模型极简且正交：

- **默认（无修饰词）**：包内私有（package-private），仅同一 `package` 内的源文件可访问。
- **`pub`**：对外公开，允许其他包导入与使用。

这一规则同时适用于函数、常量、结构体、枚举、Trait、方法以及结构体的每一个字段：

```kova
pub struct ConnectionConfig {
    pub host: String,      // 外部可直接读写
    pub port: u16,         // 外部可直接读写
    internal_token: i64,   // 包内私有：外部无法直接构造或篡改
}
```

### 透明重导出 vs 独立封装

当一个门面（Facade）包希望重新导出上游包的类型时，有两种截然不同的写法：

```kova
// 1. 透明重导出：与 upstream.Token 是同一个规范类型身份，
//    消费方保留原有字段可见性与全部方法
pub type Token = upstream.Token

// 2. 独立新类型（Newtype）：拥有全新的规范身份，
//    可隐藏内部表示并定义自己的不变量构造器
pub struct SessionToken {
    inner: upstream.Token,
}
```

### 私有字段与权限边界的本质区别

再次重申 Kova 的核心架构观：

- **私有字段**用于保护纯值类型的**数据不变量**（例如端口非零、非空路径），但纯值可以被自由复制，不构成不可伪造的系统权限；
- **资源权限（Authority）**只能由带 `@unique` 的线性资源类型承载（例如打开的文件句柄、写锁令牌或能力句柄）——它只能由授权签发方创建，只能通过 `move` 转移，不能被复制伪造。

## 清单文件 `mod.kova`

项目根目录的 `mod.kova` 声明包元信息、语言版次、实验性标准库授权以及能力声明：

```kova
Mod { name: "order_service", edition: "0.5" }
kova_version = "0.5.0"
allow_experimental = ["std.http", "std.testing"]

[capabilities]
net = true
fs = ["config", "data"]
```

各项配置的精确语义（对应 v0.5.0 规范）：

- **`Mod { name, edition }`**：必需记录。`edition` 接受 `"0.5"` 或 `"0.5.0"`。
- **`kova_version`**：可选，声明最低编译器版本（`major.minor.patch`）。
- **`allow_experimental`**：可选，按**精确且不重复**的包名列表显式授权使用实验性标准库（不支持通配符）。未在清单中声明而直接导入实验包时，编译器会发出警告 `W0113` 并给出授权提示。
- **`[capabilities]`**：可选的末尾能力声明表，仅允许使用唯一键 `fs`、`net`、`env`、`proc`、`ffi`、`unsafe`，取值为布尔值或非空作用域字符串数组。在 v0.5.0 中，该表由编译器执行模式校验用于静态审计与治理，尚不作为运行期沙箱强制拦截。

## Kova v0.5.0 标准库四层包边界

从 v0.5.0 起，Kova 清晰划分了整个随包分发库生态的四个稳定层级，方便开发者与智能体准确判断依赖的稳定性承诺：

| 层级 | 数量 | 包含包 | 稳定性与导入规则 |
| --- | ---: | --- | --- |
| **Tier 1 冻结核心 (`TIER1_FREEZE`)** | 23 | `std.bytes`, `std.collections`, `std.encoding`, `std.err`, `std.fmt`, `std.fs`, `std.hash`, `std.io`, `std.iter`, `std.json`, `std.math`, `std.mem`, `std.net`, `std.os`, `std.path`, `std.process`, `std.rand`, `std.regex`, `std.sync`, `std.task`, `std.text`, `std.time`, `std.url` | 0.5.x 全系列保持公共契约兼容，直接导入无警告。 |
| **实验性标准库 (`STD_EXPERIMENTAL`)** | 12 | `std.alloc`, `std.cli`, `std.compress`, `std.crypto`, `std.http`, `std.meta`, `std.obs`, `std.signal`, `std.testing`, `std.tls`, `std.unicode`, `std.uuid` | 带包级 `@experimental` 标记；未在 `mod.kova` 中列入 `allow_experimental` 时导入产生 `W0113`。 |
| **官方扩展包 (`x.*`)** | 13 | `x.archive`, `x.cache`, `x.config`, `x.csv`, `x.decimal`, `x.diag`, `x.dotenv`, `x.resilience`, `x.schema`, `x.semver`, `x.toml`, `x.validate`, `x.yaml` | 随工具链离线分发，聚焦应用层格式与治理组件，独立演进。 |
| **内部实现包 (`INTERNAL_ONLY`)** | 4 | `std.sys`, `std.contracts`, `std.internal`, `std.recipes` | 仅供编译器与标准库自身使用；**外部项目导入将直接被编译器拒绝（`E0925`）**。 |

> **查询任何标准库符号的最佳习惯**：在翻找源码之前，直接运行 `kova query <symbol> --json`（例如 `kova query std.io.read_exact --json`），即可一次性获得它的所属层级、稳定状态、精确签名、效果注解与可编译示例。

---

至此，我们已经完成了 Kova 核心语法与模块体系的全面学习。接下来进入全书最关键的第三部分：**内存安全、线性所有权、确定性资源释放、内存管理器与错误处理**。
