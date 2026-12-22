---
title: "极速编译与守护进程"
description: "理解 Kova 如何通过 .bmeta 接口防火墙、内存态 LLVM 流水线、全局内容寻址缓存与 kova daemon 实现亚秒级增量反馈。"
sidebar:
  order: 17
  label: "极速编译与守护进程"
---

系统语言往往面临一个两难：既要做到原生机器码的极致运行性能与严格的静态检查，又要在日常开发与 Agent 高频迭代中保持亚秒级的反馈速度。Kova 的工具链从底层架构上消除了全量重编译的常见瓶颈，将增量编译、缓存复用与内存态编译融为一体。

## `.bmeta` 接口防火墙

在传统的多文件编译模型中，只要上游包的任意文件发生改动，下游所有依赖包都必须重新解析和类型检查。Kova 在包边界引入了 **`.bmeta`（Binary Metadata）接口防火墙**：

- 每个包在语义检查完成后，都会生成一个规范化的接口摘要（可通过 `kova check --emit-bmeta` 查看），其中仅包含公开符号签名、泛型约束、布局信息与静态效应摘要。
- 当你修改某个函数的内部实现体而未改变其公开签名或效应契约时，该包的 `.bmeta` 指纹保持不变。
- 下游依赖包直接复用缓存中的 `.bmeta`，完全跳过对上游实现体的重新检查与前端降级。

:::tip[接口与实现解耦]
在设计大型工程的包边界时，保持公开 API 签名与静态效应标注（如 `@pure`、`@no_suspend`）的稳定，可以最大化 `.bmeta` 防火墙的命中率，让局部修改的编译开销严格保持在 O(改动文件) 量级。
:::

## 内存态 LLVM 流水线与双后端

磁盘 I/O 与频繁拉起外部编译器进程是冷启动延迟的主要来源。Kova 编译器在代码生成阶段采用**内存态流水线**：

- **默认 LLVM 后端（`--backend=llvm`）**：编译器在进程内直接构建并优化 LLVM IR，最终只在必要时将目标文件落盘或直接交由链接器处理，省去了大量的中间 `.ll` / `.bc` 临时文件读写。
- **Direct 后端（`--backend=direct`）**：在 `-O0` 快速开发与调试场景下，可选用直接生成机器码的轻量级后端，进一步缩短编辑-运行（edit-run）循环的等待时间。
- **多粒度优化档位**：开发期默认 `-O0`，发布构建使用 `--release`（等价于 `-O3`），同时支持 `-O2`、`-Os`、`-Oz` 以及 `--timings` / `--timings-chrome <path>` 导出编译耗时火焰图。

## 全局内容寻址缓存（Global CAS）

Kova 内置了基于内容寻址存储（Content-Addressed Storage, CAS）的构建缓存系统。所有编译单元的产物都以输入源码、`.bmeta` 摘要、目标三元组（`--target`）及编译选项的加密哈希为键进行存储。

这意味着：

1. **跨项目与跨分支复用**：只要标准库或第三方依赖的编译输入一致，不同工作区、不同 Git Worktree 之间可以直接零成本复用同一份缓存产物。
2. **并发安全与锁机制**：多进程或并行 Agent 同时触发编译时，CAS 通过原子文件锁协调写入，防止缓存损坏。

常用缓存管理命令如下：

```sh
# 查看全局与本地缓存路径、占用空间及命中统计
kova cache info --json

# 校验缓存完整性
kova cache verify

# 回收过期或未引用的缓存条目
kova cache gc

# 通过环境变量或参数指定共享缓存目录
kova build --global-cache-dir /path/to/shared-cache
```

## 常驻守护进程 `kova daemon`

对于高频触发 `kova check`、`kova build` 或 `kova test` 的交互式开发与 Agent 循环，每次冷启动进程并重新加载标准库仍然存在固定开销。`kova daemon` 提供了基于 Unix Domain Socket 的常驻编译服务：

```sh
# 启动后台守护进程（默认空闲 600 秒自动退出）
kova daemon start --idle-secs 600 --json

# 查看守护进程状态与活跃会话
kova daemon status --json

# 使用增量 QueryDb 快速路径检查单文件
kova daemon query-check src/main.kova --json

# 停止守护进程
kova daemon stop --json
```

你也可以直接通过环境变量让所有常规命令自动路由到温热的守护进程：

| 环境变量 | 默认值 | 作用说明 |
| :--- | :--- | :--- |
| `KOVA_DAEMON=1` | 未启用 | 自动将 `check`、`build`、`run`、`test` 路由至 `kova daemon` |
| `KOVA_DAEMON_SOCK` | 自动生成 | 覆盖守护进程 Unix Domain Socket 路径 |
| `KOVA_DAEMON_IDLE_SECS` | `600` | 空闲自动退出超时（设为 `0` 表示永不超时） |
| `KOVA_DAEMON_MAX_RSS_MB` | `1536` | 守护进程 RSS 内存水位上限与 QueryDb 淘汰预算 |
| `KOVA_DAEMON_STRICT=1` | `0` | 守护进程不可用时直接失败，而非静默回退到本地冷启动 |
| `KOVA_STD_SYSROOT` | 自动探测 | 从 `KSYS1` 预构建 sysroot 包预热守护进程的 QueryDb |

:::note[内存水位与淘汰保护]
当常驻进程的内存占用接近 `KOVA_DAEMON_MAX_RSS_MB`（默认 1536 MB）时，QueryDb 会自动淘汰冷数据条目，确保长期后台运行不会拖垮宿主机内存。
:::

## LSP 与 Watch 模式的 Arena 隔离

长期运行的 `kova lsp` 与 `kova dev --watch` 会经历成百上千次连续的源码编辑与重新校验。如果将每次诊断产生的 AST、类型推导节点与临时字符串直接堆分配在全局内存池中，极易造成内存碎片或缓慢泄漏。

Kova 在编译器内部为 LSP 与 Watch 循环设计了**独立请求级 `ArenaMgr` 隔离机制**：

- 每次文档变更或增量校验都在独立的 `ArenaMgr` 内存区中执行；
- 仅将需要跨请求保留的 `.bmeta` 摘要与索引结果复制到持久存储；
- 校验一结束，整块临时 Arena 立即销毁归还，使长生命周期的编辑器后端与热重载会话始终保持稳定的内存基线。

```sh
# 启动 Language Server
kova lsp

# 启动带目录监听与热补丁的本地开发循环
kova dev src/main.kova --watch src --json
```

下一章我们将了解编译产物如何进入 [增量测试、仿真与 CI](../18-rts-testing-ci/) 流水线，以最小代价守住系统正确性。
