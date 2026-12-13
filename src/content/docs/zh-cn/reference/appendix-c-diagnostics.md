---
title: "附录 C：诊断码与 Lint 码索引"
description: "Kova v0.5.0 编译器硬错误码（E0xxx / E19xx / E9901）与静态 Lint 告警码（W01xx / W10xx / W11xx / W12xx / W_PERF_*）分类索引与排障指引。"
sidebar:
  label: "C　诊断码与 Lint 码"
  order: 23
---

Kova 的全部诊断遵循稳定前缀约定：**`E` 开头为硬编译错误**（不可被 `@allow` 豁免），**`W` 开头为 Lint / 迁移告警**（支持通过 `--preset`、`mod.kova` 或带 `reason:` 的 `@allow`/`@expect` 治理）。你可以使用 `kova explain --diagnostic <CODE>` 查看任一错误码的即时说明，或在 `--format=agent` 下用 `--explain-trace=<CODE>` 展开完整传播链。

---

## C.1 词法、语法与模块导入错误（`E0000`–`E0152`）

| 代码 | 含义 | 常见原因与排障指引 |
| --- | --- | --- |
| `E0000` | 驱动/CLI 级错误 | 源文件路径错误、参数不合法或工具调用失败；检查命令行参数与退出码（`2` 为用法错误） |
| `E0001`–`E0003` | 词法与字面量错误 | 未闭合字符串字面量（`E0002`）、非法字符字面量/转义（`E0003`） |
| `E0101`、`E0120` | 语法或类型解析失败 | 缺少预期标记、C 回调未写 `extern "C" fn`（`E0101`）、缺少类型名（`E0120`） |
| `E0121` | 已移除的错误联合语法 | 误写了旧版 `T ! E`；改用 `Result[T, E]` |
| `E0150` | 循环模块导入 | 包依赖图中出现环；提取共享类型到独立底层包打破循环 |
| `E0151` | 无法解析导入路径/符号 | 检查包名拼写或 `mod.kova` 依赖声明 |
| `E0152` | 不支持通配符导入 | Kova 禁止 `import pkg.*`；请导入包名或显式列出符号 `import pkg.{A, B}` |

---

## C.2 类型、所有权、效应与 FFI 核心错误（`E0200`–`E0241`）

| 代码 | 含义 | 常见原因与排障指引 |
| --- | --- | --- |
| `E0200`–`E0202` | 定义重复、未定义或泛型实参个数错 | 检查同包重名定义（`E0200`）、拼写（`E0201`）与类型别名/泛型参数个数（`E0202`） |
| `E0203` | 非法可变写入 | 向不可变绑定或只读字段赋值；为变量或参数补全 `mut` |
| `E0205`–`E0207` | 控制流与 `catch` 类型错误 | 缺少返回/控制流不合法（`E0205`）、循环外 `break`/`continue`（`E0206`）、对非 `Result` 使用 `catch`（`E0207`） |
| `E0208` | 使用已移动（Moved-From）绑定 | 绑定所有权已被 `move` 转移，后续（含 `defer` 中）不可再读取 |
| `E0209` | 违反 `@pure` 契约 | `@pure` 函数体或其调用链包含副作用/I/O；用 `--explain-trace=E0209` 定位违规节点 |
| `E0210` | 类型未实现所需 Trait | 为目标类型补充 `impl Trait for Type` |
| `E0211`–`E0212` | 访问私有成员/跨包构造含私有字段的结构体 | 改用该包提供的公开构造器（如 `.new()`）与公开方法 |
| `E0213` | 禁止模块级可变全局变量 | Kova 禁止 `mut` 模块级全局状态；改用显式能力参数或局部/作用域状态 |
| `E0219` | 违反 `@no_alloc` 契约 | `@no_alloc` 路径触发堆分配；预分配缓冲或移出热路径，用 `--explain-trace=E0219` 排查 |
| `E0220` | 违反 `@no_suspend` 契约 | `@no_suspend` 路径触发可挂起调用；用 `--explain-trace=E0220` 查看完整调用链 |
| `E0223`–`E0224` | 缺少 `unsafe` 块 | 调用 `extern "C"` 函数或 C 函数指针值时未包裹在 `unsafe { ... }` 中 |
| `E0225`–`E0226` | 非 C 兼容 ABI 类型 | `@repr(.c)` 结构体字段或 `extern "C"` 签名包含非 C ABI 类型（见第 17.2 节） |
| `E0238` | 方法效应契约不满足 | Trait 实现或重写方法违背了声明的静态效应约束 |

---

## C.3 资源、所有权、Trait 与语法演进错误（`E0700`–`E0733`）

| 代码 | 含义 | 常见原因与排障指引 |
| --- | --- | --- |
| `E0700`–`E0703` | 已退役注解/语法 | `@value`（`E0700`）、缺少 `->` 返回箭头（`E0701`）、`@context_value`（`E0702`）、旧全局 arena 助手（`E0703`，改用 `std.mem.ArenaMgr`） |
| `E0705` | `new` 放置构造目标非法 | `new` 放置必须绑定到合法的 `ArenaMgr` 或 `MemManager` |
| `E0707` | 视图/Arena 引用生命周期逃逸 | 投影视图或 Arena 引用超出了其来源域的存活范围 |
| `E0709` | 活跃 `@unique` 资源未消费 | 作用域退出前必须显式 `move` 移交、解构或调用 `destroy(move self)` |
| `E0710`–`E0711` | 未观测的 `Result` | `Result` 不能隐式拷贝（`E0710`），也绝不能在未用 `?`/`catch`/`match` 观测前静默丢弃（`E0711`） |
| `E0712`–`E0715` | 视图与 `@unique` 组合限制 | 枚举不可存放 `@view`（`E0712`）、只能从自有位置移出 `@unique`（`E0713`）、不可放入共享引用（`E0714`）、类型不支持结构相等（`E0715`） |
| `E0720`–`E0724` | Trait 一致性与完备性错误 | 孤儿规则违规（`E0720`）、重叠导入实现（`E0721`）、缺少关联类型（`E0722`）、缺少必需方法实现（`E0723`，Kova 禁止 trait 默认方法体）、未知关联类型（`E0724`） |
| `E0725` | 已退役 `@may_suspend` | 删除该注解；普通函数默认可挂起，反面使用 `@no_suspend` |
| `E0729` | C 回调禁止捕获闭包 | 传给 `extern "C" fn` 的闭包不得捕获外部变量 |
| `E0730`–`E0733` | 上下文绑定违规 | `DomainScope` 绑定位置错误（`E0730`）、重复上下文绑定（`E0732`）、旧版元数据需重编（`E0733`） |

---

## C.4 注解、`comptime`、模式、`select` 与泛型错误（`E0800`–`E0891`）

| 代码范围 | 类别 | 关键诊断码说明 |
| --- | --- | --- |
| `E0800`–`E0809` | 注解校验与策略规则 | `E0800` 未知/暂停注解；`E0801` 目标不合法或误用 `@todo`；`E0802` 重复或冲突注解（如 `@pure` + `@io`）；`E0803` 参数非法（如空 `todo:`、非法 `@cfg`）；`E0804` `@annotation` schema 非纯值；`E0805` `@allow`/`@expect` 缺 `reason:`；`E0806` 违反 `forbid` 或泄露 `@composition_root`；`E0807` 策略不可豁免 `E0xxx`；`E0808` 未知策略规则；`E0809` `@deny` 提升为错误或未开启预览特性 |
| `E0810`–`E0814` | `comptime` 与测试转正 | `E0810` `comptime` 循环依赖（或运行期带 `todo:` 的 `@test` 意外通过）；`E0811` 调用非 `comptime` 私有函数；`E0812` `comptime` 中用 `new` 分配；`E0814` `Option` 非法载荷 |
| `E0815`–`E0819` | 布局、对齐与导出 | `E0815` `@repr` 非法（含 `.transparent` 字段数不等于 1、枚举变体超宽、对齐非 2 的幂）；`E0816` 对齐范围须在 `1..4096`；`E0817` `@export` 非 C ABI 或非法符号名；`E0818` 重复导出符号 |
| `E0825`–`E0828` | `@derive` 与线协议 | `E0825` 派生方法重名；`E0826` 递归派生；`E0827` 缺少对应 trait；`E0828` 线协议形状冲突 |
| `E0830`–`E0836` | 字符串模板与插值 | `E0830` 未闭合插值；`E0831` 空插值；`E0832` 无效格式说明符；`E0833` `{:?}` 缺少 `debug_str` |
| `E0840`–`E0847` | 模式匹配 | `E0841`–`E0843` rest/定宽模式非法；`E0844` 模式类型不匹配；`E0845` `match` 守卫禁止调用可挂起函数；`E0846` 非穷尽 `comptime match`；`E0847` 不可反驳 `let` 后冗余 `else` |
| `E0850`–`E0854` | `select` 多路复用 | `E0850` 空 `select`；`E0851` `send`/`recv` 非 `Channel`；`E0852` 发送载荷类型不匹配；`E0853` 定时参数非整数；`E0854` 分支结果类型不兼容 |
| `E0870`–`E0886` | 常量泛型与 `dyn` Trait | `E0870`–`E0875` 常量泛型类型/推导错误；`E0880`–`E0886` `dyn` 强转、关联类型绑定与可变性不满足 |
| `E0890`–`E0891` | `.bmeta` 元数据版本 | 元数据版本不匹配或损坏，执行清理重编即可恢复 |

---

## C.5 模态内存、跨挂起安全、包边界与治理错误（`E0901`–`E1906`、`E9901`）

| 代码 | 含义 | 常见原因与排障指引 |
| --- | --- | --- |
| `E0901`–`E0911` | 模态引用与岛屿安全 | 存储通用引用/裸切片（`E0901`/`E0906`）、引用能力不兼容（`E0902`）、固定岛不可移动/销毁（`E0904`）、`AnyError` 不可存入 Arena（`E0907`）、跨岛写入（`E0908`）、重叠 `mut self` 字段投影（`E0909`） |
| `E0912` | 跨挂起非法借用 | 跨越挂起点持有悬垂或冲突借用；在挂起调用前结束借用或改为传值 |
| `E0913` | 泛型参数未满足 Trait 约束 | 为泛型实参类型实现对应 Trait |
| `E0915` | 字段反射缺少显式 `comptime` 类型实参 | 为编译期反射调用补全显式类型参数 |
| `E0920` | 注解已移出公开表 / 仅限内部使用 | 应用源码不可使用 `@experimental` 等内部实现注解（参见附录 B） |
| `E0924`、`E0929` | 线程局部变量跨越挂起点 | 线程局部地址或其析构函数不得跨越可挂起调用 |
| `E0925` | 禁止导入内部包 | 应用代码不得导入 `std.sys`、`std.contracts`、`std.internal`、`std.recipes` |
| `E0938` | 多线程 Wasm 原子要求 | 需启用 `+atomics` 与共享线性内存 |
| `E0943` | 作用域可变回调逃逸 | 将 `fn(mut T) -> R` 回调直接传入接收参数，不可持久化保存 |
| `E0946` | `AnyBitPattern` 缺少 `@repr(.c)` | 为结构体添加 `@repr(.c)`（或迁移退役的 `@any_bit_pattern`） |
| `E0973` | 禁止有损/变号隐式 `as` 转换 | 显式使用 `builtin.to[T](x)`（无损）或 `builtin.lossy_to[T](x)` / `builtin.bitcast[T](x)` |
| `E0975` | **持锁区间禁止挂起** | 在 `@sync_lock_guard` 存活词法块内调用了可挂起函数；用更窄 `{ ... }` 块或显式解锁后再挂起 |
| `E1901`–`E1905` | CI 治理棘轮失败 | `E1905`：删除/重命名测试、收窄 `@cfg`、绿灯变 `todo:`、契约弱化或逃生舱净增；恢复或由人工评审签核 `// @governance-ack: ...` |
| `E1906` | 发布构建包含 `std.todo` | `--release` 模式下禁止遗留 `std.todo(...)`，发布前须补齐实现 |
| `E9901` | 编译器内部一致性错误（ICE） | 发出的 KIR 未通过后端契约校验；请附带最小复现提报编译器缺陷 |

---

## C.6 Lint 告警码全表（`W01xx` / `W10xx` / `W11xx` / `W12xx`）

下表核对自 `compiler/lint/registry.kova`。「可自动修」表示 `kova lint --fix` 可安全自动修复；「Agent 阻断」表示在 `--preset=agent` 下直接升为错误。

| 代码 | 规则名（slug） | 可自动修 | Agent 阻断 | 说明与修复建议 |
| --- | --- | :-: | :-: | --- |
| `W0101` | `unused_imports` | 是 | — | 未使用的导入项 |
| `W0102` | `unused_variables` | 是 | — | 未使用的局部变量（若有意忽略请改用 `_`） |
| `W0103` | `unused_mut` | 是 | — | 从未被修改的 `mut` 绑定 |
| `W0104` | `dead_code` | — | — | 从未被调用的私有函数或死代码 |
| `W0105` | `unreachable_code` | — | **是** | 永不可达的语句（如 `return` 之后） |
| `W0106` | `shadowed_binding` | — | — | 内层绑定遮蔽了外层同名变量 |
| `W0107` | `redundant_concat` | — | — | 与空字符串的冗余拼接 |
| `W0108` | `unclosed_handle` | — | — | 资源句柄可能未关闭/释放（建议紧跟 `defer handle.destroy()`） |
| `W0109` | `must_use` | — | **是** | 忽略了标注 `@must_use` 的函数或类型返回值 |
| `W0110` | `deprecated` | — | — | 调用了 `@deprecated` 声明，按提示迁移 |
| `W0111` | `bare_anyerror_erasure` | — | — | 裸错误擦除；在 `?` 前补 `.context(...)` 或 `.with_field(...)` |
| `W0113` | `experimental` | — | — | 导入了 `@experimental` 包/符号（可配合带 `reason:` 的 `@allow(experimental, reason: "...")` 显式确认） |
| `W0114` | `prefix_try` | — | — | 遗留前缀 `try` 语法告警，迁移为后缀 `?` |
| `W1001` | `silent_catch_swallow` | — | **是** | 空 `catch {}` 静默吞掉错误（仅清理调用允许） |
| `W1003` | `defer_after_fallible_step` | — | — | 获取资源后中间夹了可能失败的步骤才注册 `defer`，存在泄漏窗口 |
| `W1004` | `select_missing_cancel_or_busy_spin` | — | — | `select` 缺少 `canceled` 分支或存在忙等风险 |
| `W1006` | `identical_branches_or_self_assign` | — | — | `if`/`else` 分支完全相同或自我赋值 |
| `W1101` | `unnecessary_lossy_to` | 是 | — | 实际无损却写了 `builtin.lossy_to`；改用 `builtin.to` |
| `W1102` | `sentinel_fallback_in_result_fn` | — | — | 在返回 `Result` 的函数里却用 `-1`/空串等哨兵值掩盖错误 |
| `W1103` | `wildcard_masks_small_enum_or_error` | — | — | 通配符 `_` 遮蔽了小枚举或错误变体，妨碍新增变体时的穷尽检查 |
| `W1104` | `eager_fallback_alloc_or_call` | 是 | — | 急切求值回退分支导致不必要的分配/调用 |
| `W1105` | `production_placeholder` | — | **是** | 生产代码中出现无注释空 `if {}` 占位体 |
| `W1106` | `blocking_call_in_suspending_fn` | — | — | 在可挂起函数中调用阻塞式系统调用；改用协作原语或 `TaskMgr.offload_cpu` |
| `W1107` | `suspicious_float_bitcast_or_const_overflow` | — | — | 可疑的浮点位转换或常量溢出 |
| `W1201` | `W_TAIL_ALLOC_IN_LOOP` | — | — | 循环内无托管堆分配损害尾延迟；将缓冲提至循环外或绑定 `with (mem: arena)` |
| `W1203` | `W_MISSING_PURE_CANDIDATE` | — | — | 叶子函数无副作用，建议加 `@pure` 解锁编译期折叠与 CSE |
| `W1204` | `W_MISSING_NO_ALLOC_CANDIDATE` | — | — | 叶子函数无堆分配，建议加 `@no_alloc` 锁定零分配热路径 |
| `W1205` | `W_ALLOW_MISSING_REASON` | — | — | `@allow(...)` 缺少必填 `reason:`，不会生效 |
| `W1206` | `W_STALE_BASELINE_ENTRY` | — | — | `kova.baseline.json` 中存在已修复的陈旧条目，运行 `--update-baseline` 清理 |
| `W1207` | `W_LARGE_VALUE_COPY` | — | — | 大结构体按值拷贝影响性能，建议改传 `ref` |
| `W1210` | `unbounded_arena_literal` | — | **是** | 给 `ArenaMgr` 传入 `i64.MAX` 导致无界预算；设置有限字节上限 |
| `W1211` | `loop_accumulated_arena` | — | **是** | 循环不断向外层 `with (mem: arena)` 分配累积；把 arena 作用域下沉到单次迭代内 |
| `W1212` | `accidental_serial_suspend` | — | — | 相邻独立挂起调用被意外串行化；改用 `TaskScope` 并发扇出 |
| `W1213` | `quadratic_string_concat_in_loop` | — | — | 循环内二次方复杂度字符串拼接；改用 `Bytes` 或缓冲构建器 |
| `W_PERF_*` | `W_PERF_LARGE_PARAM` / `W_PERF_LARGE_RETURN` / `W_PERF_LARGE_PTR_COPY` | — | — | `--perf-hints` 报告的大值参数传递、大值返回或循环整结构体拷贝 |
