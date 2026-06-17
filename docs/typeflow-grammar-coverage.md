# TypeFlow Grammar Coverage Map

This document maps `docs/grammar.md` to the independent `typeflow/` engine.
It is an implementation audit, not a language reference.  The goal is to keep
the TypeFlow scope explicit: static type/state inference belongs here; parser,
MIR, LLVM lowering, vtable layout, destructor emission, runtime traps, and ABI
wrappers belong to `cyc/` unless they require a static TypeFlow fact.

Status keys:

- `Implemented`: represented in `typeflow/`, covered by unit or fixture tests.
- `Partial`: represented, but a narrower subset than `docs/grammar.md`.
- `Pending`: should be implemented in `typeflow/` for the complete plan.
- `Compiler layer`: intentionally outside the independent TypeFlow algorithm.

## Type Surfaces

| Grammar surface | TypeFlow status | Evidence / gap |
| --- | --- | --- |
| Primitive built-ins | Implemented | `int8`/`int16`/`int32`/`int64`, `uint8`/`uint16`/`uint32`/`uint64`, `float32`/`float64`, `bool`, `str`, and `NoneType` are modeled. Numeric literals default to `int64`/`float64` and can be checked into explicit narrower primitive annotations. |
| `list[T]`, `dict[K,V]`, `set[T]`, `tuple[...]` | Implemented | Container type identities, literals, indexing, iteration, membership, static facts, copy/update APIs, and fixtures are implemented. |
| `ilist[T]` | Partial | HIR `HirIListType` adapts as `list[T]`; a distinct ilist-only constructor/check-mode domain is not modeled. |
| `slice` | Partial | Slice expressions and list/string/tuple/list-assignment semantics are modeled; standalone `slice` object identity is not modeled. |
| Generic class instance `Class[T]` | Partial | Type identity and direct generic method/function specialization are implemented; full higher-rank constraints are pending. |
| `ref[T]` | Implemented | Creation, dereference, nullable flow, pointer arithmetic, index/read-through, alias mutation, borrow blocking, unsafe cast boundary. |
| `cref[T]` | Partial | Read-through value/container behavior and read-only class method dispatch are modeled; readonly overloads are selected ahead of mutating/consuming receiver overloads, which are rejected when no readonly candidate applies. Full parser-level `@const` metadata parity remains compiler-layer. |
| `uref` | Implemented | Erased reference boundary, nullable assignment, unsafe restoration checks, no direct dereference. |
| `vref[T]` | Partial | Declared surface validation, interface associated-type closure, dynamic dispatch summary, `type`/`isinstance` known-target reflection, and `hasattr` static surface are modeled; keyed vtable slot identity is compiler-layer/pending. |
| `variant[...]` / `optional[...]` | Implemented | Storage members, current tag certainty, explicit construction, branch/member narrowing, `None` narrowing, method dispatch over closed members. |
| `array[T,N]` | Implemented | Fixed-size identity, construction, default init, indexing, membership, iteration, refs, fixtures, HIR adapter. |
| `const[T]` | Partial | HIR adapter erases to inner type for TypeFlow. Compile-time expression evaluation is compiler-layer. |
| `type[T]` | Partial | Type-object facts and constrained interface filtering are modeled; full dynamic construction over imported dependency actuals is partial. |
| `callable[[...], R]` | Implemented | Callable storage, invoke, overload unions, effects, captures, higher-rank-style local instantiation. |
| Associated type references and constrained protocol targets | Implemented | Adapter and engine support `Interface[Assoc = T]`, defaults, inherited requirements, validation. |
| Storage-context `A | B` vs parameter constraint `A | B` | Implemented | `TypeKind.VARIANT` and `TypeKind.UNION_CONSTRAINT` are distinct; policy controls implicit variant materialization. |

## Expressions

| Grammar surface | TypeFlow status | Evidence / gap |
| --- | --- | --- |
| Literals | Partial | Core literals and constants are modeled. Hex/bin/oct source spelling and exact narrow primitive literal widths are parser/compiler-layer. |
| Name lookup | Implemented | Definite initialization, local/global/nonlocal bindings, captured bindings, moved/deleted diagnostics. |
| List/set/tuple/dict literals | Implemented | Element inference, empty literal check-mode for declared container annotations, static facts. |
| Array construction | Implemented | `ArrayLiteral` plus Cy HIR `HirArrayConsExpr` coverage. |
| Variant construction | Implemented | `VariantCons` and Cy HIR adapter coverage. |
| `new` and constructor calls | Partial | Constructor summary, args/kwargs/defaults and field writes are modeled. Allocation/destructor lowering is compiler-layer. |
| `ref`, `cref`, `vref` expressions | Implemented | `RefOf` models reference creation and surface validation. |
| Unsafe casts | Implemented | `UnsafeCast` models `uref`/ref-like recovery with static alias preservation. |
| `type(expr)` | Implemented | Static type-object facts; known-target `vref` runtime target reflection. |
| `isinstance(expr, T)` | Implemented | Static and variant/member narrowing, interface/constrained interface filtering, ref/vref behavior. |
| `hasattr(expr, name)` | Implemented | Class/interface and ref/cref/vref annotation-surface checks, including unknown mixed variant surface results. |
| Attribute read | Implemented | Class fields, methods as call surfaces, refs/crefs/vrefs, static container/view fields where applicable. |
| Method call | Partial | Class/interface dispatch, variant dispatch, vref declared-surface dispatch, many built-ins. Complete Cy built-in method surface remains pending. |
| Function call | Implemented | User functions, module-qualified functions, overload filtering, recursion, kwargs, static/dynamic `**kwargs` where shape is known enough. |
| Callable invocation | Implemented | `Invoke` and callable storage summaries/effects. |
| `*args` / `**kwargs` | Partial | Static tuple/list-like `*args`, known string-key dict `**kwargs`, and target-aware unknown-shape `dict[str, T]` dynamic `**kwargs` are supported, including unknown-shape `**kwargs` mixed with explicit positional/keyword arguments to fill remaining parameters; possible overlap with explicit arguments or between multiple unknown-shape unpacks is diagnosed, and multiple unpack value types are joined conservatively. |
| Unary/binary/comparison operators | Partial | Numeric/bool/bitwise/comparison/operator overloads are implemented across primitive widths, including deterministic mixed numeric promotion; every future operator surface remains pending policy decisions. |
| Membership | Implemented | Core containers, dict views, strings, sequence protocol, static facts. |
| Ternary and bool short-circuit | Implemented | Branch env splitting and effect-aware statement-context inference, including condition/left-operand effects and skipped-effect paths. |
| Subscript and slice | Implemented | Container/ref-like reads, assignment, slices, protocol `__getitem__`/`__setitem__`. |
| Lambda | Partial | Lambda values, captures, invoke, escape/ownership safety are modeled; full closure lifetime/region safety is pending by design. |
| Local function expression/alias | Partial | Function/callable values are modeled at TypeFlow function-summary level; parser-local nested def lowering details are compiler-layer. |

## Statements And Control Flow

| Grammar surface | TypeFlow status | Evidence / gap |
| --- | --- | --- |
| Variable declaration and typed assignment | Implemented | Annotation check-mode, delayed init, storage variant policy, aliases, field/index assignment. |
| Reassignment | Implemented | Strong updates, storage compatibility, invalidation of stale facts. |
| Destructuring assignment | Implemented | `TupleAssign` destructures tuple values into name, field, index, and dereference targets; Cy HIR tuple assignment targets and JSON fixtures are covered. |
| `del` | Partial | Definite-deleted ref slots and borrow end are modeled; destructor/deallocator emission is compiler-layer. |
| `return` | Implemented | Return joins, annotation checks, and pending-return preservation/override through `finally`, including `try/except/finally` handlers. |
| `raise` | Partial | Built-in exception effects, StopIteration-for-loop handling, and typed `except ... as name` payload binding/routing are modeled for statically known payload classes, including subclass-to-base handlers; dynamic payload routing remains conservative. |
| Expression statement | Implemented | Statement-context expression effects are propagated left-to-right through compound expressions. |
| `if` / `elif` / `else` | Implemented | Adapter lowers `elif` to nested `If`; condition effects are propagated before branch pruning/narrowing/join, with short-circuit skipped-effect paths. |
| `while` | Implemented | Header fixed-point and widening-style member cap through `max_variant_members`; CFG condition edges propagate condition effects before loop true/false narrowing. |
| `for` | Implemented | Iterable binding, tuple targets, break/continue, enumerate/range/iter/view coverage. |
| `break` / `continue` | Implemented | Loop abrupt state and `finally` propagation are modeled. |
| `try` / `except` / `finally` | Implemented | Normal/exception/abrupt joins, typed handler-name initialization, statically known exception handler selection, finally override behavior, and unhandled try-body raise-through-finally propagation are modeled. |
| `match` / `case` | Implemented | Type, literal, tuple, class, rest, guard and bind patterns with narrowing plus finite-residual non-exhaustive diagnostics. |
| `pass` | Implemented | Cy HIR adapter maps to no-op `None` expression statement. |
| `global` | Implemented | Module global storage, writes, import-order initialization. |
| `nonlocal` | Implemented | Captured outer binding writes and lambda reference-capture write-back. |
| Branch ambiguity from outer read/local write | Compiler layer | Name-resolution diagnostic belongs to Cy semantic analysis; TypeFlow consumes resolved binding intent. |

## Functions, Classes, Interfaces, Modules

| Grammar surface | TypeFlow status | Evidence / gap |
| --- | --- | --- |
| Function summaries | Implemented | Direct recursion, mutual recursion, parameter binding, return/effect summaries. |
| Generic functions | Partial | First-order specialization and bounds are implemented; full higher-rank constraint solving is pending. |
| Defaults, keyword args, `*args`, `**kwargs` | Partial | Defaults and common expansion paths are implemented, including target-aware unknown-shape `dict[str, T]` dynamic `**kwargs` mixed with explicit arguments plus ambiguity diagnostics for possible overlap with explicit parameters or other unknown-shape unpacks. |
| Return annotations | Implemented | Annotation checks, tuple returns, explicit `NoneType`, summary boundary const erasure. |
| Method summaries | Implemented | Receiver handling, field writes, interface compatibility, generic methods. |
| Class fields and inheritance | Implemented | Field/method lookup, inherited surfaces, multiple bases in TypeFlow summaries. Layout conflicts are compiler-layer. |
| Constructors and `__init__` | Implemented | New-object summaries and constructor field writes. Heap allocation/lifetime lowering is compiler-layer. |
| `__del__`, `__assign__` | Partial | Effects/ownership and assignment semantics can be represented; deterministic destructor emission and copy-lowering are compiler-layer. |
| Operator overloads | Partial | Core binary/comparison and sequence protocol methods are modeled; full overload-resolution parity with Cy is pending. |
| Interface / Protocol methods | Implemented | Required methods, inherited methods, associated types, defaults, effect compatibility. |
| `@interface` closed ABI | Partial | Static closed surface/assignability is modeled. Slot ABI identity and wrapper/trap generation are compiler-layer. |
| Hard `Protocol` restrictions | Partial | Interface requirements and conformance checks are modeled; concrete parser/decorator restrictions are compiler-layer. |
| `vref` dynamic dispatch | Partial | Static target validation and call summaries are modeled. Exact vtable generation and pointer adjustment are compiler-layer. |
| Module imports | Partial | Module summaries, imports, globals and cycles are modeled for independent fixtures; not yet connected to Cy's concrete module loader/sidecars. |
| Type aliases | Implemented | Alias normalization and cyclic alias diagnostics. |

## Effects, Ownership, And Lowering Readiness

| Grammar surface | TypeFlow status | Evidence / gap |
| --- | --- | --- |
| Mutation/escape effects | Implemented | Function/method/callable effects, declared contracts, propagation and field-fact invalidation. |
| Ownership consume/move | Implemented | Unique/shared/escaped ownership, `Move`, consumed params/receivers, live ref/callable capture borrowers. |
| Lifetime extension for temporaries | Compiler layer | TypeFlow can model reference/capture facts, but scoped destructor scheduling is MIR/codegen. |
| Region/lifetime checking | Partial | Returned and explicitly/effect-escaped ref-like or callable values that may outlive local reference/capture targets are diagnosed at lowering-readiness boundaries; rich region graphs, path-sensitive lifetime relations and allocator-region effects are still pending. |
| Lowering readiness validation | Implemented | Unknown/top/unresolved, moved/deleted, returned-local-ref, returned-closure-capture, and escaped-local-ref/capture lifetime checks with origin metadata and policy gate. |
| Runtime null checks/traps | Compiler layer | TypeFlow tracks nullable/ref-like facts; trap emission is lowering/runtime. |

## Current High-Value Gaps

1. Expand region/lifetime facts beyond direct returned/escaped local
   refs/closures and live ref/callable borrowers.
2. Close remaining Cy HIR adapter unsupported surfaces where they affect static
   inference: richer associated-type metadata and any future HIR expression
   forms.
