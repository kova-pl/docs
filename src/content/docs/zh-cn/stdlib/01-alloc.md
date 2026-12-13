---
title: "std.alloc · 底层字节分配器"
description: "std.alloc (@experimental) 参考：Layout 内存布局、Allocator trait、FixedBufferAllocator 零堆分配器、SystemAllocator 与用于 OOM 恢复测试的 FaultInjectAllocator。"
sidebar:
  order: 2
---

`std.alloc` 是位于 `std.mem` 之下的**底层原始字节分配层**。它只处理字节大小（`size`）、对齐（`align`）与原始地址/偏移量，不感知托管对象或作用域 `ArenaMgr`。所有可能失败的分配操作均显式返回 `Result[i64, AllocErr]`。

> **稳定性级别**：`@experimental`（`Allocator interfaces may change before stabilization`）。导入该模块会触发 `W0113` 告警，可在包头或使用点添加 `@allow(experimental, reason: "...")` 显式确认。
>
> **导入方式**：
> ```kova
> import std.alloc.{Layout, AllocErr, Allocator, FixedBufferAllocator, SystemAllocator, FaultInjectAllocator}
> ```
> 速查命令：`kova query std.alloc --json`

---

## 核心类型、枚举与 Trait

| 名称 | 种类 | 关键字段 / 变体 | 语义与生命周期说明 |
| --- | --- | --- | --- |
| `Layout` | `struct` | `pub size: i64`<br/>`pub align: i64` | 描述一次分配的字节大小与对齐要求（2 的幂，上限验证为 `<= 4096`）。纯值类型。 |
| `AllocErr` | `enum` | `OutOfMemory`、`BudgetExceeded`、`InvalidLayout` | 底层分配错误分类：宿主内存不足、固定缓冲区/注入预算耗尽、布局参数非法。 |
| `Allocator` | `trait` | `fn alloc(mut self, layout: Layout) -> Result[i64, AllocErr]`<br/>`fn free(mut self, ptr: i64, layout: Layout) -> void` | 底层字节分配器统一抽象接口。 |
| `FixedBufferAllocator` | `struct` | `storage: [512]u8`、`used: i64`、`capacity: i64` | 内置 `[512]u8` 固定字节缓冲区；所有方法均标注 `@no_alloc`，适合严禁触发堆分配的热路径。返回的地址为缓冲区内偏移量（`i64`）。 |
| `SystemAllocator` | `struct` | `live_bytes: i64` | 直接封装宿主系统堆分配器并追踪实时存活字节数 `live_bytes()`；兼容 ASan/TSan 检测。 |
| `FaultInjectAllocator` | `struct` | `inner: SystemAllocator`、`fail_after: i64`、`attempts: i64`、`successes: i64`、`injected: i64` | 包装 `SystemAllocator`，在第 `fail_after` 次分配起确定性注入 `Err(AllocErr.OutOfMemory)`，专用于单元测试验证 OOM 回退路径与零泄漏。 |

---

## 常用函数与方法速查

### `Layout`

| 签名 | 效应注解 | 说明与契约 |
| --- | --- | --- |
| `Layout.new(size: i64, align: i64) -> Layout` | `@no_alloc` `@pure` | 构造布局描述符；`O(1)` 零分配，满足 `result.size == size && result.align == align`。 |
| `Layout.of(size: i64, align: i64) -> Layout` | `@no_alloc` `@pure` | `Layout.new` 的等价语义别名。 |
| `layout.is_valid(self) -> bool` | — | 验证 `size >= 0 && align > 0` 且 `align` 为 2 的幂。 |
| `layout.aligned_size(self) -> i64` | — | 要求 `self.align <= 4096`；返回向上对齐后的字节数，若非法或溢出返回 `-1`。 |

### `FixedBufferAllocator`

| 签名 | 效应注解 | 说明与错误语义 |
| --- | --- | --- |
| `FixedBufferAllocator.new() -> FixedBufferAllocator` | `@no_alloc` `@pure` | 初始化容量为 512 字节的空栈上缓冲分配器。 |
| `FixedBufferAllocator.over(buffer: [512]u8, capacity: i64) -> FixedBufferAllocator` | `@no_alloc` `@pure` | 基于已有 `[512]u8` 数组与指定有效上限 `capacity` 构造分配器。 |
| `fba.used(self) -> i64` | `@no_alloc` `@pure` | 返回当前已占用字节数。 |
| `fba.remaining(self) -> i64` | `@pure` | 返回剩余可用字节数（`capacity - used`）。 |
| `fba.capacity(self) -> i64` | `@no_alloc` `@pure` | 返回总有效容量（`<= 512`）。 |
| `fba.reset(mut self) -> void` | `@no_alloc` | `O(1)` 重置 `used` 为 0，复用整块缓冲区。 |
| `fba.write_u8(mut self, offset: i64, value: u8) -> void` | `@no_alloc` | 向指定偏移量写入单字节。 |
| `fba.read_u8(self, offset: i64) -> u8` | `@no_alloc` `@pure` | 从指定偏移量读取单字节。 |
| `fba.alloc(mut self, layout: Layout) -> Result[i64, AllocErr]` | `@no_alloc` | 返回对齐后的缓冲偏移量；布局非法返回 `InvalidLayout`，空间不足返回 `BudgetExceeded`。 |
| `fba.free(mut self, ptr: i64, layout: Layout) -> void` | `@no_alloc` | 线性推进式缓冲释放为空操作（使用 `reset()` 整体回收）。 |

### `SystemAllocator` 与 `FaultInjectAllocator`

| 签名 | 效应注解 | 说明与错误语义 |
| --- | --- | --- |
| `SystemAllocator.new() -> SystemAllocator` | — | 创建跟踪 `live_bytes` 的系统堆分配器。 |
| `sys.live_bytes(self) -> i64` | `@pure` | 返回当前尚未 `free` 的活跃字节总数。 |
| `sys.alloc(mut self, layout: Layout) -> Result[i64, AllocErr]` | — | 申请系统内存；失败返回 `InvalidLayout` 或 `OutOfMemory`。 |
| `sys.free(mut self, ptr: i64, layout: Layout) -> void` | — | 释放由 `sys.alloc` 返回的指针并扣减 `live_bytes`。 |
| `FaultInjectAllocator.new(inner: SystemAllocator, fail_after: i64) -> FaultInjectAllocator` | — | 包装系统分配器，在成功 `fail_after` 次后注入 OOM。 |
| `FaultInjectAllocator.over(inner: SystemAllocator, fail_after: i64) -> FaultInjectAllocator` | — | `new` 的语义别名。 |
| `FaultInjectAllocator.failing_at(fail_after: i64) -> FaultInjectAllocator` | — | 快捷构造内置全新 `SystemAllocator` 的故障注入器。 |
| `fia.attempts(self) -> i64` / `successes(self) -> i64` / `injected(self) -> i64` / `live_bytes(self) -> i64` | `@pure` | 观测总尝试次数、成功次数、已注入失败次数与底层存活字节数。 |

---

## 实战代码范例

### 范例 1：`@no_alloc` 路径中使用 `FixedBufferAllocator`

```kova
@allow(experimental, reason: "使用 std.alloc 固定缓冲区分配器")
package demo.alloc_fixed

import std.alloc.{AllocErr, FixedBufferAllocator, Layout}

@no_alloc
pub fn pack_two_bytes(first: u8, second: u8) -> Result[u8, AllocErr] {
    let mut scratch = FixedBufferAllocator.new()
    let layout = Layout.new(2, 1)
    if !layout.is_valid() {
        return Err(AllocErr.InvalidLayout)
    }

    let offset = scratch.alloc(layout)?
    scratch.write_u8(offset, first)
    scratch.write_u8(offset + 1, second)

    let sum = scratch.read_u8(offset) + scratch.read_u8(offset + 1)
    scratch.reset()
    return Ok(sum)
}
```

### 范例 2：使用 `FaultInjectAllocator` 验证 OOM 零泄漏

```kova
@allow(experimental, reason: "单元测试 OOM 回退路径")
package demo.alloc_oom_test

import std.alloc.{AllocErr, FaultInjectAllocator, Layout}

@test("oom injection leaves zero live bytes")
fn test_oom_rollback() -> void {
    // 第 1 次分配成功，第 2 次触发注入失败
    let mut alloc = FaultInjectAllocator.failing_at(1)
    let layout = Layout.new(64, 8)

    let p1 = alloc.alloc(layout) catch {
        assert(false)
        return
    }
    // 无论后续是否失败，确保已分配块按序回收
    let p2_res = alloc.alloc(layout)
    assert(p2_res.is_err())
    assert_eq(alloc.injected(), 1)

    alloc.free(p1, layout)
    assert_eq(alloc.live_bytes(), 0)
}
```

---

## 工程注意事项与常见陷阱

1. **`FixedBufferAllocator.alloc` 返回偏移量而非进程指针**：由于内部存储是纯值数组 `storage: [512]u8`，`alloc` 返回 `[0, 512)` 范围内的偏移索引，请通过 `write_u8` / `read_u8` 访问；它不是 `SystemAllocator` 的原生堆地址。
2. **`Layout.aligned_size` 的对齐上界**：形式化前置条件要求 `self.align <= 4096` 且必须为 2 的幂，超出将由 `is_valid()` 或 `aligned_size()` 拒绝。
3. **成对释放与 `live_bytes()` 核对**：`SystemAllocator.free(ptr, layout)` 必须传入与分配时一致的 `layout`，否则会破坏 `live_bytes()` 统计精度。应用层常规内存管理应优先使用 `std.mem.ArenaMgr` 或标准容器。
