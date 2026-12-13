---
title: "第 17 章：unsafe 与 C 互操作"
description: "掌握 Kova 的最小化 unsafe 边界、extern \"C\" 外部函数声明、@repr(.c) 内存布局、@export 符号导出、kova bindgen 头文件绑定、kova emit-header C99 头文件生成，以及 --shared 动态库与 --freestanding-archive 独立归档构建。"
sidebar:
  label: "17　unsafe 与 C 互操作"
  order: 17
---

系统编程语言不可能活在真空中。无论你是在接入操作系统内核 API、复用久经考验的 C 密码学/压缩库，还是把 Kova 核心引擎打包成 `.so`/`.dylib`/`.dll` 或 WebAssembly 静态归档嵌入到 C/C++/Python/Swift 宿主里，**清晰、零额外开销、且边界可审计的 C ABI 互操作**都是必需品。

本章系统介绍 Kova v0.5.0 的 `unsafe` 边界与完整的双向 C FFI 工具链。

---

## 17.1 `unsafe { ... }` 边界与规则

在 Kova 中，绝大多数业务代码都不需要 `unsafe`。只有在跨越编译器无法自动证明内存安全的底层边界时，才必须用 `unsafe { ... }` 块显式圈定审计范围：

1. **调用 `extern "C"` 外部函数**或调用 `extern "C" fn(...)` 函数指针（未包裹 `unsafe` 会触发 `E0223` / `E0224`）。
2. **解引用或读写原始指针**（`*T` 只读原始指针、`*mut T` 可变原始指针，以及 `ptr_load` / `ptr_store` / `ptr.from_addr` 等低层内存原语）。
3. **跨 FFI 边界传递未受类型系统跟踪所有权的裸句柄**。

### 最佳实践：将 `unsafe` 封装在窄接口内部

切忌把 `unsafe` 散落到业务调用点，而应当在底层适配模块内部用安全类型与 `defer` 包装成符合 Kova 所有权契约的安全抽象：

```kova
package example.posix_wrap

extern "C" fn strlen(s: *u8) -> usize

@no_alloc
@no_suspend
pub fn c_bytes_len(ptr: *u8) -> Result[usize, String] {
    if builtin.addr(ptr) == 0 {
        return Err("null C string pointer")
    }
    let n = unsafe { strlen(ptr) }
    return Ok(n)
}
```

:::caution[CI 治理与 `unsafe` 棘轮]
`kova check --ci-governance` 会跟踪代码库中的逃生舱（escape hatch）净增量。在受治理的仓库中，无故增加新的 `unsafe` 块会触发 `E1905` 门禁告警，需由代码评审人通过 `// @governance-ack: <approver and reason>` 显式签核。尽量缩小每个 `unsafe` 块的语句数量，让每一行不安全代码都一目了然。
:::

---

## 17.2 `@repr` 布局控制与 C ABI 类型规则

Kova 默认允许编译器对普通 `struct` 字段进行重排以优化内存对齐与缓存局部性。一旦结构体需要跨越 C ABI 边界（无论是作为参数、返回值，还是在 C 结构体中嵌套），就**必须**使用 `@repr(.c)` 锁定标准 C 结构体布局。

### `@repr` 支持的全部模式

| 写法 | 可用目标 | 语义 |
| --- | --- | --- |
| `@repr(.c)` | `struct`、`enum` | 使用目标平台的标准 C 字段顺序与对齐规则 |
| `@repr(.packed)` | `struct` | 取消字段间填充字节（对齐为 1），用于紧致二进制协议头 |
| `@repr(.transparent)` | `struct` | 要求恰好包含一个非零大小字段（否则报 `E0815`），ABI 布局与该单一字段完全一致 |
| `@repr(.u8)` / `.u16` / `.u32` / `.u64` / `.i32` | `enum` | 显式固定无载荷枚举（fieldless enum）的底层判别式整数宽度 |
| `@repr(align: N)` / `@repr(.c, align: N)` | `struct`、`enum`、`field` | 显式指定最小对齐字节数，`N` 必须为 `1..4096` 之间的 2 的幂（否则报 `E0815`） |

### Kova 与 C99 的类型映射表

编译器在检查 `extern "C"` 声明（`E0225` / `E0226`）、`@export` 签名（`E0817`）以及执行 `kova emit-header` 时，遵循统一的 C99 ABI 映射：

| Kova 类型 | C99 类型 | 备注 |
| --- | --- | --- |
| `i8` / `i16` / `i32` / `i64` | `int8_t` / `int16_t` / `int32_t` / `int64_t` | 固定宽度有符号整数（C ABI 上限 64 位） |
| `u8` / `u16` / `u32` / `u64` | `uint8_t` / `uint16_t` / `uint32_t` / `uint64_t` | 固定宽度无符号整数 |
| `isize` / `usize` | `intptr_t` / `size_t` | 指针宽度整数 |
| `f32` / `f64` | `float` / `double` | IEEE-754 单/双精度浮点 |
| `bool` | `bool`（`<stdbool.h>`） | 布尔值 |
| `char` | `uint32_t` | Unicode 标量值 |
| `void` | `void` | 仅作返回类型或 `*void` / `*mut void` 指向类型 |
| `*T` / `*mut T` | `const T *` / `T *` | 只读与可变原始指针 |
| `[N]T`（结构体字段内） | `T field[N]` | 仅允许作为 `@repr(.c)` 结构体内嵌正长度定长数组（不可直接按值作 C 函数参数） |
| `String`（仅直接参数/返回） | `const char *` | 仅顶层参数/返回支持适配器，禁止嵌入 `@repr(.c)` 结构体字段 |
| `@repr(.c) struct` | `struct Name` | 所有字段必须递归满足 C 布局要求 |
| 无载荷 `@repr(.u8/.u16/.u32/.u64/.c) enum` | 对应整型/枚举判别式 | 载荷枚举（tagged union）不可直接跨越 C ABI |
| `extern "C" fn(...) -> R` | C 函数指针 | **严禁捕获环境变量**（捕获闭包作为 C 回调报 `E0729`） |

---

## 17.3 调用 C：`extern "C"` 与 `kova bindgen`

### 手写 `extern "C"` 与链接原生库

当只需要调用少量 C 函数时，可以直接声明 `extern "C" fn` 并通过 `--link-lib=<lib>`（可重复指定）或 `--system-libs` 链接目标库：

```kova
package example.zlib_call

@repr(.c)
pub struct Point2D {
    pub x: f64,
    pub y: f64,
}

@no_suspend
extern "C" fn hypot(x: f64, y: f64) -> f64

pub fn distance(p: Point2D) -> f64 {
    return unsafe { hypot(p.x, p.y) }
}
```

编译并链接系统数学库：

```sh
kova build src/main.kova --link-lib=m -o ./dist_demo
```

:::tip[为非阻塞 C 函数标注 `@no_suspend`]
如果你确定某个外部 C 函数不会回调 Kova 挂起逻辑，可以在 `extern "C" fn` 上直接叠加 `@no_suspend`（甚至 `@no_alloc`），这样它就可以在 Kova 的 `@no_suspend` 热路径或持锁区间中被合法调用。
:::

### 用 `kova bindgen` 自动生成 Kova 绑定

面对庞大的 C 头文件，手工翻译结构体布局与函数签名极易出错。Kova 内置了原生 `bindgen` 子命令，直接从 `.h` 头文件生成强类型的 `.kova` 声明文件：

```sh
kova bindgen include/mylib.h -o src/mylib_ffi.kova
```

`kova bindgen` 会将 C 标量、指针（`const T*` → `*T`，`T*` → `*mut T`）、定长数组（`T[N]` → `[N]T`）以及 C 结构体（自动附加 `@repr(.c)`）翻译为标准 Kova v0.5.0 声明，同时对超出 C99 嵌套深度或非法标识符给出清晰报错。

---

## 17.4 导出给 C：`@export` 与 `kova emit-header`

反过来，当你希望把 Kova 模块编译为共享库或对象文件，供 C、C++、Python (`ctypes`/`cffi`) 或 Swift 调用时，使用 `@export` 注解与 `kova emit-header` 命令。

### 编写 `@export` 函数

`@export` 只能修饰非泛型、非方法（无 `self` 接收者）、非 `main` 的自由函数；所有参数不得带 `mut` 或 `move` 修饰，且参数与返回值都必须满足 C ABI 类型规则（否则报 `E0817`）；重复导出同名符号会报 `E0818`。

- `@export`：使用函数自身名称作为 C 导出符号。
- `@export("custom_c_name")`：显式指定导出的 C 符号名（v0.5.0 推荐位置字符串写法，合法 C 标识符）。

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

### 自动生成 C99 头文件：`kova emit-header`

无需手动维护与 Kova 源码容易脱节的 `.h` 文件。使用 `kova emit-header`（或在 `kova build` 时附加 `--emit-c-header <path>`）直接从经过 PIR 验证的导出表中生成标准 C99 头文件：

```sh
kova emit-header src/checksum.kova -o include/kova_checksum.h
```

生成的头文件会自动包含 `<stdbool.h>`、`<stddef.h>`、`<stdint.h>`，按拓扑依赖顺序输出所有涉及的 `@repr(.c)` 结构体定义与 C 函数原型，并校验符号名不与 C99 保留关键字或标准宏前缀冲突。

---

## 17.5 产物交付：`--shared`、`--emit-obj` 与 `--freestanding-archive`

Kova 的构建驱动覆盖了从原生动态库到独立 WebAssembly 归档的完整交付链路：

### 1. 构建原生动态库（`--shared`）

```sh
kova build src/checksum.kova \
  --shared \
  --release \
  --emit-c-header include/kova_checksum.h \
  -o build/libkova_checksum.dylib
```

在 Linux 上输出 `.so`，在 macOS 上输出 `.dylib`，在 Windows 上输出 `.dll`。C 宿主代码只需 `#include "kova_checksum.h"` 并链接该共享库即可直接调用 `kova_fnv1a64`。

### 2. 输出可重定位目标文件（`--emit-obj` + `print-link-args`）

如果你需要把 Kova 嵌入既有的 CMake / Bazel / Ninja C++ 工程中，可以只产出 `.o` 目标文件，并用 `kova print-link-args` 获取精确的运行时链接参数：

```sh
# 产出目标文件（可叠加 --export-only 隐藏非 @export 符号）
kova build src/checksum.kova --emit-obj --export-only -o build/checksum.o

# 查询链接 Kova 运行时所需的参数（支持 --json 与 --target=<triple>）
kova print-link-args --emit-obj-runtime --json
```

### 3. 独立 WebAssembly 归档（`--freestanding-archive`）

针对浏览器、边缘计算 Worker 或自托管 Wasm 宿主，Kova 支持产出不依赖传统 OS 运行时的独立 WebAssembly 归档：

```sh
# 单包独立归档（默认 standalone）
kova build src/engine.kova \
  --target=wasm32-unknown-unknown \
  --freestanding-archive=standalone \
  -o build/engine.wasm

# 或面向 64 位 Wasm 内存模型（wasm64）与分层归档（layered）
kova build src/engine.kova \
  --target=wasm64-unknown-unknown \
  --freestanding-archive=layered \
  -o build/engine64.wasm
```

:::note[`--freestanding-archive` 的约束条件]
`--freestanding-archive[=standalone|layered]` 要求目标为 `wasm32-unknown-unknown` 或 `wasm64-unknown-unknown`、后端为默认 `llvm`、且为单 chunk 模式（不与 `--wasm-chunks=layered` 或 `--wasm-trace` 混用）。如果只想验证前端与 LLVM IR 合法性，也可以执行 `kova check --target=wasm32-unknown-unknown --emit-llvm --freestanding-archive=standalone <file.kova>`。
:::

---

## 本章小结

- `unsafe { ... }` 是 Kova 中唯一允许调用 `extern "C"`、操作裸指针与跨越低层内存边界的区域，并受 `--ci-governance` 逃生舱棘轮审计。
- `@repr(.c)`、`@repr(.packed)`、`@repr(.transparent)` 与固定宽度枚举判别式精确控制内存布局，与 C99 类型一一对应。
- `kova bindgen` 负责把 C 头文件引入 Kova，`@export` 与 `kova emit-header` 负责把 Kova 安全地暴露给 C；`--shared`、`--emit-obj` 与 `--freestanding-archive` 覆盖了从原生动态库到独立 Wasm 归档的全部集成形态。
- 至此，第四部分「并发、效应与系统能力」全部完成。接下来进入第五部分「工程工具链与 Agent 工作流」，第 18 章将揭秘 Kova 编译器为何能够做到编译极快、内存极省、写盘极少。
