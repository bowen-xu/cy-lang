> **Language**: **English** · [简体中文](overload-resolution.zh-CN.md)

# Cy Function Overloading and Overwriting

This document describes Cy's current function overloading and overwriting semantics, along with how the compiler implements them in the HIR stage. For all other syntax rules not explicitly covered here, see [grammar.md](grammar.md).

## Design Goals

Function overloading in Cy is purely static. When loading a module, the compiler first collects the signatures of top-level functions, classes, class methods, and global declarations, and only then analyzes function bodies and performs type inference. Call targets must be resolved statically at compile time from argument types; if no candidate matches, compilation fails.

Core rules:

- Both module-level functions and class methods can be overloaded or overwritten.
- A plain `def name(...)` overwrites: it discards previously visible candidates for `name` in that scope and starts a new candidate set with the current function.
- `@overload def name(...)` overloads: it appends the current function to the candidate set for `name` in that scope.
- `from module import name` is a plain binding, semantically equivalent to replace.
- `@overload from module import name` is an overload import, semantically equivalent to append.
- Top-level imports may appear anywhere at module top level before `main()`; the source order of imports and function definitions affects the final candidate order.
- Local functions defined inside a function body do not participate in overload sets. A local function is an ordinary local symbol that can shadow an outer function of the same name.
- Local functions cannot use `@overload` or generic type parameters, and their parameters and return type must be explicitly annotated.
- `main()` is the entry point executed when a module runs directly; importing a module does not execute its `main()`.

This model intentionally avoids dynamic overload binding. Control flow inside a function body never alters the overload set of a name, and local functions never participate in overload merging across control flow.

## Module Top-Level Order

Module top-level code enforces only one ordering rule: `main()` must appear last.

```text
imports / classes / functions / global variables
main function
```

In other words, imports may be interleaved with class, function, and global variable declarations:

```cy
def foo(x: int64) -> int64:
    return 1

@overload
from other import foo

@overload
def foo(x: bool) -> int64:
    return 3

def main() -> int64:
    return foo(1) + foo(True)
```

The compiler applies these top-level bindings in source order. Any import, class, function, or global variable declaration appearing after `main()` is an error.

## Core Concepts

Each scope holds three categories of binding information:

```text
HirScope
  parent: HirScope | None
  symbols: dict[str, HirNode]
  overloads: dict[str, Overloads]
  imports: dict[str, ImportBinding | ImportBindingGroup]
```

`symbols` handles regular name resolution. `overloads` stores the materialized final overload sets in the current scope. `imports` stores lazy import bindings that have not yet been materialized.

### Overloads

`Overloads` represents the final candidate set for a source name within an owning scope:

```text
Overloads
  name: str
  funcs: list[HirFunction]
  kind: "overload" | "overwrite" | None
  imported_from: list[ImportedSymbol]
```

The order of `funcs` is determined by binding order in source code and never changes at call sites. Resolution scans `funcs` in reverse order, so later matching candidates have higher priority.

`imported_from` only records provenance metadata after materialization to track which candidates in the local overload set came from imports. It does not participate in matching.

### ImportBinding

A plain naked-name import does not immediately copy the imported module's function set; instead, it records a lazy binding:

```text
ImportBinding
  local_name: str
  source_overloads: Overloads
  source_module: HirModule | None
  source_name: str | None
```

`ImportBinding` is materialized on first naked-name overload resolution, or when a local `@overload def` extends that imported name: the compiler clones the source module's final overload set into the current module's `scope.overloads[local_name]`.

This clone is owned independently by the importing module. Adding further overloads in the current module does not affect the source module or any other importer.

### ImportBindingGroup

Multiple `@overload from ... import ...` statements can merge into the same local name:

```cy
@overload
from a import foo

@overload
from b import foo
```

Internally, `ImportBindingGroup` stores multiple sources:

```text
ImportBindingGroup
  local_name: str
  sources: list[ImportBinding]
```

Upon materialization, the compiler clones each source's final overload set in import order and merges them into the current module's own `Overloads(local_name)`.

### HirResolvedImport and ScopeBinding

During import resolution, syntactic forms are first lowered into explicit records:

```text
HirResolvedImport
  local_name: str
  imported_module: HirModule
  source_name: str
  mode: "replace" | "overload"
```

Top-level function definitions and function imports are then unified into scope bindings:

```text
ScopeBinding
  target_name: str
  mode: "replace" | "append"
  source: HirFunction | ImportBinding
```

Mapping from syntax to bindings:

```text
def foo(...)                         -> ScopeBinding("foo", "replace", HirFunction)
@overload def foo(...)               -> ScopeBinding("foo", "append", HirFunction)
from mod import foo                  -> ScopeBinding("foo", "replace", ImportBinding)
@overload from mod import foo        -> ScopeBinding("foo", "append", ImportBinding)
from mod import foo as bar           -> ScopeBinding("bar", "replace", ImportBinding(source_name="foo"))
@overload from mod import foo as bar -> ScopeBinding("bar", "append", ImportBinding(source_name="foo"))
```

`NameResolver` applies these bindings in the source order of `module.body`, so local functions and imported function sets follow the exact same replace/append rules.

## Binding Rules

There are only two binding operations: `replace` and `append`.

### replace

`replace` resets the visible binding for a name.

Local function replace:

```text
def foo(...)

scope.imports.pop("foo")
scope.overloads["foo"] = Overloads(
  funcs = [local foo],
  kind = "overwrite",
)
```

Import replace:

```text
from mod import foo

scope.overloads.pop("foo")
scope.imports["foo"] = ImportBinding(mod.foo)
```

Therefore, if a module defines `foo` locally and then performs a plain import of `foo`, the import overwrites the local definition:

```cy
def foo(x: int64) -> int64:
    return 1

from b import foo
```

Subsequent naked-name calls `foo(...)` use the lazy import binding to `b.foo`.

### append

`append` adds candidates to the overload set for a name.

Local function append:

```text
@overload
def foo(...)

if scope.imports["foo"] exists and scope.overloads["foo"] does not exist:
  materialize imported overload set first

scope.overloads["foo"].funcs.append(local foo)
```

Import append:

```text
@overload
from mod import foo

if scope.overloads["foo"] exists:
  clone mod.foo final set and append cloned funcs
else:
  merge ImportBinding(mod.foo) into scope.imports["foo"] lazily
```

Thus `@overload from ... import ...` explicitly expresses that the current module's `foo` extends the imported `foo`.

## Candidate Matching

Overload resolution does not perform complex specificity ranking, nor does it treat multiple matching candidates as an ambiguity error. The rule is:

```text
Scan the final funcs list in reverse order; the first matching candidate wins.
```

Pseudocode:

```python
for func in reversed(overloads.funcs):
    if matches(func, arg_types, kwargs):
        return func
return None
```

Matching checks include:

- Positional argument count.
- Keyword arguments.
- Default parameter values.
- Primitive and class type assignability.
- Generic type variable binding.
- Consistency of repeated occurrences of the same generic type variable.
- Generic constraint checking.
- Skipping the leading `self` parameter on method calls.
- Basic `*args` / `**kwargs` shape checks.

If no candidate matches, `TypeInferrer` reports an error:

```text
No overload of <name> matches call
```

### Latest Match Wins

```cy
def foo(x: int64, y: float64 = 1.0) -> int64:
    return 1

@overload
def foo(x: int64) -> int64:
    return 2

@overload
def foo(x: int64, y: bool = True) -> int64:
    return 3

def main() -> int64:
    return foo(1)
```

Final internal state:

```text
module.scope.overloads["foo"].funcs = [
  foo__ov1(x: int64, y: float64 = 1.0),
  foo__ov2(x: int64),
  foo__ov3(x: int64, y: bool = True),
]
```

All three candidates match `foo(1)`, but reverse scanning sees `foo__ov3` first, so `foo__ov3` is selected.

## Module Function Overwriting and Overloading

A plain `def` restarts the overload set for that name:

```cy
@overload
def pick(x: bool) -> int64:
    return 10

@overload
def pick(x: float64) -> int64:
    return 20

def before_overwrite() -> int64:
    return pick(1.0)

def pick(x: float64) -> int64:
    return 30

@overload
def pick(x: int64) -> int64:
    return 40
```

Final state:

```text
module.scope.overloads["pick"].funcs = [
  pick__ov3(x: float64),
  pick__ov4(x: int64),
]
```

`pick__ov1(bool)` and `pick__ov2(float64)` remain HIR function definitions, but they were overwritten by the later plain `def pick(float64)` and are no longer in the final overload set.

Note: even though `before_overwrite()` appears before the overwrite, function body analysis runs after the pre-scan, so it also uses the final overload set. `pick(1.0)` inside `before_overwrite()` selects `pick__ov3`.

## Class Method Overwriting and Overloading

Class scopes follow the exact same replace/append rules:

```cy
class Box:
    @overload
    def value(self, x: bool) -> int64:
        return 1

    @overload
    def value(self, x: float64) -> int64:
        return 2

    def value(self, x: str) -> int64:
        return 3

    @overload
    def value(self, x: int64) -> int64:
        return 4
```

Final state:

```text
Box.scope.overloads["value"].funcs = [
  value__ov3(self, x: str),
  value__ov4(self, x: int64),
]
```

`b.value("x")` selects `value__ov3`. `b.value(1)` selects `value__ov4`.

### Method Lookup in Inheritance Hierarchies

For `obj.method(...)`, the current implementation finds the class from the static type of `obj` and collects method overload sets of the same name along the inheritance chain. Candidates are ordered base-first, derived-last:

```text
Base -> Child
combined funcs = Base.method.funcs + Child.method.funcs
```

Resolution still scans in reverse order. Derived candidates are therefore checked first; if a derived candidate matches, it wins immediately. Only if no derived candidate matches does lookup fall back to base candidates.

```cy
class Base:
    def __init__(self):
        pass

    @overload
    def value(self, x: int64) -> int64:
        return 1

class Child(Base):
    def __init__(self):
        pass

    @overload
    def value(self, x: int64, y: int64 = 1) -> int64:
        return 2

def main() -> int64:
    c = Child()
    return c.value(1)
```

Combined candidates:

```text
[
  Base.value__ov1(self, x: int64),
  Child.value__ov1(self, x: int64, y: int64 = 1),
]
```

`c.value(1)` checks `Child.value__ov1` first; `y` takes its default value, so the derived method is selected.

If the derived method has no default value:

```cy
@overload
def value(self, x: int64, y: int64) -> int64:
    return 2
```

`c.value(1)` does not match the derived candidate, continues scanning, and selects `Base.value(self, x)`. Lowering uses the method owner resolved in HIR and emits a call to `Base__value__ov1`.

## Generic Constraints

Generic candidates do not match unconditionally. While checking parameters, the matcher binds generic type variables and validates their constraints:

- The first occurrence of `T` binds it to the argument type.
- Subsequent occurrences of `T` in the same candidate must agree with the bound type.
- `T: SomeType` requires the argument type to be assignable to `SomeType`.
- `T: A | B` requires the argument type to satisfy at least one member constraint.

These constraints filter valid candidates first; reverse scanning then selects the latest matching candidate.

```cy
@overload
def pick[T](x: T) -> int64:
    return 1

@overload
def pick[T: int64](x: T) -> int64:
    return 2

@overload
def fallback[T](x: T) -> int64:
    return 10

@overload
def fallback[T: bool](x: T) -> int64:
    return 20

def use_int() -> int64:
    return pick(1)

def use_fallback() -> int64:
    return fallback(1)
```

Matching trace:

```text
pick(1):
  pick__ov2[T: int64] matches, T = int64
  result = pick__ov2

fallback(1):
  fallback__ov2[T: bool] does not match
  fallback__ov1[T] matches, T = int64
  result = fallback__ov1
```

## Import Rules

Imports fall into three categories.

### Naked-Name Imports

```cy
from mod import foo
from mod import foo as bar
from mod import *
```

Naked-name imports use replace semantics with a lazy `ImportBinding`. They do not immediately copy `mod.foo` into the current module's `scope.overloads`.

```text
scope.imports["foo"] = ImportBinding(source_module=mod, source_name="foo")
scope.overloads["foo"] does not exist yet
```

Actual copying happens upon materialization:

```text
scope.lookup_overloads("foo")
  local overloads["foo"] not found
  imports["foo"] found
  clone imported final funcs into overloads["foo"]
```

### Overload Imports

```cy
@overload
from a import foo

@overload
from b import foo

@overload
def foo(x: bool) -> int64:
    return 30
```

After materialization:

```text
scope.overloads["foo"].funcs = [
  cloned a.foo candidates,
  cloned b.foo candidates,
  local foo(bool),
]
```

Matching still scans in reverse order, so the local `foo(bool)` takes precedence for `bool` arguments; other types try `b.foo` and then `a.foo`.

Aliases use the local name as the overload set name:

```cy
@overload
from a import foo1 as foo, boo1 as boo
```

This adds `a.foo1` as a candidate source for the current module's `foo`, and `a.boo1` as a candidate source for `boo`.

`@overload from a import *` creates an overload import binding for each public function in `a`. Non-function declarations do not enter the merged set of `@overload from ... import *`.

`@overload import a` is illegal because a namespace import introduces no naked-name functions and therefore has no overload set to merge.

### Namespace Imports

```cy
import mod
import mod as alias
```

A namespace import does not create naked-name function bindings and does not insert the imported module's functions into the current module's `scope.overloads`. When calling `mod.foo(...)`, type inference resolves `foo` inside the namespace module's own scope:

```text
mod.foo(...)
  obj.resolved_def is HirModule("mod")
  lookup mod.scope.overloads["foo"]
  resolve inside mod
```

This differs from `from mod import foo`, which creates a lazy naked-name binding in the current module scope so that naked calls `foo(...)` resolve against the current module's independent copy.

## Circular Imports

Overall policy:

```text
Allow declaration cycles; forbid initialization cycles.
```

When loading a module, the compiler first builds HIR and pre-declares the module's class, function, class-method, and global names to form a signature placeholder scope. It then inserts the module into the `compiled` cache with `_loading = True` before recursively processing imports.

If a recursive import encounters a module currently being loaded, it returns the placeholder directly. This allows declaration cycles to succeed:

```cy
# a.cy
import b

def fa() -> int64:
    return 1

def use_b() -> int64:
    return b.fb()
```

```cy
# b.cy
import a

def fb() -> int64:
    return a.fa()
```

Key flow:

```text
load a:
  predeclare a.scope: fa, use_b
  compiled[a] = a placeholder, a._loading = True
  load b:
    predeclare b.scope: fb
    compiled[b] = b placeholder, b._loading = True
    import a -> returns a placeholder
    resolve b.fb body: a.fa resolves from a placeholder
    b._loading = False
  resolve a.use_b body: b.fb resolves from completed b
  a._loading = False
```

Initialization cycles are rejected. If a global initializer references an imported module that is still in the `_loading` state, the compiler reports `Initialization cycle`.

```cy
# a.cy
import b

x: int64 = b.y
```

```cy
# b.cy
import a

y: int64 = a.fa()
```

When processing the initializer for `b.y`, `a` still has `_loading = True`, so compilation fails.

## Local Functions

Local functions do not participate in overload sets:

```cy
@overload
def foo(x: int64) -> int64:
    return 1

def main() -> int64:
    def foo(x: float64) -> int64:
        return 2

    return foo(1.0)
```

Internal state:

```text
module.scope.overloads["foo"].funcs = [foo__ov1(int64)]
main.scope.symbols["foo"] = local foo(float64)
main.scope.overloads does not contain "foo"
```

Inside `main`, `foo(1.0)` binds directly to the local `foo(float64)` without consulting `module.scope.overloads["foo"]`.

The following local function forms are errors:

```cy
def main() -> int64:
    @overload
    def foo(x: int64) -> int64:
        return 1
    return foo(1)
```

```text
Name resolution error: @overload function foo must be defined at module or class level
```

```cy
def main() -> int64:
    def id[T](x: T) -> T:
        return x
    return id(1)
```

```text
Name resolution error: Generic function id must be defined at module or class level
```

```cy
def main() -> int64:
    def foo(x: int64) -> int64:
        return 1
    def foo(x: float64) -> int64:
        return 2
    return foo(1)
```

```text
Name resolution error: Local function foo cannot redefine another local function
```

## Global Initialization and `const`

The compiler pre-loads module, class, function, and class-method signatures before processing global variables. Therefore, a non-`const` global initializer may reference a function defined later in the file:

```cy
x: int64 = value()

def value() -> int64:
    return 1
```

A `const` initializer must be evaluable at compile time:

```cy
x: const[int64] = 1 + 2      # ok
y: const[int64] = value()    # error
z: int64 = value()           # ok at HIR/type stage
```

The backend lowers non-`const` global variables of the current module to module-level storage. When imported functions actually lowered into the current executable reference global variables from their origin module, separate storage is also allocated for those imported globals; if their initializers reference other globals in the same origin module, the compiler transitively collects those dependencies. The backend emits an internal `__cy_module_init()` that executes these initializers in module/source order; the entry block of `main()` calls `__cy_module_init()` before executing user statements in `main()`. Reading a global inside a function loads from that storage, and writing after `global x` stores to the same storage. `global x` must refer to a variable already declared at the top level of the current module and cannot implicitly create a new global.

Class-value globals are destroyed in reverse initialization order inside an internal `__cy_module_fini()`. Before `main()` returns normally, it destroys local RAII objects first and then calls `__cy_module_fini()`. If a built-in exception is raised during global initialization, `__cy_module_init()` destroys already-initialized class-value globals in reverse order and then takes the uncaught exception trap path. Imported modules' `main()` functions are never executed.

## Implementation Map

Primary implementation files:

- [cyc/hir/overloader.py](../../cyc/hir/overloader.py): `Overloads`, `ImportBinding`, `ImportBindingGroup`, `ScopeBinding`, and candidate matching logic.
- [cyc/hir/nodes.py](../../cyc/hir/nodes.py): `HirScope`, `HirImport`, `HirResolvedImport`, and `HirModule`.
- [cyc/hir/modules.py](../../cyc/hir/modules.py): main module loading pipeline, builtins injection, circular import placeholders, and global initialization cycle checks.
- [cyc/hir/module_imports.py](../../cyc/hir/module_imports.py): import/export selection rules, namespace import cloning, and imported module placement.
- [cyc/hir/module_dependencies.py](../../cyc/hir/module_dependencies.py): loading-module reference checks in global initializers and completion of resolved imported call dependencies.
- [cyc/hir/semantic_analysis/name_resolution.py](../../cyc/hir/semantic_analysis/name_resolution.py): applies top-level bindings in source order, constructs scope chains, and enforces local function restrictions.
- [cyc/hir/semantic_analysis/calls.py](../../cyc/hir/semantic_analysis/calls.py): helper logic for looking up overload sets and selecting candidates for module/class/function calls.
- [cyc/hir/semantic_analysis/type_inference.py](../../cyc/hir/semantic_analysis/type_inference.py): invokes overload resolution during type inference and records the result on `HirCall.resolved_func`.
- [cyc/mir/lower.py](../../cyc/mir/lower.py): lowers calls directly from `HirCall.resolved_func` without re-running overload resolution.

Verification entry points:

- [tests/unit/test_scope_overloader.py](../../tests/unit/test_scope_overloader.py)
- [tests/integration/test_scope_overloader_integration.py](../../tests/integration/test_scope_overloader_integration.py)
- [examples/overload_model](../../examples/overload_model)

Common verification commands:

```bash
python -m unittest discover -s tests
python -m compileall cyc tests
python -m cyc.main ir examples/overload_model/import_order_user.cy
python -m cyc.main ir examples/overload_model/import_overload_user.cy
python -m cyc.main ir examples/overload_model/inherited_method_latest.cy
python -m cyc.main ir examples/overload_model/generic_constraint_latest.cy
python -m cyc.main ir examples/overload_model/import_cycle_a.cy
```

## Known Limitations

- Overload resolution currently uses a "latest match wins" rule without more complex specificity ranking.
- `*args` / `**kwargs` perform only basic shape checks and do not yet do full unpacked type matching.
- Top-level runtime statements are not executed as a general module body for imported modules; entry logic should be placed in `main()`.
- Imported modules' `main()` functions are not executed; the current executable invokes internal module init/fini only from the entry module's `main()`.
