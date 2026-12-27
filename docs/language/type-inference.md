> **Language**: **English** · [简体中文](type-inference.zh-CN.md)

# Cy Type Inference Guide

The entry point for Cy's type inference is `TypeInferrer` in `cyc/hir/semantic_analysis/type_inference.py`.

It runs right after name resolution:

```text
parse source
  -> HirBuilder
  -> NameResolver
  -> TypeInferrer
  -> ConstEvaluator
  -> Monomorphizer
  -> NameResolver
  -> TypeInferrer
  -> MIR/LLVM
```

This document focuses on the current implementation. It covers variables, expressions, functions, classes, calls, containers, references, protocols/interfaces, variants, and control flow, but it is not a global constraint solver. More precisely, it is:

```text
Bottom-up type inference over the HIR tree
+ Assignability checking at explicit type boundaries
+ Call-site overload, generic, and varargs instantiation
+ Definite assignment analysis over control flow
```

In other words, Cy's type inference is intentionally local, structured, and compiler-engineering-friendly rather than Hindley-Milner whole-program constraint solving.

## Core File Map

`TypeInferrer` itself is thin; the actual logic is split across mixins:

```python
class TypeInferrer(
    BuiltinCallInferenceMixin,
    CallExpressionInferenceMixin,
    CallInferenceMixin,
    ClassAssignInferenceMixin,
    ClassInferenceMixin,
    ConstructorInferenceMixin,
    CrefTypeSupportMixin,
    ExceptionInferenceMixin,
    ExpressionFormInferenceMixin,
    ExpressionInferenceMixin,
    FlowInferenceMixin,
    FunctionInferenceMixin,
    LoopInferenceMixin,
    OperatorInferenceMixin,
    ProtocolInferenceMixin,
    StatementInferenceMixin,
    TupleTypeSupportMixin,
    VariantTypeSupportMixin,
    VariableInferenceMixin,
    TypeCheckSupportMixin,
):
```

Responsibilities by file:

| File | Primary Responsibility |
| --- | --- |
| `type_inference.py` | `TypeInferrer` entry point, global state initialization, top-level declaration traversal |
| `type_checks.py` | `_resolve_type`, `_check_assignable`, compatibility checks for type aliases, primitives, containers, references, class interfaces, and variants |
| `expressions.py` | `_infer_expr` main expression dispatch, literals, binary and unary operators |
| `expression_forms.py` | Specific expression forms: attributes, subscripts, `ref`/`cref`/`vref`, `new`, list/dict/set/tuple literals |
| `statements.py` | Statement dispatch: `return`, assignments, `if`/`while`/`for`/`try`/`match` |
| `variables.py` | Variable declarations, initialization, redefinition, and class/function/type-alias bindings |
| `function_context.py` | Function body inference, parameter/return state management, template function skipping |
| `calls.py` | Function call resolution, argument completion, and argument coercion |
| `call_expressions.py` | Name calls, method calls, constructor calls, type-object calls, `*args`/`**kwargs` expansion |
| `call_resolution.py` | Selecting a matching candidate from an overload set |
| `generic_calls.py` | Monomorphization/specialization for generics, duck parameters, union parameters, `*args`, and `**kwargs` |
| `classes.py` | Class field types, method tables, inherited fields, and `__init__` field collection |
| `flow.py` | Definite assignment, branch state merging, and `isinstance` narrowing |
| `loops.py` | `for` target variable inference for `range`/list/dict/set/tuple/protocol iterators |
| `builtin_calls.py` | Built-in calls such as `range`, `len`, `iter`, `enumerate`, `alloc`, and `dealloc` |
| `protocol.py` | Class interface and hard `Protocol` satisfaction, closed interface surfaces, runtime `vref` support |
| `variant.py` | `variant`/`union` boxing, member selection, and narrowing |

## Overview of Supported Capabilities

Core capabilities currently implemented in type inference include:

- Primitive types: `int8` through `uint64`, `float32`/`float64`, `bool`, `str`, and `NoneType`.
- Literal inference: integers default to `int64`, floats to `float64`, strings to `str`, booleans to `bool`, and `None` to `NoneType`.
- Explicit variable type checking: `let x: T = expr` checks that `expr` is assignable to `T`.
- Inferred variable declarations: `let x = expr` takes `initializer.resolved_type`.
- Function return type inference: when no explicit return type is given, it is inferred from `return` values.
- Function call inference: selects the target function from the callee, argument types, and overload set.
- Method calls: supports instance methods, `@staticmethod`, `@const` receivers, and inherited method lookup.
- Constructor calls: class-name calls, type-object calls, and type-alias constructors.
- Container types: `list[T]`, `dict[K, V]`, `set[T]`, `tuple[...]`, and `array[T, N]`.
- Reference types: `ref[T]`, `cref[T]`, `vref[T]`, and `uref`.
- Class interfaces: `@interface` closed surfaces, hard `Protocol` requirement checks, and runtime `vref[Interface]`.
- Unions and variants: assignment compatibility, boxing, and `isinstance`/`match` narrowing.
- Overload resolution: selects candidates by argument types.
- Generic/template functions: generates monomorphized instances at call sites.
- `*args` and `**kwargs`: expands and specializes template functions at call sites.
- Definite assignment: variables must be assigned before use.
- Control-flow merging: merges assigned and deleted-reference states across `if`/`while`/`match`/`try` branches.

The overall style is "explicit types first, local inference to fill in the rest." Most complex inference happens at call sites rather than by constructing a whole-program constraint graph.

## `TypeInferrer.infer()` Main Flow

At a high level, the entry point performs:

```python
def infer(self, module: HirModule):
    reset internal state
    collect class/type alias/class-interface bindings
    resolve top-level type aliases
    infer each top-level declaration
    check hard Protocol/interface requirements
    cache runtime interface classes
    infer generated monomorphized function instances
    return module
```

In more detail:

1. Reset per-run internal state:
   - `_assigned`
   - `_deleted_refs`
   - `_mono_instances`
   - `_inferred_functions`
   - `_inferring_functions`
   - `_inferred_classes`
   - `_inferring_classes`
   - `_match_narrowing_stack`
2. Collect module-level type environments:
   - `_classes`
   - `_type_aliases`
   - `_protocols`
3. Select the current module's grounding:
   - `_grounding = grounding_for_module(module.name)`
4. Mark top-level variables as assigned:
   - `_module_assigned`
   - `_assigned`
5. Resolve top-level type aliases first.
6. Walk `module.declarations` and invoke `_infer_decl()`.
7. After class inference finishes, verify hard `Protocol` / interface requirements.
8. Monomorphized functions generated during inference are queued in `_mono_instances`, inferred one by one, and appended to `module.declarations`.

## State Fields

`TypeInferrer` is stateful rather than pure; it maintains contextual state while traversing HIR.

Key state fields:

| Field | Meaning |
| --- | --- |
| `_assigned` | Variable names definitely assigned along the current control-flow path |
| `_deleted_refs` | Reference variable names definitely deleted along the current control-flow path |
| `_module_assigned` | Module-level assigned variables used to seed `_assigned` upon entering a function body |
| `_current_return_type` | Expected return type of the current function |
| `_infer_current_return_type` | Whether the current function's return type should be inferred from `return` statements |
| `_current_class` | Class currently being inferred |
| `_current_function` | Function currently being inferred |
| `_classes` | Map from visible class names to `HirClass` in the current module |
| `_type_aliases` | Map of visible type aliases in the current module |
| `_protocols` | Map of legacy/internal protocol carriers visible in the current module; the user-facing surface comes primarily from class interfaces |
| `_grounding` | Primitive and built-in grounding visible to the current module |
| `_mono_instances` | Monomorphized function instances generated during inference |
| `_match_narrowing_stack` | Stack of temporary type-narrowing environments for `isinstance`/`match` branches |

This state explains why `TypeInferrer` is more than a plain AST visitor: it also tracks active control-flow state and enclosing function/class context.

## Type Resolution: `_resolve_type`

`_resolve_type()` in `type_checks.py` resolves HIR type nodes into concrete forms.

Common transformations:

- `HirUnresolvedType("int64")` -> `HirPrimitiveType(INT64)`
- `HirUnresolvedType("bool")` -> `HirPrimitiveType(BOOL)`
- Class alias -> underlying class name
- Type alias -> deep-copy target type and resolve recursively
- Generic class type -> instantiate or retrieve the concrete generic class instance
- `ref[T]`, `cref[T]`, `list[T]`, `dict[K, V]`, `tuple[...]`, etc. -> recursively resolve inner types
- `variant[...]` / `union[...]` -> resolve members and normalize

Note that many call sites invoke `_resolve_type()` before comparing or checking types. HIR types may therefore remain in unresolved-name form until materialized at a semantic check boundary.

## Type Compatibility: `_check_assignable`

`_check_assignable(declared, inferred)` is the core of Cy's type checker.

It answers the question:

```text
Can an expression of type `inferred` be assigned to a location expecting `declared`?
```

Typical call sites:

- Variable declarations: `x: T = value`
- Assignments: `x = value`
- Returns: `return value`
- Function call arguments: `f(value)`
- Container element writes: `list[i] = value`
- Protocol, variant, reference, and coercion checks

Key rules supported:

- Identical primitive types are assignable.
- Integer types are mutually assignable.
- Floating-point types are mutually assignable.
- `float64` accepts selected integer types.
- `None` is only assignable to `NoneType` or nullable reference types.
- `ref[T]`, `cref[T]`, and `vref[T]` each enforce their own assignment rules.
- `list[T]`, `dict[K, V]`, and `set[T]` check inner types recursively.
- The unknown element type `?` of an empty container is accepted in explicit-type contexts.
- `tuple` requires matching arity and element-wise compatibility.
- `array[T, N]` requires compatible element types and either `...` or matching lengths.
- `variant` requires `inferred` to match one member of `declared`, or both variants to have matching members.
- `union` requires `inferred` to be assignable to at least one member.
- Protocol/interface targets require the class to satisfy the interface/protocol.
- Nominal class types require the same class or a subclass relationship.

This function is the closest equivalent to a formal typing-rule table in Cy's type system.

## Expression Inference: `_infer_expr`

`_infer_expr(expr)` in `expressions.py` is the main expression inference dispatcher.

Its pattern is:

```text
Recursively infer sub-expressions
Then compute and write expr.resolved_type from the expression form
```

Key cases:

### Name References

`HirNameRef` inspects `resolved_def` produced by name resolution:

- Variable: uses the variable's `resolved_type`.
- Function: ensures the function is inferred, then builds `HirFuncType`.
- Class / protocol: builds `HirTypeObjectType`.
- Built-in call name: deferred to call inference.
- Missing definition: reports an undefined name error.

It also checks definite assignment:

```text
Variable name not in _assigned -> Variable used before assignment
```

### Literals

Literal rules are straightforward:

```text
int   -> int64
float -> float64
str   -> str
bool  -> bool
none  -> NoneType
```

### Binary Operations

`HirBinOp` infers both operands first:

```python
self._infer_expr(expr.left)
self._infer_expr(expr.right)
expr.resolved_type = self._binop_type(expr)
```

`_binop_type()` handles:

- Operator overloads first.
- Comparisons and membership tests returning `bool`.
- `and`/`or` returning `bool`.
- Dedicated rules for `ref + int64`, `ref - int64`, and `ref - ref`.
- `str + str` returning `str`.
- `list[T] + list[T]` returning `list[T]`.
- Primitive operations resolved via magic methods in grounding (such as `__add__` and `__sub__`).

### Unary Operations

Unary `not` returns `bool`. `+`, `-`, and `~` map to primitive grounding methods:

```text
+x -> __pos__
-x -> __neg__
~x -> __invert__
```

### Call Expressions

`HirCall` delegates to `_infer_call_expr()`, one of the most involved paths in type inference (covered separately below).

### Attributes, Subscripts, References, and Containers

Instead of crowding `expressions.py`, these delegate to `expression_forms.py`:

- `_infer_attr_expr`
- `_infer_subscript_expr`
- `_infer_ref_expr`
- `_infer_cref_expr`
- `_infer_vref_expr`
- `_infer_list_literal`
- `_infer_tuple_literal`
- `_infer_dict_literal`
- `_infer_set_literal`

This keeps `_infer_expr` as a clean dispatch table while housing detailed typing rules in dedicated helpers.

## Variable Declaration Inference

Variable declaration logic lives in `variables.py`.

### With Initializer, Without Explicit Type

```cy
let x = 1
```

Flow:

```text
infer initializer
x.resolved_type = initializer.resolved_type
mark x assigned
```

Empty container exception:

```cy
let xs = []
```

This fails because an empty container lacks enough information to infer its element type; an explicit annotation is required:

```cy
let xs: list[int64] = []
```

### With Initializer and Explicit Type

```cy
let x: int64 = 1
```

Flow:

```text
resolve declared type
infer initializer
apply coercion guided by declared type if needed
check_assignable(declared, initializer.resolved_type)
x.resolved_type = declared
```

Container literals in an explicit-type context use storage-directed inference—for example, `list[int64]` resolves `[]` to `list[int64]`.

### Without Initializer, With Explicit Type

```cy
let x: int64
```

Flow:

```text
x.resolved_type = int64
```

Readability is still governed by `_assigned`: having a declared type does not imply the variable is definitely assigned along the current path.

### Redefinition / Rebinding

If name resolution marked a declaration with `_is_redefinition`, inference runs `_infer_var_redefinition()`, which:

- Infers the new initializer.
- Verifies assignability to the original variable type if one already exists.
- Rejects reassigning `const`.
- Rejects reassigning `cref`.
- Preserves the original target type.

## Function Inference

Function logic lives in `function_context.py`.

### Skipping Template Functions

If a function uses any of the following features and is not already a concrete instance, `_infer_function()` marks it as a template and returns early:

- `*args`
- `**kwargs`
- Union parameter templates
- Duck parameters (parameters without type annotations)
- Generic type parameters

Such functions wait until call sites provide concrete argument types, at which point concrete instances are generated and inferred.

### Entering a Function Body

Before inferring a function body, `TypeInferrer` saves outer state and installs function-local state:

```text
_current_return_type
_infer_current_return_type
_assigned
_deleted_refs
_current_generic_params
_current_function
_current_class
_grounding
```

Upon entering the body:

- `_assigned` starts from `_module_assigned`.
- Function parameters are added to `_assigned`.
- Captured variables are added to `_assigned`.
- Default parameter expressions are inferred and checked for assignability to their parameter types.

When function body inference finishes, all outer state is restored so nested functions, class methods, and built-in functions do not pollute each other.

### Return Types

When a function has an explicit return type:

```cy
def f() -> int64:
    return 1
```

Each `return` checks:

```text
check_assignable(int64, value.resolved_type)
```

When a function omits its return type:

```cy
def f():
    return 1
```

The first non-`None` return sets `_current_return_type`, which is written back to `func.return_type` at the end of function inference.

Mixing bare `return` and value `return` in an inferred-return function is currently forbidden:

```cy
def f():
    if cond:
        return
    return 1
```

This triggers:

```text
Cannot mix bare return and value return in an inferred-return function
```

## Statement Inference

Statement dispatch lives in `statements.py` and covers:

- Variable declarations
- Type aliases
- `return`
- Expression statements
- Assignments
- `del`
- `if`
- `match`
- `while`
- `for`
- `try`
- `raise`
- Nested functions

Assignment handling distinguishes target forms:

- Name assignment
- Tuple destructuring
- Attribute assignment
- Call-target assignment (for example, `ref` dereference writes)
- Subscript assignment

Typical assignment flow:

```text
infer value
infer/normalize target
check target writable
coerce value if needed
check_assignable(target_type, value_type)
mark target assigned
```

## Control Flow and Definite Assignment

`flow.py` manages control-flow state via two sets:

```text
_assigned
_deleted_refs
```

### `if` Branches

An `if` statement:

1. Infers the condition expression.
2. Snapshots the pre-`if` state.
3. Infers `then`, `elif`, and `else` branches independently.
4. Intersects the states of all branches that can fall through.

Why intersection? Because after `if`, a variable is definitely assigned only if every reachable path assigned it.

### `while`

After an ordinary `while` loop, state normally reverts to the pre-loop snapshot because the loop body might execute zero times.

If the condition is compile-time constant `True`, exit states from `break` statements are collected and intersected instead.

### `isinstance` Narrowing

`if isinstance(x, T):` pushes a temporary narrowed type onto `_match_narrowing_stack` for the `then` branch.

At the top of `_infer_expr()`:

```python
narrowed_type = self._match_narrowed_expr_type(expr)
```

If the expression matches an active narrowing entry, the narrowed type is used directly.

An entry is matched by a structural key (`cyc/hir/match_narrowing.py`). The lookup compares the keys on the stack with the expression part by part and stops where they differ, instead of building the key of the whole expression, so the cost of a lookup follows the length of the keys and not the size of the expression.

### `match` Narrowing

`match` narrowing lives in `match_flow.py` and follows the same mechanism: each `case` establishes its own temporary narrowing scope and restores the stack when leaving the case.

## Function Call Inference

Call inference is split across `call_expressions.py`, `calls.py`, and `call_resolution.py`.

### `_infer_call_expr`

Call inference first infers the callee and arguments:

```text
infer callee
infer positional args
infer keyword args
expand *args
expand **kwargs
```

It then dispatches by call form:

- Type-alias constructor
- Nullary `ref` load: `ref_value()`
- Class constructor
- Type-object constructor
- Variant type-object constructor
- Built-in call
- Attribute call: `obj.method(...)`
- Name call: `f(...)`
- Function-value call

If none apply, it reports an unresolved call error.

### Name Calls

`_infer_name_call_expr()` inspects `expr.callee.resolved_def`:

- `HirFunction`: regular function call.
- `HirClass`: constructor call.
- `HirVarDecl` (function alias): function-value call.
- `HirVarDecl` (class alias / type object): constructor call.
- Built-in name: delegated to built-in call inference.

### Method Calls

`_infer_class_method_call()` performs:

1. Locate the class from the receiver type.
2. If the receiver is `cref` or read-only, allow only `@const` methods or `@staticmethod`.
3. Look up the method overload set.
4. Select an overload from argument types.
5. Monomorphize for `*args`, `**kwargs`, duck, union, or generic parameters.
6. Complete default arguments and coerce arguments.
7. Write back:
   - `expr.resolved_func`
   - `expr.resolved_type`

### Overload Resolution

`call_resolution.py` provides a thin wrapper:

```python
resolve_call_overload(overloads, display_name, expr, ...)
```

It extracts:

```text
arg_types = [arg.resolved_type for arg in expr.args]
kwarg_types = {name: arg.resolved_type for kwargs}
```

and invokes `Overloads.resolve(...)`.

Core behavior of `Overloads.resolve()`:

- Finds candidates matching the call's argument types.
- Scans candidates in reverse order so later-defined or later-imported overloads win ties.
- Selects the more specific candidate where specificity comparison applies.
- Raises `No overload ... matches call` if no candidate matches.

## Generics and Call-Site Monomorphization

Generic call logic lives in `generic_calls.py`.

Several categories of template functions are specialized at call sites:

- Generic parameters
- Duck parameters
- Union parameters
- `*args`
- `**kwargs`

Typical flow:

```text
detect that the target function is still a template
  -> collect concrete types from call arguments
  -> deepcopy the template function
  -> rename, e.g. name__duck_... / name__va_...
  -> substitute parameter types or rewrite the body
  -> register in _mono_instances or owner_class.members
  -> run _infer_function() on the new instance
```

Generics in Cy are therefore compile-time monomorphized concrete instances rather than runtime generics.

## Class Inference

Class logic lives in `classes.py`.

`_infer_class(cls)` performs:

1. Skip generic class templates until instantiation.
2. Resolve base types.
3. Infer base classes.
4. Check multiple-inheritance field conflicts.
5. Collect explicitly declared fields.
6. Infer `__init__` overloads and collect field types from `self.x = value`.
7. Merge external field assignment records.
8. Populate:
   - `cls._direct_field_types`
   - `cls._field_types`
   - `cls._method_defs`
   - `cls._associated_type_bindings`
9. Infer non-`__init__` methods.

Class field types therefore come from two sources:

- Explicit field declarations in the class body.
- Assignments to `self.field` inside `__init__`.

If a field already has a declared type, assignments in `__init__` must be assignable to that type.

## Containers and Subscripts

Container inference spans `expression_forms.py`, `tuple_types.py`, and supporting helpers.

General rules:

- Non-empty list literals infer `list[T]` from their element types.
- Empty list/dict/set literals without an explicit target type raise an error.
- Dict keys must satisfy hashable runtime-type checks.
- Tuples are fixed-length heterogeneous types: `tuple[T1, T2, ...]`.
- Arrays carry both an element type and a compile-time length.
- `obj[index]` infers by container type:
  - `list[T]` -> `T`
  - `array[T, N]` -> `T`
  - `dict[K, V]` -> `V`
  - `tuple[...]` + integer literal -> element type at that index
  - `ref[T]` -> `T`
  - Sequence protocol -> item type returned by `__getitem__`

For subscript assignments, the assigned value is checked for assignability to the item type.

## Reference Types

Reference logic lives in `refs.py` and `expression_forms.py`.

Main types:

- `ref[T]`: mutable reference.
- `cref[T]`: read-only reference.
- `vref[T]`: virtual reference used for interface/runtime dynamic dispatch.
- `uref`: untyped/raw reference for low-level use.

Key rules:

- `ref(expr)` requires `expr` to be an addressable lvalue.
- `cref(expr)` also requires an lvalue and produces a read-only reference.
- `cref[T]` in rvalue positions may automatically load/coerce.
- Method calls through `cref` allow only `@const` methods or `@staticmethod`.
- `del` currently supports `ref[class]` and `ref[array[T, N]]`.

## Built-ins and Grounding

`TypeInferrer` holds a `_grounding` object obtained via:

```python
grounding_for_module(module.name)
```

It supplies low-level signatures for primitive and built-in operations.

For example, primitive operators do not rely solely on hard-coded Python tables; they query grounding:

```text
int64.__add__(int64) -> int64
float64.__truncdiv__(...) -> ...
```

`builtin_calls.py` handles language-level built-in calls:

- `range`
- `len`
- `enumerate`
- `iter`
- `alloc`
- `dealloc`

These are not ordinary user function calls; they carry specialized typing rules and lowering metadata.

## Class Interfaces and Runtime `vref`

Interface and `vref` logic lives primarily in `protocol.py` (the filename retains the earlier implementation name; the user-facing surface has moved to `class` + `@interface`, with hard contracts written as `class Interface(Protocol)`).

Type inference currently supports:

- Checking whether a class satisfies a soft interface or hard `Protocol` requirement.
- `@interface` closed ABI signature checking, while ordinary function/method annotations remain constraints.
- Runtime support checks for `vref[Interface]`.
- Return type inference for interface method calls.
- Trap slots for missing soft-interface implementations, and compile-time errors at concrete actual boundaries for missing hard `Protocol` implementations.

Plain type annotations remain constraints: `x: Interface` constrains an argument or value to satisfy the class interface and is not equivalent to `vref[Interface]` storage. A value enters the vtable-backed dynamic boundary only when `vref[Interface]` is written explicitly.

## Variants, Unions, and Narrowing

`variant.py` and `flow.py` jointly implement variant/union semantics.

Core behaviors:

- Assigning to `variant[...]` boxes values into the matching variant member.
- `union` acts as a multi-candidate static constraint in parameter and generic-bound positions.
- `isinstance(x, T)` narrows a variant to a matching member within the guarded branch.
- `match` cases establish temporary narrowed types in the same way.

Narrowing never mutates a variable's declared type permanently; it takes effect only inside the active control-flow branch via `_match_narrowing_stack`.

## Error Reporting Style

Type inference errors raise `TypeInferError` with the prefix:

```text
Type error: ...
```

`load_semantic_hir()` catches it and wraps it as:

```text
ModuleLoadError("Type error in <file>: ...")
```

Common diagnostics include:

- Undefined name or function
- Variable used before assignment
- Cannot assign inferred type to declared type
- Unsupported operator
- No overload matches call
- Empty container initializer requires explicit type
- Return type mismatch
- Mixed bare return and value return
- `ref`/`cref` write violation
- Tuple destructuring arity mismatch
- Class field duplicate/conflict
- Protocol not satisfied

## Walkthrough: Variable Declaration

```cy
let x: int64 = 1
let y = x + 2
```

Inference trace:

```text
infer x initializer:
  literal 1 -> int64
  check_assignable(int64, int64)
  x.resolved_type = int64
  mark x assigned

infer y initializer:
  infer x -> read x.resolved_type = int64
  infer 2 -> int64
  infer x + 2:
    primitive __add__(int64, int64) -> int64
  y.resolved_type = int64
  mark y assigned
```

## Walkthrough: Function Call

```cy
@overload
def pick(x: int64) -> int64:
    return x + 1

@overload
def pick(x: bool) -> int64:
    return 10

let a = pick(3)
```

Inference trace:

```text
NameResolver:
  bind pick to overload set

TypeInferrer:
  infer literal 3 -> int64
  resolve overload pick(int64)
  selected = pick__ov1
  infer selected function if needed
  complete/coerce args
  call.resolved_func = selected
  call.resolved_type = int64
  a.resolved_type = int64
```

## Walkthrough: Function Return Type Inference

```cy
def score(value: int64):
    return value + 1
```

Inference trace:

```text
func.return_type is None
_infer_current_return_type = True
param value assigned, type int64
infer value + 1 -> int64
first value return sets _current_return_type = int64
function end writes func.return_type = int64
```

Recursive call sites read the function or method's currently effective return type; if an ordinary function body is still being inferred, any declared return constraint must already be available to callers rather than treating the not-yet-inferred result as `NoneType`.

Without an explicit return annotation, mixing bare or `None` returns with value returns is an error. With an explicit return annotation, `return None` is a value return checked against the target type's assignment and storage rules: nullable `ref[T]` accepts it, whereas `cref[T]` and non-nullable primitives reject it; bare `return` is still checked separately as a valueless return.

## Walkthrough: Definite Assignment After `if`

```cy
let x: int64

if cond:
    x = 1
else:
    x = 2

print(x)
```

Inference trace:

```text
before if: x is not in _assigned
end of then branch: x is in _assigned
end of else branch: x is in _assigned
after if (intersection): x remains in _assigned
print(x) succeeds
```

Without `else`:

```cy
if cond:
    x = 1
print(x)
```

Because one path after `if` does not assign `x`, `x` is excluded from the intersection and the subsequent read fails with `Variable used before assignment`.

## Design Trade-offs

### Strengths

- Clear structure: each HIR node category has a well-defined inference entry point.
- Tight integration with name resolution: calls, fields, imports, and overloads build directly on `resolved_def` and scopes.
- Straightforward compile-time monomorphization: generics, duck parameters, `*args`, and `**kwargs` all specialize cleanly at call sites.
- Backend-friendly: inference annotates HIR nodes directly so MIR lowering can consume `resolved_type`, `resolved_func`, and metadata without re-inferring.
- Practical flow checks: definite assignment and narrowing already handle most real-world code patterns.

### Costs

- No global constraint solver, so cross-statement and cross-function backward inference is limited.
- Complex logic is spread across many mixins, requiring jumps across files when tracing call chains.
- Inference mutates HIR in place (coercions, boxing, argument completion, appending monomorphized instances).
- Template functions require call sites to trigger instantiation, so inspecting a definition alone may not reveal its final concrete types.
- Typing rules, lowering metadata, and runtime ABI are sometimes coupled (for example, built-ins, exceptions, `ref`/`vref`, and container protocols).

## Recommended Reading Order

To read the implementation systematically, follow this order:

1. `cyc/hir/semantic_analysis/type_inference.py`
   - See which mixins `TypeInferrer` composes.
   - Trace how `infer()` initializes state and walks declarations.
2. `cyc/hir/semantic_analysis/type_checks.py`
   - Understand `_resolve_type()` and `_check_assignable()` first.
3. `cyc/hir/semantic_analysis/expressions.py`
   - Read the `_infer_expr()` main dispatcher.
4. `cyc/hir/semantic_analysis/variables.py`
   - See how variable declarations derive types from initializers.
5. `cyc/hir/semantic_analysis/function_context.py`
   - See how function state is entered/restored and how return types are inferred.
6. `cyc/hir/semantic_analysis/statements.py`
   - See how `return`, assignments, and `if`/`for`/`try`/`match` plug in.
7. `cyc/hir/semantic_analysis/call_expressions.py`
   - See how call expressions are classified.
8. `cyc/hir/semantic_analysis/calls.py` and `call_resolution.py`
   - See overload selection, argument completion, and coercion.
9. `cyc/hir/semantic_analysis/generic_calls.py`
   - See how generic and template functions are monomorphized.
10. `cyc/hir/semantic_analysis/classes.py`
    - See how class field and method metadata are constructed.
11. `cyc/hir/semantic_analysis/flow.py`
    - See definite assignment and narrowing.

This path covers the backbone of Cy's type inference and answers most questions about how a given expression obtains its type.

## Summary

Cy's type inference is an engineering-oriented HIR semantic pass: running after name resolution, it writes `resolved_type` bottom-up onto expressions and declarations, enforces assignability at explicit type boundaries, performs call-site overload resolution and template instantiation, and tracks control-flow state to verify definite assignment, reference deletion, and type narrowing.
