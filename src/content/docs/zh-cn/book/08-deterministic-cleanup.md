---
title: "第 8 章：确定性清理：defer、errdefer 与 destroy"
description: "基于第 7 章的 ? 错误返回路径，掌握 Kova 显式确定性清理三件套：defer 块级 LIFO、errdefer 构造期回滚，以及 destroy(move self) 规范析构协议。"
---

> **契约导言**
> - **工程矛盾**：上一章让每一次可能失败的调用都通过 `?` 提前返回，但一旦函数持有 `@unique` 资源（堆容器、文件句柄、`AnyError`），多出口函数如果靠手工在每个 `return` 前补写释放，只要新增一个 `?` 就会泄漏；而完全隐藏的隐式析构（RAII/Drop）又会掩盖函数退出时的锁释放顺序与昂贵清理成本。
> - **前置依赖**：第 4 章 `@unique` 与 `move`、第 5 章 `impl` 方法接收者、第 7 章 `Result` 与 `?` 传播。
> - **本章不变量**：`defer` 按词法块逆序（LIFO）在所有退出路径执行；`errdefer` 仅在通过错误路径退出时执行；线性资源以 `destroy(move self)` 终结所有权（`E0709` 兜底检查未消费资源）。

---

## 1. 痛点现场：多一个 `?` 就泄漏一条资源

把第 7 章的 `?` 与第 4 章的 `@unique` 容器放在同一个函数里，最常见的事故立刻浮现：

```kova
import std.collections.{Vec, CollectionErrorKind}

fn build_bad(limit: usize, fail_step: bool) -> Result[usize, CollectionErrorKind] {
    let mut buf = Vec[u8].try_with_capacity(limit)?
    if fail_step {
        return Err(CollectionErrorKind.InvalidHandle) // 泄漏！buf 没有被释放
    }
    buf.try_reserve(64)? // 一旦这里 `?` 提前返回，buf 同样泄漏！
    let n = buf.len()
    buf.destroy()
    return Ok(n)
}
```

把 `buf.destroy()` 放在函数末尾不仅冗长，而且**极其脆弱**：只要后来者在中间多加一个 `if ... return` 或一个 `?`，就凭空制造了一条泄漏路径。

Kova 的解法不是在花括号 `}` 处偷偷插代码，而是把清理动作**显式挂在资源获取行的紧下方**，由编译器在所有控制流出口按确定顺序展开：
- **`defer`**：无论正常返回还是出错退出，离开当前作用域前必定执行。
- **`errdefer`**：仅当当前作用域通过错误路径提前退出时执行（专为构造函数与多阶段初始化设计）。
- **`destroy(move self)`**：消费所有权的唯一规范析构协议。

---

## 2. 最小可运行真相：`defer` 与 `errdefer` 协同

下面的可测试示例展示了两类典型场景：
1. `ScopedResource` 内部组合两个 `@unique` 容器，通过 `errdefer` 保证“半途失败全回滚，全部成功完整交出所有权”；
2. 消费方使用 `defer` 保证“无论中途 `?` 是否出错，已获取资源都在离开作用域前按 LIFO 释放”。

```kova
package demo.cleanup

import std.collections.{CollectionErrorKind, Vec}

@unique
pub struct IndexBundle {
    keys: Vec[i64],
    offsets: Vec[i64],
}

impl IndexBundle {
    pub fn build(count: usize, reject_negative: i64) -> Result[IndexBundle, CollectionErrorKind] {
        let mut keys = Vec[i64].try_with_capacity(count)?
        errdefer keys.destroy() // 仅当后续返回 Err 时销毁 keys

        let mut offsets = Vec[i64].try_with_capacity(count)?
        errdefer offsets.destroy() // 若下面校验失败，按 LIFO 先销毁 offsets，再销毁 keys

        if reject_negative < 0 {
            return Err(CollectionErrorKind.IndexOutOfRange)
        }

        keys.try_push(101) catch r { return Err(r.kind) }
        offsets.try_push(0) catch r { return Err(r.kind) }

        // 成功路径：两条 errdefer 均不执行，所有权通过 move 安全移交给调用方
        return Ok(IndexBundle {
            keys: move keys,
            offsets: move offsets,
        })
    }

    pub fn len(self) -> i64 {
        return self.keys.len()
    }

    // 规范析构器：接收 move self，彻底消费并释放内部全部 @unique 字段
    pub fn destroy(move self) -> void {
        self.offsets.destroy()
        self.keys.destroy()
    }
}

fn inspect_bundle(flag: i64) -> Result[i64, CollectionErrorKind] {
    let bundle = IndexBundle.build(8, flag)?
    defer bundle.destroy() // 紧跟获取之后登记，正常返回与失败路径均触发

    if flag == 0 {
        return Ok(0)
    }
    return Ok(bundle.len())
}

@test("errdefer rolls back on failure and defer cleans up on success")
fn test_defer_and_errdefer() -> void {
    let bad = inspect_bundle(-1)
    assert_eq(bad.is_err(), true)

    let ok = inspect_bundle(1)
    assert_eq(ok == Ok(1), true)
}
```

---

## 3. 故意触发一次编译器拒绝：`E0709`

前面那段反面示例 `build_bad` 在 Kova 里根本**编不过**。如果一个 `@unique` 变量在某条提前退出路径（如 `return Err(...)` 或 `?`）上既没有被 `move` 转移，也没有被 `defer` / `errdefer` / `destroy` 消费，编译器会立刻报 **`E0709`**：

```text
error[E0709]: unconsumed `@unique` resource `buf` at scope exit
 --> src/main.kova:5:9
  |
5 |         return Err(CollectionErrorKind.InvalidHandle)
  |         ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ `buf` (`Vec[u8]`) is still live on this exit path
```

运行诊断解释：

```bash
kova explain E0709
```

反过来，如果你既写了 `defer buf.destroy()`，又在正常返回前手写了一次 `buf.destroy()`，编译器会报 **`E0208`（使用已移动绑定 `Moved-From`）**——因为 `buf` 的所有权已经被消费，退出作用域时的 `defer` 不能再次读取已失效的 `buf`。

**修复法则**：获取资源后**下一行立刻写 `defer` 或 `errdefer`**，中间不夹任何 `?` 或可早退语句（否则会触发 Lint `W1003` `defer_after_fallible_step`）。

---

## 4. 心智模型与机制边界

### 4.1 `defer` 的四条刚性规则

1. **严格后进先出（LIFO）**：同作用域内先登记 `defer a.destroy()`、后登记 `defer b.destroy()`，退出时一定先执行 `b.destroy()` 再执行 `a.destroy()`。如果 `b` 依赖 `a`（例如缓冲区视图或容器绑定了底层的内存管理器），后建先拆天然保证不会出现悬垂引用。
2. **作用域是当前 `{ ... }` 词法块，而非整个函数**：在 `for` / `while` 循环体或 `if { ... }` 内写的 `defer`，会在**每一次迭代或内层块结束时立刻执行**。处理一批文件时，这保证句柄随用随关，不会囤积到函数结束才统一释放导致文件描述符耗尽：
   ```kova
   for rel in paths {
       let f = fs.open_file(rel, OpenOptions.read_only())?
       defer f.destroy() // 每次循环结束立即关闭当前文件
       scan_file(f)?
   }
   ```
3. **只执行执行流已经到达的 `defer`**：如果函数在某条 `defer` 语句之前就已经 `return` 或 `?` 退出，未到达的 `defer` 不会运行。
4. **`defer` 块内禁止控制流跳转与遗留未处理错误**：`defer` 块负责收尾，内部不应 `return` 劫持外层返回值，且任何返回 `Result` 的清理动作应在内部处理完毕。

### 4.2 `errdefer` 与成功路径转移

```text
let a = acquire_a()?
errdefer a.destroy()      ──┐
                            ├──▶ 若 b 失败或后面 `?` 返回 Err：按 LIFO 执行 b/a 的 errdefer
let b = acquire_b()?        │
errdefer b.destroy()      ──┘
return Ok(Pair { a: move a, b: move b })  ──▶ 全部成功：跳过所有 errdefer，所有权完整移交
```

只要资源在构造成功后需要 `move` 返回给调用方，就必须用 **`errdefer`** 而非 `defer`。若需要显式区分错误值，也可绑定错误：`errdefer |err| { log_err(err); a.destroy() }` 或在多步前配合 `catch` 转换。

### 4.3 为什么规范析构签名必须是 `destroy(move self)`？

自定义 `@unique` 资源类型时，规范方法签名统一写作：

```kova
pub fn destroy(move self) -> void
```

- **`move self` 是一道单向门**：调用 `x.destroy()` 后，编译器把 `x` 标记为已移动（Moved-From），任何后续访问都会触发 `E0208`，从根本上杜绝 Double Free 与 Use-After-Free。
- **内部拆解**：在 `destroy(move self)` 方法体内，可以逐个调用内部 `@unique` 字段的 `.destroy()`（如 `IndexBundle`），或者通过模式解构 `let RawHandle { fd } = move self` 取出底层原始句柄并释放。

### 4.4 `destroy(move self)` vs `close(move self) -> Result[void, E]`

不是所有清理都是“绝不失败”的。向磁盘写数据或刷出 `BufWriter` 缓冲时，`close` / `flush` 本身可能返回 I/O 错误：

- **`destroy(move self) -> void`**：兜底释放（尽力而为、忽略刷新错误），专为放在 `defer` 中使用而设计。
- **`close(move self) -> Result[void, E]` / `finish(move self) -> Result[void, E]`**：显式提交并检验关闭错误（例如 `std.fs.File.close(move self)`、`std.io.BufWriter.finish(move self)`）。

正确写法是：**先用 `errdefer` 或兜底清理保护异常路径，在正常路径末尾显式调用 `close()?`**：

```kova
import std.fs.{File, OsFs}
import std.fs.capability.{FsErr, OpenOptions}

fn write_audit_header(fs: OsFs, path: String) -> Result[void, FsErr] {
    let f = fs.open_file(path, OpenOptions.write_only())?
    errdefer (move f).destroy() // 若中间写操作 `?` 失败，自动兜底关闭句柄

    // ... 写入逻辑（若失败则触发 errdefer 并保留原始写入错误）...

    // 正常路径显式调用 close()?，确保不吞掉刷盘/关闭错误
    (move f).close()?
    return Ok(void)
}
```

---

## 5. 权衡与惯用写法（Do / Avoid）

| 场景 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **申请与登记时机** | 获取 `@unique` 资源后紧接下一行写 `defer` / `errdefer` | 中间夹杂可能失败的 `?` 调用后再补 `defer`（触发 `W1003` 泄漏窗口） |
| **构造函数 / 工厂方法** | 中间资源用 `errdefer`，最后 `return Ok(Self { ... })` | 先全用 `defer`，成功后再想办法取消（做不到且违背线性语义） |
| **有状态刷盘的资源** | 错误路径用 `errdefer x.destroy()`，成功路径末显式 `(move x).close()?` | 只用 `defer x.destroy()` 导致磁盘满时的刷盘失败被静默忽略 |
| **循环内打开大量句柄** | 在循环体内部开句柄并紧跟 `defer h.destroy()` | 在循环外建列表囤积句柄直到函数末尾才统一关闭 |
| **自定义清理方法名** | 统一命名为 `pub fn destroy(move self) -> void` | 沿用 `.release()`、`.dispose()` 或传只读 `self`（无法静态防重复释放） |

---

## 6. 小结与微验证题

### 核心小结
1. `defer` 绑定到当前 `{ ... }` 词法块，按 **LIFO** 顺序在正常返回与 `?` 错误退出时必定执行。
2. `errdefer` 仅在作用域通过错误路径退出时触发，是编写多阶段无泄漏构造函数的标准原语。
3. 编译器通过 `E0709` 阻止任何 `@unique` 资源在退出路径上遗漏清理，并通过 `E0208` 阻止释放后再次使用。
4. 常规兜底释放统一用 `destroy(move self) -> void`；需要观测刷新/关闭错误时，用 `errdefer` 护航失败路径，并在正常路径显式调用 `close(move self)?`。

### 微验证题
1. **执行顺序推演**：如果依次执行 `let a = acquire_a()?; defer a.destroy(); let b = acquire_b()?; errdefer b.destroy(); let c = step_c()?`，当 `step_c()` 返回 `Err` 时，清理动作按什么顺序执行？如果 `step_c()` 成功并返回 `Ok(b)` 呢？
2. **动手验证**：把上面 `write_audit_header` 中的 `errdefer (move f).destroy()` 改成 `defer (move f).destroy()`，再保留末尾的 `(move f).close()?`，预测编译器会报出什么错误码（提示：`f` 被 `close` 消费后，作用域结束时的 `defer` 会遭遇什么状态）？
