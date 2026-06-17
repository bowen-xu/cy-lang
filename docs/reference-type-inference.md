# 旧项目类型推断机制参考

本文记录 `docs/reference-projects.md` 中两个旧项目归档的类型推断实现，供后续改造当前 `cyc` 编译器时参考。

旧项目路径：

- `/Users/bowenxu/Codes/cy-lang (old)/archive mar 27/cy-lang`
- `/Users/bowenxu/Codes/cy-lang (old)/archive apr 30/cy-lang`

这两个版本体现了同一套目标在不同阶段的实现方式：

- 3 月版本：集中式 `IRTypeInfer` pass，带全局 `TypeInferState`、函数状态机、返回占位符和约束求解。
- 4 月版本：语义检查器驱动，把推断拆到 `infer`、`checkers`、`instantiate`、`types.relations` 几层，调用点负责懒实例化。

当前 `cyc` 的实现更接近 4 月版本的模块化方向，但 3 月版本里一些“约束来源、占位符泄漏检查、阶段化状态更新”的工程经验仍然值得保留。

## 1. 总体演进

### 1.1 3 月版本的目标

3 月归档中 `cy/types/ir_infer/IMPLEMENTATION_PLAN.md` 明确写出了当时的目标：从 JIT/runtime dispatch 思路转向 AOT 静态类型系统。

核心方向是：

- 移除核心路径上的 JIT 分派。
- 移除隐式转换。
- 移除历史的 `object` fallback。
- 移除分支/循环里自动 widening 成 `object` 的行为。
- 将类型推断收敛为“赋值推断 + 冲突检查”。
- 不做 variant 的隐式编译期展开。
- 递归返回值使用编译期 `TypeVar` 占位符，而不是退回 `object`。
- 如果占位符无法解析或出现冲突，编译报错。

这个方向和当前 `cyc` 的显式 `variant[...]` / 静态 union constraint 分离原则是一致的：不要把推断失败自动解释成动态类型。

### 1.2 4 月版本的目标

4 月归档把实现拆成更清晰的语义阶段：

```text
CompilationGraph
  -> EntryRegistryBuilder
  -> collect class skeletons / globals / generic templates
  -> collect function signatures
  -> SemanticAnalyzer
  -> check class/function bodies
  -> InstantiationEngine handles lazy/generic specialization at call sites
```

它不再像 3 月版本那样维护一个大型 `TypeInferState`，而是：

- 在 `check_expr` 中就地给表达式定型。
- 在 `check_statements` 中维护局部 `env`。
- 在控制流中 snapshot/merge `env` 和未初始化变量集合。
- 对缺参数注解或缺返回注解的函数/方法注册为 lazy template。
- 调用点根据实参类型生成或复用 specialization。
- 泛型函数/类通过 substitution 克隆为具体实例。

4 月版本因此更像“语义检查 + 调用点专门化”，而不是“全程序约束求解”。

## 2. 3 月版本：`cy/types/ir_infer`

核心目录：

```text
cy/types/ir_infer/
  core.py
  state.py
  _infer_state_update.py
  _finalize.py
  block/
  expr/
  stmts/
```

### 2.1 主入口：`IRTypeInfer`

`core.py` 中的 `IRTypeInfer` 是 3 月版本类型推断的总入口。

主要职责：

- 拥有一个全局 `TypeInferState`。
- 初始化 root scope。
- 预注册模块级符号。
- 遍历顶层 IR 节点。
- 分派函数、泛型函数、类、泛型类、普通语句。
- 最后做跨模块 placeholder finalize。

主流程可以概括为：

```text
IRTypeInfer.infer(root, module)
  -> bind root Scope
  -> pre_register_module(root, module)
  -> state.module_context(module)
  -> skip import nodes
  -> infer top-level FuncDef / Class / GenericFunctionDef / GenericClass / stmt
  -> finalize_modules()
```

一个重要细节是 import 节点会在预注册阶段处理，真正推断顶层节点时跳过 import。这说明当时已经在尝试把“符号可见性”和“类型推断”分开。

### 2.2 全局状态：`TypeInferState`

`state.py` 是 3 月版本的中心状态容器。它不是只存“当前 env”，而是存了整个推断过程需要回看的所有信息。

重要字段类型包括：

- `FuncInferStatus`
  - `UNSEEN`
  - `IN_PROGRESS`
  - `DONE`
- `ConstraintOrigin`
  - 记录约束来自哪里，用于诊断。
- `EqConstraint`
  - 类型等式约束。
- `BinOpConstraint`
  - 二元运算约束。
- `UnaryOpConstraint`
  - 一元运算约束。
- `BoolOpConstraint`
  - 布尔运算约束。
- `FunctionConstraintContext`
  - 单个函数推断期间的局部约束上下文。
- `ModuleImportContext`
  - 模块导入关系和别名状态。

`TypeInferState` 里维护的信息大致分成几类：

| 类别 | 内容 |
| --- | --- |
| 类型变量 | 计数器、定义、scope stack、约束 |
| 函数状态 | return type、`UNSEEN/IN_PROGRESS/DONE`、return placeholder |
| 函数上下文 | 当前 constraint context stack、函数定义 registry、函数 key resolver |
| 类状态 | class attrs、属性类型 |
| 引用状态 | ref 参数、ref escape 追踪、参数顺序 |
| 模块状态 | global scope、module context、import alias/module/symbol map |
| 模板状态 | template cache stats |
| 控制流状态 | `in_loop` 等 |

其中最关键的是函数返回占位符：

```text
ensure_function_return_placeholder(FunctionKey)
  -> TypeVar("Ret@{function_name}")
```

递归或互递归调用在目标函数尚未完成推断时，会先使用 `Ret@...` 占位符。函数体推断结束后，再通过约束求解把 placeholder 绑定到具体类型。

### 2.3 Scope 与变量类型历史

3 月版本的 `Scope` 不只是一个 `name -> type` 字典。它还区分：

- 类型历史：某个符号曾经出现过的候选类型。
- 当前类型：控制流当前位置下符号的 current type。
- symbol state：声明、赋值、global/nonlocal 等状态。

这让它可以表达两种不同问题：

```text
这个变量历史上出现过哪些类型？
当前位置这个变量到底是什么类型？
```

这在分支合并和 `isinstance` narrowing 中很有用，但也带来风险：如果把历史类型自动解释成存储类型，就容易回到“隐式 object/variant widening”。3 月版本后期已经在代码注释和错误逻辑里朝严格静态方向修正。

### 2.4 阶段化状态更新：`InferStateUpdate`

`_infer_state_update.py` 提供了一个很值得借鉴的模式：先计算更新，再统一提交。

`InferStateUpdate` 可以包含：

- scope symbol 更新。
- 类型历史 snapshot 替换。
- current type snapshot 替换。
- call-specific `resolved_type`。
- call-specific `expected_arg_types`。
- unresolved recursive call 的 `placeholder_key`。

应用函数：

```text
apply_infer_state_update(state, scope, update, expr=None)
```

它的意义是：

- 推断表达式时不要到处直接改 scope。
- 把“推导出的结果”和“写入编译器状态”分成两个动作。
- 如果调用返回值还没解析，但有 `placeholder_key`，统一在提交阶段 materialize return placeholder。
- 同时把 `expr.type`、`expr.expected_arg_types` 等 AST/IR 注解写好。

这个模式对当前 `cyc` 也有参考价值，尤其是调用解析、分支合并和错误恢复区域。它能降低“半途写入状态后又发现失败”的问题。

### 2.5 函数推断状态机

`block/_func_def.py` 的 `infer_func` 是 3 月版本最核心的函数。

大致流程：

```text
infer_func(func)
  -> build FunctionKey
  -> if DONE: reuse existing scope/return
  -> if IN_PROGRESS: return existing scope/placeholder
  -> initialize function scope
  -> status = IN_PROGRESS
  -> create Ret@... placeholder
  -> enter function constraint context
  -> initialize closure scope
  -> resolve/register parameters
  -> infer all statements
  -> collect return types
  -> add EqConstraint(placeholder == each return type)
  -> solve_function_return_constraints()
  -> check declared return annotation if any
  -> reject unresolved TypeVar
  -> apply placeholder bindings
  -> record final return type
  -> annotate callable type in parent scope
  -> status = DONE
```

异常时会清掉 constraint context，并把状态恢复到 `UNSEEN`，避免一个失败推断污染后续过程。

这个状态机解决的是递归问题：

- 第一次看到函数，状态从 `UNSEEN` 到 `IN_PROGRESS`。
- 函数体里递归调用自己时，不重新进入函数体，而是拿 `Ret@...`。
- 函数体结束后，把所有 return 约束到 placeholder 上。
- 求解成功后，把 placeholder 替换成具体返回类型。

它比简单的“遇到递归就 object”更严格，也更适合 AOT 编译。

### 2.6 返回值收集

`stmts/_return.py` 的 `infer_return_stmt` 做几件事：

- `return` 无值时返回 `NoneType`。
- 有值时调用表达式推断。
- 如果返回的是符号，会根据 nonlocal/global scope 找当前绑定类型。
- 如果返回函数值，并且有 declared `Callable`，会检查 callable arity。

函数级别再统一收集所有 return type，并与 `Ret@...` placeholder 建等式约束。

3 月版本的设计意图是：return 本身不立刻决定函数最终返回类型，函数结束时再统一收敛。

### 2.7 约束求解器

`block/_constraint_solver.py` 是一个小型 union-find/规则求解器。

它处理：

- 类型等式。
- 二元运算。
- 一元运算。
- bool op。

关键行为：

- `_bind` 会拒绝两个不同 concrete type 的绑定，并报 `[E-INFER-CONSTRAINT-CONFLICT]`。
- 二元运算会先尝试 concrete rule。
- 如果结果已知、某个操作数未知，会尝试反推出缺失类型。
- class magic method 优先于 primitive basic rules。
- bool op 可能把多个分支结果收集成 variant。

这里最值得借鉴的是 `ConstraintOrigin`。它让冲突错误可以指出：

```text
哪个 return / 哪个表达式 / 哪个二元运算制造了冲突
```

当前如果要加强类型推断诊断，约束来源对象比临时拼字符串更稳。

### 2.8 表达式推断

`expr/_expr.py` 是表达式分发入口。

字面量规则：

| IR 节点 | 类型 |
| --- | --- |
| `IntLiteral` | `int64` |
| `FloatLiteral` | `float` |
| `StringLiteral` | `str` |
| `BoolLiteral` | `bool` |
| `NoneLiteral` | `NoneType` |

它分发到：

- symbol
- attribute
- binary op
- unary op
- bool op
- function call
- tuple
- unpack
- tuple static subscript

不支持的表达式报 `[E-INFER-STATIC-TYPE-REQUIRED]`。

3 月版本的基本原则是：表达式必须能静态定型，不能定型时不要静默退回动态类型。

### 2.9 二元运算推断

`expr/_binop.py` 的注释很能代表当时的规则：

1. variant 必须能解析到单一类型或 current type。
2. strict static mode 下 `object` 操作数非法。
3. class magic method 可以提供运算规则。
4. `TypeVar` 操作生成新的表达式 TypeVar 和二元运算约束。
5. primitive 运算走 basic rules。
6. 其他情况报编译期错误。

它还特意禁止 `== None` / `!= None`，要求用 `is None`，错误码为 `[E-NONE-COMPARE]`。

需要注意：3 月旧代码里仍有一些历史遗留路径会对 unresolved variant 做保留/合并。这和后来的严格方向不完全一致。参考时应采纳 strict static 的部分，不要采纳隐式 variant widening。

### 2.10 赋值推断

`stmts/_assignment.py` 负责普通赋值和属性赋值。

主要规则：

- 先推断右侧 value type。
- 禁止把 template type name 当值赋给变量。
- 如果目标已有类型，检查 assignability。
- 如果给变量保存 template callable，要求显式 `Callable[[...], R]` 注解。
- 解析赋值目标属于 local/global/nonlocal 哪个 scope。
- 第一次 local 赋值时注册声明。
- global 变量必须声明且具体；union/object globalvar 被禁止。
- 使用 `InferStateUpdate` 提交 scope 更新。
- 属性赋值会记录 class attrs。
- ref 参数逃逸会在赋值中被追踪。

它体现了 3 月版本的一个重要原则：局部变量可以从 initializer 推断；跨作用域、全局、callable escape 等边界必须更显式。

### 2.11 分支与 narrowing

`stmts/_branch.py` 的分支处理方式：

```text
snapshot base scope
for each branch:
  restore branch input scope
  apply condition narrowing if any
  infer branch body
  collect branch snapshot
merge branch snapshots
```

`isinstance(x, T)` 会在 then 分支把 `x` 收窄为 `T`，else 分支保留剩余成员。如果没有剩余类型，报 `[E-ISINSTANCE-UNREACHABLE]`。

严格静态方向下，分支合并不会再默默 widening 成 `object`。如果分支后继续使用一个 divergent current type，应该报 `[E-BRANCH-TYPE-CONFLICT]`。

这是当前实现也应该坚持的边界：控制流 narrowing 可以改变 current type，但不能凭空改变变量的声明/存储类型。

### 2.12 调用推断

`expr/_funccall.py` 和 `expr/_funccall_resolve.py` 负责调用。

流程大致是：

```text
infer callee expression
infer argument expressions
collect args' current_symbol_type
build CallInferContext
dispatch by callee shape
```

支持的调用类型包括：

- builtin
- class method signature
- symbol `Callable`
- symbol `Variant` callable
- constructor
- ptr call
- attribute callable method
- ref escape fallback

`_funccall_resolve.py` 中有共享返回策略：

- 如果本地 callee 未推断，触发 `infer_func`。
- 如果 callee 正在 `IN_PROGRESS`，返回 placeholder key。
- imported/builtin/callable fallback 各自解析。
- placeholder materialization 延迟到 `apply_infer_state_update`。

这个设计避免了 call resolver 直接改太多状态，也让递归调用只拿到一个明确的 placeholder。

### 2.13 跨模块 finalize

`_finalize.py` 在所有模块推断后处理 placeholder 泄漏。

主要做法：

- 建立 `Ret@...` placeholder 到 concrete return type 的映射。
- 遍历 node fields：
  - `type`
  - `current_symbol_type`
  - `variant_type`
- 遍历 function return/params。
- 遍历 scope symbol/current types。
- 替换所有已解析 placeholder。
- 扫描是否仍有 `Ret@...` 或 `E@...`。
- 如果仍有泄漏，报 `[E-INFER-UNRESOLVED-TYPEVAR]`。

这是 3 月版本非常值得保留的一点：推断结束时必须有“无未知占位符泄漏”的硬检查。否则后端会面对半解析类型，错误会变得更隐蔽。

### 2.14 3 月版本的小结

优点：

- 对递归返回推断有清晰状态机。
- placeholder 比 `object` fallback 更严格。
- constraint origin 有利于诊断。
- 分支 snapshot/merge 模型清晰。
- staged update 降低状态污染。
- finalize leak check 能保护后端。

风险：

- 全局状态很重，调试成本高。
- Scope 同时存历史类型和 current type，边界容易混。
- 部分历史路径仍可能把多类型情况保留成 variant/object。
- 约束求解器范围有限，但容易被误用成“全局推断系统”。
- 跨模块 placeholder finalize 复杂，和模块加载/增量编译结合困难。

## 3. 4 月版本：`compiler/sema`

4 月版本重构后的核心目录：

```text
compiler/sema/
  analyzer.py
  infer/
    engine.py
    model.py
    returns.py
    calls.py
    signatures.py
  checkers/
    expr_checker.py
    stmt_checker.py
    function_checker.py
    class_checker.py
  instantiate/
    engine.py
    lazy.py
    generic.py
    substituter.py
    validator.py
  support/
    context.py
    control_flow.py
    builtins.py

compiler/types/
  relations.py

compiler/entries/
  builder.py
  collector.py
  registry.py
  model.py
```

### 3.1 分层结构

4 月版本把职责拆得更清楚：

| 层 | 主要职责 |
| --- | --- |
| `entries` | 收集声明、类骨架、函数入口、模块入口、specialization record |
| `sema.analyzer` | 组织全项目语义检查顺序 |
| `sema.infer` | 返回值推断、签名构建、调用参数反推 |
| `sema.checkers` | 表达式、语句、函数、类的语义检查 |
| `sema.instantiate` | lazy function/method、local function/lambda、generic class/function 特化 |
| `types.relations` | assignability、join、variant flatten、fully resolved 判断 |

这比 3 月版本更适合长期维护。

### 3.2 入口收集

`entries/builder.py` 先从 `CompilationGraph` 中按 compilation unit 顺序收集语句：

- module globals
- classes
- functions
- generic functions
- generic classes

然后调用 `entries/collector.py`：

- `collect_class_skeletons`
  - 先建立所有 class name 到 `ClassSig` 的骨架。
  - 内置异常类也作为 class skeleton 注册。
- `collect_module_global_names`
  - 收集函数、类、泛型、模块变量名。
- `collect_module_global_types`
  - 为简单全局赋值推断初始类型。
- `collect_generic_templates`
  - 保存泛型函数/类模板。
- `collect_function_sigs`
  - 对非 lazy 顶层函数构建 signature。
  - 对缺参数注解或缺返回注解的非 `main` 函数注册 lazy template。

重要规则：

```text
func_needs_lazy_inference(func)
  = has missing parameter annotation
    or return_annotation is None
```

顶层函数如果需要 lazy inference 且有参数，就不会马上生成普通签名，而是推迟到调用点。

### 3.3 `SemanticAnalyzer`

`sema/analyzer.py` 的流程：

```text
EntryRegistryBuilder(...).build()
analyze_type_dependencies(registry)
resolve_program_entry(path)

functions = {}
resolver = InstantiationEngine(registry, functions)
ctx = TypingContext(..., instantiation_manager=resolver)

functions.update(registry.collect_function_sigs(resolver=resolver))

for unit in compilation order:
  check classes
  check non-lazy functions

registry.functions = functions
```

class 会先按继承关系确保 base class 已检查。lazy function 在普通检查阶段会跳过，等调用点触发。

这版架构的关键点是 `InstantiationEngine` 被放进 `TypingContext`，表达式检查器遇到 lazy/generic 调用时，可以回调 resolver 生成 concrete entity。

### 3.4 `InferenceEngine` facade

`sema/infer/engine.py` 中的 `InferenceEngine` 很薄：

```text
infer_return_type(request)
infer_lazy_return_type(request)
resolve_call_param_types(func, arg_types)
build_top_signature(func)
build_local_signature(func)
```

真正逻辑分别在：

- `returns.py`
- `calls.py`
- `signatures.py`

这是一个不错的 API 边界：外部只知道“我要推返回类型 / 构建签名 / 从实参推参数”，不用依赖具体 checker 实现。

### 3.5 类型关系：`compiler/types/relations.py`

4 月版本把通用类型关系抽了出来：

- `variant_members`
  - `VariantType` 和 `ObjectType` 都展开成成员列表。
- `dedupe_types`
  - 保序去重。
- `join_types`
  - flatten variant/object。
  - 忽略 `__never__`。
  - 忽略 `__unknown__`，除非没有其他结果。
  - 多个不同类型合成 `VariantType`。
- `is_assignable`
  - unknown 双向兼容。
  - 同类型兼容。
  - callable/method 参数近似不变，返回类型双向检查。
  - `RefType` expected 可以接收 inner actual。
  - `VariantType` expected 接收成员或子集 variant。
  - `ObjectType` expected 接收同成员 object 或成员。
- `is_fully_resolved_type`
  - 递归检查 ref/ptr/array/variant/object/callable/method 中是否还有 unknown。

值得注意的是，4 月版本仍有 `ObjectType` 与 `VariantType` 在关系层相近的历史设计。迁移到当前 `cyc` 时要谨慎：当前语义里 `variant[...]` 是显式存储类型，函数参数里的 `A | B` 是静态 union constraint，不能简单沿用 `ObjectType` 兼容逻辑。

### 3.6 返回值推断

`sema/infer/returns.py` 提供两个核心入口：

```text
infer_function_return_type(...)
infer_lazy_return_type(...)
```

普通函数返回推断：

```text
infer_function_return_type(func, param_types, env...)
  -> build env from outer_env + module_globals_env + current_class self + params
  -> infer_returns_from_statements(func.stmts, env, ...)
  -> no returns => NoneType
  -> join_types(returns)
```

`infer_returns_from_statements` 会遍历语句：

- `AnnAssign`
  - 有 annotation 时把变量加入 env。
  - 无 initializer 时加入 `uninitialized_names`。
- `Assignment`
  - 首次赋值时把 value type 放进 env。
- `Return`
  - 收集 value type。
  - unresolved callable/method return 会降成 `UNKNOWN`。
- `Branch`
  - snapshot flow。
  - 按 condition narrowing 得到 true/false env。
  - 递归收集每个分支 return。
  - merge branch flow。
- `While` / `For`
  - 检查条件或 iterable。
  - body/else 分别收集 return。
  - 合并未初始化变量集合。
- `TryExcept`
  - 分别收集 try body 和 handler body 的 return。
  - 合并异常变量和未初始化集合。

返回类型最终通过 `join_types` 合并。因此 4 月版本会把多种 return type 合并成 `VariantType`。这在当前 `cyc` 中要谨慎使用：只有函数返回位置允许显式 variant/union 语义时才能这样做，否则应该报冲突或要求注解。

### 3.7 Lazy return 固定点

`infer_lazy_return_type` 专门用于 lazy function/method。

流程：

```text
if return_annotation exists:
  use annotation
else:
  current = UNKNOWN
  repeat up to 12:
    if function already in functions:
      temporarily set its signature return to current
    inferred = infer_function_return_type(...)
    if inferred == current:
      break
    current = inferred
  if current == UNKNOWN:
    error
```

这个固定点策略解决递归/互递归的一部分问题：

- 先让函数签名返回 `UNKNOWN`。
- 函数体里递归调用看到当前 provisional return。
- 每轮根据 body 重新推返回。
- 收敛后得到 concrete return。

和 3 月版本相比：

- 3 月：显式 `Ret@...` TypeVar placeholder + constraint solver。
- 4 月：`UNKNOWN` provisional signature + 最多 12 轮固定点。

3 月更严格、更可诊断；4 月实现更简单，但 `UNKNOWN` 如果泄漏，需要额外的 fully-resolved 检查兜住。

### 3.8 调用参数反推

`sema/infer/calls.py` 的 `resolve_call_param_types` 根据实参类型补齐函数参数类型。

规则：

- 实参数量必须等于形参数量。
- 默认参数不支持。
- 如果参数是 `ref`，实际类型必须是 `RefType`。
- 无注解参数使用 actual type。
- 有注解参数使用 annotation，并检查 `is_assignable(expected, actual)`。

这就是 4 月版本的“参数推断”核心：

```text
def f(x):
  ...

f(1)
```

调用点把 `x` 推成 `int64`。

如果后续同一个 non-specialized local function 用不同参数类型调用，会报冲突；如果是 lazy top-level function，则会按 arg types 生成专门化函数名。

### 3.9 签名构建

`sema/infer/signatures.py` 负责：

- `build_top_function_sig`
- `build_local_function_sig`
- `expect_main_signature`

规则：

- 当前阶段要求普通 top/local function 参数有显式注解，除非该函数被 lazy 机制接管。
- 默认参数不支持。
- 如果没有返回注解，使用 `infer_function_return_type`。
- callable/method 返回必须 fully resolved。
- `RefType` 返回不支持。
- `main` 必须无参数且返回 `int64`。

它把“能直接静态检查的函数”和“需要调用点推断的函数”分开。

### 3.10 表达式检查

`checkers/expr_checker.py` 是 4 月版本表达式定型入口。

核心类型常量：

```text
INT64 = AtomicType("int64")
BOOL = AtomicType("bool")
STR = AtomicType("str")
NONE = AtomicType("NoneType")
UNKNOWN = AtomicType("__unknown__")
NEVER = AtomicType("__never__")
```

支持的表达式类型包括：

- literals
- symbol
- unary op
- binary `Sum`
- compare
- attribute
- subscript
- function call
- lambda

字面量规则：

| 表达式 | 类型 |
| --- | --- |
| `IntLiteral` | `int64` |
| `StringLiteral` | `str` |
| `BoolLiteral` | `bool` |

符号规则：

- 如果 env 有名字，使用 env 类型。
- 如果类型是 `RefType`，表达式类型为 inner，同时记录 `binding_type`。
- 如果 env 无名字但 functions 有函数签名，生成 `CallableType`。
- 如果 resolver 有 lazy function，生成参数和返回都是 `UNKNOWN` 的 `CallableType`。
- 否则报 `[E-NAME-UNDEFINED]`。

运算规则相对保守：

- unary `+`/`-` 只接受 `int64` 或 `UNKNOWN`。
- `+`/`-`/`*` 只接受 `int64` 或 `UNKNOWN`。
- compare 除 `type(x) is T` 外，只接受 int64 比较。

方法和属性规则：

- class receiver 查字段或方法。
- ptr/ref class receiver 可以自动视为 class receiver。
- variant/object receiver 会遍历候选 class。
- 动态方法要求所有候选方法签名一致。
- 动态字段返回各候选字段类型的 join。

调用规则：

- builtin/ref/ptr/array/object 特判。
- `GenericFunc[T](...)` 或可推断泛型函数调用会进入 generic resolver。
- lazy function 调用会进入 lazy resolver。
- local callable 如果带 unknown callee id/name，会触发 lazy local/top-level 推断。
- class constructor 可能触发 lazy `__init__` 推断。
- 普通函数调用按 signature 检查参数。

### 3.11 语句检查与控制流

`checkers/stmt_checker.py` 维护局部 `env: dict[str, Type]` 和 `uninitialized_names`。

赋值规则：

- `AnnAssign`
  - annotation 必须存在。
  - 如果无 initializer，变量进入 uninitialized。
  - 如果有 initializer，检查 assignability。
  - callable escape 必须 fully resolved。
- 普通 `Assignment`
  - 首次赋值把 value type 写入 env。
  - 已有类型则检查 assignability。
  - `RefType` 变量赋值检查 inner。
  - attribute/subscript 赋值查字段或 `__setitem__`。

return 规则：

- `__init__` 不允许返回值。
- `return` 无值只能用于 `NoneType` 或包含 `NoneType` 的 variant。
- 返回值必须 assignable 到函数 return type。
- callable escape 必须 fully resolved。

控制流规则：

- `Branch`
  - 使用 `narrow_envs_from_condition`。
  - 支持 `isinstance(x, T)` 和 `type(x) is T` narrowing。
  - merge branch env。
- `While`
  - 条件必须 bool。
  - body env 更新回已有变量。
  - 合并 loop/else 的 uninitialized。
- `For`
  - `range(...)` 目标是 `int64`。
  - 其他 iterable 要求 `__iter__` / `__next__`。
- `TryExcept`
  - handler exception type 必须是内置 Exception 子类。
  - 合并 try/handler flow。

`support/control_flow.py` 把 snapshot/merge/apply 独立出来：

- `snapshot_flow`
- `merge_branch_flow`
- `merge_loop_uninitialized`
- `merge_try_flow`
- `update_existing_env`
- `apply_flow_state`

这层抽象比 3 月版本更轻，也更容易复用。

### 3.12 函数检查

`checkers/function_checker.py` 提供：

- `func_has_missing_param_annotations`
- `func_needs_lazy_inference`
- `apply_param_types_to_func`
- `check_nested_function_with_sig`
- `check_nested_function`
- `check_function`

关键边界：

- 如果嵌套函数需要 lazy inference，会注册 local function template，并在 env 中放入 `CallableType([UNKNOWN...], UNKNOWN, callee_id=...)`。
- 如果嵌套函数不需要 lazy inference，就先构建 local signature，再检查函数体。
- top-level `check_function` 使用已收集的 `FunctionSig`，把参数类型写回 IR symbol。

这个设计把“函数体是否合法”与“函数签名怎么来”分开。

### 3.13 类检查

`checkers/class_checker.py` 提供：

- base class 解析。
- inherited fields/methods 合并。
- by-value class dependency cycle 检查。
- method signature 构建。
- method body 检查。
- lazy method template 注册。

规则要点：

- method 第一参数必须是 plain `self`。
- `__init__` 返回内部标记 `AtomicType("__init__")`。
- `__deinit__` 返回 `NoneType`。
- `__copy__` 必须返回当前 class type。
- `__init__` 可以作为字段首次引入位置。
- 缺参数注解或缺返回注解的方法会注册 lazy method template。

### 3.14 Lazy 实例化

`sema/instantiate/lazy.py` 是 4 月版本类型推断最重要的增量机制。

它支持三类 lazy：

1. top-level lazy function
2. lazy method
3. local function / lambda template

#### 3.14.1 Top-level lazy function

`resolve_lazy_function_call(name, args, env, ...)`：

```text
arg_types = check_expr(args)
key = (name, arg_types)
if cache hit:
  return cached specialized function

template = lazy_functions[name]
specialized_name = mangle_specialized_name(name, arg_types)
cache key -> specialized_name
clone template
register concrete function node
param_types = resolve_call_param_types(concrete_func, arg_types)
apply param types
functions[specialized_name] = FunctionSig(..., UNKNOWN)
ret = infer_lazy_return_type(...)
functions[specialized_name] = final FunctionSig(..., ret)
validate_specialized_function(concrete_func)
record status: inferred -> checked -> lowering_ready
```

递归支持依赖这一步：

- 在真正推返回前，先把 `specialized_name` 放进 `functions`，return 是 `UNKNOWN`。
- 函数体里递归调用可以看到这个 provisional signature。
- 固定点收敛后替换成 final signature。

#### 3.14.2 Lazy method

`resolve_lazy_method_call(class_name, method_name, args, ...)`：

- 先检查 class 里是否已有非 provisional method sig。
- 如果已有且参数类型冲突，报 `[E-INFER-METHOD-CONFLICT]`。
- 否则从实际 args 推 param types。
- `__init__` 返回 `AtomicType("__init__")`。
- 其他 method 使用 `infer_lazy_return_type`。
- 写回 `cls.methods[method_name]`。
- 验证 specialized method。
- specialization record 进入 `lowering_ready`。

method 没像 top-level function 那样按参数类型生成多个 lowered name，而是更像“一个 lazy method 被首次使用后固定签名”。这对支持方法多态不够，但实现简单。

#### 3.14.3 Local function / lambda

local function template 存在 `LocalFunctionTemplate` 中：

```text
func
outer_env
current_class
module_globals_env
origin_expr
cached_sig
cached_arg_types
```

`resolve_lazy_local_function_call`：

- 根据 args 得到 arg_types。
- 如果已经 cached，要求 arg_types 完全一致，否则报 `[E-INFER-LOCAL-CONFLICT]`。
- 推参数类型。
- 推 lazy return。
- finalize local function。
- 如果 template 来自 lambda，把推断后的 callable type 和 typed lambda func 写回原 lambda。

local function/lambda 因为捕获 outer env，所以没有像 top-level 那样任意多 specialization，而是固定一次签名。

### 3.15 泛型实例化

`sema/instantiate/generic.py` 负责泛型函数和类。

泛型函数：

- `_generic_function_sig` 把 type params 变成带 constraint 的 `TypeVar`。
- 泛型函数参数必须有注解。
- 泛型函数必须显式声明返回类型。
- 调用时如果有显式类型参数，检查 arity。
- 如果没有显式类型参数，从 expected parameter type 和 actual argument type 中推 mapping。
- mapping 不完整时报 `[E-GENERIC-INFER]`，要求显式类型参数。
- 检查 constraint：
  - variant constraint 要求 actual 是成员。
  - 非 object constraint 要求 actual 等于 constraint。
- `ensure_generic_function` 克隆模板、替换类型、注册 concrete function、检查 body。

泛型类：

- annotation 中遇到 generic class 会调用 `resolve_generic_class_annotation`。
- constructor 调用中遇到 `GenericClass[T](...)` 会先 `ensure_generic_class`。
- `ensure_generic_class` 克隆 class body、替换类型参数、注册 concrete class、检查 class。
- generic base class 也会在 substitution 后解析。

### 3.16 类型替换与泛型参数反推

`sema/instantiate/substituter.py` 负责：

- `Type` -> annotation node。
- 类型中的 TypeVar 替换。
- IR 节点中的 TypeVarExpr/Symbol annotation 替换。
- annotation node -> Type。
- 从 `expected` 和 `actual` 推 type parameter mapping。

`infer_type_mapping(expected, actual, mapping)` 支持：

- `TypeVar`
- `RefType`
- `PtrType`
- generic `ClassType` 的 template args

如果同一个 type param 被推成两个不同类型，抛出：

```text
type parameter 'T' inferred as both X and Y
```

然后上层包装成 `[E-GENERIC-INFER]`。

### 3.17 SpecializationRecord

`entries/model.py` 中有 `SpecializationRecord`：

```text
declared -> inferred -> checked -> lowering_ready
```

`advance()` 禁止状态倒退。

lazy/generic 实例化时会把 concrete node、signature、status 写进 owner entry。这个记录对后端很有帮助，因为 lowering 可以只消费 `lowering_ready` 的 specialization。

当前 `cyc` 如果要做更强的缓存、增量编译或跨模块实例化，这种 record 很值得保留。

### 3.18 4 月版本测试覆盖

4 月归档中 issue5 测试覆盖了：

- function parameter inference
- method parameter inference
- nested function parameter inference
- recursive inference
- mutual recursive inference
- inferred return mismatch rejection
- MIR 中包含 specialized calls
- E2E build/run 输出正确

对应文件包括：

- `tests/sema/test_issue5_type_inference_sema.py`
- `tests/e2e/test_issue5_type_inference_build_run.py`
- `tests/mir/test_issue5_type_inference_mir.py`

这说明 4 月版本的推断重点不是“任意局部变量复杂约束求解”，而是“调用点参数推断 + lazy specialization + 递归返回收敛”。

## 4. 两个旧版本的对照

| 维度 | 3 月版本 | 4 月版本 |
| --- | --- | --- |
| 总体风格 | 集中式 inference pass | 语义 checker + instantiation |
| 主状态 | `TypeInferState` | `TypingContext` + local env + registry |
| 递归返回 | `Ret@...` TypeVar placeholder | `UNKNOWN` provisional signature + 固定点 |
| 约束 | Eq/BinOp/Unary/BoolOp constraints | 基本无全局约束，局部规则检查 |
| 分支 | scope snapshot/merge，current type/history | env snapshot/merge，join types |
| 泛型 | 早期模板/cache 状态 | explicit instantiate engine |
| lazy 函数 | 函数状态机可触发未见 callee 推断 | 调用点生成 specialization |
| 错误诊断 | constraint origin 更强 | checker error 更直接 |
| finalize | 扫描 placeholder 泄漏 | fully resolved 检查，依赖各入口 |
| 后端衔接 | scope/node 上写类型 | specialization record 可指导 lowering |

一个简化理解：

```text
3 月版本：
  先把程序放进一个推断状态机里，遇到未知就建 placeholder，最后求解/替换/验证。

4 月版本：
  先建立声明索引，能直接检查的直接检查，不能直接检查的变成模板，调用点按实参生成具体实例。
```

## 5. 对当前 `cyc` 的参考价值

当前 `cyc` 已经有更完整的 HIR、NameResolver、TypeInferrer、Monomorphizer、MIR/LLVM 管线。旧项目不能直接搬代码，但可以吸收设计经验。

### 5.1 建议保留/迁移的设计

#### 阶段化状态更新

3 月版本的 `InferStateUpdate` 很适合迁移成当前 HIR 推断内部的小工具。

适用场景：

- 调用解析完成后再写 `resolved_type`。
- 分支 merge 完成后统一更新变量状态。
- overload/generic 尝试失败时不污染当前状态。
- 表达式推断需要同时写 expected arg types、coercion、resolved callee。

#### Placeholder 泄漏检查

无论当前实现用不用 `Ret@...`，都应该有最终验证：

- HIR 节点上不能残留 unknown/error/infer placeholder。
- 函数签名不能残留未解析泛型变量。
- variant/union/member type 不能残留未解析名字。
- MIR lowering 前应做一次强校验。

3 月版本 `_finalize.py` 的扫描思想值得迁移。

#### 约束来源

如果当前要加强错误信息，可以引入轻量 `TypeConstraintOrigin`：

- return statement line
- assignment target line
- call argument index
- binary operator line
- branch merge source
- generic type parameter source

这样类型冲突不只报“expected X got Y”，还能报“X 来自哪条约束，Y 来自哪条约束”。

#### 类型关系独立模块

4 月版本的 `compiler/types/relations.py` 是好方向。当前 `cyc` 也应尽量让：

- assignability
- equality/normalization
- variant member logic
- generic constraint satisfaction
- callable compatibility

集中在少数稳定模块里，而不是分散在每个表达式推断函数里。

#### Entry/specialization record

4 月版本的 `SpecializationRecord` 对后端和缓存有价值。

当前如果要继续加强单态化缓存、native cache、跨模块模板实例，可以记录：

- template owner
- type args / call-site inferred args
- lowered symbol
- HIR node
- inferred signature
- semantic check status
- MIR/LLVM lowering status
- object/cache artifact

#### Lazy local function 的捕获环境

4 月版本的 `LocalFunctionTemplate` 显式保存：

- `outer_env`
- `current_class`
- `module_globals_env`
- origin lambda expr

这对 ref-capture closure、lambda、嵌套函数推断尤其重要。当前 `cyc` 支持 ref-capture closure escape，更需要把捕获环境作为模板的一部分，而不是只存 AST node。

### 5.2 不建议沿用的设计

#### 不要恢复 `object` fallback

两个旧版本都有 `ObjectType` 或历史 object widening 的影子。当前语义应继续坚持：

- 推断不了就是错误。
- 需要动态边界时必须显式走 `vref[T]` / interface surface。
- 需要多成员存储时显式 `variant[...]`。

#### 不要让 branch join 自动生成存储 variant

4 月版本 `join_types` 会把多个分支 return/env 类型合并成 `VariantType`。这在旧项目里方便，但当前语言语义应区分：

- 变量声明类型。
- 当前 flow-narrowed type。
- 函数参数 static union constraint。
- 显式 storage `variant[...]`。

如果变量没有显式 variant 类型，分支后出现不同 concrete current type 应该倾向报错或要求注解。

#### 不要用 `UNKNOWN` 长期流动

4 月版本 lazy 固定点实现简单，但 `UNKNOWN` 是高风险哨兵。当前如果需要未知类型，最好使用有 owner/source 的 placeholder：

```text
ReturnPlaceholder(function_key)
ExprPlaceholder(expr_id, origin)
GenericInferenceVar(type_param, call_site)
```

这样比 `AtomicType("__unknown__")` 更容易定位泄漏。

#### 不要把 generic constraint 和 runtime variant 混为一谈

4 月版本 generic constraint 用 `VariantType` 表示“允许 T 属于这些类型”。当前语义里应明确：

- `A | B` 在泛型/参数约束位置是 static union constraint。
- `variant[A, B]` 是运行时存储表示。

内部实现可以共享 member set 工具，但类型节点/语义标记不要混用。

## 6. 可参考的实现蓝图

如果后续要在当前 `cyc` 中增强类型推断，可以考虑组合两个旧版本的优点：

```text
NameResolver
  -> TypeInferrer pass
     -> local expression inference
     -> explicit assignment checks
     -> flow current-type narrowing
     -> call-site overload/generic/lazy specialization
     -> lightweight placeholders for recursive/lazy returns
     -> final unresolved-type validation
  -> ConstEvaluator
  -> Monomorphizer
  -> TypeInferrer on generated instances
  -> MIR lowering
```

具体建议：

1. 保留当前 `TypeInferrer` 的模块化 mixin 架构。
2. 把类型关系继续集中到 `type_checks.py` 或更独立的 relations 模块。
3. 对递归/lazy 返回引入结构化 placeholder，而不是裸 unknown。
4. 每个 placeholder 必须带 origin 和 owner。
5. 函数推断状态至少保留 `UNSEEN/IN_PROGRESS/DONE`。
6. 调用点实例化应有 specialization record，便于后端和缓存识别。
7. 分支 merge 只 merge flow state，不隐式改变声明类型。
8. `isinstance`/`match` narrowing 只改变 current type。
9. 所有 callable/lambda escape 必须 fully resolved。
10. MIR lowering 前做 unresolved type/placeholder leak check。

## 7. 诊断策略建议

旧项目里值得保留的错误边界：

| 场景 | 建议错误 |
| --- | --- |
| return 类型冲突 | 标出所有冲突 return origin |
| 递归返回无法收敛 | 标出递归函数 key 和占位符 |
| 分支后变量 current type 不一致 | 要求显式 variant 或重构控制流 |
| generic type param 推断成多个类型 | 标出每个实参位置 |
| callable/lambda escape 未完全解析 | 要求显式 `Callable` 注解 |
| lazy local function 被不同 arg types 调用 | 报 local inference conflict |
| placeholder 泄漏到 lowering | 编译器内部错误或前端类型错误 |

3 月版本的 `ConstraintOrigin` 和 4 月版本的 `CheckError(path, line)` 可以合并成当前更强的诊断对象。

## 8. 文件索引

3 月归档重点文件：

- `cy/types/ir_infer/IMPLEMENTATION_PLAN.md`
- `cy/types/ir_infer/core.py`
- `cy/types/ir_infer/state.py`
- `cy/types/ir_infer/_infer_state_update.py`
- `cy/types/ir_infer/_finalize.py`
- `cy/types/ir_infer/block/_func_def.py`
- `cy/types/ir_infer/block/_constraint_solver.py`
- `cy/types/ir_infer/expr/_expr.py`
- `cy/types/ir_infer/expr/_binop.py`
- `cy/types/ir_infer/expr/_funccall.py`
- `cy/types/ir_infer/expr/_funccall_resolve.py`
- `cy/types/ir_infer/stmts/_assignment.py`
- `cy/types/ir_infer/stmts/_branch.py`
- `cy/types/ir_infer/stmts/_return.py`

4 月归档重点文件：

- `compiler/sema/analyzer.py`
- `compiler/sema/infer/engine.py`
- `compiler/sema/infer/model.py`
- `compiler/sema/infer/returns.py`
- `compiler/sema/infer/calls.py`
- `compiler/sema/infer/signatures.py`
- `compiler/sema/checkers/expr_checker.py`
- `compiler/sema/checkers/stmt_checker.py`
- `compiler/sema/checkers/function_checker.py`
- `compiler/sema/checkers/class_checker.py`
- `compiler/sema/instantiate/engine.py`
- `compiler/sema/instantiate/lazy.py`
- `compiler/sema/instantiate/generic.py`
- `compiler/sema/instantiate/substituter.py`
- `compiler/sema/instantiate/validator.py`
- `compiler/types/relations.py`
- `compiler/entries/builder.py`
- `compiler/entries/collector.py`
- `compiler/entries/registry.py`
- `compiler/entries/model.py`

## 9. 总结

旧项目类型推断的主线可以概括为：

```text
3 月：
  从动态/JIT 方向收敛到严格 AOT；
  用函数状态机、TypeVar placeholder、约束求解和 finalize 检查替代 object fallback。

4 月：
  把推断工程化拆层；
  用 EntryRegistry 建声明索引；
  用 checker 做局部定型；
  用 InstantiationEngine 在调用点生成 lazy/generic specialization。
```

对当前 `cyc` 最有价值的组合不是照搬某一个版本，而是：

- 采用 4 月版本的分层与 specialization record。
- 采用 3 月版本的 placeholder origin、函数状态机、阶段化状态更新和最终泄漏检查。
- 避免两个旧版本中遗留的 `object` fallback、隐式 variant widening、裸 `UNKNOWN` 长距离传播。

