---
title: "编译器诊断码（E/W）与 Lint 索引"
description: "Kova v0.5.0 编译器硬错误码（E0xxx / E19xx / E9901）与静态 Lint 告警码（W01xx / W10xx / W11xx / W12xx / W_PERF_*）完整索引，对齐 kova explain。"
sidebar:
  label: "03　诊断码与 Lint 索引"
  order: 3
---

Kova 编译器诊断遵循严格前缀契约：
- **`E` 前缀**：硬编译错误，**不可**通过 `@allow` / `@expect` / `mod.kova` 豁免（尝试豁免报 `E0807`）。
- **`W` 前缀**：静态 Lint 与语法诊断告警，可通过 `--preset`、`kova.baseline.json`、`@allow(<rule>, reason: "...")`、`@expect(<rule>, reason: "...")` 或 `@deny(<rule>)` 治理。

### 常用诊断与解释命令

```sh
kova explain E0723                         # 查询指定错误码原因与修复模板
kova explain --diagnostic W1211            # 按诊断标志查询说明
kova check src/ --format=agent             # 极简去重输出（抑制级联次生错误）
kova check src/ --explain-trace=E0219      # 展开效应/借用违规完整调用链
kova lint --preset=agent --format=agent .  # 启用 Agent 阻断门禁检查
kova lint --fix .                          # 自动修复标记为“可自动修”的 Lint
```

---

## 1. 词法、语法与模块导入错误（`E0000`–`E0152`）

| 代码 | 含义 | 触发原因与修正动作 |
| --- | --- | --- |
| `E0000` | 驱动 / CLI 级错误 | 源文件路径不存在、参数冲突或命令用法错误（退出码 `2`） |
| `E0001`–`E0003` | 词法与字面量错误 | 非法字符、`E0002` 未闭合字符串字面量、`E0003` 非法字符字面量或转义序列 |
| `E0101` | 语法解析失败 / 非法回调 | 缺少预期词元，或传入 C FFI 的函数类型未写成 `extern "C" fn` |
| `E0120` | 缺少类型名 | 类型位置缺失合法类型标识符 |
| `E0121` | 不支持的错误联合写法 | 误写 `T ! E`；统一使用 `Result[T, E]` 或 `Result[T, ErrA | ErrB]` |
| `E0150` | 循环模块导入 | 包依赖图中存在环；将共享类型下沉至独立底层包 |
| `E0151` | 无法解析导入路径或符号 | 检查包名拼写、目录结构或 `mod.kova` 依赖配置 |
| `E0152` | 禁止通配符导入 | Kova 禁止 `import pkg.*`；改为包限定 `import pkg` 或显式列表 `import pkg.{A, B}` |

---

## 2. 类型、所有权、效应与 FFI 核心错误（`E0200`–`E0241`）

| 代码 | 含义 | 触发原因与修正动作 |
| --- | --- | --- |
| `E0200` | 重复定义 | 同包作用域内声明了重名符号 |
| `E0201` | 未定义标识符或类型 | 检查作用域、导入声明与拼写 |
| `E0202` | 泛型实参数量不匹配 | 核对目标类型或函数的 `[...]` 类型参数与常量泛型个数 |
| `E0203` | 非法可变写入 | 向不可变 `let` 绑定或只读字段赋值；补全 `mut` |
| `E0205` | 控制流缺少返回 / 路径不合法 | 函数非 `void` 返回路径遗漏 `return` 或分支类型不兼容 |
| `E0206` | 非法循环跳转 | 在循环外部使用 `break` 或 `continue` |
| `E0207` | 对非 `Result` 使用 `catch` | `catch` 左侧表达式必须为 `Result[T, E]` |
| `E0208` | 使用已移动（Moved-From）绑定 | 绑定所有权已被 `move` 转移，后续（含 `defer`）不可再读取 |
| `E0209` | 违反 `@pure` 契约 | `@pure` 函数或其调用链包含副作用/I/O；用 `--explain-trace=E0209` 定位 |
| `E0210` | 类型未实现所需 Trait | 为类型补充 `impl Trait for Type` |
| `E0211`–`E0212` | 访问私有成员 / 跨包构造含私有字段结构体 | 改用目标包导出的公开构造器（如 `.new()`）与方法 |
| `E0213` | 禁止模块级可变全局变量 | 移除模块级 `mut` 状态；改用显式参数或局部状态 |
| `E0219` | 违反 `@no_alloc` 契约 | `@no_alloc` 调用链触发堆分配；预留缓冲或移出热路径，用 `--explain-trace=E0219` 定位 |
| `E0220` | 违反 `@no_suspend` 契约 | `@no_suspend` 调用链触发可挂起操作；用 `--explain-trace=E0220` 定位 |
| `E0223`–`E0224` | 缺少 `unsafe` 块 | 调用 `extern "C"` 函数或 C 函数指针值未包裹在 `unsafe { ... }` 内 |
| `E0225`–`E0226` | 非 C 兼容 ABI 类型 | `@repr(.c)` 字段或 `extern "C"` 签名包含非 C ABI 类型 |
| `E0238` | 方法效应契约不满足 | Trait 实现或重写方法违背了接口声明的静态效应约束 |

---

## 3. 资源、所有权、Trait 与禁用语法错误（`E0700`–`E0733`）

| 代码 | 含义 | 触发原因与修正动作 |
| --- | --- | --- |
| `E0700` | 不支持的 `@value` 注解 | 直接删除 `@value`（结构体与枚举默认即为纯值） |
| `E0701` | 缺少返回类型箭头 `->` | 非 `void` 函数或需显式标注返回类型时补全 `-> RetType` |
| `E0702` | 不支持的 `@context_value` 注解 | 将能力句柄改为显式函数参数传递 |
| `E0703` | 不支持的全局 Arena 助手 | 改用 `std.mem.ArenaMgr` 与 `with (mem: arena)` |
| `E0705` | `new` 放置构造目标非法 | `new` 放置必须处于合法 `ArenaMgr` / `MemManager` 绑定上下文中 |
| `E0707` | 视图或 Arena 引用生命周期逃逸 | 投影视图或 Arena 引用不得逃逸出其来源作用域 |
| `E0709` | 不可自动丢弃资源或非法所有权消费 | 检查是否对需要显式处理的句柄遗漏消费（常规 `@unique` 类型由编译器在作用域退出时自动按 LIFO 调用 `drop`） |
| `E0710`–`E0711` | 未观测或非法复制 `Result` | `Result` 禁止隐式拷贝（`E0710`），且必须通过 `?`/`catch`/`match` 显式观测（`E0711`） |
| `E0712` | 枚举不可存放 `@view` | 移除枚举载荷中的视图类型 |
| `E0713` | 非自有位置移出 `@unique` | 只能从自有绑定或可变自有槽位 `move` 出 `@unique` 值 |
| `E0714` | `@unique` 禁止放入共享引用 | 不得将线性资源置入共享引用位置 |
| `E0715` | 类型不支持结构相等 | 检查字段或载荷是否支持 `Eq` |
| `E0720` | Trait 孤儿规则违规 | `impl Trait for Type` 要求 Trait 或 Type 至少一方在当前包定义 |
| `E0721` | 重叠 Trait 实现 | 存在冲突的重复/重叠 `impl` |
| `E0722` | 缺少关联类型定义 | 在 `impl` 中补全 Trait 声明的 `type Assoc = ...` |
| `E0723` | 缺少必需方法实现 | **Kova 永久禁止 Trait 默认方法体**，每个 `impl` 必须完整实现所有方法 |
| `E0724` | 未知关联类型 | 移除或修正 Trait 中不存在的关联类型名 |
| `E0725` | 不支持的 `@may_suspend` 注解 | 删除该注解；普通函数默认可挂起，反面使用 `@no_suspend` |
| `E0729` | C 回调禁止捕获闭包 | 传给 `extern "C" fn` 的闭包不得捕获任何外部环境绑定 |
| `E0730`–`E0733` | 上下文绑定违规与元数据陈旧 | `DomainScope` 绑定位置错（`E0730`）、重复上下文绑定（`E0732`）、重编旧元数据（`E0733`） |

---

## 4. 注解、`comptime`、模式、`select` 与泛型错误（`E0800`–`E0891`）

| 代码范围 | 类别 | 精确诊断码说明 |
| --- | --- | --- |
| `E0800`–`E0809` | 注解校验与策略规则 | `E0800` 未知或已暂停注解（`@unroll`/`@simd`/`@prefetch`/`@multiversion`）；<br/>`E0801` 注解目标不合法或误用 `@todo`；<br/>`E0802` 不可重复注解重复或互斥（如 `@pure` + `@io`）；<br/>`E0803` 参数非法（空 `todo:`、无效 `@cfg`、`@hot` 传参、非冒号命名参数、`@json` 非法选项）；<br/>`E0804` `@annotation` Schema 含 `@unique`/视图/`dyn`/闭包；<br/>`E0805` `@allow`/`@expect` 缺少非空 `reason:`；<br/>`E0806` 违反 `forbid` 或泄露 `@composition_root`；<br/>`E0807` 试图用 `@allow`/`@expect`/`@deny` 操作硬错误 `E0xxx`；<br/>`E0808` 未知 Lint 规则名；<br/>`E0809` `@deny` 将告警提升为错误，或未开启预览特性 |
| `E0810`–`E0814` | `comptime` 与测试转正 | `E0810` `comptime` 循环依赖，或带 `todo:` 的 `@test` 在运行期意外通过；<br/>`E0811` 在 `comptime` 中调用非 `comptime` 私有函数；<br/>`E0812` 在 `comptime` 中执行 `new` 分配；<br/>`E0814` `Option` 载荷类型非法 |
| `E0815`–`E0819` | 布局、对齐与导出 | `E0815` `@repr` 非法（`.transparent` 非单非零字段、枚举判别式超宽、对齐非 2 的幂）；<br/>`E0816` 对齐值超出 `1..4096` 范围；<br/>`E0817` `@export` 非 C ABI 类型、修饰 `main`/方法/泛型/含 `mut`/`move` 形参或非法 C 符号名；<br/>`E0818` 重复导出相同 C 符号名 |
| `E0825`–`E0828` | `@derive` 与线协议 | `E0825` 派生方法与手写方法重名；<br/>`E0826` 递归派生闭环；<br/>`E0827` 缺少对应前置 Trait；<br/>`E0828` JSON 线协议形状冲突 |
| `E0830`–`E0836` | 字符串模板与插值 | `E0830` 未闭合 `{...}` 插值；<br/>`E0831` 空插值 `{}`；<br/>`E0832` 无效格式说明符；<br/>`E0833` `{:?}` 要求类型实现 `Debug`（`debug_str`） |
| `E0840`–`E0847` | 模式匹配 | `E0841`–`E0843` rest/定宽模式非法；<br/>`E0844` 模式与被匹配类型不匹配；<br/>`E0845` **`match` 守卫禁止调用可挂起函数**；<br/>`E0846` 非穷尽 `comptime match`；<br/>`E0847` 不可反驳 `let` 后冗余 `else` |
| `E0850`–`E0854` | `select` 多路复用 | `E0850` 空 `select` 块；<br/>`E0851` `send`/`recv` 操作对象非 `Channel`；<br/>`E0852` 发送载荷类型不匹配；<br/>`E0853` 定时分支参数非整数；<br/>`E0854` 各分支产出结果类型不兼容 |
| `E0870`–`E0886` | 常量泛型与 `dyn` Trait | `E0870`–`E0875` 常量泛型类型错误或推导失败；<br/>`E0880`–`E0886` `dyn Trait` 强转失败、关联类型绑定缺失或可变性不满足 |
| `E0890`–`E0891` | `.bmeta` 二进制元数据 | 元数据版本不匹配或损坏；清理构建缓存重编即可恢复 |

---

## 5. 模态内存、跨挂起安全、包边界与治理错误（`E0901`–`E1906`、`E9901`）

| 代码 | 含义 | 触发原因与修正动作 |
| --- | --- | --- |
| `E0901` / `E0906` | 存储通用引用或裸切片 | 禁止在持久化结构体中存储无界引用或裸切片 |
| `E0902` | 引用能力不兼容 | 如可变借用与只读/冻结借用冲突 |
| `E0904` | 固定岛不可移动或销毁 | 解除固定状态后再行移动或释放 |
| `E0907` | `AnyError` 不可存入 Arena | 冷路径动态错误链不得分配在作用域 Arena 中 |
| `E0908` | 跨岛写入违例 | 隔离岛仅可由当前所有权任务写入 |
| `E0909` | 重叠 `mut self` 字段投影 | 避免同一路径产生重叠可变字段借用 |
| `E0912` | **跨挂起非法借用** | 借用切片/引用不得跨越可挂起调用存活；在挂起前结束借用或改用所有权传递（如 `read_append` / `write_buffer`） |
| `E0913` | 泛型参数未满足 Trait 约束 | 为实参类型实现对应 Trait |
| `E0915` | 反射调用缺少显式 `comptime` 实参 | 补全 `std.meta.fields(comptime MyStruct)` 中的 `comptime` |
| `E0920` | 注解仅限内部实现使用 | 应用代码不可使用 `@experimental` 等内部保留注解 |
| `E0922` / `E0928` | 仅限官方内部使用的低层注解 | 禁止应用代码使用 `@no_sanitize`（`E0922`）与 `@thread_local`（`E0928`） |
| `E0924` / `E0929` | 线程局部变量跨越挂起点 | 线程局部地址或其析构逻辑不得跨越可挂起调用 |
| `E0925` | **禁止导入内部包** | 应用源码禁止导入 `std.sys`、`std.contracts`、`std.internal`、`std.recipes` |
| `E0938` | 多线程 Wasm 原子特性要求 | 需开启 `+atomics` 与共享线性内存支持 |
| `E0943` | 作用域可变回调逃逸 | `fn(mut T) -> R` 回调仅可传入接收参数，不可持久化保存 |
| `E0946` | `AnyBitPattern` 缺少 `@repr(.c)` 或误用 `@any_bit_pattern` | 为类型添加 `@repr(.c)` 并改用 `@derive(BitwiseCopy, AnyBitPattern, NoPadding)` |
| `E0973` | 禁止有损/变号隐式 `as` 转换 | 显式使用 `builtin.to` / `builtin.try_to` / `builtin.lossy_to` / `builtin.truncate` / `builtin.bitcast` |
| `E0975` | **持锁区间禁止挂起** | 在 `@sync_lock_guard` 存活词法块内调用了可挂起函数；缩小锁词法块 `{ ... }` 或先解锁再挂起 |
| `E1901`–`E1905` | CI 治理棘轮失败 | `E1905` 拦截：删除/重命名测试、收窄 `@cfg`、绿灯测试改 `todo:`、弱化契约或净增逃生舱（`unsafe`/`@allow`）；需恢复或经人工评审 `// @governance-ack: ...` |
| `E1906` | 发布构建遗留 `std.todo` | `--release` 模式禁止保留任何 `std.todo(...)` 占位调用 |
| `E9901` | 编译器内部一致性错误（ICE） | KIR 未通过后端契约校验；请附最小复现提报编译器缺陷 |

---

## 6. Lint 告警码全表（`W01xx` / `W10xx` / `W11xx` / `W12xx` / `W_PERF_*`）

核对自 `compiler/lint/registry.kova`。「可自动修」对应 `kova lint --fix`；「Agent 阻断」指在 `--preset=agent` 下直接升为错误。

| 代码 | 规则名（slug） | 可自动修 | Agent 阻断 | 说明与修复建议 |
| --- | --- | :-: | :-: | --- |
| `W0101` | `unused_imports` | 是 | — | 未使用的导入项 |
| `W0102` | `unused_variables` | 是 | — | 未使用的局部变量（有意忽略改用 `_`） |
| `W0103` | `unused_mut` | 是 | — | 从未被修改的 `mut` 绑定 |
| `W0104` | `dead_code` | — | — | 从未被调用的私有函数或死代码 |
| `W0105` | `unreachable_code` | — | **是** | 永不可达的语句（如 `return` 之后） |
| `W0106` | `shadowed_binding` | — | — | 内层绑定遮蔽外层同名变量 |
| `W0107` | `redundant_concat` | — | — | 与空字符串的冗余拼接 |
| `W0108` | `unclosed_handle` | — | — | 原始非 `@unique` 资源句柄可能未关闭（补 `defer` 清理或改用带自动 `drop` 的 `@unique` 封装） |
| `W0109` | `must_use` | — | **是** | 忽略了标注 `@must_use` 的函数或类型返回值 |
| `W0110` | `deprecated` | — | — | 调用了 `@deprecated` 声明，按 `replace_with` 提示迁移 |
| `W0111` | `bare_anyerror_erasure` | — | — | 裸错误擦除；在 `?` 前补 `.context(...)` 或 `.with_field(...)` |
| `W0113` | `experimental` | — | — | 导入了 `@experimental` 标准库（在 `mod.kova` 列入 `allow_experimental` 或加 `@allow(experimental, reason: "...")`） |
| `W0114` | `prefix_try` | — | — | 前缀 `try` 语法不可用，请改用后缀 `?` |
| `W1001` | `silent_catch_swallow` | — | **是** | 空 `catch {}` 静默吞掉错误（仅纯清理调用允许） |
| `W1003` | `defer_after_fallible_step` | — | — | 获取资源后间隔可能失败的步骤才注册 `defer`，存在泄漏窗口 |
| `W1004` | `select_missing_cancel_or_busy_spin` | — | — | `select` 缺少 `canceled` 分支或存在忙等风险 |
| `W1006` | `identical_branches_or_self_assign` | — | — | `if`/`else` 分支完全相同或自我赋值 |
| `W1101` | `unnecessary_lossy_to` | 是 | — | 实际无损却使用了 `builtin.lossy_to`；改用 `builtin.to` |
| `W1102` | `sentinel_fallback_in_result_fn` | — | — | 返回 `Result` 的函数中改用 `-1`/空串等哨兵值掩盖错误 |
| `W1103` | `wildcard_masks_small_enum_or_error` | — | — | 通配符 `_` 遮蔽小枚举或错误变体，妨碍新增变体时的穷尽检查 |
| `W1104` | `eager_fallback_alloc_or_call` | 是 | — | 急切求值回退分支导致多余堆分配或函数调用 |
| `W1105` | `production_placeholder` | — | **是** | 生产代码出现无注释空 `if {}` 占位体 |
| `W1106` | `blocking_call_in_suspending_fn` | — | — | 可挂起函数中调用阻塞系统调用；改用协作原语或 `TaskMgr.offload_cpu` |
| `W1107` | `suspicious_float_bitcast_or_const_overflow` | — | — | 可疑的浮点位重解释或常量溢出 |
| `W1201` | `W_TAIL_ALLOC_IN_LOOP` | — | — | 循环内无托管堆分配损害尾延迟；外提缓冲或绑定 `with (mem: arena)` |
| `W1203` | `W_MISSING_PURE_CANDIDATE` | — | — | 叶子函数无副作用，建议加 `@pure` |
| `W1204` | `W_MISSING_NO_ALLOC_CANDIDATE` | — | — | 叶子函数无堆分配，建议加 `@no_alloc` |
| `W1205` | `W_ALLOW_MISSING_REASON` | — | — | `@allow(...)` 缺少必填 `reason:` |
| `W1206` | `W_STALE_BASELINE_ENTRY` | — | — | `kova.baseline.json` 含已修复的陈旧条目，运行 `--update-baseline` 清理 |
| `W1207` | `W_LARGE_VALUE_COPY` | — | — | 大结构体按值拷贝，建议改传 `ref` |
| `W1210` | `unbounded_arena_literal` | — | **是** | 向 `ArenaMgr` 传入 `i64.MAX` 导致无界预算；设置有限字节上限 |
| `W1211` | `loop_accumulated_arena` | — | **是** | 循环持续向外层 `with (mem: arena)` 分配累积；将 arena 下沉到单次迭代内 |
| `W1212` | `accidental_serial_suspend` | — | — | 相邻独立挂起调用被意外串行化；改用 `TaskScope` 并发扇出 |
| `W1213` | `quadratic_string_concat_in_loop` | — | — | 循环内二次方复杂度字符串拼接；改用 `Bytes` 或 `std.fmt.Buf` |
| `W_PERF_*` | `W_PERF_LARGE_PARAM` / `W_PERF_LARGE_RETURN` / `W_PERF_LARGE_PTR_COPY` | — | — | `--perf-hints` 报告的大值传参、大值返回或循环整结构体拷贝 |
