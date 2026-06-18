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
| Primitive built-ins | Implemented | `int8`/`int16`/`int32`/`int64`, `uint8`/`uint16`/`uint32`/`uint64`, `float32`/`float64`, `bool`, `str`, and `NoneType` are modeled. Numeric literals default to `int64`/`float64` and can be checked into explicit narrower primitive annotations. `str` covers search/transform/split/join plus `byte_at`, `byte_slice`, `codepoint_at`, `codepoint_len`, and `grapheme_len` type surfaces; constant folding is precise for byte/codepoint operations, `split`/`join` static container facts, and deliberately conservative for non-ASCII grapheme clusters. |
| `list[T]`, `dict[K,V]`, `set[T]`, `tuple[...]` | Implemented | Container type identities, literals, indexing, iteration, membership, static facts, list sort/reverse/update-style mutation facts, field-held container mutation write-back, copy/update APIs, and fixtures are implemented. |
| `ilist[T]` | Partial | HIR `HirIListType` adapts as `list[T]`; a distinct ilist-only constructor/check-mode domain is not modeled. |
| `slice` | Implemented | Slice expressions, `slice(...)` calls, saved slice values used as indexes, built-in `start`/`stop`/`step` and `has_start`/`has_stop`/`has_step` field surfaces, and list/string/tuple/list-assignment semantics are modeled, including static list and tuple facts where bounds are known. |
| Generic class instance `Class[T]` | Partial | Type identity, constructor/method receiver type-argument substitution, field read/write substitution, semantic-HIR default-expanded constructor names such as `Pair__int64_int64`, and direct generic method/function specialization are implemented; full higher-rank constraints are pending. |
| `ref[T]` | Implemented | Creation, dereference, nullable flow, pointer arithmetic, index/read-through, built-in and class method dispatch through referenced object surfaces, sequence protocol dispatch through referenced object surfaces, parameter-local base-class ref upcasts such as `ref[Derived]` to `ref[Base]`, alias mutation, function-summary parameter write-back to caller targets, borrow blocking, unsafe cast boundary. |
| `cref[T]` | Partial | Read-through value/container behavior, readonly built-in method read-through, sequence protocol dispatch through referenced object surfaces, name/field/index lvalue auto-binding for function/method/constructor/lambda-call and declared callable storage parameters, and read-only class method dispatch are modeled; readonly overloads are selected ahead of mutating/consuming receiver overloads, which are rejected when no readonly candidate applies. One positive raw-buffer generic corpus case still fails in Cy semantic-HIR loading before TypeFlow with `cref parameter requires an addressable lvalue`. Full parser-level `@const` metadata parity remains compiler-layer. |
| `uref` | Implemented | Erased reference boundary, nullable assignment, unsafe restoration checks, no direct dereference. |
| `vref[T]` | Partial | Declared and expression-carried surface validation, temporary-object vref construction, soft-interface runtime target allowance, interface associated-type closure, imported interface bounds, module-scoped inherited associated-type defaults, dynamic dispatch summary, sequence/iterator protocol dispatch through declared surfaces, `type`/`isinstance` known-target reflection, `hasattr` static surface, soft-interface effect annotation substitution, overload/trap slot fallback, nested generic/associated slot substitution, and generic type-object static slots are modeled. The exploratory `test_vref_integration.py` report still has 4 failures concentrated in concrete parent-helper/default body modeling, ordinary return constraint concrete override fields, multiple-nominal-base method surface recovery, and one second-base ref upcast case; keyed vtable slot identity is compiler-layer/pending. |
| `variant[...]` / `optional[...]` | Implemented | Storage members, current tag certainty, explicit construction, branch/member narrowing, `None` narrowing, method dispatch over closed members. |
| `array[T,N]` | Implemented | Fixed-size identity, construction, default init, indexing, membership, iteration, refs, fixtures, HIR adapter. |
| `const[T]` | Partial | HIR adapter erases to inner type for TypeFlow. Compile-time expression evaluation is compiler-layer. |
| `type[T]` | Partial | Type-object facts, soft interface class targets, hard Protocol targets, constrained interface filtering, static method dispatch, dynamic type-object variable calls, generic class instance construction, variant type-object storage, and constructor witness calls over statically known class actuals including imported interface-bounded actuals are modeled; ABI-level dynamic construction machinery is compiler-layer. |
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
| `new` and constructor calls | Partial | Constructor summary, args/kwargs/defaults, generic class type-argument substitution, type-object constructor calls, `cref` lvalue parameter binding, and field writes are modeled. Allocation/destructor lowering is compiler-layer. |
| `ref`, `cref`, `vref` expressions | Implemented | `RefOf` models reference creation and surface validation, including explicit vref target types from Cy HIR `HirVrefExpr`, inferred `ref[T]`/`cref[T]` inner target types from semantic HIR, field/list/dict/array/tuple/sequence-protocol index lvalue owner borrows, automatic `cref[T]` parameter binding from lvalue expressions, Cy HIR no-argument ref-call lvalue assignment targets, and ref write-back through mutable lvalues. |
| Unsafe casts | Implemented | `UnsafeCast` models `uref`/ref-like recovery with static alias preservation. |
| `type(expr)` | Implemented | Static type-object facts, type-object identity comparison, type-object values stored/passed/returned, and known-target `vref` runtime target reflection. |
| `isinstance(expr, T)` | Implemented | Static and variant/member narrowing, soft interface and hard Protocol filtering, constrained associated-type interface filtering, ref/vref behavior, and ref member-annotation reflection. |
| `hasattr(expr, name)` | Implemented | Class/interface, soft interface, supported built-in container/string method surfaces, and ref/cref/vref annotation-surface checks, including unknown mixed variant surface results. |
| Attribute read | Implemented | Class fields, interface/soft-interface implementation field surfaces, methods as call surfaces, refs/crefs/vrefs, static container/view fields where applicable. |
| Method call | Partial | Class/interface dispatch, soft interface dispatch, type-object static method dispatch, variant dispatch, ref/cref/vref declared-surface dispatch, many built-ins. Complete Cy built-in method surface remains pending. |
| Function call | Implemented | User functions, module-qualified functions, overload filtering, recursion, kwargs, static/dynamic `**kwargs` where shape is known enough. |
| Callable invocation | Implemented | `Invoke`, callable storage summaries/effects, positional/keyword/`**kwargs` invoke layouts, and Cy HIR function-typed variable/field/indexed-call adaptation, including no-argument indexed callable calls and runtime callable fallbacks from generic-call HIR nodes. |
| `*args` / `**kwargs` | Partial | Static tuple/list-like `*args`, Cy HIR synthetic call-unpack temporaries restored to single-evaluation static `*args`, known string-key dict `**kwargs`, and target-aware unknown-shape `dict[str, T]` dynamic `**kwargs` are supported, including unknown-shape `**kwargs` mixed with explicit positional/keyword arguments to fill remaining parameters; possible overlap with explicit arguments or between multiple unknown-shape unpacks is diagnosed, and multiple unpack value types are joined conservatively. |
| Unary/binary/comparison operators | Partial | Numeric/bool/bitwise/comparison/operator overloads are implemented across primitive widths, including Cy-grounding-aligned bool/integer/float promotion, integer true division, float trunc-division, conservative primitive/string constant folding for safe arithmetic/comparison/unary cases, class unary special methods, class `__bool__` truthiness checks, and reflected comparison overload direction swaps; every future operator surface remains pending policy decisions. |
| Membership | Implemented | Core containers, dict views, strings, range, saved built-in iterators, sequence protocol, static facts. |
| Ternary and bool short-circuit | Implemented | Branch env splitting and effect-aware statement-context inference, including condition/left-operand effects and skipped-effect paths. |
| Subscript and slice | Implemented | Container/ref-like reads, assignment, direct slices, `slice(...)` calls and saved slice values as indexes, protocol `__getitem__`/`__setitem__`, `__getitem__ -> ref[T]` addressable lvalues, and ref-like receiver dispatch through referenced object surfaces. |
| Lambda | Partial | Lambda values, captures, invoke, explicit callable-storage check-mode pinning for duck parameters, escape/ownership safety, returned/escaped capture diagnostics, and per-call summary parameter lifetime materialization are modeled; full closure lifetime/region safety is pending by design. |
| Local function expression/alias | Partial | Local function callable values, Cy HIR nested `HirFunction` statement adaptation, closure capture, captured synthetic function report filtering, `nonlocal` write-back, self-recursive nested-def summaries, returned/escaped capture lifetime diagnostics, call-site summary return-object freshening for function/method/local callable invokes, and recursive summary heap field graph materialization for returned objects, parameter-field writes, and global/captured binding writes are modeled; broader parser-local nested def lowering details remain compiler-layer. |

## Statements And Control Flow

| Grammar surface | TypeFlow status | Evidence / gap |
| --- | --- | --- |
| Variable declaration and typed assignment | Implemented | Annotation check-mode, delayed init, storage variant policy, aliases, field/index assignment, nested field assignment through object-valued field receivers, and field-held container index/method mutation write-back. |
| Reassignment | Implemented | Strong updates, storage compatibility, invalidation of stale facts. |
| Destructuring assignment | Implemented | `TupleAssign` destructures tuple values into name, field, index, and dereference targets, including slot-level local-ref lifetime distribution for dynamic tuple values; Cy HIR tuple assignment targets, including no-argument ref-call lvalues, and JSON fixtures are covered. |
| `del` | Partial | Definite-deleted ref slots and borrow end are modeled; destructor/deallocator emission is compiler-layer. |
| `return` | Implemented | Return joins, annotation checks, and pending-return preservation/override through `finally`, including `try/except/finally` handlers. |
| `raise` | Partial | Built-in exception effects, StopIteration-for-loop handling, bare exception-class raises, annotated always-raise function summaries, and typed `except ... as name` payload binding/routing are modeled for statically known payload classes, including subclass-to-base handlers, class constructor call payloads with arguments, module import-alias constructor payloads, built-in exception record fields (`message`, `type_id`, `payload`), `ExceptionRecord` parameters, semantic-HIR except binding annotations such as user-exception `ref[T]`, payload recovery through `uref`, raised-ref exception surface recovery, `raise e` first-matching handler edge pruning plus handler-body narrowing when the current abstract environment gives `e` a known exception type, `except ... as name` payload binding from exception-edge types, unhandled `raise e` propagation to outer handlers with remaining-member narrowing, no-return `never` differential reporting, and statement-context effects from `raise expr` payload evaluation before propagation; unknown dynamic payload routing remains conservative. |
| Expression statement | Implemented | Statement-context expression effects are propagated left-to-right through compound expressions. |
| `if` / `elif` / `else` | Implemented | Adapter lowers `elif` to nested `If`; condition effects are propagated before branch pruning/narrowing/join, with short-circuit skipped-effect paths, unary `not` refinement inversion, soft-interface class `isinstance` narrowing, nested independent-branch pressure coverage guarding against runtime-path enumeration, chained `elif`-style negative `isinstance` narrowing, repeated assignment invalidation of prior narrowing, and parameterized generated-program soundness checks against concrete boolean input enumeration. |
| `while` | Implemented | Header fixed-point and widening-style member cap through `max_variant_members`, including bounded top preservation for monotonic loop type-set growth; CFG condition edges propagate condition effects before loop true/false narrowing; parameterized generated bounded-loop soundness checks compare TypeFlow return types with concrete boolean input enumeration. |
| `for` | Implemented | Iterable binding, tuple targets, break/continue, enumerate/range/iter/view coverage, including static range length/membership facts when bounds are known, policy-bounded saved iterator/enumerate length/membership facts for statically sized inputs, loop-variable facts joined from static iterator entries where available, static empty-iterable body pruning, and static non-empty iterable zero-iteration pruning. |
| `break` / `continue` | Implemented | Loop abrupt state and `finally` propagation are modeled. |
| `try` / `except` / `finally` | Implemented | Normal/exception/abrupt joins, typed handler-name initialization, statically known exception handler selection, finally override behavior, and unhandled try-body raise-through-finally propagation are modeled. |
| `match` / `case` | Implemented | Type, literal, tuple, class, rest, guard and bind patterns with narrowing plus finite-residual non-exhaustive diagnostics; tuple and rest pattern bindings distribute dynamic tuple local-ref risks by slot, class field matching/bindings can read precise object-field facts through expression subjects, and match inside loop bodies is covered with abrupt loop exit state joining. |
| `pass` | Implemented | Cy HIR adapter maps to no-op `None` expression statement. |
| `global` | Implemented | Module global storage, writes, import-order initialization. |
| `nonlocal` | Implemented | Captured outer binding writes and lambda reference-capture write-back. |
| Branch ambiguity from outer read/local write | Compiler layer | Name-resolution diagnostic belongs to Cy semantic analysis; TypeFlow consumes resolved binding intent. |

## Functions, Classes, Interfaces, Modules

| Grammar surface | TypeFlow status | Evidence / gap |
| --- | --- | --- |
| Function summaries | Implemented | Direct recursion, mutual recursion, parameter binding, return/effect summaries, direct `return param.field` getter materialization from caller-side field facts, explicit return annotation checks across recursive summaries, explicit non-convergence failure at the configured summary iteration limit, and generated small-program soundness checks for summary-backed calls, nested calls, bounded callee loops, and finite recursion. |
| Generic functions | Partial | First-order specialization and bounds are implemented, including top-level recursive generic function summaries, imported module function bodies that call same-module generic siblings, and an incremental specialization-count limit; full higher-rank constraint solving is pending. |
| Defaults, keyword args, `*args`, `**kwargs` | Partial | Defaults and common expansion paths are implemented, including target-aware unknown-shape `dict[str, T]` dynamic `**kwargs` mixed with explicit arguments plus ambiguity diagnostics for possible overlap with explicit parameters or other unknown-shape unpacks. |
| Return annotations | Implemented | Annotation checks, tuple returns, explicit `NoneType`, summary boundary const erasure. |
| Method summaries | Implemented | Receiver handling, field writes, direct `return self.field` getter materialization, interface compatibility, generic methods, and semantic HIR overloaded method source-name grouping. |
| Class fields and inheritance | Implemented | Field/method lookup, inherited surfaces, semantic HIR inferred `_field_types`, and multiple bases in TypeFlow summaries. Layout conflicts are compiler-layer. |
| Constructors and `__init__` | Implemented | New-object summaries, constructor field writes, Cy `new T` initialization into `ref[T]` storage, and `new array[...]` adapter coverage. Heap allocation/lifetime lowering is compiler-layer. |
| `__del__`, `__assign__` | Partial | Effects/ownership and assignment semantics can be represented; deterministic destructor emission and copy-lowering are compiler-layer. |
| Operator overloads | Partial | Core unary/binary/comparison special-method overload sets, reflected arithmetic/bitwise/comparison methods, and sequence protocol methods are modeled, including variant argument splitting; full overload-resolution parity with Cy is pending. |
| Interface / Protocol methods | Implemented | Required methods, inherited methods, associated types, defaults, effect compatibility. |
| `@interface` closed ABI | Partial | Static closed surface/assignability is modeled. Slot ABI identity and wrapper/trap generation are compiler-layer. |
| Hard `Protocol` restrictions | Partial | Interface requirements and conformance checks are modeled; concrete parser/decorator restrictions are compiler-layer. |
| `vref` dynamic dispatch | Partial | Static target validation and call summaries are modeled. Exact vtable generation and pointer adjustment are compiler-layer. |
| Module imports | Partial | Module summaries, read-only `ModuleSummary` inspection, imports, namespace import aliases, symbol-level from-import aliases, semantic HIR `HirResolvedImport` symbol metadata, wildcard import resolution with ambiguity diagnostics, globals, module-relative sibling function calls/effects, module-scoped type aliases, summary-only import cycles for cross-module recursive summaries with per-module solved summary keys, module-qualified constructors, imported class method calls with declaring-module globals, imported vref/interface bounds, module-scoped class/interface/function/type-alias identity with same-short-name separation, semantic sidecar function/class/type aliases in the Cy HIR adapter, sidecar-style external function summary stubs including Cy HIR ellipsis-body functions, and concrete semantic-HIR report context for import cycles are modeled; cycles that require user global initializer execution are rejected conservatively, and ABI materialization remains compiler-layer. |
| Type aliases | Implemented | Alias normalization, cyclic alias diagnostics, module-scoped alias summaries, qualified imported alias visibility checks, local HIR type alias statements, semantic `_type_alias` sidecar declarations, HIR adapter, and fixture coverage. |

## Effects, Ownership, And Lowering Readiness

| Grammar surface | TypeFlow status | Evidence / gap |
| --- | --- | --- |
| Mutation/escape effects | Implemented | Function/method/callable effects, declared contracts, propagation and field-fact invalidation. |
| Ownership consume/move | Implemented | Unique/shared/escaped ownership, `Move`, consumed params/receivers, live ref/callable capture borrowers. |
| Lifetime extension for temporaries | Compiler layer | TypeFlow can model reference/capture facts, but scoped destructor scheduling is MIR/codegen. |
| Region/lifetime checking | Partial | Returned and explicitly/effect-escaped ref-like, callable, heap-object field, static container element, saved built-in iterator/enumerate entry, static set binary result, static list/set pop result, or dynamic-key dict get/pop/setdefault result values that may outlive local reference/capture targets are diagnosed at lowering-readiness boundaries, including known object field, recursive summary heap field graphs for returned objects, parameter-field writes, and global/captured binding writes, list/set/tuple/array/dict element, nested object-field summaries captured inside static container construction, static slice-derived, and value-carrying dict view graphs while `keys()` avoids value lifetime false positives; precise static container mutations recompute lifetime facts to avoid stale removed-element escapes, and dynamic/unknown mutations such as `list.extend`, `list.insert`, list slice assignment, dynamic-key dict assignment, `dict.update`, `dict.setdefault`, `set.add`, and `set.update` conservatively retain possible element lifetime risks for later container escape, `pop`, dynamic index reads, tuple destructuring assignment, tuple/rest pattern binding, class-pattern field matching/binding through object-valued subjects, dynamic dict `get` / `pop` / `setdefault` result validation, or value-carrying `for` iteration, including tuple-target distribution for `dict.items()` / `enumerate(...)` and field-held list/dict/set mutations crossing function summary boundaries; rich region graphs, path-sensitive lifetime relations and allocator-region effects are still pending. |
| Lowering readiness validation | Implemented | Unknown/top/unresolved, moved/deleted, returned-local-ref, returned-closure-capture, and escaped-local-ref/capture lifetime checks with origin metadata and policy gate. |
| Runtime null checks/traps | Compiler layer | TypeFlow tracks nullable/ref-like facts; trap emission is lowering/runtime. |

## Current High-Value Gaps

1. Expand region/lifetime facts beyond known object-field/static-container
   escape graphs, direct returned/escaped local refs/closures, and live
   ref/callable borrowers.
2. Close remaining Cy HIR adapter unsupported surfaces where they affect static
   inference: future HIR expression forms and richer runtime sidecar metadata.
3. Extend report-mode gates beyond the currently green container,
   sequence/iterator, class assignment, `cref`, operator overload, string,
   tuple, reflection, heap lifecycle, scope semantics, exception, ref model,
   and ref/uref TypeFlow-green subsets, then begin selected enforcement-mode
   migration while keeping HIR mutation disabled for report-mode comparisons.
