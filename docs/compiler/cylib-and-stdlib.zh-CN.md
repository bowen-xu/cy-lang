> **语言 / Language**: [English](cylib-and-stdlib.md) · **简体中文**

# 统一库产物（`.cylib`）、增量动态缓存（`.cyd`）与标准库解耦架构

本文介绍 Cy 的统一库产物体系（`.cylib`、`.cyi`、`.cyd`）、支撑它的容器无关编译器原语与泛型类协议，以及标准库（`slice`、`str`、`list[T]`、`dict[K, V]`、`set[T]`、字典视图与迭代器）如何彻底解耦并迁入 `stdlib/std.cylib`。

编译器整体背景请配合阅读 [`architecture.zh-CN.md`](architecture.zh-CN.md)、[`pipeline.zh-CN.md`](pipeline.zh-CN.md) 与 [`interface-abi.zh-CN.md`](interface-abi.zh-CN.md)。

---

## 1. 总览与设计目标

Cy 使用一套对**官方标准库**和**用户自定义库**完全通用的机制，将高层标准类型从编译器硬编码中彻底剥离：

- **留在编译器核心**：机器标量（`int8`..`int64`、`uint8`..`uint64`、`float32`、`float64`、`bool`、`NoneType`）、引用与指针原语（`ref[T]`、`cref[T]`、`uref`、`vref[T]`、`ptr[T]`）、语言级结构化聚合（`tuple[...]`、`variant[...]` / `A | B`、编译期定长 `array[T, N]`），以及定长数组与元组的一等内建迭代器（`HirArrayIteratorType`、`HirTupleIteratorType`）。
- **迁入 `stdlib/std.cylib` 的普通 Cy 类**：`slice`、`str`、`list[T]`、`dict[K, V]`、`set[T]`、`dict_values[K, V]`、`dict_items[K, V]`，以及它们的迭代器（`list_iterator[T]`、`dict_key_iterator[K, V]`、`dict_value_iterator[K, V]`、`dict_item_iterator[K, V]`、`set_iterator[T]`），编译器核心与支持运行时不再保留任何历史容器/字符串兼容类型节点或 C++ 容器运行时。

无论是 `std` 还是用户库，产物职责都清晰划分为三类，而**对外正式分发永远只需要 `.cylib` + `.cyi`**：

```text
源码模块 (foo.cy / stdlib/*.cy)
   │
   │  cy build --emit cylib [--cylib-linkage static|dynamic]
   ▼
┌──────────────────────────────────────────────────────────────────────┐
│  foo.cylib  （编译检查与链接的唯一权威基准库）                         │
│  ├── manifest:    类布局、签名、异常效应、interface ABI、.cyi 行映射   │
│  ├── template:    已封口的 Cy 源码模板，用于导入时重建 HIR             │
│  ├── provider_ir: 预处理的 provider LLVM IR 与 interface ABI 元数据    │
│  ├── object:      预编译原生目标文件（static 链接模式）                │
│  └── solidified/*: 外层打包时从 .cyd 收敛固化的目标文件与 IR           │
└──────────────┬───────────────────────────────────────┬───────────────┘
               │ 构建时自动单向渲染                     │ 调用方显式传入
               │ （强绑定 .cylib SHA-256 指纹）         │ --cylib-dynamic <MODULE> 时按需派生
               ▼                                       ▼
     foo.cyi （只读文本存根）                 foo.cyd （本地增量动态缓存）
  - 供开发者阅读与 LSP 跳转定义              - 锚定基准 .cylib 指纹与 ABI 版本的
  - 编译器绝不读取 .cyi                       原生共享库
  - 用 cy inspect 校验或一键恢复             - 多调用方复用；外层 build / .cylib
                                              打包时自动收敛，不作为外部依赖
```

---

## 2. 统一 `.cylib` 二进制库产物

核心实现：`cyc/cylib/container.py`、`cyc/cylib/archive.py`、`cyc/cylib/native_image.py`、`cyc/cylib/manifest.py`、`cyc/cylib/builder.py`、`cyc/cylib/source_template.py`。

### 2.1 `cymeta` 分段容器

`.cylib` 元数据与 `.cyd` 缓存索引共用同一套二进制分段容器 `SectionContainer`（`cyc/cylib/container.py`）：

- **头部布局**（小端序）：8 字节魔数 `b"\x89CYMETA\n"`、`format_version`（`u16`，`CYLIB_FORMAT_VERSION = 1`）、`kind`（`u16`，`ContainerKind.CYLIB = 1` 或 `ContainerKind.CYD = 2`）、`abi_version`（`u32`，`CYLIB_ABI_VERSION = 1`）、`section_count`（`u32`）以及 32 字节 SHA-256 `fingerprint`。
- **分段表**：按段名字典序排列的 `section_count` 条记录，每条记录包含 `{u16 name_len, utf8 name, u64 size, 32-byte SHA-256 digest, payload}`。
- **内容指纹**：`SectionContainer.fingerprint()` 对 `"cymeta-fingerprint\0"`、版本/种类/ABI 头字段及排序后的所有段名与段摘要做 SHA-256，与外层原生镜像封装无关；解码时逐段与整包校验，不匹配即抛出 `CylibIntegrityError`。

### 2.2 归档分段清单

`CylibArchive`（`cyc/cylib/archive.py`）在 `.cylib` 内组织如下分段：

| 分段名 | 是否必需 | 内容说明 |
| --- | --- | --- |
| `manifest` | 是 | `CylibManifest` 的规范化 JSON：记录 `module_name`、`linkage`、`source_digest`、`target_triple`、`opt_level`、`classes`（`FieldLayout`、泛型参数、方法）、`functions`（`FunctionSignature`，含 `ilist[T]` 参数的 `literal_list_only`、`ExceptionEffect`、`is_interface`、`is_template`、原生符号）、`globals`、`interface_abi`、`dynamic_interfaces`、`cyi_lines` 与 `cyi_spans`。 |
| `template` | 是 | 供导入方重建 HIR 的已封口 Cy 源码模板。`@interface` 方法体（以及外层收敛打包时已编译的非模板函数体）由 `seal_function_bodies()` 封口。 |
| `provider_ir` | 是 | 携带 `@interface` ABI 元数据的预处理 LLVM IR；对静态 `.cylib`，在 `cy run` 期间链接进 LLJIT。 |
| `object` | 静态模式必需 | 预编译原生目标文件，在 `cy build` 期间参与静态链接。 |
| `solidified/<name>` 与 `solidified_ir/<name>` | 可选 | 外层 `.cylib` 打包时从 `.cyd` 缓存收敛固化的目标文件及配对 LLVM IR。 |

### 2.3 单一扩展名统一静态与动态链接

`cy build --emit cylib` 支持 `--cylib-linkage static`（默认）和 `--cylib-linkage dynamic`，对外产物扩展名统一为 `.cylib`：

- **静态 `.cylib`**：文件本身就是一个裸 `cymeta` 容器。
  - `cy run` 时，`CylibLinkPlan.jit_dependency_irs()` 将 `provider_ir`（及已固化的 `solidified_irs`）链接进 LLJIT 模块，并由 `CylibLinkPlan.bind_jit_lifecycle()` 包装 `@main` 以执行静态 provider 的 `@llvm.global_ctors` / `@llvm.global_dtors`，与原生可执行文件行为一致。
  - `cy build` 时，`CylibLinkPlan.build_link_inputs()` 将 `object`（及 `solidified_objects`）按内容寻址提取为目标文件并静态链接。
- **动态 `.cylib`**：文件本身就是标准的 Mach-O 64 位或 ELF64 原生共享库（系统加载器 `dyld` / `ld.so` / `dlopen` 识别的是文件头魔数而非后缀名）。`cymeta` 容器通过 `cymeta_section_ir()`（`cyc/cylib/native_image.py`）写入只读数据段：
  - Mach-O：`__CY` 段、`__cymeta` 节（`__CY,__cymeta`）
  - ELF：`.cymeta` 节
  - 携带该节的目标文件还定义了一个只有一条指令的私有函数（`__cymeta_code_anchor`）。Mach-O 链接器会在每个目标文件 `__text` 的起点记录一条 unwind 表项；不含代码的目标文件 `__text` 为空，这条表项会落到 Cy 支持运行时的第一个函数上，穿过该函数抛出的异常就可能无法展开。
  - `CylibArchive.from_bytes()` 透明识别裸容器与 Mach-O/ELF 镜像，并校验 `manifest.linkage` 与物理形态一致。
  - `cy run` 时，`CylibLinkPlan.load_dynamic_images()` 以 `ctypes.CDLL(..., mode=ctypes.RTLD_GLOBAL)` 动态加载；`cy build` 时直接作为动态库输入传递给链接器。

### 2.4 提供方 `@interface` 编译截断

库作者可在封闭 ABI 的函数或方法上标注 `@interface` 来设定提供方截断线：

- `CylibBuilder` 将 `@interface` 符号预编译进 `.cylib` 二进制载荷，同时把函数体从 `template` 分段中剥离封口。
- 导入方加载 `.cylib` 时，`remap_hir_provenance_to_cyi()` 直接依据校验过的 `manifest` 写入 `provider_sealed_interface = True`、`provider_exception_may_unwind` 以及 `symbol_identity.abi_name_override`。
- 调用方编译到该边界即截断，直接生成对预编译符号的外部调用，避免在每个调用方重复编译大块实现（例如 `stdlib/std.cylib` 中的 `str.grapheme_len` 和所有 `std_raw_*` 容器内核）。

---

## 3. 只读 `.cyi` 存根、零信任安全边界与 IDE 导航

核心实现：`cyc/cylib/cyi_exporter.py`、`cyc/cylib/loader.py`、`cyc/cylib/cli.py`。

### 3.1 确定性自动导出与双摘要头

构建 `.cylib` 时，构建器通过 `render_cyi()` 仅凭 `CylibManifest` 自动输出同目录只读（`0o444`）`.cyi` 存根。存根固定带有 7 行头部（`CYI_HEADER_LINE_COUNT = 7`），因此可以在计算 `.cylib` 最终指纹之前就确定每个声明的行号与列范围：

```cy
# cy-interface-stub v1
# module: std
# cylib-fingerprint: sha256:<64-hex-chars>
# body-digest: sha256:<64-hex-chars>
# AUTO-GENERATED from std.cylib; the compiler never reads this file.
# Regenerate with: cy inspect --emit-cyi std.cylib
```

存根以确定性顺序输出公开类、字段、方法（包含双下划线协议方法，隐藏单下划线内部辅助函数）、顶层函数（依据 `literal_list_only=True` 还原打印 `ilist[T]` 参数）、全局变量、文档字符串与接口修饰符（`@interface`、`@staticmethod`、`@const`、`@overload`），函数体统一渲染为 `...`。

### 3.2 编译期零信任 `.cyi`

编译器**绝不读取或解析磁盘上的 `.cyi` 文件**：

- `cyc/hir/modules.py` 的 `find_module()` 在每个搜索目录中优先匹配 `.cy` 源码，其次匹配 `.cylib`。
- 命中 `.cylib` 时，`materialize_cylib_import()`（`cyc/cylib/loader.py`）先打开并做完整性校验，再将 `template` 分段提取到内容寻址目录 `<CY_CACHE_DIR>/cylib-templates/<fingerprint>/<module>.cy`（附 `.cylib-origin` 溯源记录）。
- 每次导入都会逐字节比对缓存模板与归档载荷，一旦发现篡改立即原子覆写，保证手改 `.cyi` 或缓存文件永远不会破坏内存布局、调用 ABI 或异常信息。

### 3.3 存根校验与一键恢复

`verify_cyi()` 将磁盘 `.cyi` 与从 `.cylib` 重新渲染的结果逐字节比对，给出四种 `CyiStatus` 状态：`current`（一致）、`stale`（属于另一版本 `.cylib` 构建）、`tampered`（指纹头相同但正文被手工改动）或 `malformed`（缺少合法头部）。

```bash
# 查看 .cylib 清单摘要（或完整 JSON）
./cy inspect stdlib/std.cylib
./cy inspect stdlib/std.cylib --json

# 校验 .cyi 是否与 .cylib 一致（退出码 0 表示 current，3 表示过期/篡改/畸形）
./cy inspect --check-cyi stdlib/std.cyi stdlib/std.cylib

# 从 .cylib 重新生成干净的只读 .cyi（-o - 输出到标准输出）
./cy inspect --emit-cyi stdlib/std.cylib
./cy inspect --emit-cyi stdlib/std.cylib -o /tmp/std.cyi
```

### 3.4 LSP `SourceSpan` 重映射

`CylibManifest.cyi_spans` 精确保存了每个声明在 `.cyi` 中的 1-based 行列范围（`CyiSpan`，包含重载索引键如 `Class.method#0`、`Class.method#1`）。加载模块后，`remap_hir_provenance_to_cyi()` 仅凭 `.cylib` 清单就把 `HirClass`、`HirFunction`、`HirVarDecl` 的 `provenance.origin_source_path`、`origin_source_digest`、`span` 与 `name_span` 重映射指向同级 `.cyi`。LSP 的跳转定义、悬停提示、签名帮助与代码补全无需任何容器或标准库特判即可直接跳进 `.cyi` 对应位置。

---

## 4. 调用方强制动态截断与 `.cyd` 增量动态缓存

核心实现：`cyc/cylib/forced_truncation.py`、`cyc/cylib/cyd_cache.py`、`cyc/cylib/cyd_shims.py`、`cyc/cylib/cyd_witness.py`、`cyc/cylib/link_plan.py`。

### 4.1 静态默认轨与调用方强制动态轨

导入静态 `.cylib` 时，默认走**静态轨**：调用方在本地展开泛型模板以获得热路径内联，仅在提供方 `@interface` 边界处截断。

当调用方希望抑制泛型单态膨胀、加速增量编译或在多处共享同一份动态实例时，可在 `cy run`、`cy ir` 或 `cy build` 中传入 `--cylib-dynamic <MODULE>`（可重复指定）：

- `discover_cylib_link_plan()` 将 `<MODULE>` 标记为 `forced_dynamic=True`。
- `CylibLinkPlan.truncation_session()` 激活 `forced_dynamic_session()`，MIR lowering 对源自 `<MODULE>` 且类型实参对提供方可见的泛型特化不再生成本地函数体，而是将其外部化并记录为结构化的 `ForcedSpecialization` 请求。

### 4.2 `.cyd` 缓存结构与锚定约束

`.cyd`（Compiler Dynamic Cache）是从静态基准 `.cylib` 派生的原生 Mach-O/ELF 共享库，默认存放在：

```text
<CY_CACHE_DIR>/cyd/<module>-<fingerprint[:16]>/<module>.cyd
```

其 `cymeta` 节保存一个 `ContainerKind.CYD` 容器，包含 `cyd_index`（记录 `base_module`、`base_fingerprint`、`abi_version`、`entries`、`chunks`、`entry_chunks`）、增量编译的目标块 `chunk/<name>` 及配对 LLVM IR `chunk_ir/<name>`。

`CydCache`（`cyc/cylib/cyd_cache.py`）强制执行以下规则：

1. **强锚定基准 `.cylib`**：`read_cyd_index()` 与 `open_cyd_for_cylib()` 每次使用前都核验基准 `.cylib` 仍在磁盘上、SHA-256 指纹与 `base_fingerprint` 一致且 `abi_version == CYLIB_ABI_VERSION`；脱离 `.cylib` 或基准变更后的旧 `.cyd` 一律拒用并重建。
2. **多调用方复用与增量追加**：
   - 请求全部命中缓存时直接返回（`compiled_chunks=()`、`relinked=False`），不同调用方共享同一份动态镜像，零重复编译。
   - 出现新入口时仅增量编译一个新的 chunk，并将原有 chunk 目标文件逐字节重新链接到新镜像。
3. **三类动态入口（`DynamicInterfaceKind`）**：
   - `DIRECT`：基准 `.cylib` 已导出的非泛型函数/方法。
   - `SPECIALIZED`（`spec-NNNN` 块）：由 `render_specialization_shim()` 基于提供方模板按需编译的具体特化。
   - `WITNESS_GENERIC`（`vw-NNNN` 块）：由 `render_witness_generic_shim()`（`cyc/cylib/cyd_witness.py`）为符合条件的泛型函数编译**唯一一份**类型擦除动态入口。调用方传入 5 字段 `RuntimeTypeDescriptor`（`{ i64 size, i64 align, ptr copy_fn, ptr drop_fn, ptr proto_vtable }`），并由配套运行时 IR（`_cyd_vw_rt`）维护单次调用的 witness frame，在正常返回和零成本异常展开路径上按 `drop_fn` 正确析构包装值。

### 4.3 外层打包时的自动收敛

`.cyd` 只是本地编译/运行缓存，绝不会泄漏为外部发布依赖：

- **`cy run --cylib-dynamic M`**：`CylibLinkPlan.load_dynamic_images()` 确保 `.cyd` 存在并以 `RTLD_GLOBAL` 动态加载（同时跳过将 `M` 的静态 `provider_ir` 静态链入 LLJIT）。
- **`cy build --cylib-dynamic M`**（可执行文件或共享库）：`CylibLinkPlan.build_link_inputs()` 调用 `CydCache.solidify(requests)`，只提取基准对象与调用方实际用到的 chunk 对象，将其收敛链接进最终原生二进制。
- **`cy build --emit cylib --cylib-dynamic M`**：`CylibBuilder` 通过 `plan.solidify_forced()` 把收敛后的目标文件与 LLVM IR 嵌入外层 `.cylib` 的 `solidified/` 与 `solidified_ir/` 分段，封口已编译的非模板函数体，并由 `prune_unused_converged_imports()` 裁剪仅内部使用的已收敛依赖导入。对外产出的外层 `.cylib` + `.cyi` 完全自包含，运行期不再依赖 `.cyd`。

---

## 5. 容器无关编译器原语与泛型类协议

为让 `list`、`dict`、`set`、`str`、`slice` 与任意用户自定义容器享有同等能力，编译器只提供类型无关的底层原语与通用类协议。

### 5.1 布局、类型化裸指针与槽位生命周期原语

核心实现：`cyc/hir/semantic_analysis/ptr_generic_intrinsics.py`、`cyc/hir/semantic_analysis/ptr_intrinsic_calls.py`、`cyc/mir/ptr_primitives.py`、`cyc/codegen/ptr_primitives_codegen.py`。

| 原语 | 签名 / 形式 | 作用 |
| --- | --- | --- |
| `sizeof[T]()` / `alignof[T]()` | `() -> int64` | 获取类型 `T` 在目标 ABI 下的编译期存储大小与对齐字节数。 |
| `ptr[T]` 类型与构造 | `ptr[T]()`、`ptr[T].null()`、`ptr[T].from_uref(raw)`、`ptr[T].from_cref(c)`、`ptr[T].alloc(n)` | 类型化裸指针，支持指针偏移（`p + i`）、下标读写（`p[i]`）、解引用（`p()`）及方法 `.is_null()`、`.as_uref()`、`.as_ref()`、`.as_cref()`、`.realloc(n)`。 |
| 堆内存分配 | `alloc[T](n) -> ptr[T]`、`alloc(bytes) -> uref`、`realloc[T](p, n) -> ptr[T]`、`dealloc(p)` | 类型化与字节级堆内存分配、扩容与释放，底层落到原生 `cy_alloc` / `cy_dealloc`。 |
| `ptr_init[T](dst, val)` | `(ptr[T], T) -> None` | 向未初始化 `ptr[T]` 槽位构造写入 `val`（按需解析类的 `__assign__` 或 `variant` 装箱）。 |
| `ptr_destroy[T](dst)` | `(ptr[T]) -> None` | 销毁 `dst` 槽位中已初始化的 `T`（平凡标量自动优化为空操作，类与聚合按析构链递归清理）。 |
| `type_desc[T]()` | `() -> uref` | 返回指向模块内唯一常量 48 字节 `StdTypeDesc` 运行时类型描述符的指针。 |
| 描述符与内存辅助原语 | `type_desc_copy_init`、`type_desc_drop`、`type_desc_hash`、`type_desc_eq`、`ptr_memcpy`、`ptr_memmove`、`ptr_trap`、`eh_is_active_unwind`、`eh_terminate` | 供预编译类型擦除内核完成元素拷贝、析构、哈希、判等、块搬移、显式 trap 与展开状态查询。 |

### 5.2 运行时类型描述符（`type_desc[T]()`）

核心实现：`cyc/codegen/type_descriptor_codegen.py`。

对每种具体类型 `T`，`emit_type_descriptor_pointer()` 在模块内最多生成一份去重后的内部常量全局对象 `__std_typedesc_<key>`，其 48 字节 LLVM 布局固定为：

```llvm
{ i64 size, i64 align, ptr copy_init_fn, ptr drop_fn, ptr hash_fn, ptr eq_fn }
```

- 平凡可拷贝或平凡可析构类型的 `copy_init_fn` / `drop_fn` 槽位填 `null`，使预编译内核直接走 `memcpy` 或空操作快路径。
- 非平凡拷贝回调在字段/元组/数组部分构造失败时，通过零成本 `invoke` / `landingpad` 回滚已构造部分。
- 所有生成的全局量与回调包装器统一使用 `__std_typedesc_` / `__std_td_` 前缀，严格避开 `cyc/support_runtime_policy.py` 保留的 `cy_*` 与 `__cy_typeinfo_*` 原生运行时命名空间。

### 5.3 泛型类协议

标准库与用户泛型类通过以下普通类协议无缝接入 Cy 语法：

- **长度协议（`__len__`）**：`len(x)` 统一分派到类、`ref[T]`、`cref[T]`、`vref[T]` 上的 `__len__() -> int64`（经由 `cref` 时要求 `@const`）。
- **成员测试（`__contains__`）**：`elem in container` 与 `elem not in container` 分派到 `__contains__`，同样受 `cref` 只读方法约束检查。
- **可哈希约束（`Hashable`）**：标注 `: Hashable` 的泛型类型参数（如 `class dict[K: Hashable, V]`、`class set[T: Hashable]`）由 `cyc/hir/semantic_analysis/call_generic_classes.py` 和 `type_assignability.py` 统一校验运行时可哈希性。
- **零异常循环协议（`__for_iter__` + `__next_opt__`）**：在 `for x in obj:` 中，语义分析（`cyc/hir/semantic_analysis/protocol_sequence_iterators.py`）优先解析轻量游标 `__for_iter__()`（否则回退 `__iter__()`），并探测 `__next_opt__(self, out: ptr[Elem]) -> bool`。命中时 `cyc/mir/iterator_loops.py` 直接生成基于栈槽输出参数的无异常循环，避免用抛出 `StopIteration` 结束迭代；而 `__iter__()` / `__next__()` 仍保留 Python 兼容的显式 `iter()` / `next()` 行为。
- **切片与左值下标协议**：重载 `__getitem__(self, index: int64) -> ref[T]`（及 `@const -> cref[T]`）支撑原地左值下标读写与取引用（`xs[i] = v`、`ref(xs[i])`）；`__getitem__(self, s: slice)` 与 `__setitem__(self, s: slice, repl)` 支撑切片读取与替换；`__setitem__(self, key, value)` 处理映射写入；`__assign__` 与 `__del__` 闭合深拷贝与确定性 RAII 清理。

---

## 6. 标准库架构（`stdlib/std.cylib`）

核心实现：`stdlib/*.cy`、`stdlib/std.cylib`、`stdlib/std.cyi`、`tools/build_stdlib.py`、`cyc/hir/std_prelude.py`。

### 6.1 自动 Prelude 注入与按需链接

- **前端（`cyc/hir/std_prelude.py`）**：除非显式传入 `--no-std`（`load_std_prelude=False`），`load_semantic_hir()` 默认调用 `inject_std_prelude()` 从 `stdlib/std.cylib` 注入公开声明的独立副本。解析后的 prelude HIR 会在进程内按 `(path, mtime_ns, size)` 缓存，并在磁盘上作为前端产物持久化到 `<CY_CACHE_DIR>/hir-artifacts/`（见 `caching.md` §2）；每个模块都从已存储的声明载入自己的副本。用户模块定义的同名顶层声明会覆盖 prelude。
- **溯源信息**：prelude 声明统一标记 `is_std_prelude = True`、`origin_module_name = "std"`，并将 `SourceSpan` 重映射至 `stdlib/std.cyi`。
- **后端（`cyc/support.py`）**：`link_support_into_module()` 在检测到未解析的 `std__*` 声明（且未通过 `--cylib-dynamic std` 强制将 `std` 切到动态轨）时，自动调用 `std_provider_ir_for_linking()` 链接 `stdlib/std.cylib` 的预编译 `provider_ir`。

### 6.2 自举构建流程（`tools/build_stdlib.py`）

`stdlib/std.cylib` 与 `stdlib/std.cyi` 通过 `--no-std` 自举模式构建：

```bash
# 重新生成 stdlib/unicode_tables.cy 并构建 stdlib/std.cylib + stdlib/std.cyi（默认 -O2）
python tools/build_stdlib.py

# 仅检查 stdlib/unicode_tables.cy 是否与 tools/unicode_grapheme_data.py 同步
python tools/build_stdlib.py --check-tables
```

`tools/build_stdlib.py` 的步骤如下：
1. 从 `tools/unicode_grapheme_data.py` 生成无状态的平衡二分查找谓词模块 `stdlib/unicode_tables.cy`，覆盖 Unicode UAX #29 与 UCD InCB 属性。
2. 将 `slice.cy`、`unicode_tables.cy`、`str.cy`、`raw_containers.cy`、`iterators.cy`、`list.cy`、`dict.cy`、`set.cy` 组装为单一 `std` 模块（`stdlib/std.cy` 为顶层导出门面）。
3. 以 `linkage=Linkage.STATIC`、`opt_level=2`、`emit_cyi=True`、`load_std_prelude=False`、`prune_private_template_functions=True` 调用 `CylibBuilder`，写出 `stdlib/std.cylib` 与只读 `stdlib/std.cyi`。

### 6.3 模块划分与“薄泛型外壳 + 截断预编译内核”落地形态

| 源码文件 | 公开类型 / 入口 | 布局与截断策略 |
| --- | --- | --- |
| `stdlib/slice.cy` | `slice` | 普通值类 `{ start, stop, step, has_start, has_stop, has_step }`，提供 0/1/2/3 参数重载构造函数。 |
| `stdlib/str.cy` + `stdlib/unicode_tables.cy` | `str` | 16 字节 `{ data: ptr[uint8], len: int64 }`。高频轻量方法（`__len__`、`byte_at`、`byte_slice`、`__add__`、`__eq__`、`__ne__`、`__hash__`、`__str__`）位于截断线以上可内联；重型 UTF-8 解码与 UAX #29 字素簇切分（`codepoint_at`、`codepoint_len`、`grapheme_len`）使用 `@interface` 截断，在 `std.cylib` 中只编译一次。 |
| `stdlib/raw_containers.cy` | 17 个 `@interface` `std_raw_*` 内核（`std_raw_list_*`、`std_raw_dict_*`、`std_raw_set_*`） | 基于裸头部指针 + 48 字节 `type_desc[T]()` 描述符的类型擦除预编译内核。在 `std.cylib` 中一次性编译，扩容、切片、开放寻址探测、rehash、深拷贝与异常安全析构不会随具体类型 `T` 重复膨胀。 |
| `stdlib/list.cy` | `list[T]` | 24 字节内联布局 `{ __data: ptr[T], __len: int64, __cap: int64 }`。内联 `__len__`、带边界检查的下标 GEP 与快路径 `append`；扩容、切片读写、拼接、成员查找、拷贝与析构委托给 `std_raw_list_*`。 |
| `stdlib/dict.cy` | `dict[K: Hashable, V]`、`dict_values[K, V]`、`dict_items[K, V]` | 40 字节内联布局 `{ __keys: ptr[K], __values: ptr[V], __states: ptr[uint8], __len: int64, __cap: int64 }`。基于 `std_raw_dict_*` 的薄泛型封装，并配套引用计数视图（`dict_values`、`dict_items`）及右值所有权转移钩子（`__values_take__`、`__items_take__`）。 |
| `stdlib/set.cy` | `set[T: Hashable]` | 32 字节内联布局 `{ __elems: ptr[T], __states: ptr[uint8], __len: int64, __cap: int64 }`。基于 `std_raw_set_*` 的薄泛型封装。 |
| `stdlib/iterators.cy` | `list_iterator[T]`、`dict_key_iterator[K, V]`、`dict_value_iterator[K, V]`、`dict_item_iterator[K, V]`、`set_iterator[T]` | 引用计数共享游标堆迭代器（同时提供抛 `StopIteration` 的 `__next__` 与零异常 `__next_opt__`），配套由 `__for_iter__` 返回的零堆分配借用游标（`_StdListCursor`、`_StdDict*Cursor`、`_StdSetCursor`）以及右值接管钩子 `__iter_take__`。 |

容器字面量（`[1, 2]`、`{"a": 1}`、`{1, 2}`）在 `cyc/mir/std_container_literals.py` 中直接降低为对普通标准库类 `std.list`、`std.dict`、`std.set` 的构造与填充调用。

### 6.4 贯穿 ABI、调试信息与周边工具链的端到端解耦

`str`、`slice`、`list[T]`、`dict[K, V]`、`set[T]`、字典视图与迭代器从前端到调试器全程按普通 `std.cylib` 类处理：

- **参数位专用 `ilist[T]`**：不再设独立 HIR 类型节点，而是通过 `HirParam.literal_list_only = True` 搭配 `HirGenericClassType("list", [T])` 表达，完整保留仅接受列表字面量的实参检查、与 `list[T]` 的重载区分和签名键隔离，以及 `.cylib`/`.cyi` 往返持久化。
- **通用递归 `CallableStorageAbi`**：`cyc/mir/callable_storage_abi.py` 与 `cyc/codegen/callable_storage_meta.py` 采用正交递归构造子（`callable`、`ref`、`array`、`tuple`、`variant` 与带环检测的 `HirClass` `fields`），取代按容器定深展开的旧元数据，同等覆盖标准库容器与用户泛型类。
- **通用 DWARF、DAP 与 LSP**：`cyc/codegen/debug_info_types.py` 直接发射通用的 `HirPtrType` 指针与真实源码级类名和字段（`str`、`list[T]`、`dict[K, V]`、`set[T]` 及用户泛型类）；`dap/` 直接格式化真实标准库内存布局；`lsp/` 直接基于 `std.cylib` 注入的 `HirClass` 提供成员补全并跳转至 `stdlib/std.cyi`。
- **极简原生支持运行时**：`support/` 仅保留 6 份 C++ 实现源码（`basic_types.cpp`、`_print.cpp`、`_time.cpp`、`eh.cpp`、`memory.cpp`、`vref.cpp`），编译内嵌进 `lljit` 并导出 45 个原生运行时符号（`lljit.cy_support_runtime_symbols()`）。

---

## 7. CLI 速查

```bash
# 将 Cy 模块打包为静态 .cylib + 只读 .cyi（默认 linkage 为 static）
./cy build --emit cylib mylib.cy -o mylib.cylib

# 打包为原生动态共享库形态的 .cylib（Mach-O __CY,__cymeta / ELF .cymeta）
./cy build --emit cylib --cylib-linkage dynamic mylib.cy -o mylib.cylib

# 以调用方强制动态截断运行或构建（派生/复用 .cyd；build 时自动收敛 .cyd）
./cy run --cylib-dynamic mylib app.cy
./cy run --cylib-dynamic std app.cy
./cy build --cylib-dynamic mylib app.cy -o app

# 外层 .cylib 打包并收敛强制动态依赖（运行期不依赖 .cyd）
./cy build --emit cylib --cylib-dynamic mylib wrapper.cy -o wrapper.cylib

# 禁用默认 stdlib/std.cylib prelude（用于标准库或裸机自举编译）
./cy build --no-std --emit cylib raw.cy -o raw.cylib

# 查看 .cylib 清单、校验 .cyi 存根或一键重新导出干净 .cyi
./cy inspect mylib.cylib [--json]
./cy inspect --check-cyi mylib.cyi mylib.cylib
./cy inspect --emit-cyi mylib.cylib [-o out.cyi]
```
