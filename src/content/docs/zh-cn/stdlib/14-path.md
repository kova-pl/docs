---
title: "std.path — 纯词法路径解析与构造"
description: "Kova v0.5.0 std.path.components 标准库参考：PathView 借用视图、PathBuf 拥有缓冲、PathStyle（Posix/Windows）、Prefix 与 Component 词法遍历与规范化。"
sidebar:
  order: 15
---

`std.path.components` 提供**零文件系统 I/O** 的纯词法路径解析、组件拆解、前缀匹配、拼接与词法规范化能力。所有操作仅依据指定的 `PathStyle`（`Posix` 或 `Windows`）解释字符串字节，绝不访问宿主磁盘或解析符号链接。

- **包路径**：`std.path.components`（如仅需简单的 `String` 级路径拼接/扩展名提取，也可使用 `std.fs` 导出的 `path_join`、`path_basename`、`path_dirname`、`path_ext`）
- **常用导入**：
  ```kova
  import std.path.components.{
      PathStyle, Prefix, Component,
      PathView, PathBuf, Components,
      path_posix, path_windows,
  }
  ```
- **API 速查**：`kova query std.path.components --json`

---

## 核心类型与枚举

| 类型 | 变体 / 说明 | 所有权与语义 |
| --- | --- | --- |
| `PathStyle` | `Posix`、`Windows` | 决定分隔符与根/盘符前缀解析规则（Windows 风格同时接受 `/` 与 `\` 作为输入分隔符） |
| `Prefix` | `Disk(u8)`、`UNC(String, String)`、`VerbatimDisk(u8)`、`VerbatimUNC(String, String)`、`DeviceNS(String)`、`Verbatim(String)` | Windows 路径前缀分类；`text(self) -> String`、`same(self, other: Prefix) -> bool` |
| `Component` | `Prefix(Prefix)`、`RootDir`、`CurDir`、`ParentDir`、`Normal(String)` | 词法路径片段；`same(self, other: Component, style: PathStyle) -> bool`、`label(self) -> String` |
| `PathView` | 轻量不可变路径视图（非 `@unique`） | 借用语义的不可变值，不修改或保有外部缓冲 |
| `PathBuf` | 可构造与变换的路径值 | 拥有文本表示；提供 `as_view(self)` / `as_path(self)` 转为 `PathView`，或 `into_string(self)` 取出字符串 |
| `Components` | 词法组件迭代器 | 通过 `next(mut self) -> Option[Component]` 逐步产出 `Component` |

---

## 常用函数与方法速查

### `PathView` 构造、查询与转换

| 方法 / 函数 | 签名 | 说明 |
| --- | --- | --- |
| `PathView.posix` / `windows` | `pub fn posix(text: String) -> PathView`<br/>`pub fn windows(text: String) -> PathView` | 按显式风格构造视图（顶层别名 `path_posix` / `path_windows`） |
| `PathView.new` / `from_str` / `with_style` | `pub fn new(text: String) -> PathView`<br/>`pub fn with_style(text: String, style: PathStyle) -> PathView` | `new` 与 `from_str` 默认采用 `PathStyle.Posix` |
| `as_str` / `style` / `is_empty` | `pub fn as_str(self) -> String` 等 | 读取原始文本、风格与判空 |
| `has_nul` / `is_valid` | `pub fn has_nul(self) -> bool`<br/>`pub fn is_valid(self) -> bool` | 检查是否包含 NUL 字节（`is_valid` 即 `!has_nul()`） |
| `has_root` / `is_absolute` | `pub fn has_root(self) -> bool`<br/>`pub fn is_absolute(self) -> bool` | `Posix` 需有 `RootDir` 即为绝对路径；`Windows` 需同时具备 `Prefix` 与 `RootDir` |
| `parent` | `pub fn parent(self) -> Option[PathView]` | 返回父路径视图（保留前缀与根结构） |
| `file_name` / `file_stem` / `extension` | `pub fn file_name(self) -> Option[String]` 等 | 提取末级文件名、无扩展名主干、扩展名 |
| `starts_with` / `strip_prefix` | `pub fn starts_with(self, prefix: PathView) -> bool`<br/>`pub fn strip_prefix(self, prefix: PathView) -> Option[PathView]` | **按路径组件边界**比较或剥离前缀（非裸字符串前缀匹配） |
| `join` / `join_buf` / `push` | `pub fn join(self, child: PathView) -> PathBuf` 等 | 拼接子路径；若 `child` 带根或前缀则按语义替换基准路径 |
| `normalize_lexical` | `pub fn normalize_lexical(self) -> PathBuf` | 纯词法折叠 `.` 与可消去的 `..`（不解析符号链接） |
| `components` | `pub fn components(self) -> Components` | 创建词法组件迭代器 |

### `PathBuf` 常用方法

`PathBuf` 提供与 `PathView` 对称的构造与查询接口，并额外支持：
- `PathBuf.from_view(value: PathView) -> PathBuf` / `to_path_buf(self) -> PathBuf`
- `as_view(self) -> PathView`、`as_path(self) -> PathView`、`into_string(self) -> String`
- `join(self, child: PathBuf) -> PathBuf`、`join_view(self, child: PathView) -> PathBuf`、`push(...)`、`pop(self) -> PathBuf`
- `starts_with(self, prefix: PathBuf)` / `starts_with_view(self, prefix: PathView)` 与对应的 `strip_prefix` / `strip_prefix_view`

---

## 实战代码范例

### 范例 1：按组件遍历路径并做跨平台前缀剥离

```kova
package example.path_walk

import std.collections.{Vec}
import std.path.components.{Component, PathBuf, PathView}

pub fn relative_subpath(base: PathView, target: PathView) -> Option[PathBuf] {
    let clean_base = base.normalize_lexical()
    let clean_target = target.normalize_lexical()
    let rel = clean_target.strip_prefix(clean_base)?
    return Some(rel)
}

pub fn collect_normal_segments(path: PathView) -> Vec[String] {
    let mut out = Vec[String].new()
    let mut iter = path.components()
    while let Some(comp) = iter.next() {
        match comp {
            Component.Normal(name) => out.push(name),
            _ => {},
        }
    }
    return out
}
```

### 范例 2：Windows 与 Posix 风格的绝对路径判定差异

```kova
package example.path_style

import std.path.components.{PathView}

pub fn inspect_styles() -> void {
    let posix_abs = PathView.posix("/var/log/app.log")
    let win_drive_rel = PathView.windows("C:logs\\app.log")
    let win_drive_abs = PathView.windows("C:\\logs\\app.log")

    // posix_abs.is_absolute() == true
    // win_drive_rel.is_absolute() == false（仅有盘符 Prefix，无 RootDir）
    // win_drive_abs.is_absolute() == true（同时包含 Disk('C') 与 RootDir）
    let _ = (posix_abs.is_absolute(), win_drive_rel.is_absolute(), win_drive_abs.is_absolute())
}
```

---

## 工程注意事项与常见陷阱

1. **不要用字符串操作代替路径操作**：`PathView.starts_with` 和 `strip_prefix` 基于组件边界语义（例如 `/var/log2` 不会误匹配 `/var/log` 前缀），而普通字符串 `starts_with` 会产生安全漏洞。
2. **词法规范化不等于真实路径解析（`realpath`）**：`normalize_lexical()` 仅做纯词法化简。若目录中存在符号链接，`a/symlink/../b` 在磁盘上的真实指向未必是 `a/b`；需要安全边界保证时请交给 `std.fs.OsFs`。
3. **Windows 盘符相对路径陷阱**：在 `PathStyle.Windows` 下，`"C:foo"` 有 `Prefix.Disk` 但没有 `Component.RootDir`，因此 `has_root()` 与 `is_absolute()` 均为 `false`；`"\foo"` 有 `RootDir` 但无盘符前缀，`has_root()` 为 `true` 而 `is_absolute()` 为 `false`。
4. **NUL 字节检查**：向底层 C/OS 系统调用传递路径前，可用 `path.is_valid()` 快速检查是否夹带 NUL 字节。
