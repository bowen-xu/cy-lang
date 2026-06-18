# TypeFlow 完整算法研究与实现计划

本文是独立类型推断算法 `typeflow/` 的完整实现计划。它面向一个目标：把“编译期模拟程序运行过程，通过静态控制流分析推断可能类型；多个可能类型可推断为 variant；variant 在上下文中可被确定或标记为不确定”的思路，做成可验证、可扩展、可接入 Cy 的独立 Python 算法模块。

当前仓库中的独立实现已经从最小原型推进为可验证的 TypeFlow 主干：

- `typeflow/domain.py`
- `typeflow/model.py`
- `typeflow/cfg.py`
- `typeflow/engine.py`
- `typeflow/functions.py`
- `typeflow/classes.py`
- `typeflow/policy.py`
- `typeflow/reporting.py`
- `typeflow/adapters/cy_hir.py`
- `tests/unit/test_typeflow.py`
- `tests/unit/test_typeflow_fixtures.py`
- `tests/unit/test_typeflow_cy_hir_adapter.py`

截至当前实现，核心单测/fixture/semantic-HIR adapter 套件为
`776 tests OK`。semantic-HIR report-mode 语料门禁中，
`tests/integration/test_container_integration.py` 为 `110 files / 131 reports
/ 0 failures / 131 same`，`tests/integration/test_sequence_iterator_integration.py`
为 `60 files / 74 reports / 0 failures / 74 same`，
`tests/integration/test_ref_uref_integration.py` 的 TypeFlow 可达报告为
`13 reports / 13 same`；另有 1 个正向 ref/uref 语料仍在 Cy semantic-HIR
load 阶段失败，错误为 `cref parameter requires an addressable lvalue`，尚未进入
TypeFlow。新增 report-mode 语料门禁中，
`tests/integration/test_class_assign_integration.py` 为 `26 files / 26 reports
/ 0 failures / 26 same`，`tests/integration/test_cref_integration.py` 为
`17 files / 27 reports / 0 failures / 27 same`，
`tests/integration/test_operator_overload_integration.py` 为 `5 files / 5 reports
/ 0 failures / 5 same`，`tests/integration/test_string_integration.py` 为
`4 files / 5 reports / 0 failures / 5 same`，
`tests/integration/test_tuple_integration.py` 为 `46 files / 53 reports
/ 0 failures / 53 same`，`tests/integration/test_reflection_integration.py`
为 `65 files / 106 reports / 0 failures / 100 same / 6 policy_difference`，
`tests/integration/test_heap_lifecycle_integration.py` 为 `31 files / 34 reports
/ 0 failures / 33 same / 1 current_more_precise`，
`tests/integration/test_scope_semantics_integration.py` 为 `192 files / 235 reports
/ 0 failures / 231 same / 4 typeflow_more_precise`，
`tests/integration/test_exception_integration.py` 为 `187 files / 216 reports
/ 0 failures / 215 same / 1 typeflow_more_precise`，
`tests/integration/test_ref_model_integration.py` 为 `220 files / 337 reports
/ 0 failures / 333 same / 2 policy_difference / 2 typeflow_more_precise`。
正在扩展中的 `tests/integration/test_vref_integration.py` 当前为 `157 files
/ 326 reports / 4 failures / 321 same / 3 policy_difference / 1
current_more_precise / 1 typeflow_more_precise`；已清除 soft-interface effect
推断中的 `unknown interface`、generic soft-interface/vref method surface、
type-object generic static slot、associated/default generic slot 和 interface
trap-slot fallback 类失败，剩余集中在 class-default interface body 的 concrete
parent helper、ordinary return constraint 的 concrete override field、multiple
nominal-base method surface、以及一个 second-base ref upcast。

本文仍作为完整版本的路线图使用：已完成的部分记录实现证据，未完成的部分继续约束后续接入 Cy、扩大语料门禁、补齐未来 grammar surface 和 lowering-readiness 验证。

## 1. 目标与边界

### 1.1 最终目标

完整 TypeFlow 应是一个独立 Python 包：

```text
typeflow/
  domain.py
  lattice.py
  model.py
  cfg.py
  engine.py
  transfer.py
  expressions.py
  statements.py
  narrowing.py
  functions.py
  modules.py
  calls.py
  generics.py
  classes.py
  effects.py
  diagnostics.py
  policy.py
  adapters/
    hir.py
```

它应该可以独立运行在自己的 typed IR 上，也可以通过 adapter 运行在 Cy HIR 上。完整算法不应依赖 `cyc.hir.semantic_analysis.TypeInferrer` 的内部状态。

### 1.2 核心能力

完整 TypeFlow 必须覆盖：

- 表达式推断。
- 显式类型上下文下的 check mode。
- 变量声明、赋值、重赋值。
- 控制流：`if/elif/else`、`while`、`for`、`match`、`try/except/finally`、`break`、`continue`、`return`、`raise`。
- 嵌套控制流和循环中的不动点。
- 函数、方法、lambda、闭包、递归、互递归。
- class 字段、方法、继承、interface surface。
- variant、optional、union constraint、storage variant 的区分。
- `isinstance`、`type(x)`、`hasattr`、match pattern narrowing。
- 调用解析、重载、operator、泛型单态化。
- ref/cref/vref/uref、alias、mutation 后 narrowing 失效。
- 模块导入、跨模块函数 summary、跨模块 class/interface/type alias 可见性。
- diagnostics 和解释性 origin。
- 终止性、soundness 边界和测试验证。

### 1.3 与当前 Cy 语义的关系

当前 `docs/grammar.md` 明确规定：

- 普通分支赋值不会自动合流成 storage variant。
- storage context 中 `A | B` 是 `variant[A, B]`。
- 函数参数/泛型约束中的 `A | B` 是静态 union constraint。

TypeFlow 的研究算法默认应具备“推断 inferred variant candidate”的能力，但接入 Cy 时必须通过 policy 控制：

```text
VariantMaterializationPolicy:
  infer_and_materialize
    无显式 annotation 也允许推断出 storage variant。

  infer_but_require_annotation
    算法推断 variant candidate，但编译器报错并建议显式 annotation。

  reject_implicit
    保持当前 Cy 规则，不从普通分支自动产生 storage variant。
```

这样算法满足研究方向，同时不会强行改变当前 Cy 语言规则。

### 1.4 增量推断语义

TypeFlow 的核心执行模型必须是增量推断：分析器像在编译期模拟程序状态推进，但推进的是抽象状态，不是实际执行程序。每个程序点保存输入/输出抽象环境，transfer rule 只消费当前输入环境并产生新的输出环境；只有当某个程序点的环境发生变化时，才继续传播到后继程序点。

这一定义包含几个硬约束：

- 不能把算法实现成一次性 AST 后序遍历。
- 不能通过枚举所有具体路径来处理嵌套分支。
- 不能按运行时循环次数实际展开循环。
- 循环、递归、互递归、跨模块 summary 都必须通过单调传播和固定点求解完成。

核心形式是：

```text
Env_in[point] = joined abstract environment before point
Env_out[point] = Transfer(point, Env_in[point])

when Env_in or summary changes:
  enqueue affected point / caller / dependent module
```

循环的“模拟运行”只表示分析迭代：

```text
incoming -> loop header
header -> condition true edge -> body transfer once per analysis iteration
body/continue -> join back to header
repeat until header environment stable or widened
```

这里的 repeat 是固定点迭代，不是运行时循环执行。递归函数和跨模块调用也使用同一模型：summary 先从 bottom / declared boundary 开始，调用点依赖 summary；summary 变化时只唤醒受影响的调用点或导入方。

## 2. 完整性的定义

所谓“完整验证的算法”不表示覆盖未来所有语言扩展，而是满足以下标准：

1. 对当前 grammar 中所有可执行语句和表达式类别有明确 transfer rule。
2. 对所有会造成控制流分叉/合流的结构有 CFG 或等价结构化分析。
3. 算法必须是增量传播式：每个程序点保存输入/输出抽象环境，状态变化才驱动后继重算。
4. 对循环、递归、互递归、跨模块依赖有终止的固定点算法，不能依赖实际执行或枚举运行次数。
5. 对 `variant` 有 storage type、possible members、current member/tag certainty 三层模型。
6. 对 narrowing 有正向、负向、嵌套、失效规则。
7. 对无法静态确定的情况有可解释 marker，而不是静默变成 `Any`。
8. 对 every unresolved placeholder / unknown / top / inferred variant candidate 有 lowering 前验证。
9. 对每个规则有单元测试、组合测试或 golden fixture。
10. 对复杂嵌套控制流有 stress tests。
11. 对算法终止性有边界测试。

## 3. 当前实现快照与剩余差距

当前 `typeflow/` 已有：

- `TypeKey` / `TypeSet` / bounded-top lattice。
- `AbstractValue`、storage type、current type、const、origin、ref/local-ref/callable/object facts。
- 结构化 IR 与 CFG/worklist 增量传播。
- 分支、循环、`try/except/finally`、`match`、`for`、`break`/`continue`/`return`/`raise`。
- 函数/方法/lambda/local function summary、递归、互递归、泛型单态化上限。
- class/interface/field/method/dispatch、operator、sequence/iterator protocol。
- type-object reflection、soft interface class surface、hard Protocol
  type-object static dispatch、generic type-object construction、variant
  type-object calls、interface-target `isinstance`/`hasattr` report-mode coverage。
- Cy semantic-HIR synthetic call-unpack temporaries are restored to static
  `*args` facts in the adapter, so hidden `__cy_unpack_tmp_*` values are
  materialized once for report-mode inference.
- Runtime callable fallback from Cy HIR generic-call nodes is adapted as
  `Invoke`, including callable values read from indexed containers.
- Captured semantic-HIR synthetic lambdas/local functions are analyzed through
  callable bindings with captured environments instead of as environment-free
  top-level report entries. Callable `Invoke` keeps positional, keyword, and
  `**kwargs` shapes, including no-argument indexed callable calls.
- Soft-interface method effect inference now substitutes associated annotations
  through both hard Protocol interfaces and `class`/`@interface` soft-interface
  surfaces, so vref/interface compatibility checks no longer fail with
  `unknown interface` before dispatch analysis.
- Cy HIR adapter restores constructor-written fields from direct
  `self.field = value` assignments, including generic constructor parameters,
  so class fields inferred by Cy semantic analysis are available to independent
  TypeFlow summaries even when `_field_types` metadata is absent.
- Interface/vref slot calls can fall back to the declared slot signature when
  the concrete implementation is partial, generic, overloaded, or represented
  as a trap/default slot. Slot substitution now preserves overloads, nested
  soft-interface generic bindings such as `list[T]`, inherited soft-interface
  associated defaults, and generic type-object static method calls such as
  `type[Tool[int64]].id`.
- Generic class constructors and methods substitute receiver type arguments,
  including semantic-HIR expanded default type arguments such as
  `Pair__int64_int64`, and storage-variant container index assignment checks
  declared storage rather than only the current element fact.
- Condition refinement handles `not` inversion and soft-interface
  `isinstance` targets, and explicit callable storage check-mode can pin duck
  lambda/function parameters by solving the captured callable summary against
  the expected callable signature.
- Ref-like class method calls dispatch through the referenced object surface,
  and function-parameter matching supports parameter-local ref upcasts such as
  `ref[Derived]` to `ref[Base]` without weakening ordinary assignment or
  mutable-container invariance.
- Exception report-mode support includes built-in exception record fields
  (`message`, `type_id`, `payload`), `ExceptionRecord` parameters, semantic-HIR
  except-binding annotations such as `ref[UserError]`, raised-ref exception
  surface recovery, no-return `never` differential reporting, and operator
  overload calls with `cref` parameters on exception paths.
- module summary、import alias、type alias、cross-module function/class/interface visibility。
- ref/cref/vref/uref、alias mutation、borrow/escape/consume、lowering-readiness lifetime validation。
- Cy semantic-HIR adapter 与 report-mode differential tooling。

缺口：

- 还需要把 report-mode 门禁扩展到更多 Cy integration corpus，并逐步迁移到选定 enforcement-mode 接入点。
- `tests/integration/test_vref_integration.py` 仍有 4 个 report-mode failure，
  是当前主干剩余工作的主要集中面。
- 还需要补齐未来 HIR expression forms、更多 Cy built-in/operator surface、allocator region effects、path-sensitive lifetime/region 关系。
- 还需要处理当前 Cy semantic-HIR loader 对正向 ref/uref raw-buffer generic 语料的 `cref` lvalue 拒绝；该失败发生在 TypeFlow 之前。
- 高阶泛型约束求解、完整 vtable slot ABI、destructor/allocator lowering 仍属于后续 Cy 接入或 compiler-layer 工作。

## 4. 语法覆盖矩阵

### 4.1 顶层

| Cy 结构 | TypeFlow 支持方式 | 验证 |
| --- | --- | --- |
| `import` / `from import` | `ModuleGraph` 加载 imported summary | 跨模块 fixture |
| `def` | `FunctionSummary` | 函数/递归测试 |
| `class` | `ClassSummary`，字段/方法 surface | class fixture |
| `type alias` | `TypeResolver` normalize | alias/cyclic alias 测试 |
| module global var | `GlobalBindingFact`，初始化顺序 | global init tests |
| 顶层执行语句 | 合成 entry function block | top-level exec tests |

### 4.2 语句

| Cy 结构 | 必要规则 |
| --- | --- |
| `return` | 终止 normal flow，join return values |
| `break` / `continue` | 汇入 loop break/continue edges |
| `raise` | 终止 normal flow，进入 exception effect/edge |
| `del` | ref/resource state 更新，后续使用检查 |
| `nonlocal` / `global` | binding resolution，不新建 local |
| `var_decl` | declaration/storage/check mode |
| assignment | lvalue resolution，strong/weak update |
| typed assignment | explicit storage check |
| expression statement | effect/call analysis |
| `if/elif/else` | condition split，正负 narrowing，fallthrough join |
| `match/case` | pattern partition，guard split，exhaustiveness |
| `while` | loop header fixpoint，break/continue join |
| `for` | iterable summary，loop target binding，fixpoint |
| `try/except/finally` | normal/exception/abrupt control join |
| nested function | closure capture summary |

### 4.3 表达式

| Cy 结构 | 必要规则 |
| --- | --- |
| literal | singleton type + optional constant |
| name | binding lookup + current narrowing |
| lambda | expected callable 或 lazy local function summary |
| call | call resolver + effects |
| generic call | type arg inference/validation |
| attr | field/method/member-wise dispatch |
| subscript/slice | container/ref/member summary |
| unary/binary/compare | operator resolver over TypeSet pairs |
| ternary | branch split + result join |
| bool `and/or/not` | short-circuit control flow |
| list/dict/set/tuple literal | expected-type propagation + element join |
| `ref/cref/vref/uref` | reference fact + alias/effect |
| `new` | allocation/ownership fact |
| `variant[...]` constructor | member selection + tag known |
| `isinstance` | type-set meet/subtract |
| `type(expr)` | static singleton or runtime type object fact |
| `hasattr` | interface/member filtering |
| `*args` / `**kwargs` | call resolver expansion |

## 5. 抽象域设计

### 5.1 类型身份

完整版本不能用裸字符串当最终类型身份。需要：

```python
TypeKey:
  kind: primitive | class | ref | cref | vref | list | dict | tuple | array | variant | union_constraint | callable | type_object | generic_param | associated_type | unknown | never
  args: tuple[TypeKey, ...]
  module: str | None
  name: str | None
```

要求：

- 可 hash。
- 可稳定排序。
- 能 round-trip 到 HIR type。
- 能区分 storage `variant` 和 static `union_constraint`。

第一阶段可以保留 string adapter，但完整算法必须迁移到 `TypeKey`。

### 5.2 TypeSet

```python
TypeSet:
  bottom
  finite frozenset[TypeKey]
  top(bound: TypeKey | None)
```

操作：

- `join`
- `meet`
- `subtract`
- `less_equal`
- `widen`
- `normalize`
- `materialize_storage(policy)`
- `as_constraint()`

Top 不能只有一个无意义 `Any`，应带 bound：

```text
Top(None)              # 完全未知
Top(interface Animal)  # 知道满足 Animal surface，但不知道具体 actual
Top(class Base)        # 知道是 Base 子类集合
```

### 5.3 AbstractValue

```python
AbstractValue:
  type_set: TypeSet
  storage_type: TypeKey | None
  current_type: TypeKey | None
  const: ConstFact
  variant: VariantFact | None
  callable: CallableFact | None
  object: ObjectFact | None
  ref: RefFact | None
  ownership: OwnershipFact
  certainty: Certainty
  origins: OriginSet
```

`certainty`：

- `exact`
- `finite_union_exact`
- `bounded_conservative`
- `unknown`

### 5.4 VariantFact

```python
VariantFact:
  storage_type: TypeKey  # variant[T...]
  all_members: tuple[TypeKey, ...]
  possible_indices: frozenset[int]
  tag_certainty: known | one_of | unknown
```

规则：

- `variant[int64, str](1)` => known index。
- branch join => one_of。
- `isinstance` true branch => subset，若一员则 known。
- assignment to same storage type => new known index。
- mutation through alias may reset to full storage set if target may be changed.

### 5.5 BindingFact

```python
BindingFact:
  binding_id
  name
  scope_id
  declared_type
  storage_type
  value
  initialized: definite | maybe | no
  mutable
  escaped
  version
  location_kind: local | global | field | element | temp | captured
```

`version` 用于 narrowing invalidation。

### 5.6 TypeEnv

```python
TypeEnv:
  reachable: bool
  bindings: dict[BindingId, BindingFact]
  field_facts: FieldStore
  heap_facts: HeapSummary
  path_conditions: tuple[PredicateFact, ...]
  effects: EffectSet
  pending_abrupt: AbruptControl
```

`join`：

- binding by binding。
- initialized 取交集语义：所有路径 definite 才 definite。
- type facts 取 join。
- path conditions 只保留公共事实，或清空。
- effects 取 union。

## 6. 控制流算法

### 6.1 CFG 优先

完整版本应引入 CFG，不再只做结构化递归。结构化递归可以作为 CFG 构建前的中间阶段，但最终需要统一处理：

- `break`
- `continue`
- `return`
- `raise`
- `try/finally` 覆盖控制流
- 嵌套 loop/try/match

```python
BasicBlock:
  id
  statements
  terminator

Edge:
  source
  target
  kind
  refinement
  effect
```

### 6.2 Worklist

Worklist 是增量推断的执行核心。它只重新分析受输入环境变化影响的 block，并把变化继续传播给后继；没有变化的 block 不应重复计算。

```text
initialize in[entry] = initial_env
initialize all other in/out = unreachable
worklist = [entry]

while worklist:
  block = pop()
  out_new = transfer_block(block, in[block])
  out_new = widen_if_loop_header(block, out_old, out_new)
  if out_new changed:
    out[block] = out_new
    for edge in successors(block):
      edge_env = transfer_edge(edge, out_new)
      in_new = join(in[edge.target], edge_env)
      if in_new changed:
        in[edge.target] = in_new
        push(edge.target)
```

### 6.3 嵌套分支

嵌套分支复杂度来自路径数量指数增长。不能枚举所有路径。策略：

- 每个 block 保存 joined env。
- edge refinement 只保存当前 guard 对应的局部事实。
- 合流时丢弃非公共 path conditions。
- 对同一 stable subject 的连续 `if/elif` 可保留 negative narrowing chain。

例：

```cy
if isinstance(x, A):
  ...
elif isinstance(x, B):
  ...
else:
  ...
```

分析：

```text
branch1 true: x = A
branch2 true: x = original - A meet B
else: x = original - A - B
```

### 6.4 循环

循环必须以 header 为固定点。
这里的 repeat 是分析迭代，不是运行时执行循环体；每轮只把当前抽象环境经过 condition/body/continue edge 转换一次，然后 join 回 header。

```text
header_in_0 = incoming
repeat:
  condition split header_in_n
  body_out = analyze body true edge
  continue_out = collect continue edges
  header_in_next = incoming join body_out join continue_out
  header_in_next = widen(header_in_n, header_in_next)
until stable
exit = false edge from stable header join break edges
```

对嵌套循环：

- 每个 loop 有自己的 break/continue target。
- 内层 break 不流向外层 break。
- `return` / `raise` 穿透所有 loop，除非被 `finally` 改写。

### 6.5 Widening

类型集合 widening：

```text
old <= new:
  if finite size <= max_members: new
  elif declared storage variant bound exists: declared bound
  elif common class/interface bound exists: Top(bound)
  else: Top(None)
```

对循环变量可以记录 growth origin：

```text
x widened at loop header L because possible members exceeded max 8:
  int64 from line ...
  str from line ...
  ...
```

## 7. 函数、递归与互递归

### 7.1 FunctionSummary

```python
FunctionSummary:
  key: FunctionKey
  call_shape: CallShape
  params: tuple[AbstractValue, ...]
  return_value: AbstractValue
  effects: EffectSet
  captured_env_shape: CaptureShape | None
  status: unseen | in_progress | solved | failed
  dependencies: set[SummaryKey]
```

`CallShape` 包括：

- explicit generic args。
- inferred generic args。
- receiver type。
- argument TypeSet tuple。
- callable boundary ABI。
- module id。

### 7.2 递归算法

单个递归：

```text
call f(args)
  summary in_progress -> return placeholder Ret[f,args]
after body analysis:
  solve Ret placeholders by summary return
  if changed, re-run dependents
```

互递归：

```text
build call dependency graph between summaries
find SCC
for each SCC:
  initialize returns = declared return or bottom
  repeat analyze all functions in SCC
  join returns/effects
  widen if needed
  until stable
```

### 7.3 返回类型策略

有显式返回类型：

- 每个 `return` 使用 check mode。
- summary return 是 declared return。
- fallthrough 必须可赋 `NoneType`，否则报错。

无显式返回类型：

- reachable returns join。
- reachable fallthrough 加 `NoneType`。
- 多类型返回形成 inferred return variant candidate。
- policy 决定允许、建议注解、或拒绝。

### 7.4 闭包与 lambda

闭包 summary key 需要 capture shape：

```text
CaptureShape:
  captured binding ids
  captured storage types
  captured versions or escaped markers
```

规则：

- 如果 lambda 有 expected callable type，按 check mode 分析。
- 如果没有 expected type，生成 lazy local function summary。
- 捕获变量如果后续 mutation，已生成 narrowing 失效。
- ref capture 默认 escaped，函数调用可能 weak update。

## 8. 跨模块算法

### 8.1 ModuleSummary

```python
ModuleSummary:
  module_name
  exports
  imports
  type_aliases
  class_summaries
  function_summaries
  global_summaries
  interface_surfaces
  sidecar_facts
```

跨模块不应直接复制整个 env。只消费 summary。

### 8.2 导入图

```text
build import graph
topologically analyze acyclic modules
for import cycles:
  form module SCC
  solve exported summaries by fixed point
```

### 8.3 Imported function

调用 imported function 时：

- 如果函数有完整 source/HIR，可按 summary call shape 专门化。
- 如果只有 ABI/sidecar，可使用 declared signature 和 effect summary。
- 如果 imported generic，需要跨模块 specialization key。

### 8.4 Imported globals

module global 是真实 storage：

- 读取 imported global 使用 global summary storage type。
- 写 imported global 需要 global/nonlocal 权限和 effect。
- global init order 需要 module init summary。

### 8.5 跨模块 variant/interface

跨模块构造 `type[Interface]()`、`vref[Interface](...)`、variant constructor witness 时：

- TypeFlow 只负责收集可能 actual type set 和 result storage bound。
- ABI sidecar/materialization 仍由后端处理。
- 如果 result variant 无法表达 imported actual，不自动扩展主模块 storage type；给出 diagnostic 或使用 erased/dynamic boundary。

## 9. 调用、重载、泛型

### 9.1 CallResolverPort

TypeFlow 不应重新实现所有 Cy 调用规则，而是通过 port 把算法核心和语言规则隔离：

```python
CallResolverPort.resolve(query) -> CallResolution
```

输入：

- callee value。
- arg abstract values。
- expected return context。
- receiver current type。
- policy。

输出：

- selected candidates。
- expected arg types。
- return abstract value。
- effects。
- specialization dependencies。
- diagnostics。

### 9.2 TypeSet 参数

对每个参数：

```text
actual TypeSet = {A, B}
expected param = P
```

处理方式：

- 若 expected 是 union constraint，检查每个 member 是否满足。
- 若 expected 是 storage variant，调用点可装箱。
- 若 expected 是 concrete type，必须所有 possible actual 都 assignable。
- 若无法所有成员通过，但 guard 可证明路径 singleton，则在对应路径成功。

### 9.3 重载选择

```text
for each candidate:
  check viability for all possible arg combinations

if exactly one candidate viable:
  select
elif multiple viable with identical observable result:
  allow as indistinguishable
else:
  ambiguous
```

为了避免笛卡尔爆炸：

- 对参数 TypeSet 做 compatibility summary。
- 如果组合数量超过阈值，要求 narrowing 或显式 dispatch。

### 9.4 泛型

泛型推断分两层：

- 类型参数求解：约束式。
- 函数体分析：summary/fixpoint。

```text
collect mapping T -> TypeSet/TypeKey
check constraints
if mapping singleton/concrete:
  instantiate concrete summary
if mapping finite but multiple:
  either specialize per member or require explicit variant/dynamic boundary
```

泛型参数中的 `A | B` 是 static constraint，不是 storage variant。

## 10. Class、字段、方法与 interface

### 10.1 ClassSummary

```python
ClassSummary:
  name
  module
  bases
  fields: dict[name, FieldSummary]
  methods: dict[name, OverloadSet]
  interface_slots
  associated_types
  type_params
```

### 10.2 字段

字段是 storage：

- 有声明：按声明检查。
- 无声明：只允许在 `__init__` 引入，策略决定是否推断。
- 不建议从普通方法的分支赋值隐式扩展字段 storage variant。

### 10.3 variant member 方法调用

```cy
v: variant[A, B]
v.m()
```

规则：

1. 若 tag known，则按具体 member 调用。
2. 若 tag one_of：
   - 每个 member 都有兼容方法，则 member-wise dispatch，return join。
   - 任一 member 缺失或签名不兼容，报错并建议 narrowing 或 vref/interface。
3. 若 method 有 mutation effect，则写回 active member storage fact。

### 10.4 interface/vref

- `vref[T]` 是 dynamic boundary，TypeFlow 不能假设 actual concrete type，除非 `type()` / `isinstance` 能证明。
- `type[Interface]` static witness 调用返回可能 actual set，必须受 result storage bound 限制。
- associated type binding 必须 closed 后才能进入 runtime boundary。

## 11. ref、alias 与 mutation

### 11.1 Strong update 与 weak update

Strong update：

- local non-escaped binding。
- 当前路径唯一可写位置。

Weak update：

- escaped local。
- global。
- field。
- container element。
- ref/vref 传入未知函数。

Weak update 规则：

```text
new_value = old_value join assigned_value
version++
invalidate narrowing depending on old version
```

### 11.2 Narrowing invalidation

每个 narrowing fact 记录：

```python
NarrowingDependency(binding_id, version)
```

以下事件失效：

- 对同一 binding 赋值。
- 通过 ref 参数调用可能修改。
- 对对象字段写入。
- 容器元素写入。
- 调用未知 effect 函数。
- 捕获变量被 escaping closure 修改。

### 11.3 cref/ref/vref

- `cref[T]` 可保留更强 read-only fact。
- `ref[T]` 允许 mutation，调用边界要记录 write effect。
- `vref[T]` 只保留 interface surface 和 nullable fact。
- `uref` 基本是 unknown reference boundary。

## 12. match 与 pattern narrowing

### 12.1 Pattern kinds

需要覆盖 grammar：

- wildcard。
- tuple pattern。
- class pattern。
- type pattern。
- `as` binding。
- guard `if expr`。

### 12.2 算法

```text
subject_set = infer(subject)
remaining = subject_set
for case:
  matched = pattern_meet(remaining, pattern)
  case_env = bind pattern variables
  if guard:
    true_env, false_env = refine guard
    case_out = analyze body true_env
    remaining = remaining updated with false_env residual
  else:
    case_out = analyze body case_env
    remaining -= matched
join case_outs
if remaining not empty and no default:
  non-exhaustive diagnostic
```

### 12.3 Exhaustiveness

对 finite variant/enum-like set 可做 exhaustiveness。对 class/interface open world 默认不能证明 exhaustive，除非 sealed/closed surface。

## 13. try/except/finally

### 13.1 控制流

`try` 不是普通分支：

- try normal edge。
- try raise edge 到匹配 except。
- except normal edge。
- finally edge 总是执行。
- finally 可覆盖 pending return/break/continue/raise。

### 13.2 EffectSet

```python
EffectSet:
  raises: TypeSet
  returns: AbstractValue
  breaks: targets
  continues: targets
  mutates: set[Location]
  allocates
  drops
```

`raise`：

- 当前 normal env 变 unreachable。
- raised value 加入 exception effect。

`except E as e`：

- meet raised set with E。
- bind `e` 为 exception binding type。
- unmatched raise set 继续传播。

`finally`：

- 对所有 outgoing abrupt states 应用 finally body transfer。
- 如果 finally 产生新的 abrupt control，覆盖旧 control。

## 14. Policy 层

完整算法必须有 policy，不要把语言选择写死。

```python
TypeFlowPolicy:
  implicit_local_variant: allow | suggest | reject
  implicit_return_variant: allow | suggest | reject
  implicit_field_variant: allow | suggest | reject
  implicit_global_variant: allow | suggest | reject
  max_variant_members: int
  max_union_combinations: int
  unknown_external_calls: strict | allow
  allow_top_at_boundary: bool
```

`unknown_external_calls=allow` 表示允许未知外部调用边界继续分析：
调用返回值标记为 unknown/top；作为表达式语句调用时，实参对象按保守
escape 处理，清除依赖非逃逸对象身份的字段精度。

当前 Cy adapter 初始建议：

```text
local variant: suggest/reject according to current grammar
return variant: require explicit unless existing language changes
field/global variant: reject
```

研究模式：

```text
local variant: allow
return variant: allow
field/global variant: suggest
```

## 15. Diagnostics

每个类型事实必须带 origin。

```python
Origin:
  file
  line
  column
  node_id
  reason
  path_summary
```

典型错误：

- 分支合流推断出 variant，但 policy 要求显式 annotation。
- variant receiver 调用时某些成员缺方法。
- operator 对某些 type pair 无效。
- loop widening 变成 top。
- recursive return 不收敛。
- cross-module summary 缺失。
- narrowing 因 mutation 失效。

诊断必须输出“为什么”：

```text
x possible types:
  int64 from if branch at ...
  str from else branch at ...
Use `x: variant[int64, str]` before the branch, or narrow before use.
```

## 16. 验证计划

### 16.1 单元测试

按模块测试：

- `TypeKey`
- `TypeSet`
- `VariantFact`
- `AbstractValue.join`
- `TypeEnv.join`
- narrowing meet/subtract
- policy materialization
- call resolver query/result

### 16.2 语句级 golden tests

每个 grammar statement 至少一组：

- var decl。
- assign。
- if/elif/else。
- nested if。
- while。
- nested while。
- for。
- match。
- try/except/finally。
- return。
- raise。
- break/continue。
- nested function。

### 16.3 复杂控制流 stress tests

必须覆盖：

- if inside while。
- while inside if。
- match inside loop。
- try/finally inside loop。
- break/continue through nested try/finally。
- chained elif negative narrowing。
- repeated mutation invalidating narrowing。

### 16.4 递归 tests

- direct recursive return singleton。
- direct recursive return variant。
- mutual recursion。
- recursion with explicit return annotation。
- recursion that fails to converge and widens。
- recursive generic function。

### 16.5 跨模块 tests

- simple imported function summary。
- imported generic function specialization。
- imported class method call。
- imported global read。
- import cycle with mutually recursive functions。
- sidecar-only external summary。
- imported interface/vref witness bound。

### 16.6 Differential tests

当 HIR adapter 可用后：

- 对现有 Cy tests 运行当前 `TypeInferrer` 和 TypeFlow。
- 比较 expression resolved type。
- 对差异分类：
  - TypeFlow 更精确。
  - 当前实现更精确。
  - 语义策略不同。
  - bug。

### 16.7 Property tests

无需一开始引入外部库，可先写生成器：

- 随机生成嵌套 if/while 的小程序。
- 限制类型集合为 `int64`、`str`、`bool`、`NoneType`。
- 用解释器跑所有小输入枚举，收集真实 runtime type set。
- 检查 runtime type set 是 TypeFlow type set 的子集。

这能验证 soundness。

### 16.8 Termination tests

- loop type set 单调增长到阈值。
- recursive summary 单调增长。
- import cycle summary fixed point。
- generic specialization 数量阈值。
- nested branch exponential path 不爆炸。

## 17. 实现阶段

### Phase 0：修正原型方向

目标：

- 保持 `typeflow/` 独立。
- 写 README 或计划文档。
- 明确当前原型只覆盖最小子集。

完成标准：

- `python -m unittest tests.unit.test_typeflow` 通过。
- `cyc/` 下没有 typeflow 代码。

当前状态：已完成。`typeflow/` 为独立目录，核心单测已扩展到完整三件套。

### Phase 1：抽象域升级

实现：

- `TypeKey`
- `TypeSet` with bounded top
- `Policy`
- `Diagnostic`
- `Origin`
- 完整 `VariantFact`

测试：

- lattice algebra tests。
- variant tag tests。
- policy materialization tests。

当前状态：已完成主干。`TypeKey`、bounded `TypeSet.top(bound)`、variant storage/current tag、policy 和 origin/diagnostic 已在单测与 fixture 中覆盖。

### Phase 2：完整结构化控制流

实现：

- `elif`
- `break/continue`
- `for`
- `match`
- `try/except/finally`

当前状态：已完成主干。CFG/worklist、循环不动点、异常边、`finally` abrupt-flow、`match`、静态分支剪枝、嵌套控制流 stress/property-style coverage 已落地。
- bool short-circuit
- ternary

先不必构建真实 CFG，但内部结果必须能表达 abrupt control。

测试：

- 语句级 golden tests。
- nested control flow tests。

### Phase 3：CFG 和 worklist

实现：

- CFG builder。
- block transfer。
- edge refinement。
- loop header widening。
- abrupt edges。

测试：

- CFG snapshot tests。
- structured analyzer 与 CFG analyzer 对小程序结果一致。

### Phase 4：函数 summary 与递归

实现：

- `FunctionSummary`
- call shape。
- recursive placeholder。
- SCC solver。
- lambda/closure capture shape。

测试：

- direct recursion。
- mutual recursion。
- recursive variant returns。
- closure capture mutation。

### Phase 5：calls/classes/generics

实现：

- `CallResolverPort`。
- basic overload resolver。
- operator resolver。
- generic mapping solver。
- class field/method summary。
- variant member-wise method dispatch。

测试：

- overload ambiguity。
- generic inference conflict。
- class method on variant。
- field access on TypeSet。

### Phase 6：module graph

实现：

- `ModuleSummary`：已实现只读摘要 API，可暴露 initialized module env、imports、globals、已求解 module-scoped function summaries。
- import graph：已实现独立模型中的显式 import、namespace alias、from-import alias、wildcard import 与歧义诊断。
- module SCC：已支持 summary-only 跨模块递归固定点；涉及 global initializer 执行的 import cycle 仍保守拒绝。
- exported function/class/global summaries：函数、class/interface/type alias/global 的独立模型可见性已覆盖；完整导出清单/ABI 物料化仍待 Cy 接入层实现。
- sidecar-only external summary stub：已支持 declared signature/effect stub；仍需接 Cy 的实际 sidecar/loader 格式。

测试：

- import cycle。
- cross-module recursive calls。
- imported generic specialization。
- imported interface bound。

### Phase 7：Cy HIR adapter

实现：

- HIR node -> TypeFlow model/CFG。
- HIR Type -> TypeKey。
- TypeFlow result -> optional HIR annotations。
- current `_resolve_type` / `_check_assignable` bridge。

测试：

- read-only analysis on existing Cy integration tests。
- no mutation to HIR in report mode。

### Phase 8：Differential and migration

实现：

- compare current TypeInferrer vs TypeFlow：已实现 `typeflow.differential` 与
  semantic-HIR report-mode CLI，可在不修改 HIR 的情况下比较 current
  `resolved_type` 和 TypeFlow return result。
- executable report gate：已支持目录/路径列表批量、per-file timeout、
  bug/failure 退出码、`--allow-load-failure` 白名单、以及
  `--python-test-corpus` 从 Python integration 测试抽取正向嵌入 Cy
  语料，用于把当前 Cy 语义加载器已知拒绝的样例、integration 正向语料、
  和 TypeFlow 推断缺口区分开。
- config gate。
- progressively route selected inference tasks through TypeFlow。

测试：

- full existing source batches in report mode：`examples/` 和
  `tests/integration/test_tuple_integration.py` 嵌入正向语料已可用 strict
  report gate 验证；剩余 integration corpus 仍需接入。
- selected semantics in enforcement mode。

## 18. 风险与决策点

### 18.1 隐式 variant 是否改变语言

这是最大语言决策。算法可以支持，但 Cy 当前规则拒绝普通分支自动 storage variant。建议：

- 研究模式允许。
- 生产 Cy 初期只给 diagnostic suggestion。
- 若未来接受新规则，再打开 materialization。

### 18.2 精度 vs 性能

高精度路径敏感会爆炸。策略：

- block-level join。
- limited path conditions。
- bounded TypeSet。
- union combination threshold。
- summary caching。

### 18.3 ref/alias soundness

必须保守。宁可失去 narrowing，也不能错误保留具体类型。

### 18.4 跨模块 world assumption

对于 source 可见模块可 closed-world 分析；对于 sidecar/external 只能按 declared/effect summary 保守。

## 19. 近期下一步

建议下一步直接进入 Phase 1 和 Phase 2：

1. 把当前 string type 改成 `TypeKey`。
2. 加 `Policy`，把隐式 variant 作为配置。
3. 加 `Diagnostic`/`Origin`。
4. 扩展 model 支持 `Elif`、`Break`、`Continue`、`For`、`Match`、`Raise`、`TryFinally`。
5. 把 block result 改成能携带 normal/break/continue/return/raise。
6. 为嵌套 if/loop/try 写 stress tests。

完成这些后，算法核心才算从“演示原型”进入“可继续完整化”的状态。
