---
title: "第 8 章：确定性清理：drop、defer 与 errdefer"
description: "基于第 7 章的 ? 错误返回路径，掌握 Kova 的确定性清理体系：@unique 类型的作用域自动 drop、defer 块级临时动作与裸句柄清理，以及 errdefer 错误路径回滚。"
---

上一章让每一次可能失败的调用都通过 `?` 提前退出，但函数一旦持有堆容器、文件句柄或事务状态，多出口函数就必须保证每一条返回与错误分支都能正确收尾，同时不引入垃圾回收器的非确定性停顿。

Kova 提供三件互补的确定性清理工具：**`@unique` 类型的作用域自动 `drop`**、**`defer`** 与 **`errdefer`**。

## 为什么需要确定性清理

把释放语句手工写在函数末尾，在遇到 `?` 和条件早退时非常脆弱：

```kova
import std.collections.{Vec, CollectionErrorKind}

fn build_manual(limit: usize, fail_step: bool) -> Result[usize, CollectionErrorKind] {
    let mut buf = Vec[u8].try_with_capacity(limit)?
    if fail_step {
        return Err(CollectionErrorKind.InvalidHandle) // 若依赖手工清理，这里极易漏掉
    }
    buf.try_reserve(64)? // 任意一个 ? 都会绕过函数末尾的清理代码
    return Ok(builtin.to[usize](buf.len()))
}
```

Kova 从两个层面根治这一问题：
1. **对 `@unique` 资源**：只要变量所有权未被 `move` 走，无论从正常 `return` 还是从 `?` 提前返回，编译器都会在离开作用域时按 **后进先出（LIFO）** 自动调用 `drop`——像 `Vec`、`AnyError`、`File` 这类标准库 `@unique` 类型无需手写 `defer` 清理样板。
2. **对临时动作、裸系统句柄与多步事务状态**：使用 `defer`（任意路径退出必执行）和 `errdefer`（仅在错误路径回滚）。

## 自动 `drop`：@unique 资源的默认生命周期

当一个类型标注 `@unique` 时，它可以定义 `drop` 方法释放自己持有的底层资源；若结构体只由其他 `@unique` 字段组合而成，编译器也会在离开作用域时逐字段自动执行 `drop`。

下面的示例展示了两种常见形态：
- `IndexBundle` 组合两个 `@unique` 容器 `Vec[i64]`：构造过程中若在校验处提前返回 `Err`，尚未移走的 `keys` 与 `offsets` 会按 LIFO 自动 `drop`；构造成功后，所有权通过 `move` 打包移出，离开调用方作用域时再自动清理；
- `RawAuditFd` 封装一个底层操作系统句柄，通过自定义 `fn drop(mut self) -> void` 确保离开作用域时确定关闭。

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
        let mut offsets = Vec[i64].try_with_capacity(count)?

        if reject_negative < 0 {
            // keys 与 offsets 均尚未被 move：编译器自动按 LIFO 先 drop offsets，再 drop keys
            return Err(CollectionErrorKind.IndexOutOfRange)
        }

        keys.try_push(101) catch r { return Err(r.kind) }
        offsets.try_push(0) catch r { return Err(r.kind) }

        // 成功路径：所有权通过 move 移交给调用方，当前作用域不再触发两者的 drop
        return Ok(IndexBundle {
            keys: move keys,
            offsets: move offsets,
        })
    }

    pub fn len(self) -> i64 {
        return self.keys.len()
    }
}

@unique
struct RawAuditFd {
    fd: i32,
}

impl RawAuditFd {
    fn drop(mut self) -> void {
        if self.fd >= 0 {
            self.fd = -1
        }
    }
}

fn inspect_bundle(flag: i64) -> Result[i64, CollectionErrorKind] {
    let bundle = IndexBundle.build(8, flag)?
    let _guard = RawAuditFd { fd: 3 }

    if flag == 0 {
        return Ok(0)
    }
    return Ok(bundle.len())
    // 函数退出时自动按 LIFO 顺序依次 drop _guard 与 bundle
}

@test("auto drop cleans up @unique values on both Ok and Err paths")
fn test_auto_drop() -> void {
    let bad = inspect_bundle(-1)
    assert_eq(bad.is_err(), true)

    let ok = inspect_bundle(1)
    assert_eq(ok == Ok(1), true)
}
```

## `defer` 与 `errdefer`：临时动作、裸句柄与事务回滚

既然 `@unique` 资源会自动 `drop`，`defer` 和 `errdefer` 在 Kova 中各自承担什么职责？

### `defer`：未封装为 `@unique` 的句柄与块级临时收尾

当你在调用未封装为 `@unique` 类型的裸 FFI/OS 句柄、作用域管理器（如 `ArenaMgr`、`OsFs`），或者需要在离开当前 `{ ... }` 块前恢复状态、记录收尾指标时，使用 `defer`：

```kova
import std.fs.{OsFs}
import std.fs.capability.{FsErr}

fn check_staging_files(fs: OsFs, paths: []String) -> Result[i64, FsErr] {
    let mut checked: i64 = 0
    for rel in paths {
        // 假设底层通过临时开关或非 @unique 资源打开辅助状态
        let flag = acquire_raw_trace(rel)
        defer release_raw_trace(flag) // 每次循环迭代结束立即执行，不囤积到函数末尾

        if fs.exists(rel) {
            checked += 1
        }
    }
    return Ok(checked)
}
```

### `errdefer`：多步骤初始化的错误路径状态回滚

如果某一步操作已经产生了**外部副作用**（例如在磁盘上创建了临时占位文件、向注册表登记了外部句柄），而后面的 `?` 步骤失败了，纯内存的自动 `drop` 无法撤销磁盘或外部状态。此时用 **`errdefer`** 专门守卫错误出口：

```kova
import std.fs.{OsFs}
import std.fs.capability.{FsErr}

fn publish_manifest(fs: OsFs, tmp_path: String, final_path: String, content: String) -> Result[void, FsErr] {
    fs.write_atomic(tmp_path, content)?
    // 若后续校验或提交步骤返回 Err / ?，自动删掉半成品临时文件；若全部成功则跳过
    errdefer {
        let _ = fs.remove(tmp_path)
    }

    verify_manifest_bytes(fs, tmp_path)?
    fs.copy(tmp_path, final_path, 64 * 1024)?
    let _ = fs.remove(tmp_path)
    return Ok(void)
}
```

### 可失败关闭：`close(move self)` 与自动 `drop` 的配合

部分资源在关闭时需要向磁盘刷盘并返回错误（例如 `std.fs.File.close(move self) -> Result[void, FsErr]`、`std.io.BufWriter.finish(move self) -> Result[void, IoErr]`），而自动 `drop` 不能向调用方返回 `Result`。

正确惯用法是：**在正常路径末尾显式调用 `(move f).close()?`**。因为所有权已经通过 `move f` 移交给 `close`，编译器会静态确认 `f` 已被消费，不再重复触发 `drop`；而如果在 `close` 之前的某个 `?` 提前失败退出，`f` 尚未被移动，自动 `drop` 依然会兜底关闭句柄。

## 编译器会拦截什么：消费后误用（`E0208`）

一旦显式通过 `move` 消费了一个 `@unique` 资源（例如调用 `(move f).close()?` 或将 `bundle` 返回），该变量绑定在当前作用域内立即失效。如果在同一作用域后续语句或 `defer` 块中继续引用它：

```kova
import std.fs.{OsFs}
import std.fs.capability.{FsErr, OpenOptions}

fn broken_close(fs: OsFs, path: String) -> Result[void, FsErr] {
    let f = fs.open_file(path, OpenOptions.write_only())?
    (move f).close()?
    let _ = f.fsync() // 错误！f 的所有权已在上面被 close(move self) 消费
    return Ok(void)
}
```

`kova check` 立即报错 **`E0208`**：

```text
error[E0208]: use of moved-from binding `f`
 --> src/main.kova:7:13
  |
6 |     (move f).close()?
  |     -------- value moved here
7 |     let _ = f.fsync()
  |             ^ value borrowed/used after move
```

执行 `kova explain E0208` 可确认原因：所有需要依赖 `f` 的操作（如 `f.fsync()`）都必须在 `(move f).close()?` 之前完成。

## 工作原理与边界

### `drop`、`defer` 与 `errdefer` 的执行语义对比

| 机制 | 触发条件 | 执行时机与顺序 | 典型职责 |
| --- | --- | --- | --- |
| **自动 `drop`** | `@unique` 变量在作用域结束时仍未 `move` 移出 | 正常退出与 `?` 错误退出均触发；按声明逆序（LIFO） | 释放堆容器、`AnyError`、`File` 等线性资源内存与句柄 |
| **`defer`** | 控制流已执行过该 `defer` 语句 | 离开当前 `{ ... }` 块时必定执行（LIFO）；含循环单次迭代 | 清理非 `@unique` 句柄（`ArenaMgr`、`OsFs`、C 句柄）与恢复临时状态 |
| **`errdefer`** | 控制流已执行过该 `errdefer`，且以 `Err` / `?` 退出 | 仅错误路径按 LIFO 执行；正常 `Ok` 返回完全跳过 | 撤销外部副作用、删除临时文件、回滚多阶段事务状态 |

### 三条刚性边界

1. **块级作用域而非函数级**：写在 `for`、`while` 或内层 `{ ... }` 中的自动 `drop` 与 `defer`，会在**每次迭代或内层块退出时立刻执行**。
2. **只执行执行流已经到达的 `defer` / `errdefer`**：在到达 `defer` 之前就已经 `return` 或 `?` 退出，该 `defer` 不会运行；在获取非 `@unique` 句柄和登记 `defer` 之间夹入可能失败的 `?` 会触发 Lint `W1003`（`defer_after_fallible_step`）。
3. **同作用域混合展开顺序**：同一词法块内，已登记的 `defer`/`errdefer` 与未移动的 `@unique` 局部变量严格遵循声明逆序（LIFO）交叉清理。例如先 `let arena = ArenaMgr.new(...); defer arena.destroy()`、再声明依赖它的 `@unique` 容器 `Vec.with_capacity_in(..., arena)`，退出时一定先自动 `drop` 容器，再执行 `arena.destroy()`。

## 实践建议

| 场景 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **标准 `@unique` 容器与错误对象** | 依赖编译器离开作用域时自动 `drop` | 到处冗余手写 `defer vec.destroy()` 样板 |
| **裸 FFI / 非 `@unique` 句柄** | 获取后紧接下一行写 `defer handle.destroy()` 或封装进带 `drop` 的 `@unique` 类型 | 中间夹杂可能失败的 `?` 后才登记 `defer`（`W1003`） |
| **多步外部副作用初始化** | 外部副作用紧接 `errdefer` 回滚，内存 `@unique` 子件交给自动 `drop` | 成功路径用 `defer` 再想办法用布尔标志位手动取消 |
| **需要检查刷盘/关闭错误** | 正常路径末尾显式 `(move x).close()?`，此前出错则交由自动 `drop` 兜底 | 依赖自动 `drop` 却指望它把磁盘满的 `flush` 错误向上传播 |
| **循环内打开临时句柄** | 在循环体内部声明绑定或 `defer`，保证每次迭代即时清理 | 在循环外建列表囤积句柄直到函数末尾才释放 |
