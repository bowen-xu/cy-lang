# Cy 编译器 Ad Hoc 实现硬化计划

状态：已完成

建立日期：2026-07-13

适用范围：`cyc/hir/`、`cyc/mir/`、`cyc/codegen/` 及相关 compiler gate

## 1. 背景与目标

当前 Cy 编译器已经形成源码 → CST → HIR → 语义分析 → MIR → LLVM IR →
LLJIT/构建的稳定主线，primitive grounding、MIR opcode、native IR provider 等边界也已具备
较通用的模型。不过，审计仍发现若干依赖字符串、对象动态属性、宽泛异常或语法白名单的实现。
这些实现通常能覆盖现有测试，却可能在新增类型、HIR 节点、控制流或 backend 能力时静默退化。

本计划的目标是：

1. 用结构化、可类型检查的模型替代参与编译语义的字符串约定。
2. 让 HIR 语义阶段显式产出 MIR/codegen 所需的 resolved metadata。
3. 将缺失 capability、未知节点和内部错误改为 fail-fast，而不是静默选择不安全默认值。
4. 将 zero-cost EH 的重复语法扫描收敛为单一、可组合的 effect analysis。
5. 保持语言行为、公共 API、ABI、CLI、文件格式和 native C ABI 不变。

本计划遵守 [`.codex/refactor-spec.md`](../.codex/refactor-spec.md)、
[`architecture.md`](architecture.md)、[`compiler-pipeline.md`](compiler-pipeline.md) 和
[`zero-cost-exception-abi-plan.md`](zero-cost-exception-abi-plan.md) 的现有边界。

## 2. 非目标

- 不借重构改变 Cy 语言语义、overload 规则、异常语义或 ownership 规则。
- 不重写整个 HIR/MIR/codegen 架构。
- 不恢复 hidden `ExceptionState*` 主线、MCJIT、外部 compiler/linker fallback 或生产期
  `llvmlite.ir` provider。
- 不直接修改 ANTLR、primitive registry、Unicode 数据等生成文件。
- 不为了消除分支引入全局服务定位器、宽泛依赖注入或空抽象层。
- 不把所有调试符号字符串都改成对象；只处理承担语义、ABI identity 或控制流决策的字符串。

## 3. 当前问题清单

### 3.1 使用 `repr(type)` 充当类型等价与 ABI identity

代表位置：

- `cyc/mir/type_helpers.py::_types_match()`
- `cyc/hir/semantic_analysis/_type_check_support_assignability.py::_check_assignable()`
- `cyc/mir/_variant_lowering_type_object_constructor_01.py`
- `cyc/hir/semantic_analysis/_protocol_inference_*`
- `cyc/codegen/_vref_wrapper_codegen_*`

问题：

- `repr()` 是显示格式，不是稳定的语义等价关系。
- 修改类型的 `__repr__`、alias 展开顺序或 member 排序可能改变 overload、variant、vref 或
  constructor fast path 的选择。
- HIR、MIR 和 codegen 各自做 canonicalize + `repr()`，可能对同一类型得到不同结论。
- 使用 `repr()` 生成 helper symbol 时，显示格式会泄漏进 ABI/cache identity。

目标状态：

- 提供不可变、可哈希的 `CanonicalTypeKey`，作为类型等价、集合去重、cache key 和稳定 ABI hash
  的唯一输入。
- 区分 `semantic_key` 与 `storage_abi_key`：语义等价不自动代表 ABI layout 等价。
- `repr()` 只用于诊断和 snapshot，不参与真假判断。

### 3.2 HIR 节点依赖未声明的动态 metadata

代表 metadata：

- `_origin_module_name`、`_module_order`、`_class_member_order`
- `_imported_dependency`、`_builtin_module`
- `_resolved_import_modules`、`_resolved_imports`
- `_call_fallback`、`_variant_method_cases`
- `_typeflow_report_modules`、`_typeflow_return_bootstrap_result`

问题：

- 这些字段没有出现在 `HirFunction`、`HirClass`、`HirModule`、`HirCall` 等节点定义中。
- 下游大量使用 `getattr(..., default)`；字段拼写错误或 pass 顺序变化会被当成“metadata 不存在”。
- provenance、语义解析结果和临时 pass 状态混在同一个对象命名空间中。
- deepcopy/monomorphization 时无法从类型定义判断哪些 metadata 必须复制、重置或重新解析。

目标状态：

- 为稳定跨阶段信息定义显式 metadata 数据类，例如：
  - `HirProvenance`
  - `HirImportMetadata`
  - `HirResolvedCallMetadata`
  - `HirRuntimeDispatchMetadata`
- HIR 节点显式声明稳定字段；只在单个 pass 内存活的状态放到 pass-local side table。
- MIR lowering 对必需 metadata 直接读取并 fail-fast，不再用 `getattr(..., None)` 猜测。

### 3.3 Mixin capability 缺失时静默使用默认实现

代表位置：

- `cyc/mir/_function_lowering_iterator_storage_analysis_07.py`
- `cyc/mir/_function_lowering_callable_storage_analysis_05.py`
- `cyc/mir/_exception_lowering_try_fast_path_07.py`
- `cyc/mir/_variant_lowering_type_object_constructor_02.py`

高风险例子：`_type_needs_cleanup` 缺失时默认返回 `False`。这不是普通兼容默认值，而是可能改变
copy/destroy/unwind 行为的 ownership 决策。

目标状态：

- 将 lowering 必需能力定义为显式 protocol 或由组合根在初始化时验证。
- 必需 capability 缺失时抛出内部编译器错误。
- 只有真正可选的观测能力可以使用 Null Object；ownership、ABI、unwind 和类型判断不得使用
  `lambda: False` fallback。

### 3.4 宽泛异常被解释为“候选不匹配”

代表位置：

- `cyc/hir/_overload_resolution.py`
- `cyc/hir/semantic_analysis/_type_check_support_assignability.py`
- `cyc/hir/semantic_analysis/constructors.py`
- `cyc/hir/semantic_analysis/calls.py`

问题：

- `except Exception` 可能吞掉 `AttributeError`、状态不一致或未知 HIR 节点等内部错误。
- overload candidate 可能因实现 bug 被跳过，并最终报告误导性的“无匹配 overload”。
- union/variant candidate 探测与真正的编译错误缺少类型化边界。

目标状态：

- 引入明确的内部结果或异常，例如 `CandidateMismatch`、`TypeNotAssignable`、
  `ConstraintBindingMismatch`。
- candidate probing 只捕获上述预期失败。
- 未知异常保留原 traceback 并作为 compiler internal error 暴露。

### 3.5 Zero-cost EH eligibility 由重复语法扫描维护

当前 try/finally/unwind/payload/zero-cost 相关 family 约 38 个 Python 文件、10k 行。核心逻辑反复回答：

- 函数/语句是否可能 unwind。
- try body 可能抛出哪些异常。
- catch/finally body 是否可进入 zero-cost fast path。
- cleanup temporary、payload borrow 或 callable storage 是否可逃逸。
- `break`、`continue`、`return`、rethrow 如何退出 active catch/finally。

问题：

- 新增 HIR 语句或表达式时必须同步多个递归 scanner。
- “未识别”有时意味着拒绝 fast path，有时意味着无 unwind，默认策略不统一。
- eligibility、lowering 和 cleanup ownership 分开推导，容易发生一边放行、一边没有实现 cleanup。
- 大量 `clean_callable_*_names` 集合通过参数长距离传播，扩展 container shape 时容易漏传。

目标状态：

- 在 HIR semantic 后建立统一的 `ExceptionEffectSummary`，至少表达：
  - `may_unwind`
  - `thrown_types`
  - `catch_exit_effects`
  - `cleanup_effects`
  - `payload_borrow_effects`
  - `dynamic_call_boundary`
- effect 使用显式 join/sequence/branch 规则组合。
- MIR eligibility 与 lowering 消费同一 summary；未知 effect 默认拒绝并给出结构化 reason。
- 现有 `explicit_exception_abi_reason` 字符串逐步改为枚举 + payload。

本工作流是 [`zero-cost-exception-abi-plan.md`](zero-cost-exception-abi-plan.md) 的硬化补充，不替代
其中的 ABI 与 runtime 迁移目标。

### 3.6 函数名和 block label 承担语义身份

代表位置：

- `print__va_` 在 HIR inference、MIR lowering 和 grounding 中分别通过 `startswith()` 识别。
- class/method/imported symbol 在多处通过 `owner__method` prefix 判断是否已 mangled。
- `main` 和 `main_uncaught_landing` 在 exception/lifecycle 路径中被直接比较。

其中 `main` 作为语言入口是合法语义；问题在于身份只由最终字符串隐式表达。

目标状态：

- 定义 `FunctionIdentity`/`SymbolIdentity`，显式包含 source name、owner、origin module、实例化种类和
  entrypoint/builtin capability。
- mangling 只在单一 symbol encoder 中完成。
- HIR/MIR 判断 capability，不反向解析最终符号名。
- block 之间传递 `MirBasicBlock`/region identity，字符串 label 只用于序列化和诊断。

### 3.7 Fibonacci 专用 canonicalization

`cyc/hir/canonicalize.py` 当前识别相邻 `n == 0`、`n == 1` identity return，并改写为 `n < 2`。
该规则有严格的非负证明，因此目前主要风险是优化脆弱而非语义错误：等价源码稍有变化就无法命中。

目标状态二选一：

1. 将规则推广为有明确 proof object 的通用 adjacent range/identity-return canonicalization；或
2. 若 LLVM/native backend 已能稳定优化原始形态，删除该源码形态 rewrite。

不得继续追加 Fibonacci 特有的字面量、函数名或 benchmark 分支。

### 3.8 Native provider 错误文本与 LLVM 文本 patch

代表位置：

- `cyc/codegen/native_ir_provider.py` 通过 C++ error message substring 区分缺失 pointee/elements。
- `cyc/codegen/eh.py::_inject_function_personality()` 逐行识别 LLVM function header 并注入
  personality。

目标状态：

- native C ABI 返回稳定错误码/状态枚举，Python Adapter 不解析人类错误消息。
- native provider 必须原生支持 `setPersonalityFn`；LLVM 文本 patch 只保留为明确的 legacy test
  Adapter 边界，并有删除条件。
- production gate 禁止 native 主线进入文本 personality fallback。

## 4. 实施阶段

### Phase 0：建立库存与防回流门禁

产物：

- 新增只读审计工具或 gate，统计：
  - 参与比较的 `repr(type)` / `str(llvm_type)`。
  - HIR 节点动态 metadata 写入和读取。
  - lowering 中 capability 的静默 fallback。
  - semantic candidate probing 中的宽泛异常捕获。
  - 解析 mangled name 的 `startswith`/`endswith`。
- 将库存分为 semantic decision、ABI identity、diagnostic-only 三类。
- 为每类建立 JSON baseline；迁移期间只允许数量下降或显式更新原因。

验收：

- gate 能区分生成文件、测试 fixture 和手写生产代码。
- 新增 `repr()` 语义比较、ownership 默认 `False`、宽泛 candidate exception 时 CI 失败。
- baseline 不以“一次性清零”为前提，避免大爆炸重写。

### Phase 1：类型化 candidate mismatch 与 capability fail-fast

步骤：

1. 定义 candidate mismatch 的最小异常层次或结果对象。
2. 收紧 overload、union、variant、constructor probing 的捕获范围。
3. 为 MirLowerer/LLVMCodeGen 建立启动期 capability validation。
4. 逐项删除 ownership、cleanup、unwind、ABI 判断中的 `lambda: False/None`。

验收：

- 内部 `AttributeError`/`RuntimeError` 不再被报告为 overload mismatch。
- 删除一个必需 mixin/capability 的测试会稳定 fail-fast。
- 用户可见的正常类型错误消息保持兼容或更具体。

### Phase 2：CanonicalTypeKey

步骤：

1. 定义独立于 `repr()` 的 immutable type key。
2. 覆盖 primitive、nominal class/protocol、ref family、callable、container、tuple、array、variant、
   generic/associated type。
3. 为 alias、const、union/variant source order 明确 canonical 规则。
4. 先 dual-compute：同时计算旧 `repr()` key 和新 key，发现分歧立即报告。
5. 按 HIR assignability → overload/generic → MIR → codegen helper identity 顺序迁移。
6. helper symbol 使用 `storage_abi_key` 的 deterministic hash。

验收：

- 修改任意 HIR type `__repr__` 不改变编译结果、ABI manifest 或 helper symbol。
- 全仓库不再使用 `repr(type)` 做布尔等价判断。
- type key snapshot 在不同 Python 进程中稳定。

### Phase 3：显式 HIR metadata

步骤：

1. 列出每个 metadata 的 owner、写入 pass、消费者、复制/失效规则。
2. 先迁 provenance 与 import metadata，再迁 resolved call/runtime dispatch metadata。
3. monomorphization/deepcopy 显式实现 metadata projection/reset。
4. MIR lowering 对必需 metadata 使用类型化 accessor，并给出缺失字段诊断。
5. 删除对应 `getattr(..., default)` 与动态字段写入。

验收：

- Pyright 能检查稳定 metadata 字段。
- HIR snapshot 明确显示跨阶段 metadata。
- 任意 pass 顺序测试缺少前置 metadata 时 fail-fast。
- import、generic、type-object、vref、variant 和 callable ABI 回归全部通过。

### Phase 4：结构化 exception effect analysis

步骤：

1. 建立 effect 数据模型和 branch/sequence/loop/try 组合规则。
2. 用现有 scanner 作为 oracle，dual-run 新旧分析并记录差异。
3. 先迁 thrown-type/no-unwind，再迁 cleanup temporary 和 control-flow exit。
4. 迁 payload borrow/escape 与 dynamic callable boundary。
5. MIR eligibility 和 lowering 只消费统一 summary。
6. 删除重复 scanner、长参数集合和基于 reason string 的控制逻辑。

验收：

- 每个 HIR statement/expression 类型都有显式 effect rule。
- 新增未知 HIR 节点时分析拒绝并指出节点类型，不得默认 no-unwind。
- `break`、`continue`、return、rethrow、nested function、nested try/finally 有组合测试。
- copy/destroy/assignment/return/unwind cleanup 五条 ownership 路径均有 executable 证据。
- exception ABI residual audit 与 compiler/runtime optimization gate 全绿。

### Phase 5：SymbolIdentity 与 backend 边界清理

步骤：

1. 集中 function/class/method/imported symbol identity 与 mangling。
2. 用 capability 替换 `print__va_`、owner prefix 和 imported prefix 反向解析。
3. main entrypoint 与 module lifecycle 使用显式标志。
4. native C ABI 增加稳定错误状态；Python Adapter 按状态映射异常。
5. 证明 native personality setter 覆盖生产路径后，关闭 production 文本注入。

验收：

- 改变内部 mangled spelling 不影响 grounding、method dispatch 或 lifecycle 选择。
- native 错误消息文字变化不影响 Python 行为。
- production native provider 不调用 `_inject_function_personality()`。
- interface ABI sidecar 与 symbol hash 保持 deterministic。

### Phase 6：Canonicalizer 决策与尾部清理

步骤：

1. 用 O1/O2/O3 IR 和性能 gate 验证 Fibonacci rewrite 是否仍必要。
2. 若必要，改为通用 proof-driven range canonicalization；否则删除。
3. 清理迁移期 dual-read、inventory allowlist 和 legacy Adapter。
4. 更新 architecture、compiler pipeline 和 code-reading-order 文档。

验收：

- 不存在按 benchmark 名称或单一示例追加的 canonicalization。
- Fibonacci gate 仍满足性能阈值，且所有优化级别无 primitive/EH residual。
- 所有临时兼容路径均有删除、保留理由或独立后续 issue。

## 5. 提交与 Review 切片

每个切片必须可独立 Review，推荐顺序：

1. `test(audit): inventory ad hoc compiler contracts`
2. `refactor(hir): type candidate mismatch outcomes`
3. `refactor(mir): require lowering capabilities`
4. `refactor(types): add canonical type identity`
5. `refactor(hir): model declaration provenance metadata`
6. `refactor(hir): model resolved dispatch metadata`
7. `refactor(eh): add structured exception effects`
8. `refactor(symbols): centralize compiler symbol identity`
9. `refactor(codegen): remove native text fallbacks`
10. `refactor(hir): generalize or remove benchmark canonicalization`

规则：

- dual-write/dual-read 只作为短期迁移手段，每个兼容入口必须有删除条件。
- 不把结构迁移、行为修复和全文件格式化混入同一提交。
- 发现旧实现与新模型结果不一致时，先补 characterization test，再决定哪一边正确。
- 不以测试期 typed-pointer Adapter 作为生产通用实现。

## 6. 验证矩阵

每个阶段先运行最窄测试，再按影响范围扩大：

```bash
python -m compileall -q cyc typeflow tools
python -m pytest -q tests/unit/<相关测试文件>.py
python -m pytest -q tests/integration/<相关测试文件>.py
```

共享类型、HIR metadata、EH 或 symbol identity 修改完成后必须运行：

```bash
python -m pytest -q tests/unit
python -m pytest -q tests/integration
python tools/typeflow_gate.py --preset smoke-plus --keep-going
python tools/compiler_runtime_optimization_gate.py \
  --runs 3 \
  --max-ratio 1.25 \
  --cpp-exe /tmp/cy-fibonacci-cpp
```

同时验证全部示例：

- `examples/` 中带 `main` 的文件执行，库文件生成 IR。
- `web/` 下 `.cy` 示例同样执行或生成 IR。
- 预期总数维持 79 个；新增/删除示例时同步更新 gate 的权威发现逻辑，不能只修改数字。

专项验证：

- Type identity：不同 `__repr__`、alias/order、跨进程 deterministic key。
- HIR metadata：import graph、generic clone、local function、type-object/vref dispatch。
- EH effect：nested try/finally、catch loop exit、payload borrow、destructor unwind、module lifecycle。
- Symbol identity：overload、staticmethod、imported method、interface ABI sidecar、split-object build。
- Native boundary：opaque pointer、personality、错误状态、LLJIT executable。

## 7. 完成定义

只有同时满足以下条件，计划才可标记完成：

- [x] 参与语义等价的 `repr(type)` 已清零。
- [x] 稳定跨阶段 HIR metadata 全部显式建模。
- [x] ownership、cleanup、ABI 和 unwind capability 不再有静默默认值。
- [x] semantic candidate probing 不再捕获宽泛 `Exception`。
- [x] exception eligibility 与 lowering 消费统一的 effect summary。
- [x] `print__va_`、method owner prefix 等字符串不再承担 capability 判断。
- [x] native provider 不解析人类错误消息，生产路径不 patch LLVM personality 文本。
- [x] Fibonacci canonicalization 已删除，并通过性能/IR gate。
- [x] 完整 unit、integration、TypeFlow、compiler/runtime gate 与全部 examples 通过。
- [x] `git diff` 不含生成物、调试代码、无删除条件的兼容层或无关格式化。

完成验证（2026-07-13）：

- `python -m pytest -q tests/unit`：4141 passed，1377 subtests passed；仅保留一条既有的
  `TestFactory` collection warning。
- `python -m pytest -q tests/integration`：1736 passed，213 subtests passed。
- Conda `cylang` 的 Python 3.14.4：`compileall` 通过，symbol identity、scope/overload、ref model
  和 optimization CLI 的 525 项关键回归通过；workspace loader 会优先选择同仓库 LLJIT，避免旧
  site-packages 包遮蔽当前 native ABI。
- `python tools/typeflow_gate.py --preset smoke-plus --keep-going`：全部 gate 通过，所有 source/corpus
  分片均为 0 failure、0 bug、0 diagnostic、0 lowering issue。
- compiler/runtime optimization gate（3 次采样、1.25x 阈值）：84 个源文件 ABI 审计 clean，
  Cy/C++ 最佳比值 1.004x，
  1798 个 inline primitive registry 符号和 external lifecycle cleanup 通过。
- 权威发现的 79 个 examples 中，71 个含 `main` 的文件实际运行成功，8 个库文件生成 IR 成功。
- `python tools/audit_cyc_adhoc_contracts.py`：所有脆弱分类清零；只保留已分类的 4 个 raw ABI
  linker 边界、2 个诊断用途 type repr/key 和 1 个保留源名称策略。

## 8. 风险与缓解

| 风险 | 缓解 |
| --- | --- |
| 类型 key 迁移改变 overload 或 variant member 顺序 | dual-compute、差异 gate、ABI snapshot |
| metadata 显式化破坏 deepcopy/monomorphization | 先记录复制/失效规则，补 clone characterization test |
| EH effect 迁移误放行 cleanup 不完整路径 | 新旧 oracle 并行、unknown 默认拒绝、executable ownership test |
| fail-fast 暴露大量既有隐性依赖 | 分 family 收紧 capability，禁止一次性全仓启用 |
| symbol identity 影响跨 object ABI | sidecar golden test、deterministic hash、旧新 symbol 对照审计 |
| 删除文本 fallback 影响 legacy test provider | 将 fallback 限定在测试 Adapter，并独立验证 native 主线 |

## 9. 与现有计划的关系

- [`zero-cost-exception-abi-plan.md`](zero-cost-exception-abi-plan.md)：定义异常 ABI/runtime 迁移；本文负责
  eligibility/effect analysis 的通用化。
- [`compiler-runtime-optimization-plan.md`](compiler-runtime-optimization-plan.md)：定义性能、callable storage、
  native runtime gate；本文负责消除字符串和隐式 capability 契约。
- [`typeflow-complete-implementation-plan.md`](typeflow-complete-implementation-plan.md)：TypeFlow 自身计划；本文只
  涵盖 `cyc` HIR metadata 与可选 TypeFlow bridge 的边界。
- [`compiler-profiler-and-native-cache-plan.md`](compiler-profiler-and-native-cache-plan.md)：profiler/cache 计划；
  本文 inventory gate 可复用 profiler snapshot，但不改变 cache 设计。

本文是跨专项的硬化总计划。各专项实现细节仍记录在对应计划中，避免继续把迁移日志追加到单一超长文档。
