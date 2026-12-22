---
title: "实战：Kova UI 生态"
description: "通过 Pure-Kova 五包架构、@state Store 快照热重载、0-unsafe CSS Grid 布局、WebGPU SDF 与 kova-studio 掌握 Kova UI 开发。"
sidebar:
  order: 20
  label: "实战：Kova UI 生态"
---

Kova UI（`kova-pl/ui`）是将 Kova 的所有权模型、静态效应与零外部重型依赖理念延伸至图形界面与终端界面的原生框架。它不绑定笨重的浏览器引擎，也不在核心布局层依赖 C++ 或脚本语言，而是以 Pure-Kova 驱动渲染指令生成，再通过极薄的平台宿主层对接原生窗口与 WebGPU。

## Pure-Kova 五包核心架构

Kova UI 的核心能力全部使用 Pure-Kova 实现，按职责清晰划分为五个基础层（辅以领域扩展包）：

| 包名 | 核心职责 | 关键抽象 |
| :--- | :--- | :--- |
| `x.ui` | 声明式组件树与细粒度响应式图 | `@view`、`@state`、`UiNode`、`Rx`、`ReactiveGraph` |
| `x.ui.store` | 状态投影与 **0-unsafe** 布局求解 | `Store`、`Lens`、`StoreVec`、`GridWorkspace` |
| `x.ui.motion` | 解析阻尼弹簧动画与合批调度 | 闭式弹簧物理、`DIRTY_COMPOSITE` 调度器 |
| `x.ui.gpu_view` | 声明式 GPU / WebGPU SDF 渲染表面 | `GpuView`、WGSL 着色器管线、`DisplayList` |
| `x.ui.behaviors` | 无头交互状态机（A11y 与键盘导航） | `combobox`、`listbox`、`focus`、`form`、`popup` |

在此之上，框架还提供用于终端界面的 `x.ui.tui`（Pure-Kova `CellBuffer` 与 VT 解析器）以及 IDE 级组件库 `x.ui.workbench`（`VirtualDataTable`、`DockArea`、`CodeEditor`、`DiffView`）。底层渲染管线统一经由 `x.infra.render` 输出非阻塞、标注 `@no_suspend` 的 `DisplayList`，确保 UI 绘制阶段绝不阻塞或直接泄露平台句柄。

## `@state` 结构体、`<Name>Store` 与 `HotSerializable`

在热重载与跨帧状态保持场景中，传统 UI 框架常因布局变化导致内存崩溃或状态丢失。Kova UI 通过编译期 `@state` 标注与 `HotSerializable` 契约解决这一问题：

- 使用 `@state` 标记纯数据状态结构体，编译器与 UI 工具链（`kova-ui check`）会自动分析其字段布局，生成对应的 `<Name>Store` 投影结构与 FNV-1a 布局指纹（`state_layout_fingerprint`）。
- 状态结构体满足 `HotSerializable` 序列化契约：在开发期修改界面代码触发热刷新时，只要编译成功，运行时即可安全迁移或重建状态；若新代码编译失败，则保留当前正在运行的实时会话，避免工作区中断。

```kova
import x.ui.{ReactiveGraph, WriteCtx, TrackCtx, state}
import x.ui.store.{Lens, Store, store_batch}

@state
pub struct PanelState {
    pub zoom: f64 = 1.0,
    pub show_grid: bool = true,
    pub title: String = "Workspace",
}

pub struct PanelStore {
    pub zoom: Lens[f64],
    pub show_grid: Lens[bool],
    pub title: Lens[String],
}

pub fn create_panel_store(write: WriteCtx, init: PanelState) -> Store[PanelStore] {
    return Store[PanelStore].create(write, |w: WriteCtx| -> PanelStore {
        return PanelStore {
            zoom: Lens[f64].create(w, init.zoom),
            show_grid: Lens[bool].create(w, init.show_grid),
            title: Lens[String].create(w, init.title),
        }
    })
}
```

## 0-unsafe CSS Grid 布局与细粒度更新

`x.ui.store` 内置了完全不依赖 `unsafe` 代码的 CSS Grid 与 Flex 布局求解器（`GridWorkspace` / `FlexWorkspace`）：

- 通过预分配工作区容量（`GridWorkspace.with_capacity(cols, rows, items)`）并在视图更新期间复用缓冲区，实现零堆分配的轨道解析与矩形求解（`rect_at`）。
- 配合 `Store` 与 `Lens`，每个叶子字段拥有独立的响应式信号句柄。使用 `store_batch` 批量更新多个字段时，只有真正依赖被修改 `Lens` 的视图节点才会触发局部重绘（`DIRTY_PAINT` 或 `DIRTY_COMPOSITE`）。

## WebGPU SDF 渲染与 `kova-studio`

在图形渲染侧，Kova UI 采用有向距离场（Signed Distance Field, SDF）原语绘制圆角矩形、边框、阴影与矢量图形：

- 在原生宿主端（macOS AppKit、iOS UIKit、Windows Win32/Direct2D、Linux GTK4、Android JNI）通过极薄的 C11 Host ABI 驱动渲染表面；
- 在 Web 端通过 `@kova-pl/ui-web-runtime` 提供的 `kova-ui-shader.mjs` 驱动 WebGPU / WebGL2 WGSL 管线，实现跨端一致的抗锯齿与高帧率表现。

同时，工具链内置 Pure-Kova 编写的 **`kova-studio`** 单页 HTML Storybook 与可视化工作台，开发者无需配置 Node 构建链或重型外部预览器，即可在本地一键浏览组件变体、检查布局边界并调试主题色板。

## `kova-ui` CLI 与无头验证闭环

与编译器一脉相承，`kova-ui` 命令行工具同样为人类开发者与 Agent 提供了确定性的验证闭环：

```sh
# 1. 检查 UI 源码并导出 ViewHIR 与状态 Schema
kova-ui check src/app.kova --emit-view-hir=out/view.jsonl

# 2. 在无头仿真器中追踪首帧挂载与脏标记操作
kova-ui sim --trace out/view.jsonl

# 3. 启动本地预览与文件监听（支持 kova-studio 单页预览）
kova-ui dev src/app.kova

# 4. 查看确定性组件与 Agent 交互词汇表
kova-ui vocab --recipes
```

:::tip[Agent 交互与语义调试]
在自动化测试中，宿主与 Web 运行时均暴露统一的语义桥接接口（`snapshot`、`query`、`act`、`commands`），Agent 可以直接按语义引用查询控件、派发点击或输入动作，并用 `kova-ui evidence` 对比渲染结果的 CIEDE2000 色差，无需依赖脆弱的像素坐标硬编码。
:::

至此，你已经掌握了 Kova 从核心语法、内存安全、无色并发到极速工具链与原生 UI 生态的完整体系。接下来可以进入 [标准库领域指南与速查参考](../../stdlib/01-overview-and-query/) 查阅各模块的具体用法。
