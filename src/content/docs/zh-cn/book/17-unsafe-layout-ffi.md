---
title: "第 17 章：unsafe、内存布局与 C 互操作"
description: "掌握 Kova 的最小化 unsafe 隔离边界、@repr(.c)/.u8/.packed/.transparent 内存布局规则、extern \"C\" 与 @export 双向 FFI，以及 ArenaMgr 与所有权在 C 边界的安全约束。"
sidebar:
  label: "17　unsafe、内存布局与 C 互操作"
  order: 17
---

## 17.1 契约导言

系统编程无法脱离现有 C ABI 生态孤立存在。Kova 通过两道强边界实现安全可控的底层互操作：第一，用 **`unsafe { ... }`** 精确圈定编译器无法自动证明内存安全的语句（裸指针解引用与 `extern "C"` 调用），防止不安全逻辑污染业务层；第二，用 **`@repr(.c)` / `@repr(.u8)`** 等布局控制与显式所有权封装，确保跨语言传递的数据结构布局严丝合缝、生命周期绝不逃逸。

---

## 17.2 痛点现场：错位结构体、隐式空悬与失控的裸指针

跨语言 C FFI 最常见的灾难几乎都出自以下三类失误：

1. **结构体字段被重排或宽度错位**：直接把默认语言结构体传给 C 函数，结果编译器为了优化缓存把字段重排，或者枚举判别式宽度与 C 端 `uint8_t` 不匹配，读取到错位垃圾内存。
2. **`ArenaMgr` 临时内存逃逸到 C 回调**：在局部作用域用 `ArenaMgr` 分配了一块缓冲并把裸指针交给 C 句柄保存，函数返回后 `defer arena.destroy()` 回收整块内存，C 端随后触发 Use-After-Free。
3. **`unsafe` 漫延**：为了调两个 C 函数，把裸指针解引用直接写进高层业务逻辑，CI 和代码评审根本分不清哪几行真正需要人工审计。

---

## 17.3 最小可运行真相：布局锁定、窄 `unsafe` 包装与 `@export`

下面示例同时演示了导入 C 函数（`extern "C"`）、用安全包装隔离 `unsafe`，以及向 C 宿主导出符号（`@export`）：

```kova
package example.c_ffi_bridge

import std.fmt.{println}

// 1. 锁定 C ABI 布局与显式枚举判别式宽度
@repr(.u8)
@derive(Debug)
pub enum CheckStatus {
    Ok = 0,
    NullInput = 1,
}

@repr(.c)
pub struct CBufferStat {
    pub status: CheckStatus,
    pub length: usize,
}

// 2. 声明外部 C 函数（若确认不回调挂起，可标 @no_suspend）
@no_suspend
extern "C" fn strlen(s: *u8) -> usize

// 3. 窄安全包装：把 unsafe 关在最小边界内，外部调用方无需写 unsafe
@no_alloc
@no_suspend
pub fn safe_cstr_len(ptr: *u8) -> Result[usize, String] {
    if builtin.addr(ptr) == 0 {
        return Err("null pointer")
    }
    let len = unsafe { strlen(ptr) }
    return Ok(len)
}

// 4. 向 C 宿主导出符合 C ABI 的自由函数
@export("kova_inspect_cstr")
@no_alloc
@no_suspend
pub fn inspect_cstr(ptr: *u8) -> CBufferStat {
    if builtin.addr(ptr) == 0 {
        return CBufferStat { status: CheckStatus.NullInput, length: 0 }
    }
    let len = unsafe { strlen(ptr) }
    return CBufferStat { status: CheckStatus.Ok, length: len }
}

@io
pub fn main() -> i64 {
    let raw: [5]u8 = [0x6B, 0x6F, 0x76, 0x61, 0x00]
    let stat = inspect_cstr(&raw[0])
    println(f"status={stat.status:?} len={stat.length}")
    return 0
}
```

请特别留意 Kova 的 `@repr` 语法：**括号内采用点前缀枚举字面量写法**，即 `@repr(.c)`、`@repr(.u8)`、`@repr(.packed)`、`@repr(.transparent)`，不可省略前缀点 `.`。

---

## 17.4 故意触发编译器拒绝：`E0223` / `E0225` 与 `kova explain`

无论是在 `unsafe` 块外调用 `extern "C"`，还是尝试让非 C ABI 类型穿过 `@repr(.c)` / `@export` 边界，编译器都会立刻拦下：

```kova
package example.ffi_reject

extern "C" fn strlen(s: *u8) -> usize

@repr(.c)
pub struct BadAbiPacket {
    // 错误：动态 String 不能作为 @repr(.c) 结构体字段
    pub label: String,
}

pub fn call_without_unsafe(p: *u8) -> usize {
    // 错误：调用 extern "C" 函数必须位于 unsafe { ... } 块内
    return strlen(p)
}
```

编译器分别报出 **`E0225`**（非 C 兼容 ABI 类型）与 **`E0223`**（缺少 `unsafe` 块）：

```text
error[E0225]: field `label` of `@repr(.c)` struct `BadAbiPacket` has non-C-ABI type `String`
 --> src/main.kova:8:9
  |
8 |     pub label: String,
  |         ^^^^^^^^^^^^^ `String` cannot be embedded in `@repr(.c)` struct

error[E0223]: call to `extern "C"` function `strlen` requires an `unsafe` block
  --> src/main.kova:13:12
   |
13 |     return strlen(p)
   |            ^^^^^^^^^ wrap FFI call in `unsafe { ... }`
```

使用 `kova explain` 查看诊断细节与修复指引：

```sh
kova explain E0223
kova explain E0225
```

此外，如果把捕获了外部局部变量的闭包传给 `extern "C" fn(...)` 作为 C 回调，会触发 **`E0729`**——C 函数指针没有环境指针槽，回调只能是无捕获函数或通过显式 `userdata: *mut void` 传入上下文。

---

## 17.5 心智模型与边界：布局规则、C99 映射与 `ArenaMgr` 所有权

### 1. `@repr` 布局模式与对齐约束

| 注解写法 | 可用目标 | 精确语义与报错边界 |
| --- | --- | --- |
| `@repr(.c)` | `struct`、`enum` | 禁用字段重排，采用目标平台标准 C 对齐与字段顺序 |
| `@repr(.packed)` | `struct` | 取消字段间填充字节（对齐降为 1），用于紧致协议头 |
| `@repr(.transparent)` | `struct` | 仅允许恰好 1 个非零大小字段（否则报 `E0815`），ABI 与该单字段完全一致 |
| `@repr(.u8)` / `.u16` / `.u32` / `.u64` / `.i32` | `enum` | 固定无载荷枚举底层判别式整数宽度 |
| `@repr(align: N)` / `@repr(.c, align: N)` | `struct`、`enum`、`field` | 最小对齐字节数，`N` 必须为 `1..4096` 之间的 2 的幂（否则报 `E0815`/`E0816`） |

### 2. 跨 FFI 的所有权与 `ArenaMgr` 边界

跨越 C ABI 时，编译器无法跟踪 C 侧指针的释放时机，因此必须遵守三条铁律：

1. **禁止将 `ArenaMgr` 临时分配指针移交到 Arena 作用域之外**：`ArenaMgr` 的内存随 `defer arena.destroy()` 整块收回。若 C 侧需要在 Kova 函数返回后继续持有对象，必须由调用方预先分配目标缓冲区（传入 `*mut u8` + `len: usize` 由 Kova 填充），或由 `@export` 显式提供配对的 `create_*` / `destroy_*` 堆所有权 API。
2. **明确所有权归属注释与包装**：谁分配谁释放；在 Kova 侧接管 C 分配的资源句柄时，立刻用 `@unique struct` 封装并通过 `destroy(move self)` 在内部调用 C 的 `free` 函数。
3. **验证与治理工具**：对含 `unsafe` 与 C FFI 的模块运行 `kova test --sanitize=address` 与 `--sanitize=thread` 检查越界与竞争；在受治理仓库中，`kova check --ci-governance` 会监控 `unsafe` 块净增量（`E1905`），促使团队将不安全代码压至最小。

关于如何使用 `kova bindgen`、`kova emit-header`、构建 `--shared` 动态库、`--emit-obj` 目标文件及 `--freestanding-archive` 独立产物，请参阅 [工程指南：多目标交付（C 集成、裸机与 WebAssembly）](../guides/03-targets-c-freestanding-wasm/)。

---

## 17.6 权衡：Do vs Avoid

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **`unsafe` 范围** | 封装在底层窄模块内，对外暴露带边界校验的安全 `Result` 接口 | 让 `unsafe { ... }` 与裸指针算术直接暴露在业务控制流中 |
| **数据结构跨界** | 专设 `@repr(.c)` 边界 DTO，字段用定宽整数、`*u8`、`[N]T` | 直接拿内部带 `String`、`Vec` 或载荷枚举的业务结构体跨 C ABI |
| **临时内存** | 在单次 C 同步调用内部使用 `ArenaMgr` 临时缓冲，调用结束即销毁 | 把 `ArenaMgr` 分配出的地址保存给长生命周期 C 回调或全局变量 |
| **C 回调与信号** | 对不挂起的外部 C 函数显式标注 `@no_suspend` 并用无捕获回调 | 往 `extern "C" fn` 传递捕获局部变量的环境闭包（`E0729`） |

---

## 17.7 极简小结与微验证题

- `unsafe { ... }` 只负责最小化的 `extern "C"` 调用与裸指针操作，不应向外扩散；`@repr(.c)` 与 `@repr(.u8)` 等点前缀注解锁定跨语言内存布局。
- 跨 FFI 必须清晰划分缓冲所有权与生命周期，严禁让 `ArenaMgr` 临时内存逃逸至 C 宿主长期持有。

**微验证题**

1. 为什么在 `@repr(.c)` 结构体内可以写 `pub raw: [16]u8`，却不能写 `pub name: String`（`E0225`）？
2. 当一个 `@export` 函数需要向 C 调用方输出可变长度结果时，如果不允许把 Kova 内部 `ArenaMgr` 指针返回给 C 长期保存，通常有哪两种安全的接口设计？

<details>
<summary>参考解答要点</summary>

1. `[16]u8` 是固定大小、连续内联的 C 数组类型（`uint8_t raw[16]`），内存布局完全自包含；而 `String` 是 Kova 内部托管字符串视图/结构，不具备跨 C 结构体字段的稳定 POD 布局。
2. 第一种：由 C 调用方传入输出缓冲区指针与容量（`out_buf: *mut u8, out_cap: usize`）并由 Kova 写入实际长度；第二种：提供成对的 `@export` 构造与销毁函数（如 `create_ctx` / `destroy_ctx`），由 Kova 显式管理非局部堆句柄并在内部释放。

</details>
