---
title: "std.recipes 最佳实践与 x.* 扩展库全景"
description: "Kova v0.5.0 std.recipes 内部惯用法配方索引以及全部 13 个随仓离线分发 x.* 扩展包（x.archive、x.cache、x.config、x.csv、x.decimal、x.diag、x.dotenv、x.resilience、x.schema、x.semver、x.toml、x.validate、x.yaml）完整参考。"
sidebar:
  order: 37
---

在 Kova v0.5.0 的四层标准库架构中：
- **`std.recipes`** 收录了 15 份经过编译器与测试套件验证的惯用法配方（Recipe），作为 `kova query` 与开发者的规范范本；注意它是**内部隔离包**，应用代码中禁止直接 `import std.recipes`（会触发 `E0925`）。
- **`x.*` 扩展层**包含 **13 个随主仓离线分发的应用扩展包**，覆盖配置与格式解析（`x.config`、`x.toml`、`x.yaml`、`x.dotenv`、`x.csv`）、数据校验与诊断（`x.schema`、`x.validate`、`x.diag`）、数值与版本（`x.decimal`、`x.semver`）以及基础设施原语（`x.archive`、`x.cache`、`x.resilience`）。

> 使用 `kova query x.<mod> --json` 可随时检查任意扩展包的完整签名与文档。

---

## 一、`std.recipes` 核心惯用法配方速查

下表列出 v0.5.0 标准库自带的 15 个配方主题及其体现的核心语言契约：

| 配方模块 | 核心展示的 v0.5.0 惯用法 | 关键类型 / 方法 |
| --- | --- | --- |
| `bytes_try_with_capacity` | 可失败预分配与早期 OOM 防护 | `Bytes.try_with_capacity(cap)` + `let Ok(mut b) = ... else { ... }` |
| `collections_bounded_recover` | 有界容器拒绝插入时不丢失 `@unique` 载荷 | `Result[void, CapacityRejected[T]]` 归还原值 |
| `collections_ordered_dedup` | 保序去重与哈希键映射 | `IndexMap` / `HashSet` 与 `destroy(move self)` |
| `err_anyerror_context` | 错误链上下文附加与传播 | 后缀 `?` 与 `std.err.context` |
| `fs_write_atomic` | 原子临时文件落盘防半写损坏 | `ScopedTempFile.create(".")` + `defer file.close()` + `write_atomic` |
| `io_memory_writer` | 面向内存缓冲的 `Writer` 实现 | `MemoryWriter` / `flush()` / `Writer` Trait |
| `io_read_exact` / `io_write_all` | 完整循环读写避免短读/短写 | `read_exact` / `write_all` |
| `json_cursor_roundtrip` | `@no_suspend` 流式解析与 `JsonBuilder` | `JsonCursor.new` + `expect_eof()` + `JsonBuilder.new` |
| `std_bytes_bitpack` | 紧凑比特流打包与解包 | `std.bytes.bitpack.BitpackReader`（实验性子模块） |
| `sync_channel_select` / `sync_mutex_with_lock` | 通道多路选择与作用域互斥锁 | `Channel[T].new(n)`、`CoMutex.with_lock(...)` |
| `task_scope_timeout` | 结构化并发作用域与超时取消 | `TaskMgr.local(n)` + `Deadline.after(...)` + `scope[T](...)` |
| `x_config_toml` | TOML 分层配置加载与只读解析 | `ConfigLayers.from_toml` + `resolve(...)` |
| `x_resilience` | 有上限指数退避重试策略 | `RetryPolicy.create` + `retry_backoff_with_sleep` |

---

## 二、`x.*` 扩展库全景总览

| 扩展包 | 导入路径 | 核心定位 | 关键类型 / 入口 |
| --- | --- | --- | --- |
| `x.archive` | `x.archive.tar` | USTAR 与 PAX 扩展头 Tar 归档流式读写 | `TarReader`, `TarWriter`, `TarEntry`, `TarHeader`, `TarErr` |
| `x.cache` | `x.cache`, `x.cache.s3fifo` | 带 TTL 缓存与分片字节加权 S3-FIFO 并发缓存（带 singleflight） | `Cache`, `S3FifoCache[K, V]`, `CacheUsage`, `CacheLoadErr` |
| `x.config` | `x.config`, `x.config.layers` | 四层配置合并（Default → File → Env → CLI）、脱敏与类型绑定 | `ConfigLayer`, `Config`, `SecretString`, `LoadedConfig[T]`, `ConfigLayers`, `config_load_stack` |
| `x.csv` | `x.csv` | 零分配流式扫描、表结构解析、结构体编解码与防公式注入写出 | `CsvReader`, `CsvTable`, `CsvWriter`, `CsvReadOptions`, `CsvWriteOptions`, `csv_scan_fields` |
| `x.decimal` | `x.decimal` | 无堆分配高精度定点数（银行/财务四舍五入与 `HashKey`） | `Decimal`, `DecimalText`, `RoundingMode`, `DecimalErr` |
| `x.diag` | `x.diag` | 多文件源诊断渲染（Plain/ANSI/JSON）与无分配词法扫描器 | `SourceDiag`, `SourceFile`, `SourceSpan`, `Scanner`, `DisplayCluster` |
| `x.dotenv` | `x.dotenv` | 安全 `.env` 解析（禁命令替换、自动识别敏感键、转 `ConfigLayer`） | `Dotenv`, `DotenvDoc`, `DotenvOptions`, `DotenvError` |
| `x.resilience` | `x.resilience` | 令牌桶限流、熔断器（含故障因果追踪）与指数退避重试 | `TokenBucket`, `CircuitBreaker`, `RetryPolicy`, `retry_backoff_with_sleep`, `retry_with_budget` |
| `x.schema` | `x.schema.json2020` | JSON Schema 2020-12 注册表与带步数/引用深度预算的校验器 | `SchemaRegistry`, `ValidationReport`, `ValidationLimits`, `SchemaError`, `validate` |
| `x.semver` | `x.semver.kernel` | SemVer 2.0.0 版本解析、比较与区间集合运算（交/并/满足性） | `Version`, `Range`, `parse_version`, `parse_range`, `SemVerError`, `RangeError` |
| `x.toml` | `x.toml` | 完整 TOML 解析（含日期时间）、格式化、JSON 转换与配置层导出 | `Toml`, `TomlDoc`, `TomlValue`, `TomlDateTime`, `TomlLimits`, `toml_decode`, `toml_encode` |
| `x.validate` | `x.validate` | 流式多规则收集器（一次校验收集全部违规而非遇错即止） | `Validator`, `Violation` |
| `x.yaml` | `x.yaml` | 受锚点/别名展开预算保护的 YAML 解析、转 JSON/配置层与编解码 | `Yaml`, `YamlDoc`, `YamlValue`, `YamlParseOptions`, `YamlError` |

---

## 三、各扩展包核心 API 速查

### 1. 数据格式与配置族：`x.config`、`x.toml`、`x.yaml`、`x.dotenv`、`x.csv`

#### `x.config` 与 `x.config.layers`
- **四层优先级合并**：`resolve(defaults, file, env, cli) -> Config`，按 `Default < File < Env < Cli` 覆盖，并可追溯来源 `LoadedConfig[T].source(path) -> Option[ConfigSource]`。
- **敏感值脱敏**：`SecretString.create(val)` 通过 `display_redacted()` 掩码输出，仅显式调用 `expose()` 获取明文。
- **一键加载四层栈**：`config_load_stack[T](defaults, file_format, file_text, dotenv_text, cli) -> Result[LoadedConfig[T], LayerLoadError]` 在不修改进程全局环境变量的前提下完成加载。
- **格式适配器**：`ConfigLayers.from_dotenv` / `from_toml` / `from_yaml` / `from_format`。

#### `x.toml` 与 `x.yaml`
- **`x.toml`**：`Toml.parse(text)` / `Toml.parse_with_limits(text, TomlLimits)` 返回 `TomlDoc`；支持 `.get_path("server.port")`、`.to_json()`、`.to_config_layer()`、`.format()`，以及泛型编解码 `toml_decode[T]` / `toml_encode[T]`。时间值 `TomlDateTime` 可转为 `std.time` 的 `CivilDate`/`OffsetDateTime`。
- **`x.yaml`**：`Yaml.parse(text)` / `Yaml.parse_with_options(text, YamlParseOptions)` 返回 `YamlDoc`；通过 `YamlParseOptions` 限制 `max_depth`（默认 64）、`max_anchors`（默认 256）、`max_alias_expansions`（默认 1024）与 `max_expanded_bytes`（默认 1 MiB），并提供 `strict_no_aliases()` 彻底禁用别名以防 Billion Laughs 攻击。

#### `x.dotenv` 与 `x.csv`
- **`x.dotenv`**：`Dotenv.parse_with_options(text, opts)` 默认 `forbid_command_substitution: true` 禁止 `$(...)` 命令注入，且 `auto_secret_keys: true` 自动把含 `SECRET`/`TOKEN`/`PASSWORD` 等键标记为机密；支持 `.to_config_layer()` 与 `.to_env_snapshot()`。
- **`x.csv`**：提供三种层级接口：
  1. **零分配流式扫描**：`CsvReader.create(opts)` + `next_token(input, scratch)` 或 `csv_scan_fields`（均带 `@pure @no_alloc @no_suspend`）；
  2. **表格视图与结构体编解码**：`Csv.parse_table(text, opts)`、`csv_decode_rows[T]`、`csv_encode_rows[T]`；
  3. **安全写出**：`CsvWriter.create(CsvWriteOptions.safe_spreadsheet())` 自动转义 `=`/`+`/`-`/`@` 开头的公式触发字符，防止 CSV 电子表格公式注入。

---

### 2. 校验、精确数值、版本与诊断族：`x.schema`、`x.validate`、`x.decimal`、`x.semver`、`x.diag`

| 模块 | 核心签名与特性 |
| --- | --- |
| `x.schema.json2020` | `SchemaRegistry.create()` 添加多文档后调用 `validate(uri, instance, ValidationLimits.defaults()) -> Result[ValidationReport, SchemaError]`；单次校验可直接调用 `validate(schema_json, instance_json, limits)`；使用后须对 `SchemaRegistry` 与 `ValidationReport` 调用 `destroy(move self)`。 |
| `x.validate` | `Validator.create()` 链式调用 `check_range_i64`、`check_min_len`、`check_max_len`、`check_non_empty`、`check_invariant`，最后调用 `.finish() -> Result[void, String]` 汇总全部错误。 |
| `x.decimal` | 96 位尾数 + 标度纯值定点数（`@pure @no_alloc`），支持 `from_str`、`checked_add/sub/mul/div/rem`、`round_dp(scale, RoundingMode.HalfEven \| HalfUp \| ...)`、`to_str() -> DecimalText`，并已实现 `HashKey` 可直接作 `HashMap` 键。 |
| `x.semver.kernel` | `parse_version("1.2.3-rc.1")` 与 `parse_range("^1.2.0")`；`Range` 支持 `contains(ver)`、`intersection(other)`、`union(other)`、`is_satisfiable()` 与 `canonical()` 规范串输出。 |
| `x.diag` | `SourceDiag.new(code, Severity.Error, msg)` 配合 `LabeledSpan` 与 `SourceFile` 渲染为 `Plain` / `Ansi` / `Json` 编译器风格错误报告（`destroy(move self)` 释放）；内置零分配回溯词法器 `Scanner` 与等宽终端显示计算 `next_display_cluster`。 |

---

### 3. 基础设施族：`x.archive`、`x.cache`、`x.resilience`

| 模块 | 核心签名与释放契约 |
| --- | --- |
| `x.archive.tar` | `TarWriter.new()` + `add(entry)` + `finish()` 构建支持 PAX 长路径与高精度时间戳的 USTAR 归档（`destroy(move self)`）；`TarReader.new(archive_slice)` 按 `next()` 逐项解码（`TarReader` 与每个返回的 `TarEntry` 均须 `destroy(move self)`）。内置 `tar_path_safe` 与 `tar_link_target_safe` 检查。 |
| `x.cache` / `x.cache.s3fifo` | 基础 `Cache.create(cap)` 提供带纳秒 TTL 的键值缓存；并发核心 `S3FifoCache[K, V].new(max_bytes, max_entries, weigher)` 提供基于权重的 S3-FIFO 淘汰与同键并发合并加载 `get_or_try_init(key, loader)`（减少缓存击穿），结束时调用 `destroy(self)`。 |
| `x.resilience` | `TokenBucket.create(cap, refill_per_sec)` 实现令牌桶限流；`CircuitBreaker.create(failure_threshold, open_duration_ns)` 实现三态熔断器并记录 `FailureCause`（两者均须 `destroy(self)`）；`RetryPolicy.create(max_attempts, base_ms, max_ms)` 配合 `backoff_delay_ms`（已通过形式化 `@proves` 无溢出证明）、`retry_backoff_with_sleep` 或 `retry_with_budget` 执行有界重试。 |

---

## 四、实战代码范例

### 范例 1：四层配置栈加载（`x.config` + `x.config.layers` + `x.toml`）

```kova
import x.config.{ConfigLayer, ConfigValue, SecretString, resolve}
import x.config.layers.{ConfigLayers, LayerLoadError}

fn load_app_port(toml_text: String, dotenv_text: String) -> Result[i64, LayerLoadError] {
    let defaults = ConfigLayer.create()
        .set("port", ConfigValue.Int(8080))
        .set("api_key", ConfigValue.Secret(SecretString.create("dev-only")))

    let file_layer = ConfigLayers.from_toml(toml_text)?
    let env_layer = ConfigLayers.from_dotenv(dotenv_text)?
    let cli = ConfigLayer.create()

    let cfg = resolve(defaults, file_layer, env_layer, cli)
    match cfg.get("port") {
        Some(entry) => {
            match entry.value {
                ConfigValue.Int(p) => { return Ok(p) },
                _ => { return Ok(8080) },
            }
        },
        None => { return Ok(8080) },
    }
}
```

### 范例 2：高精度金融计算与有界退避重试（`x.decimal` + `x.resilience`）

```kova
import x.decimal.{Decimal, RoundingMode, DecimalErr}
import x.resilience.{RetryPolicy, retry_backoff_with_sleep}

fn compute_tax(amount_str: String, rate_str: String) -> Result[Decimal, DecimalErr] {
    let amount = Decimal.from_str(amount_str)?
    let rate = Decimal.from_str(rate_str)?
    let raw_tax = amount.checked_mul(rate)?
    return raw_tax.round_dp(2, RoundingMode.HalfEven)
}

fn fetch_with_retry() -> Result[String, String] {
    let policy = RetryPolicy.create(3, 10, 100)
    return retry_backoff_with_sleep[String, String](
        policy,
        |attempt| {
            if attempt < 1 {
                return Err("transient")
            }
            return Ok("ok")
        },
        |_delay_ms| {},
    )
}
```

---

## 工程注意事项与常见陷阱

1. **禁止应用代码导入 `std.recipes`（`E0925`）**：`std.recipes` 是随仓分发的内部惯用法参考包，只用于 `kova query` 检索或源码阅读；生产代码应直接导入对应的 `std.*` 或 `x.*` 包。
2. **解析外部 YAML 务必启用预算或禁止别名**：不可信 YAML 载荷若携带嵌套锚点引用可能触发指数级内存膨胀（Billion Laughs），请使用 `YamlParseOptions.strict_no_aliases()` 或收紧 `max_alias_expansions` / `max_expanded_bytes`。
3. **导出面向 Excel/表格软件的 CSV 时启用公式消毒**：若单元格内容来自用户输入，务必传入 `CsvWriteOptions.safe_spreadsheet()`，避免以 `=`、`+`、`-`、`@` 开头的值被客户端当成可执行公式。
4. **切勿忽略 `x.decimal` 的 `checked_*` 错误**：金额乘法或除法可能超过 96 位系数上限或除零，所有算术方法均返回 `Result[Decimal, DecimalErr]` 且 `@pure @no_alloc`，严禁直接假设不溢出。
5. **跨任务共享的 `Cache` / `TokenBucket` / `CircuitBreaker` 生命周期**：这些并发设施内部持有共享页存储句柄，必须在所有工作协程退出后再调用一次 `.destroy()`，避免悬垂访问。
