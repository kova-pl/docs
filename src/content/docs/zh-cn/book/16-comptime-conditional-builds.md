---
title: "第 16 章：编译期求值与条件构建"
description: "掌握 Kova 如何用普通语法编写 comptime 编译期函数、用 @derive 自动生成实现与布局见证、用 @annotation 定义类型化自定义切面，以及用 @cfg 实现声明式跨平台条件编译。"
sidebar:
  label: "16　编译期求值与条件构建"
  order: 16
---

## 16.1 契约导言

Kova 拒绝 C 预处理器的文本宏展开，也不需要维护独立进程或编译过程宏动态库（Proc-Macro）。编译器内置确定性沙箱 **`ComptimeVM`** 与四套正交机制：**`comptime fn` 编译期求值**、**`@derive` 确定性派生**、**`@annotation` 类型化自定义元信息**以及 **`@cfg` 声明式条件编译**。一切元编程都在普通 Kova 类型系统与静态校验之下完成。

---

## 16.2 痛点现场：文本宏黑盒与迟到的平台错误

在大型跨平台工程中，元编程与条件编译常带来两类顽疾：

1. **过程宏/文本宏黑盒**：一旦代码里充斥自定义宏，IDE、AI Agent 与增量编译器都必须先展开不可预测的 Token 流才能看懂类型签名，编译速度骤降，报错行号直指展开后的虚拟代码。
2. **启动期初始化表与跨平台失明**：要么把原本固定不变的查找表推迟到程序启动后用堆循环构造；要么在 `#ifdef` 未激活分支里留下早已过时的错误语法，直到切换 CI 机器才暴露。

---

## 16.3 最小可运行真相：`comptime`、`@derive`、`@annotation` 与 `@cfg`

下面这段完整模块展示了四项机制如何协同工作：

```kova
package example.comptime_meta

import std.fmt.{println}
import std.mem.{AnyBitPattern, BitwiseCopy, NoPadding}

// 1. comptime 编译期求值：在编译沙箱内提前算出常量与定长数组
comptime fn slot_count(lanes: usize) -> usize {
    return lanes * 2
}

comptime fn build_crc_mask() -> [4]u8 {
    return [0x11, 0x22, 0x44, 0x88]
}

const MAX_SLOTS: usize = slot_count(4)
const MASKS: [4]u8 = build_crc_mask()

// 2. @derive：通用行为派生 + 底层二进制布局编译期见证
@repr(.c)
@derive(Eq, Debug, BitwiseCopy, AnyBitPattern, NoPadding)
pub struct FrameHeader {
    pub magic: u32,
    pub flags: u16,
    pub length: u16,
    pub reserved: [MAX_SLOTS]u8,
}

// 3. @annotation：声明类型化的自定义注解 Schema（必须是纯值 struct）
@annotation(targets: [.fn], repeatable: false)
pub struct Route {
    pub method: String,
    pub path: String,
    pub timeout_ms: i64 = 3000,
    pub owner: Option[String] = None,
}

// 4. @cfg：按目标平台条件编译，支持 kova check --all-targets 校验
@cfg(target_family: "native")
@pure
@no_alloc
pub fn arch_tag() -> String {
    return "native-host"
}

@cfg(target_family: "wasm")
@pure
@no_alloc
pub fn arch_tag() -> String {
    return "wasm-sandbox"
}

// 应用自定义注解：Option[String] 字段支持直接传裸值 "core-net"
@Route(method: "POST", path: "/v1/frames", owner: "core-net")
@io
pub fn main() -> i64 {
    let hdr = FrameHeader {
        magic: 0x4B4F5641,
        flags: 1,
        length: 8,
        reserved: [MASKS[0]; MAX_SLOTS],
    }
    println(f"env={arch_tag()} slots={MAX_SLOTS} hdr={hdr:?}")
    return 0
}
```

关键细节：
- `comptime fn` 使用普通 Kova 语法编写，但可驱动 `const` 与 `[MAX_SLOTS]u8` 数组长度，运行时零开销。
- `@derive(BitwiseCopy, AnyBitPattern, NoPadding)` 会在编译期静态证明结构体无填充空洞（防止未初始化栈字节泄露到网络或磁盘）。
- `@Route(...)` 中 `owner` 字段类型为 `Option[String]`，传入裸值 `"core-net"` 时编译器自动包装为 `Some("core-net")`。

---

## 16.4 故意触发编译器拒绝：`E0812` / `E0804` 与 `kova explain`

`ComptimeVM` 必须保持 100% 确定性与零运行时依赖，因此严格禁止在编译期上下文执行堆分配或引用不纯状态。同样，`@annotation` Schema 也必须是纯值结构体：

```kova
package example.comptime_reject

comptime fn bad_alloc() -> i64 {
    // 错误：comptime 上下文中禁止使用 `new` 进行堆/区域分配
    let p = new i64 { 42 }
    return p
}

const X: i64 = bad_alloc()
```

编译器立即以 **`E0812`** 拒绝：

```text
error[E0812]: `new` allocation is not allowed in `comptime` evaluation
 --> src/main.kova:5:13
  |
5 |     let p = new i64 { 42 }
  |             ^^^^^^^^^^^^^^ ComptimeVM forbids dynamic `new` allocations
```

若尝试在 `@annotation` 结构体上同时标注 `@unique`（或包含闭包/视图字段），则会触发 **`E0804`**；若向 `comptime` 函数传入非法注解参数（如给 `@cfg` 写了未知谓词），则触发 **`E0803`**。随时用以下命令查阅解释：

```sh
kova explain E0812
kova explain E0804
```

---

## 16.5 心智模型与边界：沙箱求值、派生规则与条件谓词

### 1. `ComptimeVM` 的能力与边界

- **允许**：纯整数/浮点/布尔/字符串/定长数组计算、`comptime` 控制流、读取其他 `const` 与 `comptime fn`，以及与实验性 `std.meta` 配合做字段内省。
- **禁止**：外部 I/O、系统时钟、随机熵、全局可变状态、`new` 分配（`E0812`）、调用非 `comptime` 私有函数（`E0811`）或循环依赖（`E0810`）。

### 2. `@derive` 与 `@annotation` 规则边界

- **通用行为配方**：`Eq`、`Hash`、`Clone`、`Debug`、`Display`、`Json`。按结构体字段或枚举变体顺序确定性展开；同一 `struct`/`enum` 允许叠加多个 `@derive(...)`，但若与手写方法重名报 `E0825`，出现递归派生环报 `E0826`。
- **布局见证配方**：`BitwiseCopy`、`AnyBitPattern`（须搭配 `@repr(.c)`，否则报 `E0946`）、`NoPadding`。
- **`@annotation` 自定义模式**：仅可修饰纯值 `struct`（`E0804`）；必须用 `targets: [...]` 声明允许附着的目标（如 `.fn`、`.struct`、`.enum`、`.field`，误用报 `E0801`）；默认 `repeatable: false`（重复标注报 `E0802`）；缺必填字段或类型不匹配报 `E0803`。跨包使用时需声明为 `pub struct`。

### 3. `@cfg` 条件谓词矩阵

| 谓词 | 值类型 | 允许取值 |
| --- | --- | --- |
| `target_os` | `String` | `"linux"`、`"macos"`、`"windows"` |
| `target_arch` | `String` | `"x86_64"`、`"aarch64"`、`"wasm32"`、`"wasm64"` |
| `target_family` | `String` | `"native"`、`"wasm"` |
| `pointer_width` | 整数 | `32`、`64` |

同一声明上叠加多个 `@cfg` 取逻辑**与（AND）**关系。配合 `kova check --all-targets`，可以在单机一次检查多个目标平台的静态合法性。

---

## 16.6 权衡：Do vs Avoid

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **固定查找表** | 用 `comptime fn` 生成 `const` 定长数组 `[N]T`，零启动延迟 | 程序 `main` 启动后先跑循环 `Vec.push` 构造静态常量表 |
| **协议二进制结构** | 加上 `@repr(.c)` 与 `@derive(BitwiseCopy, AnyBitPattern, NoPadding)` | 靠肉眼计算字节偏移和猜测编译器是否插入了填充字节 |
| **领域元信息** | 用 `@annotation` 定义纯值 `struct` Schema，享受编译期类型校验 | 用自由格式字符串注释或外部脚本正则解析代码元数据 |
| **跨平台差异** | 把平台差异收敛到小范围 `@cfg` 包装函数，并跑 `--all-targets` | 把 `@cfg` 散落到业务控制流深处，甚至切出不同函数签名 |

---

## 16.7 极简小结与微验证题

- Kova 用沙箱化的 `comptime fn` 替代黑盒文本宏与过程宏，结果直接融入常量与 `[N]T` 定长类型系统。
- `@derive` 负责机械 trait 与布局见证展开；`@annotation` 提供严格类型化的自定义注解；`@cfg` 基于 4 个受控平台谓词实现声明式条件编译。

**微验证题**

1. 为什么 `FrameHeader` 必须同时标上 `@repr(.c)` 才能派生 `@derive(AnyBitPattern)`（否则触发 `E0946`）？
2. 为什么 `@annotation` 声明的 Schema 结构体禁止标记 `@unique` 或包含闭包字段（`E0804`）？

<details>
<summary>参考解答要点</summary>

1. Kova 对未加 `@repr(.c)` 的普通 `struct` 允许编译器重排字段布局且不承诺跨编译单元稳定内存表示；只有 `@repr(.c)` 锁定布局后，编译器才能静态审计所有位模式与填充字节是否安全。
2. 注解参数在编译期由 `ComptimeVM` 静态求值并作为只读元数据附着在语法节点上，必须在编译期完全可构造、可比较、可序列化为纯值，不能持有运行期线性所有权资源或捕获环境闭包。

</details>
