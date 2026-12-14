---
title: "高级主题：编写自定义编译期注解（以 @Route 为例）"
description: "端到端掌握 Kova 自定义编译期注解的设计与实战：类型化 @annotation Schema、comptime 静态校验、常见诊断码排查、静态高阶切面与所有权/效应守恒，以及 std.meta 元信息消费。"
sidebar:
  label: "编写自定义编译期注解"
  order: 5
---

在不少系统语言和框架里，自定义注解往往意味着编写黑盒过程宏（Proc-Macro）或操作 Token 流：不仅要额外维护一套宏展开工程，还会让函数真实签名、源码行号与报错位置变得扑朔迷离。Kova 选择了另一条更透明的路径：用 **类型化 `@annotation` Schema + `comptime` 纯函数 + 静态高阶切面** 替代黑盒宏展开。所有注解参数都在编译期完成强类型检查，不篡改 AST，也不改变原函数的公开签名与行号。

本指南以 Web 框架中常见的 `@Route` 为主线，带你走完从定义 Schema、拦截错误、叠加静态切面到消费元信息的完整流程。

---

## 第一步：定义 `@Route` 注解 Schema

在 Kova 中，自定义注解本质上是一个标注了 `@annotation(...)` 的 **纯值 `struct`**。下面我们在 `web.router` 包中声明 `@Route`：

```kova
package web.router

// 1. 声明类型化注解 Schema：仅限纯值 struct，不可标注 @unique
@annotation(targets: [.fn], repeatable: false)
pub struct Route {
    pub method: String,
    pub path: String,
    pub timeout_ms: i64 = 3000,
    pub auth: Option[String] = None,
}

// 2. 用普通 comptime 函数在编译期拼接并校验路由前缀
comptime fn api_v1(sub: String) -> String {
    return "/api/v1" + sub
}

pub struct OrderReq {
    pub sku: String,
    pub qty: i64,
}

pub struct OrderResp {
    pub order_id: i64,
}

pub enum ApiErr {
    InvalidQty,
}

// 3. 在处理函数上应用 @Route：所有参数在编译期求值与类型检查
@Route(method: "POST", path: api_v1("/orders"), auth: "bearer")
pub fn create_order(req: OrderReq) -> Result[OrderResp, ApiErr] {
    if req.qty <= 0 {
        return Err(ApiErr.InvalidQty)
    }
    return Ok(OrderResp { order_id: 1001 })
}
```

这里有四处值得留意的语言细节：

- **`targets` 精确限定附着目标**：`targets: [.fn]` 表示 `@Route` 只能写在函数声明上（其他常见目标还有 `.struct`、`.enum`、`.field`、`.variant`）。
- **默认值与命名参数**：`timeout_ms: i64 = 3000` 让调用方可以省略超时配置；传参统一使用冒号 `key: value`。
- **`Option[T]` 裸值语法糖**：`auth` 字段类型是 `Option[String]`，使用时可以直接写 `auth: "bearer"`，编译器会自动包装为 `Some("bearer")`，免去冗余的 `Some(...)`。
- **跨包可见性**：将 `Route` 声明为 `pub struct` 后，其他包既可以通过 `import web.router.{Route}` 直接写 `@Route(...)`，也可以用限定名 `@web.router.Route(...)`。

---

## 第二步：编译期校验与常见报错

Kova 在编译前端就会针对 `@annotation` 的定义与使用执行四项静态核验，任何不合法写法都会在运行前被精准拦截：

| 诊断码 | 触发场景 | 示例错误写法 | 修复方式 |
| --- | --- | --- | --- |
| **`E0804`** | Schema 不是纯值 `struct` | 在 `@annotation` 结构体上加 `@unique`，或字段含 `@unique` 资源、视图、`dyn Trait`、闭包 | 只使用标量、`String`、纯值 `struct`/`enum`、`Option[T]` 等编译期可求值类型 |
| **`E0801`** | 附着目标不合法 | 把声明为 `targets: [.fn]` 的 `@Route(...)` 标在了 `struct` 上 | 修正标注位置，或在 Schema 的 `targets` 列表中显式补充目标种类 |
| **`E0802`** | 违反不可重复约束 | 在同一个函数上写了两次 `@Route(...)`，而 Schema 为 `repeatable: false` | 删除重复标注，或对需要多次附着的注解（如 `@Column`）设置 `repeatable: true` |
| **`E0803`** | 参数不合法或缺失 | 漏传必填字段 `method:`、写错字段名、用 `=` 代替 `:`，或传入运行期变量 | 补全必填字段，使用 `key: value` 语法并保证实参为编译期常量表达式 |

下面演示 `E0804` 与 `E0801` 的典型触发与报错：

```kova
package web.router_errors

@unique
pub struct DbConn {
    pub fd: i64,
}

// 错误 E0804：@annotation 结构体字段不得包含 @unique 资源类型
@annotation(targets: [.fn])
pub struct BadRoute {
    pub conn: DbConn,
}
```

如果把 `targets: [.fn]` 的 `@Route` 错贴到结构体上：

```kova
@Route(method: "GET", path: "/health")
pub struct HealthPayload {
    pub ok: bool,
}
```

编译器直接定位到错贴位置：

```text
error[E0801]: annotation `@Route` cannot be applied to `struct`
 --> src/router.kova:12:1
  |
12| @Route(method: "GET", path: "/health")
  | ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ allowed targets for `@Route`: [.fn]
```

此外，你可以编写 `comptime fn` 对注解参数做前置静态计算，例如提前校验路径必须以 `"/"` 开头并产出编译期常量表：

```kova
comptime fn checked_route_path(prefix: String, sub: String) -> String {
    return prefix + sub
}

const ORDERS_ROUTE: String = checked_route_path("/api/v1", "/orders")
```

---

## 第三步：用静态高阶函数切面附加运行时行为

在很多框架里，注解不仅携带元信息，还常希望配套重试（`@Retry`）、追踪（`@Trace`）或鉴权（`@Route`）等横切行为。Kova **禁止注解在暗中篡改函数体或改变公开签名**，而是鼓励用 **静态高阶函数切面** 显式包装调用链——既保留原函数的清晰签名与源码行号，又让编译器静态守住两道底线：

### 1. 所有权守恒：禁止重复消费 `@unique` 参数

假设你想为带 `@Retry` 语义的请求执行重试切面。如果原函数消费了一个 `@unique` 线性资源（例如一次性请求令牌 `AuthLease`），那么在循环里多次把同一个 `move lease` 传给原函数会在编译期被直接拦截（`E0208` 使用已移动值）——因为第二次重试时所有权早已转移。

```kova
package web.aspect_safety

import std.fmt.{println}

@unique
pub struct AuthLease {
    pub token_id: i64,
}

pub fn consume_once(move lease: AuthLease) -> i64 {
    return lease.token_id
    // lease 在作用域退出时自动执行 drop
}

// 切面高阶函数：对于可重试逻辑，要求调用方传入按值或只读借用的纯查询，而非消费型 @unique
pub fn with_retry[R](attempts: i64, op: fn() -> Option[R]) -> Option[R] {
    let mut i: i64 = 0
    while i < attempts {
        if let Some(res) = op() {
            return Some(res)
        }
        i += 1
    }
    return None
}
```

如果业务确实需要“只执行一次并消费 `@unique` 句柄”，编译器会迫使你把切面收敛为单次执行的包裹器（如 `with_trace`），或者让重试逻辑只持有只读视图 `ref AuthLease`，从根源杜绝二次释放或悬空消费。

### 2. 效应守恒：绝不在暗中污染 `@no_alloc` / `@no_suspend` 路径

由于高阶切面就是普通 Kova 函数，效应约束会沿着调用链自动穿透校验。如果你为 `@no_alloc` 或 `@no_suspend` 的核心处理函数套了一个会打印日志（`@io`）或分配堆内存的 `with_trace` 切面，而外层调用方声明了 `@no_alloc` / `@no_suspend`，编译器立刻报出 `E0219` 或 `E0220`：

```kova
@annotation(targets: [.fn])
pub struct Trace {
    pub span_name: String,
}

@no_alloc
@no_suspend
fn fast_health_check() -> i64 {
    return 200
}

// 带 @io 日志的切面函数：只能在普通或 @io 外壳层调用，绝不会悄无声息渗入 @no_alloc 内核
@io
pub fn with_trace[R](span_name: String, op: fn() -> R) -> R {
    println(f"[trace:enter] {span_name}")
    let out = op()
    println(f"[trace:exit] {span_name}")
    return out
}

@Trace(span_name: "healthz")
pub fn handle_healthz() -> i64 {
    return fast_health_check()
}

fn main() {
    let code = with_trace("healthz", || -> i64 {
        return handle_healthz()
    })
    println(f"status={code}")
}
```

可以看到：`fast_health_check` 与 `handle_healthz` 的签名、行号和效应担保丝毫不受影响，而所有横切追踪逻辑都在 `with_trace` 调用处一目了然。

---

## 第四步：配合 `std.meta` 与工具链消费元信息

当框架或代码生成工具需要在编译期或 CI 阶段读取类型结构与契约形状时，可以结合实验性模块 `std.meta`（导入时需用 `@allow(experimental, reason: "...")` 确认）以及命令行内省工具完成静态审计，而不需要在运行期依赖反射字典：

```kova
@allow(experimental, reason: "使用 std.meta 在编译期检查接口请求结构与线协议契约")
package web.meta_audit

import std.meta
import std.meta.{WireShape}

@derive(Json)
pub struct CreateOrderDto {
    @json(rename: "sku_code")
    pub sku: String,
    pub qty: i64 = 1,
}

comptime fn verify_dto_shape() -> bool {
    let shape: WireShape = meta.deserialize_shape[CreateOrderDto]()
    if shape.member_count != 2 {
        return false
    }
    for member in shape {
        if member.name == "sku" && member.wire_name != "sku_code" {
            return false
        }
    }
    return true
}

const DTO_CONTRACT_OK: bool = verify_dto_shape()
```

结合 CLI 工具链，团队可以在本地和 CI 中零成本完成静态核验与线协议导出：

```sh
# 1. 静态检查全部 @annotation Schema、comptime 校验与效应边界
kova check src/ --format=agent

# 2. 导出 @derive(Json) 数据结构的完整 WireShape 契约供前后端/网关对齐
kova inspect wire-shape src/router.kova --json
```

---

## 实践建议

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **Schema 设计** | 保持 `@annotation` 结构体为小巧纯值，用 `Option[T]` 默认 `None` 减少调用噪音 | 试图把 `@unique` 资源、数据库连接或闭包塞进注解 Schema（`E0804`） |
| **目标与重复性** | 精确指定 `targets: [...]` 与 `repeatable`，让误用立即在编译期报错 | 全部开放为任意目标或无节制允许重复注解导致歧义 |
| **横切行为** | 用显式静态高阶函数（`with_trace` / `with_retry`）包裹调用，守住所有权与效应边界 | 期待注解在编译期偷偷重写原函数签名或吞掉 `@unique` 所有权 |
| **简单复用** | 只有一两处需要复用的普通逻辑，直接调用普通辅助函数即可 | 为简单的两行前缀检查强行堆砌自定义注解与元编程抽象 |
