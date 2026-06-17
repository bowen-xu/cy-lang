# 类型推断算法调研与 Cy 静态抽象执行方案

本文目标：

1. 调研现有类型推断和相关静态分析算法，重点理解算法机制，而不是停留在概念层。
2. 基于“编译期模拟程序运行过程，通过静态控制流分析推断可能类型；多个可能类型推断为 variant；variant 在上下文中可被静态确定或标记为不确定”的思路，提出适合 Cy 的推断算法。
3. 将该机制抽象成相对独立的算法和模块边界，便于后续接入当前 `cyc` 编译器。

相关已有文档：

- `docs/type-inference.md`：当前 `cyc` 的类型推断实现笔记。
- `docs/reference-type-inference.md`：旧项目中两版类型推断实现总结。
- `docs/grammar.md`：当前 Cy 语法语义背景。

本文不是要替换当前 `TypeInferrer`，而是定义一套可独立实现、逐步接入的核心推断引擎。它可以先作为实验模块运行在 HIR 上，输出类型事实、diagnostics 和建议 rewrite；成熟后再替换或增强当前局部推断逻辑。

## 1. 结论摘要

对 Cy 最合适的方向不是纯 Hindley-Milner，也不是完全依赖 SMT/约束求解，而是：

```text
flow-sensitive abstract interpretation
+ bidirectional typing at explicit type contexts
+ local constraint solving for calls/generics/operators
+ variant-aware type-set lattice
+ interprocedural summary/fixpoint for functions
```

原因：

- Cy 是命令式/系统语言风格，有变量赋值、引用、类、方法、异常、循环、match、variant、vref、泛型和单态化。
- 用户期望的是“模拟程序运行过程”的推断模型，这本质上接近 abstract interpretation 和 data-flow analysis。
- `variant` 是语言级表示，适合做类型集合的 join 结果。
- 但 Cy 仍有显式类型位置、函数签名、调用重载、泛型约束，这些位置需要 bidirectional checking 和局部 constraint solving。
- 递归函数、循环和互递归需要 worklist/fixpoint，而不是单次 AST 后序遍历。

建议给这个新算法取一个内部名：

```text
CATE: Cy Abstract Type Execution
```

核心思想：

```text
用抽象值 AbstractValue 代替运行时值；
用抽象环境 TypeEnv 代替运行时栈帧；
按 CFG 解释语句；
分支处按 guard split 环境；
合流处 join 环境；
循环和递归用 worklist 求不动点；
多个可能类型形成 TypeSet；
TypeSet 在 storage context 中可物化为 variant；
在 guard/match/attribute/call 上尽量把 variant 收窄成 singleton；
不能收窄时保留不确定标记，并要求上下文支持所有成员或显式动态边界。
```

## 2. 外部算法调研

### 2.1 Hindley-Milner / Algorithm W

Hindley-Milner 适合 ML 类函数式语言。它的核心目标是为表达式推断 principal type，也就是最一般类型。

基本对象：

```text
Type:
  TypeVar(a)
  TypeConst(int, bool, ...)
  Function(Type, Type)
  TypeApp(Constructor, args)

Scheme:
  forall a1..an. Type

Env:
  name -> Scheme

Substitution:
  TypeVar -> Type
```

Algorithm W 的基本流程：

```text
W(env, expr) -> (subst, type)

literal:
  return ({}, primitive_type)

variable x:
  scheme = env[x]
  return ({}, instantiate(scheme))

lambda x -> body:
  a = fresh_type_var()
  env2 = env + {x: a}
  s1, t_body = W(env2, body)
  return (s1, s1(a) -> t_body)

application f arg:
  s1, t_fun = W(env, f)
  s2, t_arg = W(s1(env), arg)
  a = fresh_type_var()
  s3 = unify(s2(t_fun), t_arg -> a)
  return (s3 o s2 o s1, s3(a))

let x = e1 in e2:
  s1, t1 = W(env, e1)
  scheme = generalize(s1(env), t1)
  s2, t2 = W(s1(env) + {x: scheme}, e2)
  return (s2 o s1, t2)
```

关键机制：

- fresh type variables 表示未知。
- unify 合并类型方程。
- occurs check 防止 `a = list[a]` 这类无限类型。
- let-generalization 只泛化不在环境中自由出现的类型变量。
- instantiate 在每次使用泛型值时生成新 type variables。

优点：

- principal type 明确。
- 对无注解函数式代码很强。
- 算法结构紧凑。

局限：

- 原始 HM 不处理 subtyping、overload、mutable variables、flow-sensitive narrowing、union/variant runtime tag、effect/ref ownership。
- let-polymorphism 和 mutable reference 结合会产生 value restriction 等额外复杂度。
- 对 Cy 这种命令式语言，单纯把每个变量当不可变 binding 会丢失赋值语义。

对 Cy 的启发：

- `TypeVar`、unification、occurs check 可以用于局部表达式、泛型参数和递归返回 placeholder。
- let-generalization 不应作为 Cy 主推断模型，但可用于纯局部函数模板或泛型函数内部。
- HM 的“principal type”目标可降级为 Cy 的“最小足够 TypeSet / variant 上界”。

### 2.2 约束式类型推断

约束式推断把“收集约束”和“求解约束”分开。

典型流程：

```text
generate(expr) -> (type_var, constraints)
solve(constraints) -> substitution / error
```

示例：

```text
x + y
  x : Tx
  y : Ty
  result : Tr
  constraints:
    SupportsAdd(Tx, Ty, Tr)

f(a)
  f : Tf
  a : Ta
  result : Tr
  constraints:
    Callable(Tf, [Ta], Tr)
```

约束可以是：

- 等式：`T1 = T2`
- 子类型：`T1 <: T2`
- 成员约束：`T in {int64, float64}`
- trait/protocol 约束：`T implements Add[T2, R]`
- overload 选择约束：`candidate_i viable`
- effect/ownership 约束：`ref[T] not escaped`

求解策略：

- union-find 解决等式。
- worklist 传播子类型和集合成员。
- deferred constraints 等待更多类型信息。
- 分支/路径约束进入 flow-sensitive 环境，而不是全局一锅求解。

优点：

- 错误来源可以记录得很细。
- 适合 overload/generic/associated type。
- 可以延迟求解，处理互相依赖的表达式。

局限：

- 如果所有控制流都转成全局约束，错误定位和性能会恶化。
- variant/union 的路径敏感 narrowing 不适合完全扁平化到全局约束。

对 Cy 的启发：

- 用约束系统处理局部难点：函数调用、泛型推断、operator method、recursive return。
- 不把整个程序都变成一个大约束图；控制流仍用 abstract execution。

### 2.3 双向类型检查

双向类型检查把类型过程分成两个模式：

```text
synthesize(expr) -> Type
check(expr, expected_type) -> ok / error / typed expr
```

典型规则：

```text
literal:
  synthesize 42 = int64

variable:
  synthesize x = env[x]

annotation:
  check expr against annotation
  synthesize annotated expr = annotation

function literal/lambda:
  if expected callable type exists:
    check params/body against expected
  else:
    require annotations or create lazy template

call:
  synthesize callee
  use callee parameter types as expected types for args
  synthesize result
```

优点：

- 显式上下文能向内传播，减少 unknown。
- 错误位置更好。
- 对复杂类型系统比全局推断更可控。

对 Cy 的启发：

- 变量声明、return、call argument、container literal、variant constructor 都是 expected-type context。
- `variant[int64, str]` 的 initializer 应该在 check mode 下选择具体成员。
- lambda/闭包/函数值逃逸必须依赖 expected callable type 或 lazy template。

### 2.4 Abstract Interpretation

Abstract interpretation 的核心是用抽象语义近似具体执行语义。

基本结构：

```text
Concrete value: actual runtime value
Abstract value: set/summary of possible concrete values

Concrete state:
  pc + stack + heap

Abstract state:
  control location + abstract env + abstract heap

Transfer function:
  abstract_state -> abstract_state

Join:
  merge states from multiple paths

Fixpoint:
  repeat transfer/join until stable
```

类型推断可以被视为一种 abstract interpretation：

```text
具体值 1, 2, 3          -> 抽象为 int64
具体值 "a", "b"         -> 抽象为 str
具体值 1 or "a"         -> 抽象为 TypeSet{int64, str}
具体对象 A/B            -> 抽象为 ClassType(A/B)
具体 variant tag         -> 抽象为 KnownTag(i) / UnknownTag({i,j})
```

它需要定义 lattice：

```text
Bottom: unreachable / no value
Singleton type: exactly T
TypeSet: possible T1 | T2 | ...
Top: unknown / any valid Cy value
```

以及 `join`：

```text
join(int64, int64) = int64
join(int64, str) = TypeSet{int64, str}
join(TypeSet{int64,str}, str) = TypeSet{int64,str}
join(unreachable, T) = T
join(T, unknown) = unknown
```

Abstract interpretation 是用户思路的理论基础：编译期“模拟运行”，但运行的是抽象值，遇到不确定路径就保守合并。

### 2.5 Data-flow Analysis / Kildall Worklist

数据流分析把程序表示成 CFG，然后在 basic block 之间传播状态。

基本算法：

```text
for block in cfg:
  in[block] = bottom
  out[block] = bottom

in[entry] = initial_env
worklist = [entry]

while worklist not empty:
  b = pop(worklist)
  new_out = transfer_block(b, in[b])
  if new_out != out[b]:
    out[b] = new_out
    for succ in successors(b):
      new_in = join(in[succ], edge_transfer(b, succ, new_out))
      if new_in != in[succ]:
        in[succ] = new_in
        push(succ)
```

关键点：

- transfer 必须单调。
- lattice 高度要有限，或引入 widening。
- 循环通过不动点自然处理。
- edge transfer 可编码 guard narrowing。

对 Cy 的启发：

- 当前 `TypeInferrer` 是 AST walk，循环处理偏保守；新算法应有 CFG/worklist 模式。
- `if/match/try/loop` 都可以统一为 CFG edge。
- break/continue/return/raise 不是特殊递归语句，而是 CFG 终止或跳转边。

### 2.6 Sparse Conditional Constant Propagation

SCCP 是编译器优化算法，但对本设计很有启发。它用抽象解释在 SSA 上传播常量，并根据分支条件只执行可达边。

典型 lattice：

```text
UNDEF < CONST(c) < OVERDEFINED
```

分支处理：

```text
if condition abstract value is CONST(true):
  only true edge executable
elif CONST(false):
  only false edge executable
else:
  both edges executable
```

对 Cy 类型推断的启发：

- 不仅类型可以是抽象值，常量布尔也可参与 path pruning。
- `if isinstance(x, T)` 可像 SCCP 的 branch executable 一样，把 true/false edge 上的 `x` 分别 refine。
- `match` 可以按 tag/constant pattern 去掉不可达 case。
- SSA/稀疏形式可以减少重复传播，但第一版可以先用 HIR CFG + env。

### 2.7 Occurrence Typing / Flow-sensitive Narrowing

Occurrence typing 和 TypeScript narrowing 都是在控制流位置改变变量的“当前可用类型”。

典型例子：

```text
def f(x: int64 | str):
    if isinstance(x, int64):
        # x current type = int64
    else:
        # x current type = str
```

这里有两个不同概念：

```text
declared/storage type of x = int64 | str
current flow type of x in branch = int64 or str
```

TypeScript 官方文档也强调：类型系统会沿着程序可能执行路径分析，在 type guard 和 assignment 后把值 refine 到更具体类型。

对 Cy 的启发：

- 必须区分 `declared_type` 和 `flow_type`。
- `variant` 的成员集合是 storage bound；当前分支里可能是 singleton。
- 赋值会重置 current flow type。
- alias/ref/field mutation 可能使 narrowing 失效。

### 2.8 Refinement Type Inference

Refinement type 把类型扩展为：

```text
{ v: T | predicate(v) }
```

例如：

```text
{ v: int64 | v > 0 }
```

Cy 当前的目标不是完整 refinement type，但可以借鉴：

- guard 产生 path condition。
- path condition 参与 narrowing。
- 某些 builtin predicate 可被解释成类型 refinement。

第一版不建议引入 SMT。可以只做类型级 refinement：

```text
isinstance(x, T)
type(x) is T
match variant tag
None check
hasattr/interface check
literal enum/tag check
```

### 2.9 对比总结

| 算法 | 机制核心 | 适合 Cy 的部分 | 不适合直接采用的部分 |
| --- | --- | --- | --- |
| Hindley-Milner / W | type variables + unification + let-generalization | 局部未知、泛型参数、递归返回 placeholder | 命令式赋值、subtyping、flow narrowing、variant tag |
| 约束式推断 | 生成约束，再求解 | call/generic/operator/overload 局部约束 | 全程序大约束图 |
| 双向类型检查 | synthesize/check 两种方向 | 显式类型上下文、call args、container、variant boxing | 无上下文表达式仍需其他机制 |
| Abstract interpretation | 抽象执行 + lattice + fixpoint | 主体算法，非常匹配“模拟运行” | 需要精心设计 lattice 和 widening |
| Data-flow worklist | CFG 上传播 in/out state | if/loop/match/try 统一处理 | 需要从 HIR 构造 CFG 或虚拟 CFG |
| SCCP | 可达边 + 抽象值传播 | 常量条件剪枝、guard edge refine | 类型比常量 lattice 更复杂 |
| Occurrence typing / narrowing | flow type 随控制流改变 | variant/union narrowing | alias/mutation 需要失效规则 |
| Refinement inference | predicate 约束 | 后续增强 path condition | 第一版不引入 SMT |

## 3. Cy 的目标语义

本文建议的新推断机制遵循这些语义原则。

### 3.1 类型事实分层

每个表达式或变量位置有三层类型信息：

```text
declared_type:
  源代码或签名声明的存储/接口上界。

possible_type:
  静态分析知道该值运行时可能属于哪些类型。
  多个类型时可以表示为 TypeSet 或 variant。

current_type:
  当前控制流位置下可用的最精确类型。
  可能是 singleton，也可能是带标记的 variant。
```

示例：

```text
let x: variant[int64, str] = ...

declared_type = variant[int64, str]
possible_type = {int64, str}

if isinstance(x, int64):
    current_type = int64
else:
    current_type = str
```

如果变量没有显式 annotation：

```text
let x = cond ? 1 : "a"
```

新算法可以推导：

```text
possible_type = {int64, str}
inferred_storage_type = variant[int64, str]
current_type = variant[int64, str] with tag unknown
```

是否在源级允许这种隐式 storage variant，是语言策略问题。算法层可以先输出：

```text
InferredVariant([int64, str], materialization=ImplicitCandidate)
```

前端可配置为：

- 允许隐式 variant。
- 只允许局部变量隐式 variant。
- 要求显式 annotation，但诊断建议 `variant[int64, str]`。

### 3.2 variant 的两个维度

`variant` 不只是“类型集合”，还涉及运行时 tag 是否已知。

建议内部表示：

```text
VariantFact:
  storage_type: variant[T1, T2, ...]
  possible_members: {0, 1, ...}
  tag_state:
    Known(index)
    OneOf({indices})
    Unknown
  certainty:
    Exact
    Conservative
```

例子：

```text
let x: variant[int64, str] = 1
```

初始化后：

```text
storage = variant[int64, str]
possible_members = {0}
tag_state = Known(0)
current_type = int64
```

经过分支 join：

```text
if cond:
    x = 1
else:
    x = "a"

after if:
  possible_members = {0, 1}
  tag_state = OneOf({0, 1})
  current_type = variant[int64, str]
```

经过 guard：

```text
if isinstance(x, str):
    tag_state = Known(1)
    current_type = str
```

### 3.3 确定与不确定标记

用户提到“如果能确定/不能确定，则打上具体类型/标记”。建议具体化为：

```text
TypeCertainty:
  Exact:
    此位置运行时一定是该类型。

  UnionExact:
    此位置运行时一定属于有限集合，但当前路径无法确定是哪一个。

  Conservative:
    分析为了终止或模块边界做了保守近似，集合可能比实际更大。

  Unknown:
    分析无法建立有用上界。
```

对于表达式：

```text
ExprTypeFact:
  type_set: TypeSet
  current_type: HirType | None
  certainty: TypeCertainty
  reasons: list[Origin]
```

规则：

- `type_set` 只有一个成员且 certainty 不是 Unknown，则 `current_type` 可设为该成员。
- `type_set` 多个成员，则 `current_type` 通常是 variant/union view。
- 如果上下文要求具体类型，必须尝试 narrowing 或 member-wise checking。
- 如果仍不能确定，报错或要求显式动态 dispatch。

### 3.4 静态 union constraint 与 storage variant

当前 Cy 已区分：

- storage context 中 `A | B` 变成 `variant[A, B]`。
- 参数/泛型约束中的 `A | B` 是静态 union constraint。

新算法也要保留这个区分：

```text
TypeSet:
  分析内部的可能类型集合。

HirUnionType:
  静态约束，表示一个类型参数/参数位置允许若干候选。

HirVariantType:
  运行时存储类型，有 tag 和布局。
```

转换规则：

```text
TypeSet -> HirVariantType:
  只在 storage materialization context 中发生。

TypeSet -> HirUnionType:
  只在 static constraint context 中发生。

HirVariantType -> TypeSet:
  用于 flow narrowing / member dispatch。

HirUnionType -> TypeSet:
  用于检查某个 actual type 是否满足 constraint。
```

## 4. 抽象域设计

### 4.1 类型集合

```python
TypeId = str  # normalized stable identity

class TypeSet:
    members: frozenset[TypeId]
    top: bool = False
    bottom: bool = False
```

语义：

```text
bottom:
  不可达或无值。

singleton {T}:
  确定类型 T。

finite set {T1, T2}:
  运行时可能是这些类型之一。

top:
  任意类型。只应在错误恢复、外部动态边界或 widening 失控时出现。
```

操作：

```text
join(a, b)
meet(a, b)
subtract(a, b)
is_subset(a, b)
normalize()
to_storage_type(policy)
to_constraint_type(policy)
```

`join`：

```text
join(bottom, x) = x
join(top, x) = top
join({A}, {A}) = {A}
join({A}, {B}) = {A, B}
```

`meet` 用于 guard：

```text
meet({A, B}, {B, C}) = {B}
meet({A}, {B}) = bottom
```

`subtract` 用于 `else` 分支：

```text
subtract({A, B, C}, {B}) = {A, C}
```

### 4.2 抽象值

```python
class AbstractValue:
    type_set: TypeSet
    storage_type: HirType | None
    current_type: HirType | None
    const_value: ConstValue | UnknownConst
    variant: VariantFact | None
    callable: CallableFact | None
    ref: RefFact | None
    object_surface: InterfaceFact | None
    certainty: TypeCertainty
    origins: tuple[Origin, ...]
```

解释：

- `type_set` 是核心。
- `storage_type` 表示变量/字段实际存储类型，可能是显式 annotation，也可能是 inferred variant candidate。
- `current_type` 是当前控制流可直接使用的类型。
- `const_value` 用于条件剪枝和 literal tag。
- `variant` 描述 runtime variant tag。
- `callable` 描述函数值、重载集、模板、闭包。
- `ref` 描述引用/cref/vref/uref 和 alias 风险。
- `certainty` 指明是否完全确定。

### 4.3 绑定状态

```python
class BindingFact:
    name: str
    declared_type: HirType | None
    storage_type: HirType | None
    value: AbstractValue
    initialized: InitState
    mutable: bool
    escaped: bool
    version: int
```

`version` 用于 invalidation：

- 赋值 `x = ...` 后 version++。
- narrowing 记录依赖 `(binding_id, version)`。
- 如果 alias/ref 写入可能影响该 binding，相关 narrowing 失效。

### 4.4 环境

```python
class TypeEnv:
    bindings: dict[BindingId, BindingFact]
    path_conditions: tuple[PathPredicate, ...]
    reachable: bool
    return_values: TypeSet
    effects: EffectSet
```

`TypeEnv.join`：

```text
reachable:
  OR

bindings:
  对每个 binding 做 BindingFact.join

path_conditions:
  合流后通常清空或保留双方共同条件

return_values:
  union/join

effects:
  union
```

`BindingFact.join`：

```text
declared_type:
  必须一致，或按 scope 规则取声明处类型。

storage_type:
  如果两边都是同一显式类型，保留。
  如果无显式类型且类型集合变多，根据 policy 推 inferred variant candidate。

value:
  AbstractValue.join。

initialized:
  definitely initialized 只有所有 incoming 都 initialized 才成立。

escaped:
  OR。
```

### 4.5 有限性与 widening

为了让循环和递归终止，需要限制 lattice 高度。

建议策略：

- TypeSet 只允许 normalized concrete type id。
- TypeSet 成员超过阈值时，根据上下文：
  - 如果有 declared variant/interface 上界，提升到该上界。
  - 如果是 class family，可提升到最近共同 nominal base 或 interface surface。
  - 否则提升到 `top` 并发出低优先级 diagnostic。
- 循环 header 如果连续增长超过 N 次，触发 widening。

```text
widen(old, new):
  if new <= old:
    return old
  if size(old ∪ new) <= max_variant_members:
    return old ∪ new
  if common_declared_bound exists:
    return bound
  return top
```

第一版建议 `max_variant_members` 默认 8。超过 8 的隐式 variant 很难产生好代码，也难以给出清晰错误。

## 5. 核心算法

### 5.1 总流程

```text
analyze_module(module):
  registry = collect declarations/classes/functions/type aliases
  build function/class summaries with declared surfaces
  for each top-level item:
    analyze declaration
  solve pending function summaries
  validate no unresolved placeholder/top leakage
  emit annotations + diagnostics
```

函数体：

```text
analyze_function(func, call_context):
  cfg = build_cfg(func.body)
  initial_env = env_from_params(func.params, call_context)
  result = analyze_cfg(cfg, initial_env)
  return function_summary(result.return_values, effects, diagnostics)
```

CFG：

```text
analyze_cfg(cfg, entry_env):
  for block in cfg:
    in[block] = unreachable
    out[block] = unreachable

  in[entry] = entry_env
  worklist = [entry]

  while worklist:
    block = pop(worklist)
    old_out = out[block]
    new_out = transfer_block(block, in[block])

    if new_out != old_out:
      out[block] = widen_if_needed(block, old_out, new_out)

      for edge in cfg.successors(block):
        edge_env = transfer_edge(edge, out[block])
        new_in = join(in[edge.target], edge_env)
        if new_in != in[edge.target]:
          in[edge.target] = new_in
          push(edge.target)

  return collect_exit_facts(cfg, in, out)
```

### 5.2 表达式推断

表达式 API 应双向：

```python
infer_expr(expr, env) -> AbstractValue
check_expr(expr, expected: ExpectedType, env) -> AbstractValue
```

`infer_expr` 示例：

```text
literal:
  return AbstractValue.singleton(type_of_literal, const_value)

name:
  fact = env.lookup(name)
  if not initialized: error
  return fact.value.with_current_narrowing()

binary op:
  left = infer_expr(left)
  right = infer_expr(right)
  return resolve_operator(op, left, right)

call:
  callee = infer_expr(callee)
  args = infer/check args depending on candidate params
  return resolve_call(callee, args)

attribute:
  obj = infer_expr(obj)
  if obj is singleton:
    return attr_type(obj.type)
  if obj is variant:
    return memberwise_attr_join(obj)
```

`check_expr` 示例：

```text
expected T:
  if expr is container literal:
    infer children with element expected types
  elif expr is variant context:
    infer expr, select variant member, box if needed
  elif expr is lambda/function value:
    use expected callable type
  else:
    actual = infer_expr(expr)
    check_assignable(T, actual)
```

### 5.3 赋值

```text
transfer_assign(env, target, expr):
  target_fact = resolve_lvalue(target, env)

  if target has declared/storage type:
    value = check_expr(expr, target.storage_type, env)
    stored_value = coerce_to_storage(value, target.storage_type)
  else:
    value = infer_expr(expr, env)
    stored_type = materialize_storage_type(value.type_set, policy)
    stored_value = value.with_storage(stored_type)

  env[target] = update_binding(
    storage_type=stored_type,
    value=stored_value,
    initialized=yes,
    version=old.version + 1,
  )
```

关键策略：

- 显式类型优先，实际值必须 assignable。
- 无显式类型时，单一类型直接作为 storage type。
- 无显式类型但多可能类型时，生成 inferred variant candidate。
- 如果策略不允许隐式 variant，诊断建议添加 annotation。

### 5.4 if / elif / else

```text
transfer_if(env, cond, then_body, else_body):
  cond_fact = infer_expr(cond, env)
  true_env, false_env = refine_by_condition(cond, env)

  if cond_fact.const_value == true:
    then_out = analyze_body(then_body, true_env)
    return then_out

  if cond_fact.const_value == false:
    else_out = analyze_body(else_body, false_env)
    return else_out

  then_out = analyze_body(then_body, true_env)
  else_out = analyze_body(else_body, false_env)
  return join(then_out, else_out)
```

`refine_by_condition` 支持：

```text
isinstance(x, T):
  true:  x.type_set = meet(x.type_set, TypeSet(T))
  false: x.type_set = subtract(x.type_set, TypeSet(T))

x is None:
  true:  meet with NoneType
  false: subtract NoneType

type(x) is T:
  同 isinstance，但要求 exact runtime type。

match tag:
  根据 variant tag partition。

hasattr/interface predicate:
  根据 interface surface 过滤候选 class。
```

### 5.5 match

`match` 比 `if` 更适合 variant。

```text
transfer_match(env, subject, cases):
  subject_value = infer_expr(subject, env)
  remaining = subject_value.type_set
  outputs = []

  for case in cases:
    case_possible = pattern_filter(remaining, case.pattern)
    if case_possible is bottom:
      mark case unreachable
      continue

    case_env = env.refine(subject, case_possible)
    bind pattern variables in case_env

    if guard exists:
      guard_true, guard_false = refine_by_condition(guard, case_env)
      case_env = guard_true
      remaining = join(remaining not matched, guard_false subject residual)
    else:
      remaining = subtract(remaining, case_possible)

    outputs.append(analyze_body(case.body, case_env))

  if remaining not bottom and no default:
    emit non-exhaustive warning/error depending context

  return join(outputs)
```

### 5.6 循环

循环必须用不动点。

```text
analyze_while(env0, cond, body):
  header_in = env0
  previous_header = unreachable

  while header_in changed:
    cond_value = infer_expr(cond, header_in)
    body_env, exit_env = refine_by_condition(cond, header_in)

    body_out = analyze_body(body, body_env)
    continue_env = collect_continue(body_out)
    next_header = join(env0 if first_iter_possible else bottom, continue_env)
    header_in = widen(previous_header, next_header)
    previous_header = header_in

  false_exit = refine_false(cond, header_in)
  break_exit = collect_breaks()
  return join(false_exit, break_exit)
```

简化第一版：

- `while` body 至少分析一次用于发现类型增长。
- 如果 condition const false，body 不可达。
- 如果 condition const true 且无 break，循环后不可达。
- 普通 while 后变量类型取 header fixpoint 的 false edge。

### 5.7 函数和递归

函数分析使用 summary。

```python
class FunctionSummary:
    key: FunctionKey
    param_types: tuple[AbstractValue, ...]
    return_value: AbstractValue
    effects: EffectSet
    status: Unseen | InProgress | Solved
    origins: tuple[Origin, ...]
```

调用：

```text
resolve_function_call(f, arg_values):
  context_key = specialize_context(f, arg_values)
  summary = summaries[context_key]

  if summary.status == Solved:
    return summary.return_value

  if summary.status == InProgress:
    return ReturnPlaceholder(context_key)

  summary.status = InProgress
  initial_env = bind_params(f, arg_values)
  result = analyze_function_body(f, initial_env)
  summary.return_value = solve_placeholders(result.return_values)
  summary.status = Solved
  wake dependents
```

互递归需要全局 worklist：

```text
pending summaries form SCCs
solve each SCC by fixpoint:
  initialize returns to bottom or declared return
  repeat analyze functions in SCC
  join return summaries
  until stable or widening
```

策略：

- 如果函数有显式返回类型，return checks 使用 expected type，summary return 是该类型。
- 如果无返回类型，summary return 从 return statements join。
- 多个 return type 可推 inferred variant candidate。
- 如果 policy 不允许隐式 function return variant，要求 annotation。

### 5.8 调用、重载、泛型

调用解析不要由抽象执行直接硬编码，应该委托给 `CallResolverPort`。

输入：

```python
CallQuery:
  callee
  arg_values: list[AbstractValue]
  expected_return: ExpectedType | None
  context
```

输出：

```python
CallResult:
  selected: HirFunction | Builtin | DynamicDispatch
  arg_expected_types: list[HirType]
  return_value: AbstractValue
  effects: EffectSet
  diagnostics
```

对于 variant receiver：

```text
obj.m(args)
  if obj current type singleton:
    resolve method normally
  else:
    for each possible member:
      resolve method
    if all candidates have compatible param/return surface:
      result = join(member returns)
    else:
      require narrowing or explicit dynamic dispatch/interface/vref
```

对于 overload：

```text
candidates = all overloads
viable = candidates whose params accept arg TypeSets

if one viable:
  select it
elif multiple viable but same return/effect and same coercions:
  ambiguous but harmless; keep joined result
else:
  report overload ambiguity with candidate origins
```

对于泛型：

```text
for each arg/param:
  collect type parameter constraints
solve mapping
check constraints
instantiate
analyze instantiated function or use cached summary
```

### 5.9 异常和 try

`try` 可以建 CFG：

```text
try body normal edge -> after try
try body raise edge  -> matching handlers
handler normal edge  -> after try
finally edge         -> always executes
```

第一版可简化：

- 分析 try body 正常出口。
- 对每个 handler 建 exception binding。
- handler 出口和 try 正常出口 join。
- finally 对 join 后环境再 transfer。
- `raise` 终止当前正常 flow，并把 exception effect 记入 env。

异常类型也是 AbstractValue：

```text
raise E
  E must be subtype of Exception
  current flow stops
  env.effects.raises += type(E)
```

### 5.10 引用、别名和 narrowing 失效

引用是 Cy 中最容易破坏 flow-sensitive 精度的部分。

规则建议：

- 对不可变值和普通局部变量允许 strong update。
- 对被 `ref` 捕获、传给未知函数、存入对象字段的变量，标记 `escaped=True`。
- 对 escaped binding 的 narrowing 只能在无 mutation 的短区域内使用。
- 调用可能写入 `ref[T]` 参数时，参数对应 binding version++，清除其 narrowing。
- `vref` 视为动态边界；只能保留 interface surface，不可假设 concrete class，除非 guard 能重新建立。

示例：

```text
if isinstance(x, A):
    mutate_ref(ref(x))
    # x 的 A narrowing 失效，回到 declared/storage possible type
```

## 6. 独立模块设计

建议新增实验模块：

```text
cyc/typeflow/
  __init__.py
  domain.py
  lattice.py
  env.py
  cfg.py
  transfer.py
  expr.py
  calls.py
  functions.py
  narrowing.py
  diagnostics.py
  ports.py
  engine.py
```

这个模块不直接依赖 `TypeInferrer` mixin 状态。它通过 ports 访问 HIR 和类型系统。

### 6.1 `domain.py`

定义核心数据：

```python
TypeSet
TypeCertainty
VariantFact
CallableFact
RefFact
AbstractValue
BindingFact
TypeEnv
FunctionSummary
Placeholder
Origin
```

要求：

- dataclass/frozen where possible。
- 所有类型比较使用 normalized `TypeId`。
- 不直接用 `repr(type)` 做最终 identity；可临时 adapter 实现。

### 6.2 `lattice.py`

定义：

```python
join_type_set
meet_type_set
subtract_type_set
widen_type_set
join_value
join_env
env_less_equal
```

要求：

- 所有 join 单调。
- 可配置 `max_variant_members`。
- join 记录 origin，方便诊断“这个 variant 从哪些路径来”。

### 6.3 `env.py`

定义环境操作：

```python
lookup
bind
assign
mark_initialized
mark_escaped
invalidate_narrowing
snapshot
join
```

环境要区分：

- lexical binding
- field binding
- temporary expression binding
- pattern binding

### 6.4 `cfg.py`

第一版可以用轻量虚拟 CFG。

```python
BasicBlock:
  id
  statements
  terminator

Edge:
  source
  target
  kind
  condition_refinement
```

如果不想先改 HIR，可先提供 `StructuredAnalyzer`：

```text
analyze_stmt_list
analyze_if
analyze_while
analyze_match
```

但内部仍按“in/out env + join + fixpoint”组织，后续可替换成真实 CFG。

### 6.5 `expr.py`

表达式双向接口：

```python
class ExprAnalyzer:
    def infer(self, expr, env) -> AbstractValue
    def check(self, expr, expected, env) -> AbstractValue
```

它不直接做 overload/generic 决策，而是调用 `CallResolverPort`。

### 6.6 `transfer.py`

语句 transfer：

```python
transfer_stmt(stmt, env) -> TransferResult
transfer_block(block, env) -> TypeEnv
```

`TransferResult`：

```python
normal: TypeEnv | Unreachable
breaks: list[TypeEnv]
continues: list[TypeEnv]
returns: list[AbstractValue]
raises: list[AbstractValue]
diagnostics: list[Diagnostic]
```

### 6.7 `narrowing.py`

负责 guard/pattern 转换：

```python
refine_condition(expr, env) -> tuple[true_env, false_env]
refine_isinstance(subject, target, env)
refine_type_is(subject, target, env)
refine_none_check(subject, env)
refine_match_pattern(subject, pattern, env)
```

所有 narrowing 必须带依赖：

```text
NarrowingDependency(binding_id, version)
```

赋值或 mutation 让依赖失效。

### 6.8 `calls.py`

定义抽象调用解析适配器。

```python
class CallResolverPort(Protocol):
    def resolve_call(self, query: CallQuery) -> CallResult: ...
    def resolve_operator(self, query: OperatorQuery) -> CallResult: ...
    def resolve_constructor(self, query: ConstructorQuery) -> CallResult: ...
```

当前 `cyc/hir/semantic_analysis/call_resolution.py`、`generic_calls.py`、`operator_calls.py` 可以逐步封装进这个 port。

### 6.9 `functions.py`

函数 summary 和 interprocedural fixpoint。

```python
class FunctionAnalyzer:
    def get_summary(function_key, arg_values, expected_return) -> FunctionSummary
    def solve_scc(function_keys) -> None
```

缓存 key：

```text
FunctionKey
+ normalized arg TypeSet tuple
+ generic type args
+ receiver type if method
+ capture env shape for local function/lambda
```

### 6.10 `ports.py`

隔离 `cyc` 当前类型节点：

```python
class TypeSystemPort:
    def normalize_type(self, typ) -> TypeId
    def resolve_type(self, typ) -> HirType
    def assignable(self, expected, actual) -> bool
    def join_to_variant(self, types: TypeSet) -> HirType
    def common_bound(self, types: TypeSet) -> HirType | None
    def type_members(self, typ) -> TypeSet
```

```python
class HirPort:
    def node_origin(self, node) -> Origin
    def children(self, node) -> Iterable
    def annotate_expr(self, expr, value: AbstractValue) -> None
    def rewrite_variant_box(self, expr, target_variant) -> HirExpression
```

这样 `cyc/typeflow` 不需要继承当前 `TypeInferrer`，也不需要知道所有 mixin 内部状态。

### 6.11 `engine.py`

对外入口：

```python
class TypeFlowEngine:
    def analyze_module(self, module, services) -> ModuleTypeFlowResult
    def analyze_function(self, function, context) -> FunctionSummary
```

输出：

```python
class ModuleTypeFlowResult:
    expression_facts: dict[NodeId, AbstractValue]
    binding_facts: dict[BindingId, BindingFact]
    function_summaries: dict[SummaryKey, FunctionSummary]
    diagnostics: list[Diagnostic]
    rewrites: list[Rewrite]
```

## 7. 接入当前 `cyc` 的路线

### 7.1 第一阶段：只读实验分析

目标：

- 不改变现有编译行为。
- 在 `NameResolver` 后、当前 `TypeInferrer` 前或后运行。
- 输出 report，对比当前 `resolved_type`。

实现：

```text
TypeFlowEngine.analyze_module(module)
  -> collect facts
  -> do not mutate HIR except optional debug metadata
```

验证：

- 对现有测试跑 typeflow report。
- 找出当前 TypeInferrer 与新算法不一致的点。

### 7.2 第二阶段：表达式和局部变量推断接管

目标：

- 接管 literal/name/container/assignment/if/match 的类型事实。
- 仍使用当前 call resolver 和 `_check_assignable`。

接入点：

- `cyc/hir/semantic_analysis/expressions.py`
- `variables.py`
- `flow.py`
- `match_flow.py`
- `variant.py`

### 7.3 第三阶段：循环和函数 summary

目标：

- 用 worklist/fixpoint 处理 loop。
- 函数返回推断由 summary 给出。
- 递归/互递归使用 placeholder/SCC。

接入点：

- `function_context.py`
- `loops.py`
- `statements.py`

### 7.4 第四阶段：variant materialization

目标：

- 无注解局部变量在多类型 join 时生成 inferred variant candidate。
- 在需要 runtime storage 时插入 variant boxing。
- 在上下文可静态确定 member 时避免动态 dispatch。

需要决策：

- 是否允许隐式 variant 成为语言语义。
- 如果不允许，算法仍可输出 diagnostic suggestion。

### 7.5 第五阶段：替换当前 TypeInferrer 主流程

目标：

- `TypeInferrer` 成为 adapter/facade。
- 真正状态迁移到 `cyc/typeflow`。
- 保留现有 monomorphizer、MIR lowering、codegen 的接口。

## 8. 关键规则细化

### 8.1 `join` 后是否产生 variant

建议策略矩阵：

| 上下文 | join 结果多个 concrete type | 行为 |
| --- | --- | --- |
| 局部变量无 annotation | 生成 inferred variant candidate |
| 局部变量有 `variant[...]` annotation | 收窄成员集合，storage 保持 annotation |
| 局部变量有非 variant annotation | 检查每个分支 assignable，否则报错 |
| 函数返回无 annotation | 生成 inferred return variant candidate |
| 函数返回有 annotation | 检查每个 return assignable |
| 函数参数 | 不改变参数 storage，只改变 flow current type |
| 字段 | 默认要求显式 annotation；不建议隐式改字段 layout |
| global | 默认要求显式 annotation；不建议隐式 ABI 变化 |

### 8.2 variant member call

```text
v: variant[A, B]
v.m()
```

规则：

1. 如果当前 tag 已知为 A，直接解析 `A.m`。
2. 如果 tag 是 `{A, B}`：
   - 若 A 和 B 都有 `m`，参数列表兼容，返回类型可 join，则允许。
   - 否则要求先 narrowing。
3. 如果调用需要 ref/self mutation，必须检查所有候选的 mutation effect 是否兼容。

### 8.3 field access

```text
v.field
```

规则：

- 如果 current singleton，普通 field lookup。
- 如果 TypeSet 多成员：
  - 所有成员都有字段，字段类型 join，允许。
  - 有成员缺字段，报错并列出缺字段成员。
- 如果字段类型 join 多成员，可形成 derived variant/TypeSet。

### 8.4 binary operator

```text
a + b
```

规则：

```text
left_set = possible types of a
right_set = possible types of b
results = {}

for L in left_set:
  for R in right_set:
    result = resolve_operator("+", L, R)
    if no result:
      record invalid pair
    else:
      results += result

if invalid pairs and no valid pairs:
  error
elif invalid pairs:
  error unless path conditions prove invalid pairs impossible
else:
  return join(results)
```

这样可以处理：

```text
if isinstance(x, int64):
    x + 1
```

但拒绝：

```text
x: variant[int64, str]
x + 1  # str + int64 invalid unless str operator exists
```

### 8.5 return inference

无注解函数：

```text
return_values = join(all reachable returns)
if empty and fallthrough:
  add NoneType
if multiple:
  inferred return = variant[...]
```

有注解函数：

```text
for each return:
  check return value against annotation
fallthrough:
  check NoneType against annotation
```

递归：

- 显式返回类型时，递归调用直接使用 annotation。
- 无返回类型时，使用 `ReturnPlaceholder`，SCC fixpoint 解出最终 TypeSet。

### 8.6 diagnostics

每个 TypeSet 成员要带 origin：

```text
TypeOrigin:
  node
  path
  line
  reason
```

分支 join 产生 variant 时，诊断可解释：

```text
x inferred as variant[int64, str]
  int64 from branch at foo.cy:10
  str   from branch at foo.cy:12
```

不能静态确定时：

```text
cannot call method 'm' on x because x may be:
  A: has m(self) -> int64
  B: missing m
Narrow with isinstance(x, A) or convert to vref[Interface].
```

## 9. 正确性约束

### 9.1 Soundness

分析结果必须保守：

```text
runtime_type(value at program point) ∈ abstract_type_set(program point)
```

除非：

- 代码未定义行为。
- 外部 unsafe/native 函数违反声明。
- 用户显式 cast/unsafe 操作。

### 9.2 Monotonicity

所有 transfer 必须单调：

```text
env1 <= env2
=> transfer(stmt, env1) <= transfer(stmt, env2)
```

否则 worklist 不保证收敛。

### 9.3 Termination

保证：

- TypeSet 有阈值。
- loops 使用 widening。
- recursive summaries 使用 SCC + widening。
- generic specialization 有缓存和实例数量限制。

### 9.4 No leak

到 MIR lowering 前禁止残留：

- `Unknown` type。
- unresolved placeholder。
- inferred variant candidate 未决定 materialization。
- impossible bottom expression in reachable code。

## 10. 与当前实现的关系

当前 `cyc` 已经有：

- `TypeInferrer` mixin 架构。
- `_check_assignable` 和 `_resolve_type`。
- variant boxing helpers。
- `isinstance`/`match` narrowing。
- monomorphizer。
- definite assignment。

新模块不是推倒重写，而是把状态模型升级：

| 当前实现 | 新模块 |
| --- | --- |
| `_assigned` set | `BindingFact.initialized` |
| `_match_narrowing_stack` | `TypeEnv.path_conditions` + `NarrowingDependency` |
| AST recursive walk | CFG/worklist or structured worklist |
| expression `resolved_type` | `AbstractValue` + `current_type` |
| variant helper scattered | `VariantFact` + TypeSet lattice |
| function `_inferring_functions` set | `FunctionSummary.status` + SCC |
| implicit local behavior | policy-driven materialization |

第一阶段可以复用当前：

- `HirType` 节点。
- `_resolve_type`。
- `_check_assignable`。
- call resolution。
- variant boxing rewrite。

然后逐步替换状态流。

## 11. 建议实现顺序

1. 新增 `cyc/typeflow/domain.py` 和 `lattice.py`，不接 HIR。
2. 给 TypeSet/AbstractValue/Env 写单元测试。
3. 实现 `TypeSystemPort` 的当前 HIR adapter。
4. 实现表达式 literal/name/assignment/if 的最小 structured analyzer。
5. 加入 `isinstance` narrowing。
6. 加入 branch join -> inferred variant candidate。
7. 加入 while fixpoint。
8. 接入 call resolver port。
9. 加入 function summary 和递归 placeholder。
10. 对比现有 `TypeInferrer` 输出。
11. 决定隐式 variant 语言策略。
12. 开始让当前 `TypeInferrer` 调用 typeflow 结果。

## 12. 最小可验证原型

建议先支持一个小子集：

```cy
fn f(cond: bool) {
    let x
    if cond {
        x = 1
    } else {
        x = "a"
    }

    if isinstance(x, int64) {
        return x + 1
    }
    return len(x)
}
```

期望分析：

```text
after if:
  x.storage_type = inferred variant[int64, str]
  x.current_type = variant[int64, str]
  x.tag_state = OneOf({int64, str})

then isinstance:
  x.current_type = int64
  x + 1 -> int64

else:
  x.current_type = str
  len(x) -> int64

f return -> int64
```

再支持循环：

```cy
fn g(n: int64) {
    let x = 0
    while n > 0 {
        if n == 1 {
            x = "last"
        }
        n = n - 1
    }
    return x
}
```

期望：

```text
x after loop = variant[int64, str]
g return = variant[int64, str]
```

## 13. 参考资料

- Damas and Milner, "Principal type-schemes for functional programs", POPL 1982.
- Milner, "A Theory of Type Polymorphism in Programming", Journal of Computer and System Sciences, 1978.
- François Pottier and Didier Rémy, "The Essence of ML Type Inference", Advanced Topics in Types and Programming Languages, 2005.
- Jana Dunfield and Neel Krishnaswami, "Bidirectional Typing", ACM Computing Surveys 2021 / arXiv:1908.05839: https://arxiv.org/abs/1908.05839
- Jana Dunfield and Neelakantan R. Krishnaswami, "Complete and Easy Bidirectional Typechecking for Higher-Rank Polymorphism", ICFP 2013 / arXiv:1306.6032: https://arxiv.org/abs/1306.6032
- Patrick Cousot and Radhia Cousot, "Abstract Interpretation: A Unified Lattice Model for Static Analysis of Programs by Construction or Approximation of Fixpoints", POPL 1977: https://www.di.ens.fr/~cousot/AI/
- Gary A. Kildall, "A Unified Approach to Global Program Optimization", POPL 1973.
- Wegman and Zadeck, "Constant Propagation with Conditional Branches", ACM TOPLAS 1991.
- TypeScript Handbook, "Narrowing": https://www.typescriptlang.org/docs/handbook/2/narrowing.html
- Sam Tobin-Hochstadt and Matthias Felleisen, "The Design and Implementation of Typed Scheme", arXiv:1106.2575: https://arxiv.org/abs/1106.2575
- Giuseppe Castagna et al., "Revisiting Occurrence Typing", arXiv:1907.05590: https://arxiv.org/abs/1907.05590
- Zvonimir Pavlinovic, Yusen Su, Thomas Wies, "Data Flow Refinement Type Inference", POPL 2021 / arXiv:2011.04876: https://arxiv.org/abs/2011.04876

## 14. 最终建议

Cy 的新类型推断算法应定位为：

```text
可配置的 flow-sensitive abstract type execution engine
```

不要追求一次性全程序“最一般类型”。更实际的目标是：

- 对每个程序点给出保守且尽量精确的 possible type set。
- 在单成员时给出具体类型。
- 在多成员时生成 variant candidate。
- 在 guard/match/call/field/operator 上尽量静态确定具体成员。
- 不能确定时保留明确标记，并让上下文决定是否允许 member-wise static dispatch、variant runtime dispatch、vref/interface 动态边界，或报错。

这样既符合用户提出的“编译期模拟运行过程”，也能和当前 Cy 的 HIR、variant、vref、monomorphizer、MIR lowering 逐步衔接。

## 15. 目标覆盖核对

本文对三个目标的覆盖关系：

| 目标 | 覆盖位置 |
| --- | --- |
| 调研现有类型推断算法，理解机制细节 | 第 2 节调研 HM/Algorithm W、约束式推断、双向类型检查、抽象解释、数据流 worklist、SCCP、occurrence typing、refinement inference；每节包含核心数据结构、算法流程、适用性和局限 |
| 研究“编译期模拟运行 + 控制流静态分析 + 多可能类型推断为 variant + 上下文确定/不确定标记”的方案 | 第 3-5 节定义 Cy 目标语义、TypeSet/AbstractValue/TypeEnv 抽象域、variant tag/certainty 模型，以及 if/match/loop/function/call/ref 的 transfer/fixpoint 算法 |
| 抽象成相对独立的算法和模块，便于后续接入 Cy | 第 6-7 节给出 `cyc/typeflow` 模块拆分、ports/adapter 边界、对当前 `cyc` 的分阶段接入路线；第 8-12 节补充关键规则、正确性约束、实现顺序和最小原型 |
