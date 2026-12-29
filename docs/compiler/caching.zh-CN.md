> **语言 / Language**: [English](caching.md) · **简体中文**

# 缓存与增量编译

Cy 的缓存分三层，归属不同：

1. **目标级构建缓存——已实现。** 当一次构建记录的输入、选项、编译器与工具链都没有变化时，`cy build` 与 `cy run` 跳过该目标（见 §1）。
2. **编译器自身的前端产物——已实现。** 只依赖随编译器分发的文件的结果只计算一次，之后的每个进程直接加载（见 §2）。
3. **模块、模板与对象缓存——已有设计，尚未实现。** 它们让单次编译复用模块级结果；设计保留在 §3，并登记在持久化增量缓存路线图（UR-001）中。

## 1. 目标级构建缓存

### 1.1 职责划分

| 层 | 职责 |
|---|---|
| 编译器核心（`cyc/compilation_inputs.py`） | 机制：报告一次编译读取的每个文件以及每条导入的解析结果 |
| 构建驱动（`cyc/cache/`） | 策略：目标是否最新、构建戳存放位置、失效规则、清理 |
| 调试适配器、VS Code 扩展 | 只调用 `cy build`，不判断是否需要构建 |

编译器在真正读文件和解析导入的位置（`_build_hir`、`_resolve_imports`）报告输入，因此报告不会偏离真实输入集合。`.cylib` 导入记录的是归档本身，而不是缓存中物化的模板。

### 1.2 构建戳

构建成功后，驱动在 `CY_CACHE_DIR/targets/` 下写一个带版本号的小型 JSON 文档：

| 字段 | 内容 |
|---|---|
| identity | 命令种类、入口路径、输出路径、工作目录。每个身份只有一个构建戳。 |
| key | 全部非内容因素的摘要：`-O`、`-g`、`--emit`、`--no-std`、`--typeflow-return-gate`、显式链接输入、`--cylib-dynamic`、`CY_LLJIT_PRODUCER_BACKEND`、编译器分发指纹，以及原生工具链指纹（`liblljit_native.dylib`、support 运行时归档，以及原生库加载的系统库） |
| inputs | 每个被消费文件及其 SHA-256，以及每条导入解析结果（模块名、搜索路径、解析到的路径） |
| artifacts | 可执行文件及其伴生文件（`-g` 时为 `.cy-debug/<exe>.o`、`<exe>.cy-debug.json`），或 `cy run` 目标的已链接 IR 镜像，各带 SHA-256 |

随编译器分发的文件（`cyc/`、`typeflow/`、`stdlib/`、`builtins/`、`support/`、`lljit/src/lljit/`）不按目标跟踪；整个分发只有一个摘要（`cyc/compiler_identity.py`），它参与每个 key。

### 1.3 新鲜度判定

编译之前，驱动读取构建戳；除非以下条件全部成立，否则重新构建。各项按此顺序检查，最后一步才加载编译器前端：

1. 构建戳可解析且 schema 为当前版本。
2. 其 key 等于当前 key。
3. 每个记录的文件摘要不变。
4. 每个记录的产物仍存在且摘要不变。这覆盖了二进制被删除、被手工修改，以及链接中途被终止的情况。
5. 每条记录的导入重新解析到同一文件。这覆盖了新增模块遮蔽原有导入的情况。

构建失败不会改动旧构建戳：旧产物仍与它一致，因此把源码改回原样后直接命中。

### 1.4 命令行行为

- `cy build` 始终输出 `Built: <产物>`；目标最新时另在 stderr 输出一行 `Up to date: <产物>`，并在 `CY_PROGRESS=1` 流中报告 `build.up_to_date` 阶段，而不是各编译阶段。
- `--force-build` 在目标最新时也强制重建；重建的结果与其他构建一样记录，因此下一次不带它的构建会得到最新状态。`CY_BUILD_CACHE=0` 对整个 shell 会话关闭目标级缓存与 §2 的前端产物，是排查构建问题时排除缓存因素最快的办法。`--profile` 记录的是实际执行的路径，要剖析未变更目标的完整构建，需加上 `--force-build`。
- `--explain` 让 `build` 与 `run` 说出这样做的原因。目标被保留时，在 `Up to date:` 之后输出 `Inputs, options, toolchain, and artifacts are what the build stamp recorded.`；目标被重建时输出 `Rebuilding <目标>: <原因>`。原因指出 §1.3 中第一个未通过的检查，例如 `input changed: <文件>` 或 `build options changed: opt_level`；也可能是缓存已关闭、强制重建，或尚无构建戳。
- `--verify-cache` 对缓存本会保留的目标，按缓存关闭的方式重建一次，并把结果与缓存记录的内容比较：每个产物（`cy run` 则是镜像）都相同时输出 `Verified:`，有一个不同则输出 `Cache mismatch:` 并以状态 1 退出。重建会就地写入产物，但不动构建戳，因此验证通过的构建戳仍然有效，不一致的构建戳会让下一次构建重建。修改编译器或缓存之后，在真实项目上运行一次：它就是 §1.3 的检验。它不能与 `--force-build` 同用，不接受已关闭的缓存，也不接受 `--emit static-archive`，因为两次相同的静态归档字节并不相同。
- `cy cache status` 显示缓存根目录及各目录占用；`cy cache prune [--days N]` 清理目标或依赖源已不存在的构建戳及其产物，以及超过 `N` 天（默认 30）未使用的按内容命名的缓存条目（`cylib-templates`、`cylib-objects`、`cyd`、`dependency-objects`）。使用条目会刷新它的记录时间，至多每天一次。没有任何构建戳引用的已存储 run 镜像或依赖目标文件，也在超过同样天数后删除：构建在写出它之后、记录构建戳之前中止，就会留下这种文件。`cy cache clear` 移除全部缓存目录。同样的修剪还会在写戳之后至多每天自动执行一次，避免临时目录里的构建不断累积。
- `cy run` 对未变更的目标直接执行先前链接的镜像，并输出 `Up to date:` 而不是 `Compiling`。`.cylib` 链接计划处于激活状态的程序始终走完整路径，因为它们的 JIT 镜像依赖动态 provider 的加载。

以下限制是有意为之：

- 工作目录是目标身份的一部分，因为相对路径 `.` 在导入搜索路径上。从两个目录构建同一输出会保留两个构建戳。
- `--emit cylib` 不缓存；它通过自己的打包器产出。
- `liblljit_native.dylib` 加载的系统库（如 LLVM 与 lld）按路径、大小和修改时间参与指纹，而不是按内容：每次构建都读取 170 MB 的 LLVM 约需 85 ms，接近一次最新检查耗时的三分之二。如果某个工具替换了其中一个库，却保留了旧文件的大小和修改时间，缓存就会过期；只被其他库加载的库同样不参与。这两种情况下，执行 `cy build --force-build` 或 `cy cache clear` 即可丢弃旧工具链的产物。macOS 与 Linux 之外的平台上不覆盖任何系统库。

### 1.5 磁盘布局

```
CY_CACHE_DIR/                   # 默认：<repo>/.cache/cy
  targets/
    build/<id>.json             # 每个 `cy build` 目标一个构建戳
    run/<id>.json               # 每个 `cy run` 目标一个构建戳
    run/<id>.ll                 # `cy run` 目标执行的已链接 IR 镜像
    dependency/<id>.json        # 每个依赖源一个构建戳（见 §1.6）
    dependency/<id>.o           # 为该依赖源生成的目标文件
    dependency/<id>.interface.ll  # 与目标文件一同链接的接口 ABI IR
    .last-trim                  # 最近一次自动修剪的修改时间
  hir-artifacts/                  # 由编译器自有输入派生的前端产物（见 §2）
  cylib-templates/<fingerprint>/  # 从 `.cylib` 归档物化的 `.cy` 模板
  cylib-objects/<fingerprint>/    # 从 `.cylib` 归档提取的原生目标文件
  cyd/<module>-<fingerprint>/     # 由 `.cylib` 归档派生的动态（`.cyd`）镜像
  dependency-objects/<digest>/    # 缓存关闭时为 `--dependency-source` 输入生成的目标文件
```

### 1.6 依赖源

`--dependency-source FILE` 与 `--dependency-source-imports` 会让构建把依赖源再各编译一次——每个
依赖源单独作为一个模块——并生成目标文件（`cyc/cache/dependency_target.py`）。每个依赖源自身
就是一个目标：每个源文件加工作目录对应一个构建戳，记录其编译读取的输入、会改变目标文件的
选项（优化级别、TypeFlow 门控、外部化与模块限定符号）、编译器、工具链，以及目标文件和它
旁边接口 ABI 附属文件的摘要。该构建戳仍然有效时，构建直接链接已存储的目标文件，不再重新
编译该源文件。

依赖的输入同时成为程序的输入，因此依赖源变化或其导入变化会让两者都过期。于是只修改程序
时，带不带 `--dependency-source-imports` 的代价相同。

`CY_BUILD_CACHE=0` 时不记录任何内容：目标文件写到 `dependency-objects/` 下，每次构建都
重新生成。

## 2. 由编译器派生的前端产物

有两项前端结果只依赖随编译器分发的文件：

- `std` 前奏的公开声明，读自 `stdlib/std.cylib`；
- `builtins/` 模块（如 `print`）编译后的声明。

每个进程都需要它们，而用户源码改变不了它们，所以各计算一次，存入 `CY_CACHE_DIR/hir-artifacts/`。
之后的进程加载已有条目，不再重新编译（`cyc/hir/hir_artifact_cache.py`）。

前奏条目按声明逐个保存。加载模块时，该模块自己的前奏声明副本从这些字节载入：名称绑定和
类型推导会就地标注模块的节点，两个模块绝不能共用一个节点。从字节载入副本比深拷贝节点快数倍。字节按值保存源码位置，每个副本都从进程内的一张表取用它们
（`cyc/hir/location_pickle.py`）：位置不可变，却占一个副本一半以上的对象。内建声明的条目按同样方式保存，载入时间因此减半。

条目的文件名包含一切能改变其内容的东西：它是哪一项产物、派生自哪些输入的摘要（归档的指纹，以及其声明指向的路径，如 `stdlib/std.cyi`）、格式版本，以及 §1.2 的编译器分发指纹。
条目缺失、无法读取或过期都视为未命中：重新计算并写入，替换上一个编译器为同一输入留下的条目。这种回退之所以安全，是因为每项产物都是其文件名中各项输入的纯函数。
每种产物最多保留四个条目，最先丢弃最久未使用的那个。

新装编译器后的第一次构建、`cy cache clear` 之后的第一次构建，以及编译器分发的任意文件变化之后的第一次构建，会各重新计算一次这两项产物。
同一个编译器之后的每次构建都直接加载。

## 3. 模块、模板与对象缓存（设计，尚未实现）

> **实现状态：尚未实现。** 当前 `compile_file()` / `load_semantic_hir()` 只有进程内的 `compiled` 字典缓存，
> 变更过的目标仍会连同它导入的模块一起重新编译。§1 的目标级缓存让未变更的*目标*零成本，§1.6 复用
> 依赖源的目标文件；下面的设计则让变更过的目标更便宜。

**2026-12 已评估，暂缓实施。** 在详细设计之前先对第二层做了测量：在一个 21 个模块的测试程序中，进程内加载
一个被导入的模块约需 70 ms，其中给该模块的标准前奏副本约 21 ms、类型推导约 27 ms、名称绑定约 6 ms、
解析并构建 HIR 约 4 ms，其余加载步骤约 12 ms。让模块免去解析与构建的条目只能省下其中约 5%；让它免去
名称绑定与类型推导，则必须保持模块指向其前奏副本的每个引用有效，必须以每个直接导入的内容为键（Cy 会
消费被导入声明的函数体），并且每次改编译器后都要与绕过缓存的构建对比。近三分之一的成本花在大多数模块
根本不会提到的前奏上。因此先削减了模块的固定成本（从约 260 ms 降到约 70 ms），等模块自身的分析成为
剩余成本的主体之后，再考虑语义结果的按模块复用。

### 3.1 缓存层级

```
┌─────────────────────────────────────────────────┐
│                缓存层级                         │
│                                                 │
│  ┌───────────────────────────────────────────┐  │
│  │  模块缓存（模块级）                        │  │
│  │  key: (source_hash, dep_hashes...)        │  │
│  │  value: 已编译的 HirModule + MirModule    │  │
│  └───────────────────────────────────────────┘  │
│                        │                        │
│  ┌───────────────────────────────────────────┐  │
│  │  模板缓存（模板实例级）                    │  │
│  │  key: (generic_id, concrete_types)        │  │
│  │  value: 单态化后的 HirFunction            │  │
│  └───────────────────────────────────────────┘  │
│                        │                        │
│  ┌───────────────────────────────────────────┐  │
│  │  对象缓存（目标文件级）                    │  │
│  │  key: module_hash                         │  │
│  │  value: .o 文件路径                       │  │
│  └───────────────────────────────────────────┘  │
└─────────────────────────────────────────────────┘
```

### 3.2 模块缓存

```python
@dataclass
class ModuleCacheKey:
    source_hash: str          # 源文件内容的 SHA256
    cyc_version: str          # 编译器分发指纹
    dep_hashes: frozenset[tuple[str, str]]  # (依赖名, 依赖摘要)
    compile_flags: tuple      # 编译选项
```

```python
@dataclass
class ModuleCacheValue:
    hir_module: HirModule       # 完成语义分析的 HIR
    mir_module: MirModule | None # 降低后的 MIR
    exported_symbols: dict[str, HirNode]  # 公开符号
    dependencies: list[str]     # 直接依赖的模块名
```

当模块的 `source_hash` 变化、任一直接依赖的 `dep_hash` 变化、编译器分发变化或编译选项变化时，重新编译该模块。

### 3.3 模板实例缓存

```python
@dataclass
class TemplateCacheKey:
    generic_id: str             # 泛型函数/类的唯一标识（module::name）
    concrete_types: tuple[HirType, ...]  # 具体类型实参
```

模板实例缓存与模块缓存绑定：模块重新编译时，属于它的全部模板实例一并失效；跨模块的实例化共享条目。

### 3.4 依赖图

```python
class DependencyGraph:
    edges: dict[str, set[str]]      # 节点 → 直接依赖
    versions: dict[str, str]        # 节点 → 当前摘要
    status: dict[str, Status]       # UNCOMPILED、COMPILED、DIRTY
```

模块 A 变更时被标记为 `DIRTY`，沿边可达 A 的全部模块也被标记为 `DIRTY`，下一次编译只重编这些模块。遇到 `import B` 时，依赖图回答 B 是否已编译且干净；无论结果如何，都记录边 A → B 以及 A 的 key 中 B 的摘要。

### 3.5 缓存管理器接口

```python
class CacheManager:
    def get_module(self, key: ModuleCacheKey) -> ModuleCacheValue | None: ...
    def put_module(self, key: ModuleCacheKey, val: ModuleCacheValue): ...
    def get_template(self, key: TemplateCacheKey) -> TemplateCacheValue | None: ...
    def put_template(self, key: TemplateCacheKey, val: TemplateCacheValue): ...
    def invalidate_module(self, module_name: str): ...
    def get_dep_graph(self) -> DependencyGraph: ...
    def clear(self): ...
```

### 3.6 规划的磁盘布局

```
CY_CACHE_DIR/
  modules/
    <hash>.pickle           # 已编译的 HirModule，以带版本号的 schema 摘要作为文件名的一部分
  templates/
    <key_hash>.pickle       # 单态化后的实体
  objects/
    <module>.o              # LLVM 编译出的目标文件
  depgraph.pickle           # 持久化的依赖图
```

序列化必须带版本号，§2 的条目已经如此；无版本号的 pickle 不可接受。
