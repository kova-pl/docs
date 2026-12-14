---
title: "多目标交付：C 集成、裸机 Freestanding 与 WebAssembly"
description: "端到端交付手册：使用 kova bindgen 引入 C 头文件，用 @export 与 kova emit-header 导出 C99 接口，产出 --shared 动态库、--emit-obj 目标文件、--freestanding-archive 独立归档与 WebAssembly/WASI 模块。"
sidebar:
  label: "C 集成、Freestanding 与 Wasm"
  order: 3
---

Kova 不仅用于构建独立原生可执行程序，也原生支持嵌入既有 C/C++/Python/Swift 宿主工程，或编译为无操作系统依赖的独立 WebAssembly 归档与 WASI 组件。本指南覆盖从 C ABI 边界约束到各目标产物交付的完整命令与排查要点。

---

## 1. 交付形态选型矩阵

| 目标场景 | 核心命令 / 参数 | 产物形态 |
| --- | --- | --- |
| 供 C / C++ / Python / Swift 动态加载 | `kova build --shared --release --emit-c-header <h>` | `.so` / `.dylib` / `.dll` + C99 `.h` |
| 嵌入既有 CMake / Bazel / Ninja 工程 | `kova build --emit-obj --export-only` + `kova print-link-args` | `.o` 可重定位目标文件 + 运行时链接参数 |
| 浏览器 / 边缘 Worker / 自托管无 OS Wasm 宿主 | `kova build --target=wasm32-unknown-unknown --freestanding-archive=standalone` | 独立 Wasm 归档（支持 `wasm64` 与 `layered`） |
| 浏览器轻量 Wasm 模块 | `kova build --target=wasm32-unknown-unknown --release` | 标准 `wasm32` 模块 |
| 服务端 WASI 沙箱（文件与网络能力） | `kova build --target=wasm32-wasip2 --release` | WASI Preview 2 组件 |

---

## 2. C ABI 边界契约与 `unsafe` 治理

跨越 C ABI 边界时，编译器强制执行三类硬性规则：

1. **`unsafe { ... }` 显式隔离**：调用 `extern "C"` 函数或函数指针（否则报 `E0223` / `E0224`）、解引用裸指针（`*T` / `*mut T`、`ptr_load` / `ptr_store` / `ptr.from_addr`）必须包裹在 `unsafe` 块中，并封装在窄适配层内。
2. **CI 逃生舱棘轮**：受治理仓库运行 `kova check --ci-governance` 时，未签核的 `unsafe` 净增量会触发 `E1905`，必须由评审人添加 `// @governance-ack: <approver and reason>`。
3. **布局锁定（`@repr`）**：普通 Kova `struct` 允许编译器重排字段。跨 ABI 结构体必须显式声明布局：
   - `@repr(.c)`：标准平台 C 字段顺序与对齐（支持 `struct` / `enum`）。
   - `@repr(.packed)`：取消字段填充字节（对齐为 1，用于二进制协议头）。
   - `@repr(.transparent)`：要求恰好一个非零大小字段（否则 `E0815`），ABI 与该字段完全一致。
   - `@repr(.u8)` / `.u16` / `.u32` / `.u64` / `.i32`：固定无载荷枚举底层判别式宽度。
   - `@repr(align: N)` / `@repr(.c, align: N)`：指定最小对齐字节数，`N` 为 `1..4096` 之间的 2 的幂（否则 `E0815`）。

### Kova ↔ C99 精确类型映射

`extern "C"`（`E0225`/`E0226`）、`@export`（`E0817`）与 `kova emit-header` 共享同一套 C99 映射表：

| Kova 类型 | C99 类型 | 约束说明 |
| --- | --- | --- |
| `i8` / `i16` / `i32` / `i64` | `int8_t` .. `int64_t` | C ABI 整数上限 64 位 |
| `u8` / `u16` / `u32` / `u64` | `uint8_t` .. `uint64_t` | 固定宽度无符号整数 |
| `isize` / `usize` | `intptr_t` / `size_t` | 指针宽度整数 |
| `f32` / `f64` | `float` / `double` | IEEE-754 浮点 |
| `bool` / `char` / `void` | `bool` / `uint32_t` / `void` | `void` 仅作返回或 `*void` / `*mut void` |
| `*T` / `*mut T` | `const T *` / `T *` | 只读与可变原始指针 |
| `[N]T` | `T field[N]` | 仅允许作 `@repr(.c)` 结构体字段，不可直接按值作 C 函数参数 |
| `String` | `const char *` | 仅限顶层直接参数/返回适配器，禁止嵌入 `@repr(.c)` 字段 |
| `@repr(.c) struct` | `struct Name` | 所有字段须递归满足 C 布局 |
| 无载荷 `@repr(...) enum` | 对应整型/枚举判别式 | 载荷枚举（tagged union）不可直接跨 C ABI |
| `extern "C" fn(...) -> R` | C 函数指针 | **严禁捕获环境变量**（捕获闭包作 C 回调报 `E0729`） |

---

## 3. 消费 C 库：`extern "C"` 与 `kova bindgen`

### 自动生成绑定：`kova bindgen`

面对大型 C 头文件，直接用内置 `bindgen` 生成强类型 `.kova` 声明文件，避免手工翻译结构体布局出错：

```bash
kova bindgen include/mylib.h -o src/mylib_ffi.kova
```

`kova bindgen` 会自动将 `const T*` 映射为 `*T`、`T*` 映射为 `*mut T`、`T[N]` 映射为 `[N]T`，并为 C 结构体附加 `@repr(.c)`。

### 手写薄封装与链接外部库

对于少量系统调用，可手写 `extern "C"` 声明，并为确认不触发 Kova 挂起或分配的 C 函数叠加 `@no_suspend` / `@no_alloc`，使其可在热路径或持锁区间合法调用：

```kova
package example.math_ffi

@no_suspend
@no_alloc
extern "C" fn hypot(x: f64, y: f64) -> f64

pub fn norm2d(x: f64, y: f64) -> f64 {
    return unsafe { hypot(x, y) }
}
```

通过 `--link-lib=<lib>`（可重复指定）或 `--system-libs` 链接目标库：

```bash
kova build src/main.kova --link-lib=m -o ./dist_demo
```

---

## 4. 暴露给 C 宿主：`@export` 与 `kova emit-header`

### 编写 `@export` 导出函数

`@export` 仅允许修饰**非泛型、非方法（无 `self`）、非 `main`** 的自由函数；所有参数不得带 `mut` 或 `move` 修饰，签名必须满足 C ABI 规则（否则 `E0817`），同名符号重复导出报 `E0818`。

- `@export`：按原函数名导出。
- `@export("custom_c_name")`：显式指定 C 导出符号名（v0.5.0 规范位置字符串写法）。

```kova
package example.crypto_lib

@repr(.c)
pub struct ChecksumResult {
    pub hash: u64,
    pub length: usize,
}

@export("kova_fnv1a64")
@no_alloc
@no_suspend
pub fn fnv1a64(data: *u8, len: usize) -> ChecksumResult {
    let mut h: u64 = 0xcbf29ce484222325
    let mut i: usize = 0
    while i < len {
        let b = unsafe { ptr_load[u8](builtin.lossy_to[i64](builtin.addr(data)), builtin.lossy_to[i64](i)) }
        h = (h ^ builtin.to[u64](b)).wrapping_mul(0x100000001b3)
        i += 1
    }
    return ChecksumResult { hash: h, length: len }
}
```

### 生成 C99 头文件：`kova emit-header`

直接从经过编译器验证的导出表生成标准 C99 头文件，自动包含 `<stdbool.h>`、`<stddef.h>`、`<stdint.h>` 并按拓扑序输出结构体与函数原型：

```bash
kova emit-header src/checksum.kova -o include/kova_checksum.h
```

也可以在 `kova build` 时通过 `--emit-c-header <path>` 同步生成。

---

## 5. 原生集成交付：`--shared` 与 `--emit-obj`

### 1. 构建动态共享库（`--shared`）

```bash
# macOS 输出 .dylib，Linux 输出 .so，Windows 输出 .dll
kova build src/checksum.kova \
  --shared \
  --release \
  --emit-c-header include/kova_checksum.h \
  -o build/libkova_checksum.dylib
```

C 宿主只需 `#include "kova_checksum.h"` 并链接该共享库即可调用 `kova_fnv1a64`。

### 2. 嵌入 CMake / Bazel / Ninja（`--emit-obj` + `print-link-args`）

需要由外部构建系统主导最终链接时，产出 `.o` 目标文件并查询 Kova 运行时所需的精确链接参数：

```bash
# 产出可重定位目标文件，并用 --export-only 隐藏非 @export 内部符号
kova build src/checksum.kova --emit-obj --export-only -o build/checksum.o

# 查询链接 Kova 运行时所需参数（支持 --json 与 --target=<triple>）
kova print-link-args --emit-obj-runtime --json
```

---

## 6. 裸机 Freestanding 归档与 WebAssembly 交付

### 独立 Freestanding WebAssembly 归档（`--freestanding-archive`）

针对浏览器、边缘 Worker 或自托管无 OS 运行时，Kova 支持产出独立 WebAssembly 归档：

```bash
# 单包独立归档（wasm32，默认 standalone）
kova build src/engine.kova \
  --target=wasm32-unknown-unknown \
  --freestanding-archive=standalone \
  -o build/engine.wasm

# 64 位 Wasm 内存模型（wasm64）与分层归档（layered）
kova build src/engine.kova \
  --target=wasm64-unknown-unknown \
  --freestanding-archive=layered \
  -o build/engine64.wasm
```

**`--freestanding-archive` 硬性约束与预检**：
- 目标三元组必须为 `wasm32-unknown-unknown` 或 `wasm64-unknown-unknown`；
- 后端必须为默认 `llvm`；
- 必须为单 chunk 模式，**不可与 `--wasm-chunks=layered` 或 `--wasm-trace` 混用**；
- 如只需验证前端类型与 LLVM IR 合法性而不执行最终链接，可运行：

```bash
kova check --target=wasm32-unknown-unknown --emit-llvm --freestanding-archive=standalone src/engine.kova
```

### 标准 WebAssembly 与 WASI Preview 2 构建

```bash
# 面向浏览器 / 无宿主环境的 wasm32 模块
kova build --target=wasm32-unknown-unknown --release

# 面向支持标准文件与网络能力的 WASI Preview 2 服务端沙箱
kova build --target=wasm32-wasip2 --release
```

### 跨平台差异代码隔离

使用 `@cfg` 在同一代码库中维护原生平台与 WebAssembly 实现，避免维护多套分支：

```kova
@cfg(target_family: "wasm")
pub fn platform_tag() -> String {
    return "wasm"
}
```
