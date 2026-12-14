---
title: "高级主题：编写自定义编译期注解（以 @Route 为例）"
description: "端到端掌握 Kova 自定义编译期注解的设计与实战：定义 @Route Schema、方案 A（std.meta + comptime for 自动注册 HttpRouter）、方案 B（显式白名单 + @annotation(target: .fn_wrap) 静态切面）及所有权/效应守恒。"
sidebar:
  label: "编写自定义编译期注解"
  order: 5
---

很多开发者刚看到 Kova 的 `@annotation` 时，会顺着过程宏或 Spring 的直觉发问：如果只声明一个纯值结构体并贴在函数上，这些注解怎么真正驱动 Web 路由生效？

Kova 既不用修改 AST 的黑盒过程宏，也不在程序启动后靠运行期反射全量扫描包路径。相反，它把自定义注解拆成两步透明机制：先在编译期声明 **强类型 `@annotation` 元信息**，再通过 **显式消费** 将其落成普通代码——既可以用 **方案 A（`std.meta` + `comptime for` 编译期反射自动挂载）**，也可以用 **方案 B（显式白名单注册 + `@annotation(target: .fn_wrap)` 编译期静态切面）**。

下面用同一个 `@Route` → `std.http.HttpRouter` → `HttpTestClient` / `HttpServer` 的 Web 路由闭环，把两条路径完整跑通。

---

## 第一步：定义 `@Route` 注解 Schema 与编译期校验

在 Kova 中，元数据注解本质上是一个标注了 `@annotation(...)` 的纯值 `struct`。我们先在 `web.router` 包中声明 `@Route`：

```kova
package web.router

@annotation(targets: [.fn], repeatable: false)
pub struct Route {
    pub method: String,
    pub path: String,
    pub timeout_ms: i64 = 3000,
    pub auth: Option[String] = None,
}
```

这里的几条语法细节由编译器直接校验：

- **`targets: [.fn]`**：限定 `@Route` 只能写在函数声明上（跨包使用需声明为 `pub struct`）。
- **`timeout_ms: i64 = 3000`**：支持字段默认值，调用方使用冒号 `key: value` 命名传参。
- **`auth: Option[String] = None`**：`Option[T]` 字段支持直接传裸值（如 `auth: "bearer"`），编译器自动包装为 `Some("bearer")`。

一旦注解定义或使用违背 Schema 契约，编译器前端立即拦截并给出精确诊断码：

| 诊断码 | 触发场景 | 示例错误写法 |
| --- | --- | --- |
| **`E0804`** | Schema 不是纯值 `struct` | 给 `@annotation` 结构体加 `@unique`，或字段含 `@unique` 资源、视图、`dyn Trait`、闭包 |
| **`E0801`** | 附着目标不合法 | 把 `targets: [.fn]` 的 `@Route(...)` 错贴到 `struct` 上 |
| **`E0802`** | 违反不可重复约束 | 在 `repeatable: false` 时对同一函数贴两次 `@Route(...)` |
| **`E0803`** | 实参不合法或缺失 | 漏传必填 `method:`、写错字段名、用 `=` 代替 `:`，或传入运行期变量 |

例如，若误将 `@Route` 贴到结构体上：

```kova
@Route(method: "GET", path: "/health")
pub struct HealthPayload {
    pub ok: bool,
}
```

编译器在编译期立刻报错：

```text
error[E0801]: annotation `@Route` cannot be applied to `struct`
 --> src/router.kova:12:1
  |
12| @Route(method: "GET", path: "/health")
  | ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ allowed targets for `@Route`: [.fn]
```

---

## 第二步（方案 A）：用 `std.meta` + `comptime for` 自动注册进 `HttpRouter`

当你希望像控制器（Controller）那样，把一组带 `@Route` 的处理函数统一扫描挂载到 `std.http.HttpRouter` 时，可以使用 `std.meta` 在 **编译期** 展开全部注册代码——运行期零反射开销，且所有路径格式错误都在编译阶段直接拦截。

```kova
@allow(experimental, reason: "使用 std.meta 编译期反射与 std.http 路由器")
package app.auto_router

import std.fmt.{println}
import std.http.{
    HttpErr,
    HttpRequest,
    HttpResponse,
    HttpRouter,
    HttpServer,
    HttpTestClient,
    RouteParams,
}
import std.meta
import std.text.{starts_with}
import web.router.{Route}

pub struct OrderController {}

impl OrderController {
    @Route(method: "GET", path: "/api/v1/health")
    pub fn health(_req: HttpRequest, _params: RouteParams) -> Result[HttpResponse, HttpErr] {
        return Ok(HttpResponse.ok_json("{\"status\":\"ok\"}"))
    }

    @Route(method: "POST", path: "/api/v1/orders", auth: "bearer")
    pub fn create_order(req: HttpRequest, _params: RouteParams) -> Result[HttpResponse, HttpErr] {
        if req.body.len() == 0 {
            return Ok(HttpResponse.bad_request("empty body"))
        }
        return Ok(HttpResponse.created_json("{\"order_id\":1001}"))
    }
}

// 框架侧通用挂载器：在编译期遍历控制器方法并静态校验 @Route 参数
pub fn mount_controller[C](mut router: HttpRouter) -> void {
    comptime for func in std.meta.functions_of(comptime C) {
        comptime for ann in std.meta.annotations_of(func) {
            if ann is Route {
                let route: Route = ann
                comptime assert(starts_with(route.path, "/"), "route path must start with '/'")
                comptime assert(
                    route.method == "GET" || route.method == "POST",
                    "unsupported HTTP method in @Route",
                )

                if route.method == "GET" {
                    router.get(route.path, func)
                } else if route.method == "POST" {
                    router.post(route.path, func)
                }
            }
        }
    }
}

fn main() {
    let mut router = HttpRouter.new()
    defer router.destroy()

    // 编译期展开为 router.get("/api/v1/health", ...) 与 router.post("/api/v1/orders", ...)
    mount_controller[OrderController](mut router)

    // 1. 进程内无套接字端到端验证请求分发
    let client = HttpTestClient.simple(router)
    let health_resp = client.get("/api/v1/health") catch err {
        println(f"health check failed: {err:?}")
        return
    }
    let order_resp = client.post_json("/api/v1/orders", "{\"sku\":\"KOVA-1\"}") catch err {
        println(f"create order failed: {err:?}")
        return
    }
    println(f"health={health_resp.status} order={order_resp.status}")

    // 2. 真实网络服务只需绑定监听端口并按请求分发
    let mut srv = HttpServer.bind("127.0.0.1", 8080) catch err {
        println(f"bind skipped or failed: {err:?}")
        return
    }
    defer srv.close()
}
```

方案 A 的核心优势是 **零运行期扫描成本**：`comptime for` 在编译期间把 `OrderController` 的路由全部展开成直接的 `router.get(...)` 与 `router.post(...)` 调用。如果有人漏写了路径开头的 `"/"`（比如写了 `path: "orders"`），`comptime assert` 会直接在编译阶段阻断构建，根本等不到服务上线。

---

## 第三步（方案 B）：显式白名单注册 + `@annotation(target: .fn_wrap)` 编译期高阶切面

自动扫描控制器写起来很省事，但在大型核心服务里，团队往往希望 **显式列出对外暴露的每一条路由** （打开注册入口一眼就能看清全部暴露面，防止误把新加的内部方法顺带挂到公网上），同时又希望鉴权、追踪、重试等横切逻辑通过注解 **自动生效**，而不用在每个调用处手写包装函数。

这就是 `@annotation(target: .fn_wrap)` 的用武之地：它允许注解直接为目标函数提供一层 **编译期静态包装器 `wrap`**，在不篡改 AST、不改变函数公开签名、不打乱源码行号的前提下，自动织入前置与后置逻辑。

### 1. 定义 `@RequireAuth` 切面与显式挂载器

```kova
@allow(experimental, reason: "使用 std.meta 与 std.http")
package app.explicit_router

import std.fmt.{println}
import std.http.{
    HttpErr,
    HttpRequest,
    HttpResponse,
    HttpRouter,
    HttpTestClient,
    RouteParams,
}
import std.meta
import std.task.{Local}
import web.router.{Route}

// 1. 声明函数包装切面注解：target: .fn_wrap
@annotation(target: .fn_wrap)
pub struct RequireAuth {
    pub role: String,
}

// 2. 实现编译期静态 wrap 协议：零 AST 篡改、保留原函数签名与行号
impl RequireAuth {
    pub fn wrap[F, Args, R](
        comptime cfg: RequireAuth,
        comptime meta: std.meta.FnMeta,
        inner: F,
        args: Args,
    ) -> R {
        let current_role = Local[String].new("auth_role").get_or("guest")
        println(f"[auth] handler={meta.name} required={cfg.role} actual={current_role}")
        return inner(args)
    }
}

// 3. 在处理函数上同时叠加 @Route（元信息）与 @RequireAuth（编译期切面）
@Route(method: "POST", path: "/api/v1/admin/refund")
@RequireAuth(role: "admin")
pub fn refund_order(req: HttpRequest, _params: RouteParams) -> Result[HttpResponse, HttpErr] {
    if req.body.len() == 0 {
        return Ok(HttpResponse.bad_request("missing refund payload"))
    }
    return Ok(HttpResponse.ok_json("{\"refunded\":true}"))
}

// 4. 显式白名单挂载：只读取 @Route 元信息注册；@RequireAuth 已在调用边界自动织入
pub fn mount_handler(mut router: HttpRouter, comptime handler: fn(HttpRequest, RouteParams) -> Result[HttpResponse, HttpErr]) -> void {
    let route: Route = std.meta.annotation_of[Route](comptime handler)
    if route.method == "GET" {
        router.get(route.path, handler)
    } else if route.method == "POST" {
        router.post(route.path, handler)
    }
}

fn main() {
    let mut router = HttpRouter.new()
    defer router.destroy()

    // 显式列出暴露接口，代码审查一眼即可看清全部公网路由
    mount_handler(mut router, comptime refund_order)

    let client = HttpTestClient.simple(router)
    let resp = Local[String].new("auth_role").with("admin", || -> Result[HttpResponse, HttpErr] {
        return client.post_json("/api/v1/admin/refund", "{\"order_id\":1001}")
    }) catch err {
        println(f"refund call failed: {err:?}")
        return
    }
    println(f"refund status={resp.status}")
}
```

可以看到，调用方和 `mount_handler` 既不需要手写 `with_auth(...)` 样板，也不会丢掉 `refund_order` 原本的函数类型与调试行号；而当业务需要针对 `HttpHandler` 在鉴权失败时直接短路返回 HTTP 403 响应时，只需将 `wrap` 的返回与参数收敛为 `Result[HttpResponse, HttpErr]` 与 `(HttpRequest, RouteParams)` 即可安全构造 `HttpResponse`。

### 2. 切面的两道编译期安全守卫

正因为 `@annotation(target: .fn_wrap)` 生成的是普通强类型 Kova 调用，编译器会像普通函数一样守住所有权与静态效应底线，绝不允许切面暗中破坏原函数的安全契约：

#### 所有权守恒：禁止重复消费 `@unique` 参数

假设你编写了一个 `@Retry(attempts: 3)` 切面，在 `wrap` 内部循环调用 `inner(args)`。如果被标注的原函数接收了一个 `@unique` 线性资源（例如 `move ticket: SessionTicket`），那么在循环里第二次调用 `inner(args)` 会直接触发 **`E0208`（使用已移动绑定）**——编译器拒绝在可能多次重试的切面中重复移动所有权。只有纯值或只读借用（`ref`）参数的函数才能安全叠加 `@Retry`，`@unique` 资源则由编译器强制要求“至多消费一次”，未移交时在作用域退出自动执行 `drop`。

#### 效应守恒：禁止向 `@no_alloc` / `@no_suspend` 路径注入副作用

如果一个健康检查或锁内处理函数标有 `@no_alloc` 或 `@no_suspend`，而你给它贴了一个内部会打印日志（`@io`）或使用动态 `Vec` 缓冲（堆分配）的 `@Trace` / `@RequireAuth` 切面，编译器在静态效应传播阶段会立刻以 **`E0219`**（违反 `@no_alloc`）或 **`E0220`**（违反 `@no_suspend`）阻断编译。切面永远无法悄无声息地把堆分配或挂起操作渗入核心热路径。

---

## 第四步：方案 A vs 方案 B 选型对比与实践建议

| 对比维度 | 方案 A：`std.meta` + `comptime for` 自动挂载 | 方案 B：显式白名单 + `.fn_wrap` 切面 |
| --- | --- | --- |
| **路由暴露透明度** | 控制器内带 `@Route` 的函数自动挂载，新增接口零样板 | 必须显式写入白名单挂载列表，适合强审计核心服务 |
| **切面织入方式** | 元数据驱动配置（如按 `route.auth` 分发） | 声明式 `@RequireAuth` / `@Trace` 自动在函数外层织入 |
| **运行期开销** | 零运行期反射扫描，编译期展开为直调注册 | 零 AST 篡改，编译期静态单态化内联包装 |
| **适用场景** | CRUD 控制器较多、路由规律统一的业务服务 | 高安全网关、需严格审计暴露面与横切策略的核心模块 |

### 实践建议

| 维度 | Do（推荐做法） | Avoid（反模式） |
| --- | --- | --- |
| **Schema 设计** | 保持 `@annotation` 结构体为小巧纯值，用 `Option[T]` 默认 `None` 减少调用噪音 | 试图把 `@unique` 资源、数据库连接或闭包塞进注解 Schema（`E0804`） |
| **路由校验** | 在 `mount_controller` / `mount_handler` 里用 `comptime assert` 提前拦截非法路径与方法 | 等到进程启动甚至收到线上请求后才发现路由配置写错 |
| **切面与所有权** | 对会多次调用 `inner` 的切面只接收纯值或 `ref` 参数；`@unique` 资源保持单次消费 | 试图在 `@Retry` 切面循环里重复传递 `move` 所有权（`E0208`） |
| **切面与效应** | 把含 `@io` 日志或堆分配的切面留给外层服务边界，守住内核 `@no_alloc` 边界 | 期望切面绕过 `@no_alloc` / `@no_suspend` 静态效应检查 |
