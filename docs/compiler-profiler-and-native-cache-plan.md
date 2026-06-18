# Compiler Profiler And Native Cache Plan

## 背景

`cy run` 在遇到 active zero-cost EH 时会从 MCJIT 切到 native object + `clang++` 链接执行路径。这样可以保证平台 unwinder 正确处理 C++ carrier exception，但端到端运行时间会包含 object emission、native link 和子进程启动成本。

在继续实现 native executable cache 之前，需要先建立编译器 profiler：

- 精确看到每个 pipeline 阶段耗时，避免凭体感优化。
- 在关键阶段保存 HIR / MIR / LLVM IR 等中间状态，方便检查 parse、name resolution、type inference、overload resolution、monomorphization、MIR lowering 和 codegen 是否正确。
- profiler 默认关闭，打开后可配置采样范围和输出目录，不应该把调试逻辑散落到编译器主流程里。

## 目标

1. 提供可关闭、低侵入的 compiler profiler。
2. 记录编译 pipeline 的阶段耗时、cache hit/miss、输入输出规模和关键状态摘要。
3. 可选 dump 中间状态，尤其是 HIR 各阶段状态。
4. 让 `cy run`、`cy build`、`cy ir` 都能启用 profiler。
5. 在 profiler 建好后，再实现 native executable cache，并用 profiler 对比优化前后的耗时。
6. 在 zero-cost exception 语义和 ABI 迁移稳定后，再评估 LLVM ORC JIT / LLJIT，不把 ORC/LLJIT 和当前异常语义迁移混在同一阶段完成。

## 非目标

- 不在第一阶段重写 compiler pipeline。
- 不把 profiler 变成硬依赖；关闭 profiler 时编译输出和异常行为必须不变。
- 不在 profiler 第一阶段做完整可视化 UI。
- 不在 native cache 第一阶段切换到 ORC JIT。
- 不为 `ir` 模式生成 native executable；`ir` 模式使用同一 profiler 和 IR artifact/cache 机制，但不执行 native binary。

## 总体设计

新增一个独立模块，例如：

- `cyc/profiler.py`

核心对象：

```python
class CompilerProfiler:
    def stage(self, name: str, **meta): ...
    def snapshot(self, name: str, obj, *, kind: str, meta=None): ...
    def event(self, name: str, **meta): ...
    def finish(self): ...

class NullCompilerProfiler:
    ...
```

设计原则：

- 使用 Null Object pattern：默认传入 `NullCompilerProfiler`，调用点无需到处写 `if profiler`。
- 使用 context manager 记录耗时：

```python
with profiler.stage("hir.load"):
    hir_module = load_semantic_hir(...)
```

- 使用 Strategy pattern 处理 snapshot 格式：
  - `JsonSummarySnapshotWriter`：默认主格式，面向后续 Web 可视化。
  - `TextSnapshotWriter`：辅助调试格式，不作为 Web viewer 的数据源。
  - `LlvmIrSnapshotWriter`：保存 `.ll` artifact，并在 JSON 中记录索引和元信息。
- profiler 只观察 pipeline，不改变 AST/HIR/MIR 对象。

## Pipeline 阶段划分

### 第一阶段：粗粒度打点

先在 `compile_file()` 和 support 执行层加稳定阶段：

- `compile.cache.lookup`
- `hir.load_semantic`
- `hir.post_inference.const_eval`
- `hir.post_inference.monomorphize`
- `hir.post_inference.name_resolution`
- `hir.post_inference.type_inference`
- `mir.lower`
- `llvm.codegen`
- `llvm.optimize`
- `llvm.inline_primitive_check`
- `support.link_ir`
- `support.execution.select`
- `support.jit_execute`
- `support.native_eh.cache_lookup`
- `support.native_eh.emit_object`
- `support.native_eh.link_exe`
- `support.native_eh.run_exe`
- `build.emit_object`
- `build.link_exe`

第一阶段的目标是快速定位 “2s” 中到底是 HIR、LLVM optimize、emit object、clang++ link，还是 runtime execution。

### 第二阶段：细粒度 HIR loader 打点

在 `load_semantic_hir()` 内部增加可选 profiler 参数：

- `source.read`
- `parse.cst`
- `hir.build`
- `hir.tag_origin`
- `builtins.inject`
- `entry.inject`
- `signature.predeclare`
- `imports.resolve`
- `name_resolution`
- `type_inference`
- `const_eval`
- `global_init_cycle_check`
- `import_dependencies.attach`

这里要保持向后兼容：没有 profiler 参数时行为不变。

### 第三阶段：局部热点打点

只在 profiler 显式开启 `--profile-detail` 时启用更细的热点统计：

- overload resolution 次数、候选数量、命中候选。
- type inference 中每类 expression / statement 的访问次数。
- monomorphization 生成的函数数量。
- MIR lowering 中函数数量、basic block 数、instruction 数、EH region 数。
- LLVM codegen 中函数声明数、函数体生成数、extern 数。

这阶段避免一开始侵入过多代码。

## 中间状态快照

### 快照级别

建议提供三档：

- `off`：不保存快照，只记录耗时。
- `summary`：保存结构摘要，适合常开。
- `full`：保存较完整文本，适合调试单个 case。

CLI 示例：

```bash
./cy ir --profile --profile-dir .cy-profile case.cy
./cy run --profile --profile-snapshots summary case.cy
./cy build --profile --profile-snapshots full case.cy -o case
```

### 保存格式原则

后续需要在 Web 页面中可视化查看 profiler 结果，因此保存格式必须 JSON-first：

- `profile.json` 是一次 profiler run 的主索引。
- 每个 HIR / MIR / LLVM snapshot 都必须有对应 JSON 文件。
- `.txt` / `.ll` 只作为 human-readable artifact，不作为 Web viewer 的唯一数据源。
- JSON schema 要稳定、版本化，允许 Web 端按 `schema_version` 做兼容处理。
- JSON 中不得直接 dump Python 对象的 `repr()`；必须转成无循环、可解析、字段名稳定的数据结构。
- 大对象拆分到独立 artifact，`profile.json` 只存相对路径、hash、大小和摘要。

### 快照目录结构

```text
.cy-profile/
  latest -> runs/<timestamp>-<pid>-<module>/
  runs/
    2026-06-12T20-30-00-12345-case/
      profile.json
      profile.txt
      snapshots/
        010-hir-after-build.json
        020-hir-after-imports.json
        030-hir-after-name-resolution.json
        040-hir-after-type-inference.json
        050-hir-after-const-eval.json
        060-hir-after-post-monomorphize.json
        070-mir-after-lowering.json
        080-llvm-before-opt.ll
        080-llvm-before-opt.json
        090-llvm-after-opt.ll
        090-llvm-after-opt.json
      artifacts/
        080-llvm-before-opt.ll
        090-llvm-after-opt.ll
```

`snapshots/*.json` 是结构化数据，`artifacts/*` 是大文本或二进制辅助文件。

### Web 可视化 JSON schema

所有 snapshot JSON 使用统一外壳：

```json
{
  "schema_version": 1,
  "kind": "hir",
  "stage": "hir.after_type_inference",
  "module": {
    "name": "case",
    "path": "/abs/path/case.cy",
    "is_entry": true
  },
  "summary": {},
  "nodes": [],
  "edges": [],
  "indexes": {},
  "artifacts": []
}
```

字段约定：

- `nodes`：Web 页面可渲染的实体节点，例如 declaration、function、class、scope、basic block、instruction。
- `edges`：实体关系，例如 parent/child、scope binding、resolved callee、control-flow edge、EH edge。
- `indexes`：便于 Web 查询的辅助索引，例如 `by_name`、`by_kind`、`by_scope_id`。
- `artifacts`：可按需加载的大文件，例如 LLVM IR、完整 pretty text。

节点 ID 必须稳定：

```text
hir:<module>:decl:<origin_module>:<name>:<module_order>
hir:<module>:func:<name>:<source_span_or_order>
hir:<module>:scope:<path>
mir:<module>:func:<name>
mir:<module>:block:<func>:<label>
mir:<module>:instr:<func>:<block>:<index>
```

如果没有可靠 source span，第一阶段使用 module order / class member order / statement index。后续可以补 source location。

### HIR snapshot 内容

`summary` 模式应包含：

- module name、source path、是否 entry module。
- declarations 列表：
  - kind: function / class / protocol / var / type alias / import
  - name
  - origin module
  - resolved type / return type
  - function params
  - decorators
  - generic params
  - monomorphized 标记
- scope 摘要：
  - symbols
  - overload sets
  - lazy imports / materialized imports
- call 摘要：
  - callee source text / node kind
  - `resolved_func`
  - `resolved_type`
  - overload candidates count
- class / protocol 摘要：
  - fields
  - methods
  - overload sets
  - inheritance / protocol runtime class mappings

HIR JSON node 建议：

```json
{
  "id": "hir:case:decl:case:main:4",
  "kind": "function",
  "name": "main",
  "origin_module": "case",
  "params": [],
  "return_type": "int64",
  "resolved_type": null,
  "decorators": [],
  "generic_params": [],
  "flags": {
    "monomorphized": false,
    "builtin": false,
    "synthetic": false
  }
}
```

Scope / overload JSON 建议：

```json
{
  "id": "hir:case:scope:module",
  "kind": "scope",
  "symbols": [
    {"name": "main", "target_id": "hir:case:decl:case:main:4"}
  ],
  "overloads": [
    {
      "name": "foo",
      "candidates": [
        {"function_id": "hir:case:decl:case:foo:1", "signature": "(int64) -> int64"}
      ],
      "imports": []
    }
  ]
}
```

Call resolution JSON 建议：

```json
{
  "id": "hir:case:call:main:3",
  "kind": "call",
  "callee": "foo",
  "resolved_func_id": "hir:case:decl:case:foo:1",
  "resolved_type": "int64",
  "candidate_count": 2,
  "selected_signature": "(int64) -> int64"
}
```

`full` 模式仍然保存 JSON；可以额外保存 pretty text artifact，但 Web viewer 不依赖该 artifact。

### MIR snapshot 内容

`summary` 模式：

- functions
- params / return type
- `uses_explicit_exception_state_abi`
- exception lowering mode
- block count
- instruction count
- terminator kinds
- EH region count
- landing blocks

MIR JSON node 建议：

```json
{
  "id": "mir:case:func:main",
  "kind": "function",
  "name": "main",
  "params": [],
  "return_type": "int64",
  "uses_explicit_exception_state_abi": false,
  "exception_lowering_mode": "ZERO_COST",
  "block_count": 4,
  "instruction_count": 18,
  "eh_region_count": 1
}
```

MIR control-flow edge 建议：

```json
{
  "from": "mir:case:block:main:entry",
  "to": "mir:case:block:main:try_landing",
  "kind": "unwind"
}
```

`full` 模式：

- 保存完整 block / instruction JSON。
- 可额外保存 MIR textual dump，若没有稳定 dumper，先实现只读 pretty-printer，不参与 codegen。

### LLVM snapshot 内容

- `llvm-before-opt.json`：记录 module hash、function list、personality functions、call/invoke count、inline primitive residual count、artifact path。
- `llvm-after-opt.json`：同上。
- `artifacts/llvm-before-opt.ll`
- `artifacts/llvm-after-opt.ll`
- 可选 `linked-before-opt.ll` / `linked-after-opt.ll` artifact。

注意：LLVM IR 可能很大，默认只在 `full` 或显式 `--profile-llvm` 时保存。

## CLI 设计

三个模式都支持：

```bash
./cy run [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] [-O0|-O1|-O2|-O3] file.cy
./cy build [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] [-O0|-O1|-O2|-O3] file.cy -o output
./cy ir [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] [-O0|-O1|-O2|-O3] file.cy
```

默认：

- profiler 关闭。
- profiler 开启时默认 `summary`。
- profiler 输出路径默认 `.cy-profile`。

可选环境变量：

- `CY_PROFILE=1`
- `CY_PROFILE_DIR=.cy-profile`
- `CY_PROFILE_SNAPSHOTS=summary`

CLI 参数优先级高于环境变量。

## JSON 输出格式

`profile.json` 示例：

```json
{
  "version": 1,
  "command": "run",
  "file": "case.cy",
  "opt_level": 3,
  "started_at": "...",
  "total_ms": 1234.5,
  "stages": [
    {
      "name": "hir.load_semantic",
      "duration_ms": 120.3,
      "meta": {
        "cache_hit": false
      }
    }
  ],
  "events": [
    {
      "name": "native_eh.cache_miss",
      "meta": {
        "key": "..."
      }
    }
  ],
  "snapshots": [
    {
      "name": "hir.after_type_inference",
      "path": "snapshots/040-hir-after-type-inference.json",
      "kind": "hir",
      "schema_version": 1
    }
  ]
}
```

`profile.txt` 面向人读：

```text
Total: 2013.4 ms
  compile_file: 520.1 ms
    hir.load_semantic: 180.2 ms
    mir.lower: 90.4 ms
    llvm.codegen: 70.1 ms
    llvm.optimize: 110.6 ms
  support.link_ir: 120.0 ms
  support.native_eh.cache_lookup: 1.1 ms
  support.native_eh.link_exe: 1100.0 ms
  support.native_eh.run_exe: 14.0 ms
```

## Native Executable Cache 计划

Profiler 稳定后，再实现 cache。

### Cache key

native EH executable cache key 至少包含：

- linked IR 内容 hash。
- optimization level。
- LLVM default triple。
- platform name/version。
- support runtime identity：
  - `support.ll` mtime / size。
  - 更稳妥时改成 `support.ll` 内容 hash。
- cache schema version。
- runner source version。

### Cache 目录

```text
.cache/cy/run-native-eh/
  <key>/
    program
    meta.json
```

`meta.json` 记录：

- key components。
- created_at。
- source module。
- opt level。
- link command。
- profiler summary。

### `run` 模式

流程：

```text
compile_file
link_support_into_module
if no active zero-cost EH:
  jit_execute
else:
  compute native cache key
  if executable exists:
    run cached executable
  else:
    emit object
    link executable
    store cache
    run executable
```

Profiler 需要明确记录：

- cache hit / miss。
- emit object time。
- link time。
- executable run time。

### `build` 模式

`build` 仍然必须把用户指定的 output 写出来。

cache 策略：

- 使用相同 artifact cache 生成或命中 cached executable。
- 命中后复制到 `-o output`。
- 未命中时 build 到 cache，再复制到 output。

需要注意：

- 输出文件权限。
- output 覆盖行为保持现有语义。
- 如果后续支持 debug symbols 或 rpath，cache key 必须包含相关选项。

### `ir` 模式

`ir` 模式不生成 native executable，但仍应支持 profiler 和 IR artifact cache：

- 记录 compile/link/opt 阶段耗时。
- 如果 `-O0` 只输出主模块 IR，记录主模块 IR 生成耗时。
- 如果 `-O1+` 会 link support 后输出 optimized IR，记录 support link 和 optimize 耗时。
- 可选保存 IR snapshots，便于后续分析 cache key 与 native path 的差异。

因此，“run/build/ir 都可以用”应理解为：

- 三个模式都能开启 profiler。
- 三个模式都能复用统一 artifact/cache key 计算基础。
- native executable cache 只对实际需要 executable 的 `run` / `build` 生效。

## ORC JIT / LLJIT 后续计划

短期不实现 ORC。

迁移条件：

- zero-cost exception ABI 主体稳定。
- `try/except/finally`、constructor cleanup、module lifecycle、高级边界已有明确语义。
- native cache 已能作为稳定 fallback。
- 有明确 C++ executor 边界或 Python extension 方案。

后续 ORC 目标：

- 用 LLVM ORC / LLJIT 替代 MCJIT。
- 正确注册 JIT object 的 EH frame / unwind metadata。
- 让平台 unwinder 能穿过 JIT-generated Cy frame。
- 保留 native executable path 作为 fallback 和性能对照。

## 实施顺序

1. 新增 `cyc/profiler.py`，实现 Null profiler、真实 profiler、stage/event/snapshot 基础结构。
2. 给 `compile_file()` 增加可选 `profiler` 参数，先记录粗粒度阶段。
3. 给 `load_semantic_hir()` 增加可选 `profiler` 参数，记录 HIR loader 内部阶段。
4. 实现 HIR JSON summary snapshot writer。
5. 实现 MIR JSON summary snapshot writer。
6. 实现 LLVM IR JSON metadata snapshot writer，并把 `.ll` 作为 artifact。
7. 给 `cyc/main.py` 增加 `--profile`、`--profile-dir`、`--profile-snapshots` 参数，覆盖 `run/build/ir`。
8. 给 support link、JIT、native EH execution、build 路径接入 profiler。
9. 用 profiler 跑当前 `cy run` zero-cost EH case，记录 baseline。
10. 实现 native executable cache。
11. 用 profiler 对比 cache miss 和 cache hit 的耗时。
12. 更新 `todos.md` / `records.md` / 相关 docs。

## 当前实现状态

已完成：

- 新增 `cyc/profiler.py`：
  - `CompilerProfileConfig`
  - `CompilerProfiler`
  - `NullCompilerProfiler`
  - `create_compiler_profiler()`
- `cy run` / `cy build` / `cy ir` 支持：
  - `--profile`
  - `--profile-dir DIR`
  - `--profile-snapshots off|summary|full`
  - `CY_PROFILE=1`
  - `CY_PROFILE_DIR`
  - `CY_PROFILE_SNAPSHOTS`
- profiler 输出：
  - `profile.json`
  - `profile.txt`
  - `snapshots/*.json`
  - `artifacts/*.ll`
  - `latest` 指向最近一次 run。
- 已接入阶段：
  - compiler cache lookup
  - source read
  - parse CST
  - HIR build
  - builtin injection
  - entry declaration injection
  - signature predeclare
  - import resolve/select/insert
  - name resolution
  - type inference
  - const eval
  - post-inference HIR passes
  - MIR lowering
  - LLVM codegen / optimize / inline primitive check
  - support IR link / optimize / inline primitive check
  - MCJIT execution
  - native EH cache lookup / emit object / link executable / run executable
  - `cy build` cache lookup / object emission / link / cache store / copy。
- 已实现 native executable cache：
  - cache root 默认 `.cache/cy`，可用 `CY_CACHE_DIR` 覆盖。
  - key 覆盖 linked IR、优化等级、target triple、platform、support runtime mtime/size、cache version。
  - 第二次运行相同 zero-cost EH 程序时跳过 object emission 和 native link。
  - 第二次 `cy build` 相同程序时命中 build executable cache，再复制到用户指定 output。

后续扩展：

- Web profiler viewer。
- 更细粒度的 overload/type inference 统计。
- 更完整的 HIR source span / resolved call graph snapshot。
- zero-cost EH 稳定后迁移到 LLVM ORC JIT / LLJIT。

## 测试计划

### Unit tests

- profiler disabled 时不创建输出目录。
- profiler stage 能记录 nested stage duration。
- profiler snapshot off / summary / full 行为正确。
- HIR / MIR snapshot JSON 可被 `json.load()` 解析，且包含 `schema_version`、`kind`、`nodes`、`edges`。
- snapshot JSON 中不包含 Python object repr 地址，例如 `<... object at 0x...>`。
- cache key 改变 opt level 时不同。
- cache key 改变 IR 时不同。
- cache key 改变 support identity 时不同。

### Integration tests

- `cy ir --profile` 生成 profile 文件和 JSON HIR snapshot。
- Web viewer 可只读取 `profile.json` 和 `snapshots/*.json` 得到阶段列表、HIR declarations、scope/overload summary、MIR CFG summary。
- `cy run --profile` 对无 EH 程序仍走 JIT。
- `cy run --profile` 对 zero-cost EH 程序走 native path，并记录 native stages。
- `cy run` 同一 zero-cost EH 程序第二次运行命中 native executable cache。
- `cy build --profile` 能命中 executable cache 并复制到指定 output。
- `cy build` 覆盖 output 语义不变。

### Performance check

使用一个含 zero-cost EH 的小程序：

```bash
./cy run --profile -O0 checked_div.cy
./cy run --profile -O0 checked_div.cy
```

期望：

- 第一次 native cache miss。
- 第二次 native cache hit。
- 第二次不出现 `support.native_eh.link_exe` 或其耗时接近 0。

使用 Fibonacci：

```bash
./cy run --profile -O3 fibonacci.cy
./cy build --profile -O3 fibonacci.cy -o /tmp/fib_cy
```

期望：

- 无 active EH 的 hot `fibonacci` 路径仍保持无 hidden exception state、无 primitive residual call。
- profiler 能区分 compile/link/run time，不把程序内部报告时间和编译端到端时间混在一起。

## 风险与约束

- HIR 对象包含循环引用和 scope，不能直接 JSON dump；第一阶段必须用显式 serializer 生成 Web-friendly JSON summary。
- full snapshot 可能很大，默认不能开启。
- JSON schema 一旦被 Web 页面依赖，字段改名需要 bump `schema_version` 或兼容旧字段。
- source span 当前不一定完整；第一阶段节点 ID 可以用声明顺序，后续补 source location 后再增强 Web 定位能力。
- import 递归加载会导致 profiler stage 嵌套；需要在 profile 中记录 module path。
- compiled dict 现在混合缓存 HIR 和 LLVM IR；profiler 需要记录 cache hit/miss，但不要改变 cache key 语义。
- native executable cache 可能运行旧 binary；cache key 必须保守，宁可多 miss，不可错 hit。
