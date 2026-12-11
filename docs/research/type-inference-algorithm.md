# Type Inference Algorithm Survey and Static Abstract Execution Design for Cy

Goals of this document:

1. Survey existing type inference and related static analysis algorithms, focusing on concrete algorithmic mechanisms rather than high-level concepts.
2. Propose an inference algorithm tailored to Cy based on the idea of "simulating program execution at compile time, inferring possible types through static control-flow analysis, representing multiple possible types as a `variant`, and statically pinning or marking uncertain variants according to context."
3. Abstract this mechanism into a relatively independent algorithm and module boundary so it can be integrated incrementally into the current `cyc` compiler.

Related existing documents:

- [`../language/type-inference.md`](../language/type-inference.md): implementation notes on the current `cyc` type inferrer.
- [`../language/grammar.md`](../language/grammar.md): current Cy syntax and semantic background.

This document is not intended to replace the current `TypeInferrer` outright, but to define a core inference engine that can be implemented independently and integrated incrementally. It can first run as an experimental module over HIR, emitting type facts, diagnostics, and suggested rewrites, before gradually replacing or enhancing the current local inference logic once mature.

## 1. Executive Summary

The most suitable direction for Cy is neither pure Hindley-Milner nor full SMT/global constraint solving, but rather:

```text
flow-sensitive abstract interpretation
+ bidirectional typing at explicit type contexts
+ local constraint solving for calls/generics/operators
+ variant-aware type-set lattice
+ interprocedural summary/fixpoint for functions
```

Rationale:

- Cy has an imperative/systems language style featuring variable assignment, references, classes, methods, exceptions, loops, `match`, `variant`, `vref`, generics, and monomorphization.
- The desired inference model—"simulating program execution"—is fundamentally close to abstract interpretation and data-flow analysis.
- `variant` is a first-class language representation well suited for materializing the join of a set of types.
- Cy still has explicit type positions, function signatures, overloaded calls, and generic constraints, which call for bidirectional checking and local constraint solving.
- Recursive functions, loops, and mutual recursion require worklist/fixpoint iteration rather than a single post-order AST traversal.

Suggested internal name for this new algorithm:

```text
CATE: Cy Abstract Type Execution
```

Core idea:

```text
Replace runtime values with AbstractValue;
Replace runtime stack frames with TypeEnv;
Interpret statements over the CFG;
Split environments at branches according to guards;
Join environments at control-flow merges;
Solve loops and recursion to a fixpoint via a worklist;
Form a TypeSet when multiple types are possible;
Materialize a TypeSet into a variant in storage contexts;
Narrow variants to singletons at guards, match arms, attributes, and calls whenever possible;
When narrowing is not possible, retain an uncertainty marker and require the context to support all members or an explicit dynamic boundary.
```

## 2. Survey of External Algorithms

### 2.1 Hindley-Milner / Algorithm W

Hindley-Milner is designed for ML-family functional languages. Its core objective is to infer a principal (most general) type for every expression.

Core objects:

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

Basic workflow of Algorithm W:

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

Key mechanisms:

- Fresh type variables represent unknowns.
- `unify` solves type equations.
- Occurs check prevents infinite types such as `a = list[a]`.
- Let-generalization generalizes only type variables not free in the environment.
- `instantiate` allocates fresh type variables at each use of a polymorphic value.

Strengths:

- Well-defined principal types.
- Very effective for unannotated functional code.
- Compact algorithmic structure.

Limitations:

- Classical HM does not handle subtyping, overloading, mutable variables, flow-sensitive narrowing, union/variant runtime tags, or effect/ref ownership.
- Combining let-polymorphism with mutable references introduces extra complexity such as the value restriction.
- For an imperative language like Cy, treating every variable as an immutable binding loses assignment semantics.

Takeaways for Cy:

- `TypeVar`, unification, and occurs checks are useful for local expressions, generic parameters, and recursive return placeholders.
- Let-generalization should not be Cy's primary inference model, though it can be used for pure local function templates or inside generic functions.
- HM's goal of a "principal type" can be relaxed to Cy's goal of a "minimal sufficient `TypeSet` / `variant` upper bound."

### 2.2 Constraint-Based Type Inference

Constraint-based inference separates constraint generation from constraint solving.

Typical pipeline:

```text
generate(expr) -> (type_var, constraints)
solve(constraints) -> substitution / error
```

Example:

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

Constraints may include:

- Equality: `T1 = T2`
- Subtyping: `T1 <: T2`
- Membership: `T in {int64, float64}`
- Trait/protocol constraints: `T implements Add[T2, R]`
- Overload selection constraints: `candidate_i viable`
- Effect/ownership constraints: `ref[T] not escaped`

Solving strategies:

- Union-find for equality constraints.
- Worklist propagation for subtyping and set membership.
- Deferred constraints waiting for more type information.
- Branch/path constraints belong in the flow-sensitive environment rather than a single global solver.

Strengths:

- Fine-grained error attribution.
- Well suited for overloading, generics, and associated types.
- Deferred solving handles mutually dependent expressions.

Limitations:

- Translating all control flow into global constraints degrades both error localization and performance.
- Path-sensitive narrowing of variants/unions does not flatten cleanly into global constraints.

Takeaways for Cy:

- Use a constraint system for local hard spots: function calls, generic inference, operator methods, and recursive returns.
- Do not turn the entire program into one giant constraint graph; keep control flow in abstract execution.

### 2.3 Bidirectional Type Checking

Bidirectional typing splits type checking into two modes:

```text
synthesize(expr) -> Type
check(expr, expected_type) -> ok / error / typed expr
```

Typical rules:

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

Strengths:

- Explicit context flows inward, reducing unknowns.
- Superior error localization.
- Much more controllable than global inference for rich type systems.

Takeaways for Cy:

- Variable declarations, `return`, call arguments, container literals, and variant constructors are all expected-type contexts.
- An initializer for `variant[int64, str]` should select its concrete member in check mode.
- Escaping lambdas, closures, and function values must rely on an expected callable type or a lazy template.

### 2.4 Abstract Interpretation

The core of abstract interpretation is approximating concrete execution semantics with abstract semantics.

Basic structure:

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

Type inference can be viewed as a form of abstract interpretation:

```text
Concrete values 1, 2, 3         -> abstracted as int64
Concrete values "a", "b"        -> abstracted as str
Concrete values 1 or "a"        -> abstracted as TypeSet{int64, str}
Concrete objects A/B            -> abstracted as ClassType(A/B)
Concrete variant tag            -> abstracted as KnownTag(i) / UnknownTag({i,j})
```

It requires defining a lattice:

```text
Bottom: unreachable / no value
Singleton type: exactly T
TypeSet: possible T1 | T2 | ...
Top: unknown / any valid Cy value
```

and a `join` operation:

```text
join(int64, int64) = int64
join(int64, str) = TypeSet{int64, str}
join(TypeSet{int64,str}, str) = TypeSet{int64,str}
join(unreachable, T) = T
join(T, unknown) = unknown
```

Abstract interpretation provides the theoretical foundation for the desired model: "simulating execution" at compile time over abstract values, conservatively merging along uncertain paths.

### 2.5 Data-Flow Analysis / Kildall Worklist

Data-flow analysis represents a program as a CFG and propagates state between basic blocks.

Basic algorithm:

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

Key points:

- Transfer functions must be monotonic.
- Lattice height must be finite, or widening must be introduced.
- Loops are handled naturally via fixed points.
- Edge transfer functions encode guard narrowing.

Takeaways for Cy:

- The current `TypeInferrer` is an AST walk with conservative loop handling; the new algorithm should support a CFG/worklist mode.
- `if`, `match`, `try`, and loops can all be unified as CFG edges.
- `break`, `continue`, `return`, and `raise` are CFG terminators or jump edges rather than special recursive statement cases.

### 2.6 Sparse Conditional Constant Propagation

SCCP is a compiler optimization algorithm with strong relevance here. It propagates constants via abstract interpretation over SSA, executing only reachable branch edges based on branch conditions.

Typical lattice:

```text
UNDEF < CONST(c) < OVERDEFINED
```

Branch handling:

```text
if condition abstract value is CONST(true):
  only true edge executable
elif CONST(false):
  only false edge executable
else:
  both edges executable
```

Takeaways for Cy type inference:

- Constant booleans, not only types, can participate in path pruning.
- `if isinstance(x, T)` can refine `x` separately on the true and false edges, much like SCCP tracks executable branch edges.
- `match` can prune unreachable cases based on tag or constant patterns.
- SSA/sparse form can reduce redundant propagation, though the first version can start with an HIR CFG + environment.

### 2.7 Occurrence Typing / Flow-Sensitive Narrowing

Both occurrence typing and TypeScript narrowing refine a variable's "currently usable type" at specific control-flow locations.

Typical example:

```text
def f(x: int64 | str):
    if isinstance(x, int64):
        # x current type = int64
    else:
        # x current type = str
```

Two distinct concepts are involved:

```text
declared/storage type of x = int64 | str
current flow type of x in branch = int64 or str
```

The official TypeScript documentation similarly emphasizes that the type system analyzes possible execution paths and refines values to more specific types after type guards and assignments.

Takeaways for Cy:

- `declared_type` and `flow_type` must be kept distinct.
- The member set of a `variant` is its storage bound; inside a branch, its flow type may be a singleton.
- Assignment resets the current flow type.
- Aliasing, references, and field mutations can invalidate narrowing.

### 2.8 Refinement Type Inference

Refinement types extend types with predicates:

```text
{ v: T | predicate(v) }
```

For example:

```text
{ v: int64 | v > 0 }
```

Full refinement types are not Cy's current goal, but several ideas carry over:

- Guards produce path conditions.
- Path conditions participate in narrowing.
- Selected built-in predicates can be interpreted as type refinements.

Introducing an SMT solver is not recommended for the first version. Type-level refinements suffice initially:

```text
isinstance(x, T)
type(x) is T
match variant tag
None check
hasattr/interface check
literal enum/tag check
```

### 2.9 Comparative Summary

| Algorithm | Core Mechanism | Parts Suited for Cy | Parts Unsuited for Direct Adoption |
| --- | --- | --- | --- |
| Hindley-Milner / W | Type variables + unification + let-generalization | Local unknowns, generic parameters, recursive return placeholders | Imperative assignment, subtyping, flow narrowing, variant tags |
| Constraint-based inference | Generate constraints, then solve | Local constraints for calls, generics, operators, and overloads | Whole-program monolithic constraint graph |
| Bidirectional typing | Two modes: synthesize and check | Explicit type contexts, call args, containers, variant boxing | Context-free expressions still need other mechanisms |
| Abstract interpretation | Abstract execution + lattice + fixpoint | Primary algorithm; closely matches "simulating execution" | Requires careful lattice and widening design |
| Data-flow worklist | Propagate in/out state over CFG | Unified handling of `if`/`loop`/`match`/`try` | Requires constructing a CFG or virtual CFG from HIR |
| SCCP | Reachable edges + abstract value propagation | Constant-condition pruning, guard-edge refinement | Type lattices are more complex than constant lattices |
| Occurrence typing / narrowing | Flow type varies with control flow | `variant`/union narrowing | Requires invalidation rules for aliasing and mutation |
| Refinement inference | Predicate constraints | Future enhancement for path conditions | Avoid SMT in the first version |

## 3. Target Semantics for Cy

The proposed inference mechanism follows these semantic principles.

### 3.1 Layered Type Facts

Every expression or variable position has three layers of type information:

```text
declared_type:
  Storage/interface upper bound declared in source code or signatures.

possible_type:
  Set of types the value may hold at runtime according to static analysis.
  Represented as a TypeSet or variant when multiple types are possible.

current_type:
  Most precise usable type at the current control-flow point.
  May be a singleton or a tagged variant.
```

Example:

```text
let x: variant[int64, str] = ...

declared_type = variant[int64, str]
possible_type = {int64, str}

if isinstance(x, int64):
    current_type = int64
else:
    current_type = str
```

If a variable has no explicit annotation:

```text
let x = cond ? 1 : "a"
```

The new algorithm can infer:

```text
possible_type = {int64, str}
inferred_storage_type = variant[int64, str]
current_type = variant[int64, str] with tag unknown
```

Whether implicit storage variants are permitted at the source level is a language policy decision. The algorithm layer can emit:

```text
InferredVariant([int64, str], materialization=ImplicitCandidate)
```

The frontend can then be configured to:

- allow implicit variants;
- allow implicit variants only for local variables; or
- require an explicit annotation while suggesting `variant[int64, str]` in diagnostics.

### 3.2 Two Dimensions of `variant`

A `variant` is not just a "set of types"—it also involves whether the runtime tag is known.

Suggested internal representation:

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

Example:

```text
let x: variant[int64, str] = 1
```

After initialization:

```text
storage = variant[int64, str]
possible_members = {0}
tag_state = Known(0)
current_type = int64
```

After a branch join:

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

After a guard:

```text
if isinstance(x, str):
    tag_state = Known(1)
    current_type = str
```

### 3.3 Certainty and Uncertainty Markers

To make "assign concrete type if statically determined, otherwise attach an uncertainty marker" precise, we define:

```text
TypeCertainty:
  Exact:
    At runtime, this position is guaranteed to have this exact type.

  UnionExact:
    At runtime, this position is guaranteed to belong to this finite set,
    but the current path cannot determine which member.

  Conservative:
    The analysis made a conservative approximation for termination or
    module boundaries; the set may be larger than the actual runtime set.

  Unknown:
    The analysis could not establish a useful upper bound.
```

For expressions:

```text
ExprTypeFact:
  type_set: TypeSet
  current_type: HirType | None
  certainty: TypeCertainty
  reasons: list[Origin]
```

Rules:

- If `type_set` has a single member and `certainty` is not `Unknown`, `current_type` can be set to that member.
- If `type_set` has multiple members, `current_type` is typically a variant/union view.
- If the enclosing context requires a concrete type, attempt narrowing or member-wise checking.
- If still undetermined, report an error or require explicit dynamic dispatch.

### 3.4 Static Union Constraints vs. Storage Variants

Cy already distinguishes between:

- `A | B` in a storage context becoming `variant[A, B]`; and
- `A | B` in parameter or generic constraint positions being a static union constraint.

The new algorithm must preserve this distinction:

```text
TypeSet:
  Internal set of possible types used during analysis.

HirUnionType:
  Static constraint indicating a type parameter or parameter position accepts several candidates.

HirVariantType:
  Runtime storage type with a tag and memory layout.
```

Conversion rules:

```text
TypeSet -> HirVariantType:
  Occurs only in storage materialization contexts.

TypeSet -> HirUnionType:
  Occurs only in static constraint contexts.

HirVariantType -> TypeSet:
  Used for flow narrowing and member dispatch.

HirUnionType -> TypeSet:
  Used to check whether an actual type satisfies a constraint.
```

## 4. Abstract Domain Design

### 4.1 Type Sets

```python
TypeId = str  # normalized stable identity

class TypeSet:
    members: frozenset[TypeId]
    top: bool = False
    bottom: bool = False
```

Semantics:

```text
bottom:
  Unreachable or no value.

singleton {T}:
  Definitely type T.

finite set {T1, T2}:
  May be any one of these types at runtime.

top:
  Any type. Should appear only during error recovery, at external dynamic boundaries, or when widening overflows.
```

Operations:

```text
join(a, b)
meet(a, b)
subtract(a, b)
is_subset(a, b)
normalize()
to_storage_type(policy)
to_constraint_type(policy)
```

`join`:

```text
join(bottom, x) = x
join(top, x) = top
join({A}, {A}) = {A}
join({A}, {B}) = {A, B}
```

`meet` (used for guards):

```text
meet({A, B}, {B, C}) = {B}
meet({A}, {B}) = bottom
```

`subtract` (used for `else` branches):

```text
subtract({A, B, C}, {B}) = {A, C}
```

### 4.2 Abstract Values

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

Field meanings:

- `type_set` is the core representation.
- `storage_type` is the actual storage type of a variable or field (either an explicit annotation or an inferred variant candidate).
- `current_type` is the type directly usable at the current control-flow point.
- `const_value` supports conditional pruning and literal tags.
- `variant` describes the runtime variant tag.
- `callable` describes function values, overload sets, templates, and closures.
- `ref` describes `ref`/`cref`/`vref`/`uref` and aliasing risks.
- `certainty` indicates whether the type is fully determined.

### 4.3 Binding State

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

`version` supports invalidation:

- Assignment `x = ...` increments `version`.
- Narrowing records a dependency on `(binding_id, version)`.
- If an alias or ref write may affect the binding, dependent narrowings are invalidated.

### 4.4 Environment

```python
class TypeEnv:
    bindings: dict[BindingId, BindingFact]
    path_conditions: tuple[PathPredicate, ...]
    reachable: bool
    return_values: TypeSet
    effects: EffectSet
```

`TypeEnv.join`:

```text
reachable:
  OR

bindings:
  BindingFact.join per binding

path_conditions:
  Typically cleared at merge, or retain only predicates common to all incoming paths

return_values:
  union/join

effects:
  union
```

`BindingFact.join`:

```text
declared_type:
  Must match, or take the declaration-site type according to scoping rules.

storage_type:
  Keep if both sides share the same explicit type.
  If unannotated and the type set grows, infer a variant candidate according to policy.

value:
  AbstractValue.join.

initialized:
  Definitely initialized only if all incoming paths are initialized.

escaped:
  OR.
```

### 4.5 Finiteness and Widening

To guarantee termination for loops and recursion, lattice height must be bounded.

Recommended strategy:

- `TypeSet` permits only normalized concrete type IDs.
- When `TypeSet` cardinality exceeds a threshold, depending on context:
  - if a declared variant or interface upper bound exists, widen to that bound;
  - if members belong to a class family, widen to the lowest common nominal base or interface surface;
  - otherwise, widen to `top` and emit a low-priority diagnostic.
- If a loop header grows for more than `N` consecutive iterations, trigger widening.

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

A default `max_variant_members` of 8 is recommended for the first version. Implicit variants with more than 8 members rarely generate good code or clear error messages.

## 5. Core Algorithm

### 5.1 Overall Pipeline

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

Function body:

```text
analyze_function(func, call_context):
  cfg = build_cfg(func.body)
  initial_env = env_from_params(func.params, call_context)
  result = analyze_cfg(cfg, initial_env)
  return function_summary(result.return_values, effects, diagnostics)
```

CFG analysis:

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

### 5.2 Expression Inference

The expression API should be bidirectional:

```python
infer_expr(expr, env) -> AbstractValue
check_expr(expr, expected: ExpectedType, env) -> AbstractValue
```

`infer_expr` examples:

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

`check_expr` examples:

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

### 5.3 Assignment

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

Key policies:

- Explicit types take precedence; the actual value must be assignable.
- Without an explicit type, a singleton type becomes the storage type directly.
- Without an explicit type and with multiple possible types, produce an inferred variant candidate.
- If policy disallows implicit variants, emit a diagnostic suggesting an explicit annotation.

### 5.4 `if` / `elif` / `else`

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

`refine_by_condition` supports:

```text
isinstance(x, T):
  true:  x.type_set = meet(x.type_set, TypeSet(T))
  false: x.type_set = subtract(x.type_set, TypeSet(T))

x is None:
  true:  meet with NoneType
  false: subtract NoneType

type(x) is T:
  same as isinstance, but requires exact runtime type

match tag:
  partition according to variant tag

hasattr/interface predicate:
  filter candidate classes by interface surface
```

### 5.5 `match`

`match` is even better suited to variants than `if`.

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

### 5.6 Loops

Loops must be solved with a fixpoint.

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

Simplified first-version behavior:

- Analyze the `while` body at least once to discover type growth.
- If the condition is constant `false`, the body is unreachable.
- If the condition is constant `true` with no `break`, the code after the loop is unreachable.
- After an ordinary `while`, variable types come from the false edge of the converged header fixpoint.

### 5.7 Functions and Recursion

Function analysis uses summaries.

```python
class FunctionSummary:
    key: FunctionKey
    param_types: tuple[AbstractValue, ...]
    return_value: AbstractValue
    effects: EffectSet
    status: Unseen | InProgress | Solved
    origins: tuple[Origin, ...]
```

Call resolution:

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

Mutual recursion requires a global worklist:

```text
pending summaries form SCCs
solve each SCC by fixpoint:
  initialize returns to bottom or declared return
  repeat analyze functions in SCC
  join return summaries
  until stable or widening
```

Policies:

- If a function has an explicit return type, `return` statements are checked against that expected type and the summary return is that type.
- Without an explicit return type, the summary return is joined across all `return` statements.
- Multiple return types produce an inferred variant candidate.
- If policy disallows implicit function return variants, require an annotation.

### 5.8 Calls, Overloads, and Generics

Call resolution should not be hardcoded into abstract execution; delegate it to `CallResolverPort`.

Input:

```python
CallQuery:
  callee
  arg_values: list[AbstractValue]
  expected_return: ExpectedType | None
  context
```

Output:

```python
CallResult:
  selected: HirFunction | Builtin | DynamicDispatch
  arg_expected_types: list[HirType]
  return_value: AbstractValue
  effects: EffectSet
  diagnostics
```

For a variant receiver:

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

For overloads:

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

For generics:

```text
for each arg/param:
  collect type parameter constraints
solve mapping
check constraints
instantiate
analyze instantiated function or use cached summary
```

### 5.9 Exceptions and `try`

`try` constructs CFG edges as follows:

```text
try body normal edge -> after try
try body raise edge  -> matching handlers
handler normal edge  -> after try
finally edge         -> always executes
```

First-version simplification:

- Analyze the normal exit of the `try` body.
- Create an exception binding for each handler.
- Join handler exits with the `try` normal exit.
- Transfer `finally` over the joined environment.
- `raise` terminates the current normal flow and records the exception effect in `env`.

Exception types are also `AbstractValue`s:

```text
raise E
  E must be subtype of Exception
  current flow stops
  env.effects.raises += type(E)
```

### 5.10 References, Aliasing, and Narrowing Invalidation

References are the feature most likely to erode flow-sensitive precision in Cy.

Recommended rules:

- Permit strong updates for immutable values and ordinary local variables.
- Mark a variable `escaped=True` if captured by `ref`, passed to an unknown function, or stored into an object field.
- Narrowings on an escaped binding are valid only across mutation-free regions.
- When a call may write through a `ref[T]` parameter, increment the corresponding binding's `version` and clear its narrowings.
- Treat `vref` as a dynamic boundary: retain only its interface surface and never assume a concrete class unless a guard re-establishes it.

Example:

```text
if isinstance(x, A):
    mutate_ref(ref(x))
    # narrowing of x to A is invalidated; revert to declared/storage possible types
```

## 6. Standalone Module Design

Recommended experimental module layout:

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

This module does not depend directly on `TypeInferrer` mixin state; it accesses HIR and the type system strictly through ports.

### 6.1 `domain.py`

Defines core data structures:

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

Requirements:

- Use frozen dataclasses wherever possible.
- Perform all type comparisons using normalized `TypeId`s.
- Do not rely on `repr(type)` as the final identity (acceptable only temporarily in an adapter).

### 6.2 `lattice.py`

Defines lattice operations:

```python
join_type_set
meet_type_set
subtract_type_set
widen_type_set
join_value
join_env
env_less_equal
```

Requirements:

- All joins must be monotonic.
- Configurable `max_variant_members`.
- Joins record origins to support diagnostics explaining "which paths contributed to this variant."

### 6.3 `env.py`

Defines environment operations:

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

The environment distinguishes:

- lexical bindings
- field bindings
- temporary expression bindings
- pattern bindings

### 6.4 `cfg.py`

The first version can use a lightweight virtual CFG:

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

To avoid modifying HIR up front, a `StructuredAnalyzer` can be provided first:

```text
analyze_stmt_list
analyze_if
analyze_while
analyze_match
```

while still organizing its internals around "in/out env + join + fixpoint", allowing a later swap to a real CFG.

### 6.5 `expr.py`

Bidirectional expression interface:

```python
class ExprAnalyzer:
    def infer(self, expr, env) -> AbstractValue
    def check(self, expr, expected, env) -> AbstractValue
```

It delegates overload and generic resolution to `CallResolverPort` rather than deciding them directly.

### 6.6 `transfer.py`

Statement transfer functions:

```python
transfer_stmt(stmt, env) -> TransferResult
transfer_block(block, env) -> TypeEnv
```

`TransferResult`:

```python
normal: TypeEnv | Unreachable
breaks: list[TypeEnv]
continues: list[TypeEnv]
returns: list[AbstractValue]
raises: list[AbstractValue]
diagnostics: list[Diagnostic]
```

### 6.7 `narrowing.py`

Handles guard and pattern refinements:

```python
refine_condition(expr, env) -> tuple[true_env, false_env]
refine_isinstance(subject, target, env)
refine_type_is(subject, target, env)
refine_none_check(subject, env)
refine_match_pattern(subject, pattern, env)
```

Every narrowing carries a dependency:

```text
NarrowingDependency(binding_id, version)
```

Any assignment or mutation invalidates dependent narrowings.

### 6.8 `calls.py`

Defines the abstract call-resolution adapter:

```python
class CallResolverPort(Protocol):
    def resolve_call(self, query: CallQuery) -> CallResult: ...
    def resolve_operator(self, query: OperatorQuery) -> CallResult: ...
    def resolve_constructor(self, query: ConstructorQuery) -> CallResult: ...
```

The existing `cyc/hir/semantic_analysis/call_resolution.py`, `generic_calls.py`, and `operator_calls.py` can be wrapped behind this port incrementally.

### 6.9 `functions.py`

Function summaries and interprocedural fixpoints:

```python
class FunctionAnalyzer:
    def get_summary(function_key, arg_values, expected_return) -> FunctionSummary
    def solve_scc(function_keys) -> None
```

Cache key components:

```text
FunctionKey
+ normalized arg TypeSet tuple
+ generic type args
+ receiver type if method
+ capture env shape for local function/lambda
```

### 6.10 `ports.py`

Isolates current `cyc` type nodes:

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

In this way, `cyc/typeflow` neither inherits from the current `TypeInferrer` nor depends on internal mixin state.

### 6.11 `engine.py`

Public entry point:

```python
class TypeFlowEngine:
    def analyze_module(self, module, services) -> ModuleTypeFlowResult
    def analyze_function(self, function, context) -> FunctionSummary
```

Output:

```python
class ModuleTypeFlowResult:
    expression_facts: dict[NodeId, AbstractValue]
    binding_facts: dict[BindingId, BindingFact]
    function_summaries: dict[SummaryKey, FunctionSummary]
    diagnostics: list[Diagnostic]
    rewrites: list[Rewrite]
```

## 7. Roadmap for Integrating Into `cyc`

### 7.1 Phase 1: Read-Only Experimental Analysis

Goals:

- Preserve all existing compiler behavior.
- Run after `NameResolver`, either before or after the current `TypeInferrer`.
- Emit a report comparing results against current `resolved_type`.

Implementation:

```text
TypeFlowEngine.analyze_module(module)
  -> collect facts
  -> do not mutate HIR except optional debug metadata
```

Verification:

- Run typeflow reports across the existing test suite.
- Identify discrepancies between the current `TypeInferrer` and the new algorithm.

### 7.2 Phase 2: Take Over Expression and Local Variable Inference

Goals:

- Take over type facts for literals, names, containers, assignments, `if`, and `match`.
- Continue using the current call resolver and `_check_assignable`.

Integration points:

- `cyc/hir/semantic_analysis/expressions.py`
- `variables.py`
- `flow.py`
- `match_flow.py`
- `variant.py`

### 7.3 Phase 3: Loops and Function Summaries

Goals:

- Handle loops via worklist/fixpoint.
- Infer function returns from summaries.
- Handle recursion and mutual recursion via placeholders and SCCs.

Integration points:

- `function_context.py`
- `loops.py`
- `statements.py`

### 7.4 Phase 4: Variant Materialization

Goals:

- Generate inferred variant candidates when unannotated local variables join multiple types.
- Insert variant boxing where runtime storage requires it.
- Avoid dynamic dispatch whenever context statically pins the active member.

Decision required:

- Whether implicit variants become part of source-level language semantics.
- If not, the algorithm still emits diagnostic suggestions.

### 7.5 Phase 5: Replace the Main `TypeInferrer` Pipeline

Goals:

- Turn `TypeInferrer` into an adapter/facade.
- Migrate actual state management into `cyc/typeflow`.
- Preserve existing interfaces to the monomorphizer, MIR lowering, and codegen.

## 8. Refinement of Key Rules

### 8.1 Whether `join` Produces a `variant`

Recommended policy matrix:

| Context | Multiple Concrete Types After `join` | Behavior |
| --- | --- | --- |
| Unannotated local variable | Generate inferred variant candidate |
| Local variable with `variant[...]` annotation | Narrow member set; storage retains annotation |
| Local variable with non-variant annotation | Check each branch for assignability; error otherwise |
| Unannotated function return | Generate inferred return variant candidate |
| Annotated function return | Check each `return` for assignability |
| Function parameter | Do not change parameter storage; update flow current type only |
| Field | Require explicit annotation by default; avoid implicit field layout changes |
| Global | Require explicit annotation by default; avoid implicit ABI changes |

### 8.2 Variant Member Calls

```text
v: variant[A, B]
v.m()
```

Rules:

1. If the current tag is known to be `A`, resolve `A.m` directly.
2. If the tag is `{A, B}`:
   - if both `A` and `B` define `m` with compatible parameter lists and joinable return types, allow the call;
   - otherwise, require narrowing first.
3. If the call involves `ref`/`self` mutation, verify that mutation effects are compatible across all candidates.

### 8.3 Field Access

```text
v.field
```

Rules:

- If `current` is a singleton, perform ordinary field lookup.
- If `TypeSet` has multiple members:
  - if all members define the field, join the field types and allow the access;
  - if any member lacks the field, report an error listing the missing members.
- If the joined field types have multiple members, form a derived variant/`TypeSet`.

### 8.4 Binary Operators

```text
a + b
```

Rules:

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

This accepts:

```text
if isinstance(x, int64):
    x + 1
```

while rejecting:

```text
x: variant[int64, str]
x + 1  # str + int64 invalid unless str operator exists
```

### 8.5 Return Inference

Unannotated function:

```text
return_values = join(all reachable returns)
if empty and fallthrough:
  add NoneType
if multiple:
  inferred return = variant[...]
```

Annotated function:

```text
for each return:
  check return value against annotation
fallthrough:
  check NoneType against annotation
```

Recursion:

- With an explicit return type, recursive calls use the annotation directly.
- Without a return type, use `ReturnPlaceholder` and solve the final `TypeSet` via SCC fixpoint.

### 8.6 Diagnostics

Each `TypeSet` member carries an origin:

```text
TypeOrigin:
  node
  path
  line
  reason
```

When a branch join produces a variant, diagnostics can explain why:

```text
x inferred as variant[int64, str]
  int64 from branch at foo.cy:10
  str   from branch at foo.cy:12
```

When a member cannot be statically resolved:

```text
cannot call method 'm' on x because x may be:
  A: has m(self) -> int64
  B: missing m
Narrow with isinstance(x, A) or convert to vref[Interface].
```

## 9. Soundness and Correctness Constraints

### 9.1 Soundness

Analysis results must be conservative:

```text
runtime_type(value at program point) ∈ abstract_type_set(program point)
```

except in the presence of:

- undefined behavior;
- external unsafe/native functions violating their declared signatures;
- explicit user casts or unsafe operations.

### 9.2 Monotonicity

All transfer functions must be monotonic:

```text
env1 <= env2
=> transfer(stmt, env1) <= transfer(stmt, env2)
```

Otherwise, worklist convergence is not guaranteed.

### 9.3 Termination

Guarantees:

- `TypeSet` has a cardinality threshold.
- Loops use widening.
- Recursive summaries use SCCs + widening.
- Generic specialization uses caching and an instantiation limit.

### 9.4 No Leakage

Before MIR lowering, none of the following may remain:

- `Unknown` types;
- unresolved placeholders;
- inferred variant candidates with undecided materialization;
- impossible `bottom` expressions in reachable code.

## 10. Relationship to the Current Implementation

The current `cyc` compiler already provides:

- the `TypeInferrer` mixin architecture;
- `_check_assignable` and `_resolve_type`;
- variant boxing helpers;
- `isinstance`/`match` narrowing;
- the monomorphizer;
- definite assignment analysis.

The new module is not a ground-up rewrite, but an upgrade to the state model:

| Current Implementation | New Module |
| --- | --- |
| `_assigned` set | `BindingFact.initialized` |
| `_match_narrowing_stack` | `TypeEnv.path_conditions` + `NarrowingDependency` |
| AST recursive walk | CFG/worklist or structured worklist |
| Expression `resolved_type` | `AbstractValue` + `current_type` |
| Scattered variant helpers | `VariantFact` + `TypeSet` lattice |
| Function `_inferring_functions` set | `FunctionSummary.status` + SCC |
| Implicit local behavior | Policy-driven materialization |

Phase 1 can directly reuse:

- `HirType` nodes;
- `_resolve_type`;
- `_check_assignable`;
- call resolution;
- variant boxing rewrites;

and then progressively replace the state-flow machinery.

## 11. Suggested Implementation Order

1. Add `cyc/typeflow/domain.py` and `lattice.py`, decoupled from HIR.
2. Write unit tests for `TypeSet`, `AbstractValue`, and `TypeEnv`.
3. Implement a `TypeSystemPort` adapter for current HIR.
4. Implement a minimal structured analyzer for literals, names, assignments, and `if`.
5. Add `isinstance` narrowing.
6. Add branch joins producing inferred variant candidates.
7. Add `while` fixpoints.
8. Wire up `CallResolverPort`.
9. Add function summaries and recursive placeholders.
10. Diff outputs against the existing `TypeInferrer`.
11. Finalize the language policy for implicit variants.
12. Begin having the current `TypeInferrer` consume `typeflow` results.

## 12. Minimal Verifiable Prototype

Start by supporting a small subset:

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

Expected analysis:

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

Then extend to loops:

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

Expected:

```text
x after loop = variant[int64, str]
g return = variant[int64, str]
```

## 13. References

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

## 14. Final Recommendation

Position Cy's new type inference algorithm as:

```text
A configurable flow-sensitive abstract type execution engine
```

Rather than chasing a whole-program "most general type" in one shot, aim for a more practical target:

- Produce a conservative yet precise possible type set at every program point.
- Assign a concrete type when the set is a singleton.
- Generate a variant candidate when multiple types are possible.
- Statically pin concrete members at guards, `match` arms, calls, field accesses, and operators whenever possible.
- When static pinning is not possible, preserve an explicit uncertainty marker and let context decide between member-wise static dispatch, variant runtime dispatch, a `vref`/interface dynamic boundary, or a diagnostic error.

This aligns with the goal of "simulating execution at compile time" while integrating smoothly with Cy's HIR, `variant`, `vref`, monomorphizer, and MIR lowering.

## 15. Goal Coverage Checklist

Mapping of this document's sections to its three goals:

| Goal | Coverage |
| --- | --- |
| Survey existing type inference algorithms and understand their mechanics | Section 2 surveys HM/Algorithm W, constraint-based inference, bidirectional typing, abstract interpretation, data-flow worklists, SCCP, occurrence typing, and refinement inference, detailing core data structures, workflows, applicability, and limitations |
| Design a scheme for "compile-time simulated execution + static control-flow analysis + multi-type variant inference + context-aware certainty/uncertainty markers" | Sections 3–5 define Cy's target semantics, the `TypeSet`/`AbstractValue`/`TypeEnv` abstract domain, the variant tag/certainty model, and transfer/fixpoint algorithms for `if`/`match`/loops/functions/calls/refs |
| Abstract into a relatively independent algorithm and module for incremental integration into Cy | Sections 6–7 specify the `cyc/typeflow` module layout, port/adapter boundaries, and phased integration roadmap into `cyc`; Sections 8–12 detail key rules, correctness constraints, implementation order, and a minimal prototype |
