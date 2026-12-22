---
title: "最小 unsafe、FFI 互操作与多目标编译"
description: "掌握 Kova 的最小化 unsafe 契约、@repr 内存布局、extern 'C' 与 @export、kova bindgen 与 emit-header 布局断言，以及共享库、独立目标与 Wasm 编译。"
sidebar:
  order: 15
  label: "unsafe、FFI 与多目标"
---

Kova 致力于将不安全操作隔离在极小、可审计的边界之内，同时与 C ABI、操作系统底层及 WebAssembly（Wasm）保持零胶水成本的原生互操作。

---

## 1. 最小化 `unsafe` 块

在 Kova 中，`unsafe { ... }` 只解锁少数绕过编译期内存安全证明的原语：

- 调用 `extern "C"` 外部函数；
- 对裸指针（`*const T` / `*mut T`）解引用或执行 `ptr_load` / `ptr_store`；
- 使用 `builtin.ptr_cast` 将裸指针转换为其他指针类型。

**设计原则**：永远把 `unsafe` 块压缩到最小词法范围，并在外层用安全函数（结合 `Result`、`@unique` 或边界检查）将其封装为安全抽象。

```kova
@no_suspend
extern "C" fn c_abs(x: i32) -> i32

pub fn safe_abs(x: i32) -> i32 {
    return unsafe { c_abs(x) }
}
```

---

## 2. 内存布局与 C ABI：`@repr`、`extern "C"` 与 `@export`

Kova 默认会对普通结构体做字段重排以优化内存紧凑度。当结构体需要跨越 C ABI 边界或映射到硬件/网络协议寄存器时，必须显式使用 `@repr` 固定布局：

- `@repr(.c)`：遵循目标平台的 C 结构体字段顺序与对齐规则；
- `@repr(.c, align: 64)`：在 C 布局基础上强制指定最小对齐（如缓存行 64 字节对齐）；
- `@repr(.packed)` 或字段级 `@align(...)`：按协议精确控制对齐。

```kova
@repr(.c)
pub struct KovaPacketHeader {
    pub magic: u32,
    pub version: u16,
    pub flags: u16,
    pub payload_len: u64,
}

@export
pub extern "C" fn kova_packet_version(hdr: *const KovaPacketHeader) -> u16 {
    if hdr == 0 as *const KovaPacketHeader {
        return 0
    }
    return unsafe { (*hdr).version }
}
```

---

## 3. 双向工程工具：`kova bindgen` 与 `kova emit-header`

手写和维护双份 C/Kova 头文件极易在迭代中产生 ABI 漂移。Kova 编译器原生内置了双向契约工具：

### 从 C 头文件生成 Kova 绑定：`kova bindgen`

```sh
kova bindgen include/native_codec.h -o src/native_codec_ffi.kova
```

`kova bindgen` 直接解析 C 声明（结构体、`typedef`、指针修饰符、`const`、数组与函数原型），生成对应的 `@repr(.c)` 结构体与 `extern "C"` 签名。

### 从 Kova 导出 C 头文件并校验布局：`kova emit-header`

当 Kova 作为底层核心库被 C/C++ 主程序集成时，使用 `kova emit-header` 生成 C 头文件，并强烈建议开启 `--emit-layout-asserts`：

```sh
kova emit-header src/ffi_api.kova -o include/kova_api.h --emit-layout-asserts
```

生成出来的 `.h` 文件会自动附带 C11 `_Static_assert(sizeof(...) == ...)` 和 `_Static_assert(offsetof(...) == ...)` 布局断言——一旦 C 侧编译器和 Kova 侧对结构体大小或字段偏移认知不一致，C 编译阶段就会立刻报错阻断！

在 CI 中还可以用 `--check` 校验头文件是否与最新 Kova 源码同步，防止“改了源码忘了更新头文件”：

```sh
kova emit-header src/ffi_api.kova -o include/kova_api.h --emit-layout-asserts --check include/kova_api.h
```

---

## 4. 多目标编译：共享库、独立内核与 Wasm

Kova 支持同一套前端与效应检查直达多种目标产物：

1. **原生可执行文件与静态/共享库**：
   - 使用 `kova build --release` 生成优化后的原生产物；
   - 使用 `kova print-link-args --target=<triple> --emit-obj-runtime --json` 获取精确的链接参数与运行时目标文件，便于嵌入现有 CMake / Bazel 构建系统。
2. **独立无宿主环境（Freestanding）**：
   - 结合 `@no_alloc`、`@no_suspend`、`@repr(.c)` 与 `std.alloc.FixedBufferAllocator`，可在不依赖 libc 堆分配器的受限环境中运行核心状态机。
3. **WebAssembly（Wasm）与 `std.wasm`**：
   - Kova 支持编译为 Wasm 目标，并通过 `kova wasm pack-base --target=<triple> --out <dir>` 打包基础运行时产物；
   - 宿主侧或纯 Kova 侧可通过 `std.wasm` 与 Wasm 模块交互，配合 `std.meta` 布局校验确保线性内存共享安全。

---

## 下一步

- 下一章：[实战项目 #2：非阻塞 TLS 微型代理与 kova-obs 诊断](../16-project-tls-proxy-obs/) —— 将并发、静态效应、`std.tls` 与 `kova-obs` 观测工具链串联起来，打造可观测的系统服务。
