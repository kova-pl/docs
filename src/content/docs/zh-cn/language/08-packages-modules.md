---
title: "包、模块与依赖管理"
description: "掌握 Kova 的包可见性、mod.kova 纯静态清单、工作区、PubGrub 依赖解析、subdir 子目录包与双哈希 Git 锁定。"
sidebar:
  order: 8
  label: "08 · 包、模块与依赖管理"
---

随着代码规模增长，清晰的模块边界与可重现的依赖构建变得至关重要。Kova 的包系统由语言级可见性规则、`mod.kova` 纯静态清单以及内建的依赖解析与锁文件机制共同构成。

## 包声明与导入

每个 `.kova` 文件顶部通过 `package` 声明所属包：

```kova
package my_service.router

import std.collections.{Vec}
import std.http.{HttpClient}
```

- **精确导入**：推荐 `import pkg.{Sym1, Sym2}` 显式列出所需符号，既避免命名空间污染，也让 `.bmeta` 增量编译追踪精确到符号级。
- **可见性控制**：包内顶层声明默认仅对当前包可见；添加 `pub` 后才对其他包暴露。
- **包布局**：标准库位于 `std.*`（如 `std.http`、`std.json`、`std.resilience` 等 52 个核心包），生态扩展包位于 `x.*`（如 `x.config`、`x.toml`、`x.yaml`、`x.ui`）。

## 纯静态清单：`mod.kova`

项目根目录的 `mod.kova` 描述模块身份、期望编译器版本、源码路径、能力声明与外部依赖：

```kova
Mod {
    name: "edge_gateway",
    version: "0.2.0",
    fingerprint: 0x3a91_c402_881b_4d10,
    kova: "0.5.1",
    paths: ["src"],
    capabilities: [],
    deps: {
        http_kit: {
            git: "https://github.com/example-org/http-kit.git",
            version: "^1.2.0",
            subdir: "packages/kit",
        },
    },
}
```

`mod.kova` 的核心设计原则是**零代码执行**：编译器仅将其作为纯静态数据结构解析，不存在类似 `build.py` 或动态脚本的任意代码执行风险，解析速度极快且完全可缓存。

### `subdir` 单仓多包支持

当一个 Git 仓库（Monorepo）中包含多个独立包时，可在依赖声明中直接指定 `subdir: "packages/kit"`，无需拆仓或发布额外镜像即可精准拉取目标子包。

## 多包工作区：`kova.work`

当项目由多个紧耦合的本地包组成时，使用 `kova init --work` 创建 `kova.work` 工作区清单：

```kova
Workspace {
    members: ["packages/core", "packages/cli"],
}
```

在工作区根目录下，以下命令均支持统一调度或按包过滤：

```bash
kova build --workspace
kova test -p core
```

## 依赖解析与供应链安全

### 纯 Kova PubGrub 解析器

执行 `kova fetch` 时，工具链内置的**纯 Kova 实现的 PubGrub 版本冲突求解器**会计算满足所有语义化版本约束（SemVer）的最小兼容依赖图。当出现版本冲突时，PubGrub 能输出清晰的因果链而非晦涩的回溯报错。

### `kova.lock` 与双哈希 Git 锁定

解析完成后，工具链生成确定性的 `kova.lock` 锁文件。为满足现代供应链审计与双算法迁移需求，`kova.lock` 对 Git 依赖实施严格校验：

- **Git 提交双哈希支持**：同时支持标准的 **40 位十六进制 SHA-1** 与 **64 位十六进制 SHA-256** Git 提交 ID，拒绝非规范或模糊引用。
- **内容完整性校验**：记录依赖包的 **BLAKE3** 内容摘要；离线构建时（`kova fetch --offline`）若本地缓存摘要与 `kova.lock` 不一致，构建会立即中止。

:::tip[离线与 CI 环境]
在 CI 或隔离环境中，将 `kova.lock` 纳入 Git 版本控制并使用 `kova fetch --offline`，可保证每次构建使用的源码比特级完全一致。
:::
