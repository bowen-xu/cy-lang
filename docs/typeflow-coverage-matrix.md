# TypeFlow Coverage Matrix

This document tracks the independent `typeflow/` implementation against
`docs/typeflow-complete-implementation-plan.md`.

## Verification

```text
python -m unittest tests.unit.test_typeflow tests.unit.test_typeflow_fixtures tests.unit.test_typeflow_cy_hir_adapter
```

Current focused coverage: 475 unit and golden fixture tests.

## Implemented

- Incremental CFG/worklist analysis with per-block input/output environments.
- Bounded `TypeSet.top(bound)` facts for conservative states that exceed finite
  member caps, preserving declared storage/interface/class bounds for later
  analysis while still failing lowering-readiness validation until resolved.
- Basic lifetime escape facts for ref-like and callable values, preserving
  known local reference/capture targets through joins, declared storage,
  variant construction, unsafe casts, and lambda creation, with
  lowering-readiness diagnostics when a returned or explicitly/effect-escaped
  value may outlive local storage it references or captures.
- Branch join, constant branch pruning, `isinstance` narrowing.
- Conditional expressions with true/false environment splitting, branch result
  join, and Cy HIR `HirTernary` adaptation.
- Boolean `and`/`or` short-circuit expression inference, including RHS
  narrowing and skipped-branch effect avoidance.
- Primitive arithmetic operator surface for signed/unsigned integer widths
  `int8`/`int16`/`int32`/`int64` and `uint8`/`uint16`/`uint32`/`uint64`,
  preserving exact width for same-type `+`, `-`, `*`, `/`, `//`, `%`, `**`,
  bitwise, shift, unary `+`/`-`/`~`, and ordering comparisons. Mixed integer
  arithmetic promotes by signedness and width; mixed integer/float arithmetic
  promotes to the participating float width, and mixed numeric comparisons
  return `bool`.
- Comparison operator resolver for primitive equality/ordering and tuple
  equality/lexicographic ordering, with unordered container ordering rejected.
- Equality/inequality condition refinement for `None` comparisons, so
  `x == None` / `x != None` narrows optional/variant/ref-like nullable values
  without unsoundly subtracting non-singleton literal types.
- Class value binary operator overload summary resolution for special methods
  such as `__add__` and comparison methods, including bool-return validation
  for comparison overloads and Cy HIR `HirBinOp` adapter coverage.
- Sequence protocol expression support for class `__len__(self) -> int64` via
  `len(obj)` and `__getitem__(self, index)` via `obj[index]`, including
  ref-like item read-through and Cy HIR subscript adapter coverage.
- Sequence protocol iterable element inference for `for item in obj`,
  `enumerate(obj)`, `iter(obj)`, and `value in obj`, reusing the
  `__len__`/`__getitem__` item type.
- Sequence protocol indexed assignment checks through `__setitem__(self,
  index, value)`, with fallback to writable ref-like `__getitem__` return
  types.
- Iterator protocol element inference for classes with `__iter__` /
  `__next__`, covering `for`, `enumerate`, explicit `iter(obj)` return typing,
  and membership checks.
- Unary operator surface for `not`, numeric `+`/`-`, and integer bitwise `~`,
  with Cy HIR `HirUnaryOp` adaptation coverage.
- Membership operators `in`/`not in` over core list/set/array/tuple/dict-key
  and string containers, including static membership facts that can prune
  control-flow branches, with Cy HIR `HirBinOp` adaptation.
- `range(...)` abstract iterable calls for `for` loop element binding, with
  arity/type checks and Cy HIR loop adaptation coverage.
- `enumerate(...)` abstract iterable calls using `iter[tuple[int64, T]]`,
  including tuple-target loop binding and Cy HIR loop coverage.
- First-class tuple destructuring assignment through `TupleAssign`, including
  name, field, index, and dereference targets, Cy HIR tuple assignment target
  adaptation, and JSON fixture coverage.
- Dict `keys()`, `values()`, and `items()` saved view types for key iteration,
  value iteration, key/value tuple-target loop binding, `len(view)`,
  membership, and explicit `iter(view)`, with Cy HIR method-call coverage.
- Direct dict key iteration and explicit `iter(...)` saved iterator calls over
  any currently supported iterable source.
- `iter[T]` and dict view values participate in `len(...)` and membership
  checks, covering `value in d.values()` / `item in d.items()` style flows.
- Container `.contains(...)` mirrors membership inference, including static
  bool facts for branch pruning when the receiver and item are statically known.
- `array[T, N]` type identity, array constructors from explicit element lists
  and default initialization, fixed-size assignability, static len/index/
  membership, iteration, JSON fixtures, and Cy HIR `HirArrayType` /
  `HirArrayConsExpr` adaptation.
- `len(...)` produces static integer facts for tuple literals/types, static
  list position facts, static primitive-key dict facts, saved dict views, and
  string literals, so equality checks can prune control-flow branches.
- `dict.remove(...)` plus `set.remove/discard(...)` return `bool`;
  `dict.pop(...)` and `dict.setdefault(...)` update static primitive-key facts
  incrementally.
- `type(expr)` type-object facts and `isinstance(expr, T)` refinement,
  including ref/cref annotation-surface reflection and known-target vref
  runtime-target reflection; exact `type is` narrowing; and `hasattr`
  class/interface plus ref/cref/vref annotation-surface narrowing, preserving
  unknown results for mixed variant surfaces.
- `while`, `for`, `break`, `continue`, `return`, `raise`, including
  `raise StopIteration` / `raise StopIteration()` inside `for` bodies lowered
  as loop break without dispatching to local `except` handlers.
- Function summary and declared effects can carry `raises StopIteration`;
  statement calls with that effect inside `for` bodies add a conservative
  break edge while preserving normal fallthrough for may-effect modeling.
- StopIteration effects in declaration initializers, assignments, returns, and
  other linear expression statements split CFG flow before the expression,
  routing to a `for` break edge, a surrounding exception handler, or an
  unhandled raise-effect block while preserving normal completion flow.
- Statement-context expression inference recursively applies effects
  left-to-right through core compound expressions, including list/set/tuple/
  dict/array literals, unary/binary expressions, field/index/slice access,
  dereference, type/hasattr/isinstance tests, and tuple/class pattern-test
  expressions, ternary conditions, and short-circuit bool operands. This makes
  mutation, escape, StopIteration, and ownership consume effects visible to
  later subexpressions in the same expression while preserving skipped-effect
  paths.
- Tuple-target `for` binding for iterable tuple elements.
- `try/except`, normal `finally`, typed `except ... as name` payload binding,
  and statically known exception handler routing, including subclass payloads
  caught by base-class handlers. Unknown payload routing stays conservative.
  `return`/`break`/`continue` lowering through `finally` includes
  branch-local abrupt exits, handler-body abrupt exits, and `finally` return
  overriding pending returns; unhandled try-body raises execute `finally`
  before propagating to outer exception handlers or remaining unhandled.
- `match` type, literal, guarded, binding, fixed/rest-arity tuple, and class
  field pattern cases lowered to narrowing/control-flow branches. Literal
  patterns use dedicated pattern-match semantics, so variant subjects with
  non-matching member types, including nested tuple/class field literal
  patterns, are filtered without triggering ordinary cross-type equality
  diagnostics. Finite residual paths without an unconditional default emit a
  non-exhaustive match diagnostic.
- Variant candidate inference, storage variant facts, current tag certainty.
- Explicit `VariantCons("variant[...]", value)` construction checks payload
  assignability, preserves storage-variant identity, and records a known
  current tag when the selected member is statically determined; Cy HIR
  `HirVariantConsExpr` adapts to this independent IR node, and JSON golden
  fixtures can express explicit variant construction through `variant_cons`.
- Research/Cy-strict implicit variant policy.
- Function summaries, direct recursion, mutually recursive summary fixed points.
- Function summary parameter binding erases value-level const facts at the
  type-only summary boundary, preventing literal call values from unsoundly
  specializing cached recursive/module summaries.
- Function and method summaries preserve return-parameter alias identity by
  using summary-local parameter object placeholders and call-site
  materialization, including annotated return values.
- Function and method summaries materialize visible parameter-object field
  writes at call sites, so explicit `param.field = value` / `self.field =
  value` bodies refine caller-visible field facts for normal functions,
  methods, and constructor `__init__` calls.
- Function and method keyword argument reordering plus static/dynamic tuple
  `*args`, statically known string-key dict-backed `**kwargs`, and target-aware
  unknown-shape `dict[str, T]` dynamic `**kwargs` expansion, including
  unknown-shape unpacks mixed with explicit positional/keyword arguments to
  fill remaining parameters. Possible overlap between unknown-shape dicts or
  with explicit arguments is surfaced as a diagnostic; multiple dynamic unpack
  value types are joined conservatively. Statically shaped kwargs include
  dicts built incrementally through static string-key index assignment after
  explicit dict annotation, through the Cy HIR adapter.
- Class constructor expressions carry positional, keyword, defaulted, `*args`,
  statically known `**kwargs`, and target-aware `dict[str, T]` dynamic
  `**kwargs` arguments through `NewObject`; constructor calls check the class
  `__init__` signature via the same summary/narrowing machinery as methods,
  and Cy HIR `HirNewExpr` / `HirGenericClassConsExpr` plus JSON golden fixtures
  preserve constructor arguments instead of dropping them.
- Function and method default arguments, including Cy HIR `HirParam.default`
  adaptation, default type checking, summary specialization with completed
  argument lists, and interface implementation arity compatibility for extra
  defaulted parameters.
- Module-qualified function summary calls and import visibility checks.
- Module global initialization in import order, with cyclic module initialization
  detection.
- Module function access to module global storage, explicit `global`
  declarations for function-local assignment to existing module globals,
  local-shadowing behavior without `global`, propagation of global write
  effects back to caller environments, and Cy HIR `HirGlobal` plus JSON fixture
  coverage.
- `nonlocal` declaration binding over captured outer variables, lambda
  reference-capture assignment write-back to caller-visible bindings, Cy HIR
  `HirNonlocal` adaptation, and JSON fixture coverage.
- Type aliases, alias normalization, cyclic alias detection.
- Class fields, methods, interface conformance, interface dispatch.
- Constrained interface associated type binding for assignability,
  `isinstance` narrowing, interface dispatch filtering, Cy HIR adaptation, and
  fixture input, with associated constraint key validation across annotations,
  class `implements`, and `vref` interface surfaces.
- Interface inheritance for inherited method requirements and associated type
  defaults, including Cy HIR `HirProtocol.base_types` adaptation and JSON
  fixture coverage.
- Class inheritance surface for assignability, field lookup, method lookup, and
  `isinstance` narrowing.
- Generic function specialization, type parameter bounds, and recursive
  container generic binding for list/dict/tuple-style annotations.
- Generic method specialization, type parameter bounds, and Cy HIR class-method
  generic adapter coverage.
- Explicit variance policy for generic assignability: mutable containers and
  writable refs are invariant, readonly tuple/iterator/view shapes are
  covariant, `vref` preserves interface-surface assignability, and callable
  parameters are contravariant while returns are covariant.
- Overload candidate filtering and variant argument splitting.
- Object identity based field facts, alias field mutation, escaped heap invalidation.
- Heap-origin ownership facts expose unique/shared/escaped object ownership
  derived from abstract object identities, including copy-created fresh
  container identities and JSON fixture validation.
- Explicit `Move(name)` transfer for uniquely owned, non-escaped heap bindings;
  moved sources are rejected on later use, and destination bindings become the
  unique owner of the transferred object identity.
- Function and callable `consumes_params` effects transfer ownership across call
  boundaries: visible `Move(param)` bodies infer consume effects, declared
  consume contracts move unique non-escaped caller bindings, and non-unique or
  escaped caller bindings are rejected.
- Method receiver consume effects participate in summary solving and interface
  conformance checks, including effect-only heap placeholders for ownership
  analysis when no concrete call site exists.
- Live `ref`/`cref`/`vref`/`uref` target borrowers participate in basic borrow
  checking: explicit `Move(name)` and cross-call consume effects reject
  ownership transfer while a live ref binding still targets the source, and
  `del` or ref reassignment ends that borrow for subsequent analysis.
- Live lambda/callable capture borrowers participate in basic closure ownership
  safety: lambda creation records actual free-name captures, and explicit
  `Move(name)` plus cross-call consume effects reject ownership transfer while
  an active callable binding captures the source name, a ref to the source, or
  the same heap object identity; nested lambda free names are propagated into
  the outer callable capture set.
- Policy-controlled unknown external calls, unknown return markers, and external
  call argument escape invalidation.
- Function summary effects for parameter field mutation, escape, and consume,
  including propagation through simple call chains and call expressions used as
  initializers.
- Function-declared mutation/escape/consume effect contracts participate in summary
  solving, including sidecar-like bodies whose declared effects exceed inferred
  local effects; visible bodies are rejected when inferred effects exceed the
  declared contract.
- Function and lambda summary global/captured binding write-back materializes
  summary-local parameter object placeholders at the call site, preserving
  nonlocal/global alias identity after assignments such as `slot = param`.
- Interface method effect compatibility for declared mutation/escape summaries,
  with visible implementation bodies inferred and checked as effect subsets of
  the protocol method contract.
- `ref`, `cref`, `vref`, and bare `uref` creation, dereference, mutable ref
  assignment, `ref[T] +/- int64` pointer arithmetic, and `cref`/ref-like
  container read-through for `len`, iteration, membership, indexed reads, and
  read-only container/class methods. Class method overload sets on `cref`
  receivers filter out mutating/consuming receiver overloads and select
  applicable readonly overloads, while preserving rejection when only mutating
  or consuming candidates apply.
  `cref[T]` also read-throughs in ordinary unary/binary value expressions, so
  `cref[int64] + 1` is checked as `int64 + int64`. `None` is assignable to
  nullable `ref`, `vref`, and bare `uref` values, and `!= None` narrows before
  dereference. Bare `uref` follows Cy's erased-reference boundary: it can
  receive erased ref-like values but cannot be dereferenced or implicitly
  restored to typed refs.
- Explicit `UnsafeCast(target_type, value)` models Cy's unsafe cast boundary,
  including `ref[T] -> uref -> ref[T]` flows while preserving known alias
  targets for later borrow/alias analysis; Cy HIR `HirUnsafeCastExpr` adapts to
  this independent IR node.
- `vref[T]` target validation for class/interface surfaces, declared
  `vref[Interface]` storage-surface coercion, and direct vref method dispatch
  restricted to the declared interface surface before resolving concrete
  implementation summaries.
- `vref[Interface]` associated-type closed-surface validation, requiring
  explicit bindings or interface defaults for required associated types, with
  bound interface targets participating in direct vref dispatch.
- `del` statements over `ref[class]` / `ref[array]`-shaped values with
  definite-deleted diagnostics, reassignment recovery, all-branch join
  propagation, loop non-propagation, JSON fixture coverage, and Cy HIR
  `HirDel` adaptation.
- List, set, tuple, dict literals and index access, including explicit
  annotation check-mode for empty list/set/dict literals, precise constant
  tuple indexing, alias-aware static list position facts for constant index
  assignment, static slice assignment, dynamic-index `list.pop` position
  variant/length facts, dynamic `list.extend` prefix-position preservation,
  static `list.insert` / `list.remove` / `list.reverse` fact updates, and
  `list.index` / `list.count` constant-result facts; static set membership/length precision across
  `add`/`remove`/`discard`/`clear`; and static primitive-key dict lookup /
  `dict.get` / `dict.pop` / `dict.setdefault` / membership precision across
  index assignment and common mutating methods; `**kwargs` expansion supports
  statically known string-key dict shapes and unknown-shape `dict[str, T]`
  values in conservative target-aware calls.
- Tuple comparison over same-arity comparable elements.
- Index assignment for list/dict/set/reference-like indexed storage, with value
  checking and mutation-effect propagation.
- Slice expressions for list/string/tuple access and list slice assignment,
  including Cy HIR `HirSlice` adaptation.
- Callable storage types, lambda expressions, closure capture, callable invocation.
- Callable overload unions and local recursive generic callable parameter
  binding for nested container annotations.
- Higher-rank-style generic callable parameters such as `callable[[T], T]`
  instantiate callable-local type parameters independently at each `invoke`,
  including when passed through function parameters; known class/interface names
  are no longer mistaken for callable-local generics.
- Callable/lambda summaries preserve return-parameter alias identity through
  call-site materialization, matching function and method summary behavior.
- Callable storage effect annotations using
  `effects[mutates=...;escapes=...;consumes=...]`
  participate in `invoke` and callable assignability, including overload
  filtering, mutation field-fact invalidation, escape propagation, ownership
  consume propagation, and effect subset compatibility checks.
- Callable storage effects also support `effects[raises=StopIteration]` for
  canonical type syntax and assignability compatibility checks.
- Escaping callable values conservatively propagate escape to captured object
  identities and captured ref targets, invalidating caller-visible field facts.
- Lowering readiness validation for unresolved top/unknown facts, nested
  unresolved `unknown` members inside container/variant storage shapes, and
  non-lowerable moved/deleted bindings, plus returned ref-like values that may
  outlive local targets or callable values that capture local targets, with
  origin metadata and policy-enforced failure mode.
- HIR adapter protocol skeleton and concrete `typeflow.adapters.CyHIRAdapter`
  for the supported Cy HIR subset, while keeping the TypeFlow core independent
  from `cyc`.
- Basic built-in operator/function/method surface for bool operators, integer
  bitwise/shift operators, unary
  numeric plus/minus and integer bitwise not, `len` over core containers, list append/extend/insert/remove/pop/reverse/index/count,
  string startswith/endswith/find/index/count/replace/lower/upper/strip/split,
  container contains/copy, dict get/update/remove/pop/setdefault/keys/values/items, and
  set add/update/remove/discard/pop/union/intersection/difference/issubset/isdisjoint.
- JSON golden fixture runner and grammar-oriented TypeFlow fixtures, including
  explicit `variant_cons` construction and constructor args/kwargs surfaces.

## Partially Implemented

- Interface signature compatibility:
  implemented for arity including extra defaulted implementation parameters,
  parameters, return annotations, and declared/inferred method-level mutation
  and escape effect compatibility.
- Effect system:
  parameter mutation/escape inference, propagation, declared function effect
  contracts, interface method effect compatibility, escaped heap invalidation,
  escaped callable capture invalidation, basic cross-call StopIteration
  propagation from function summaries into linear statement/expression CFG
  splits, callable storage effect types, and basic ownership consume/transfer
  effects are implemented; visible function/method/constructor field writes
  are materialized precisely through summaries when the written object maps to
  a call-site argument or receiver; CFG condition edges evaluate condition
  expression effects before true/false narrowing, including short-circuit
  skipped-effect paths; core compound expression subeffects are evaluated
  left-to-right in statement context; richer effects such as allocator region
  effects, path-sensitive region effects, and complete effect ordering across
  every future expression form remain pending.
- Heap/alias model:
  allocation-site object identity, explicit escape, and policy-controlled
  external-call argument escape are implemented; parameter mutation/escape
  effects propagate through function summaries, consume effects move caller
  bindings at call sites, return-parameter alias identity and visible
  parameter-object field writes are materialized at call sites, `del` tracks
  definite deleted ref slots, and heap-origin ownership
  facts expose unique/shared/escaped ownership from current object-id aliases;
  explicit `Move(name)` implements basic ownership transfer for unique
  non-escaped heap origins, and live ref-target borrowers block ownership
  transfer until deleted or reassigned; returned, explicit-escape, and
  effect-escape local ref/closure capture escapes are diagnosed at lowering
  boundaries, but precise alias sets and richer path-sensitive region/lifetime
  checking are not yet implemented.
- Module graph:
  import visibility is implemented for functions and qualified type annotations;
  import-order module global initialization and function-local `global`
  declarations are implemented for the independent model, but not yet connected
  to Cy's concrete module loader; cross-object/linkable module lifecycle and
  ABI sidecar integration remain outside the independent model.
- Cy HIR adapter:
  core expressions, statements, functions, classes, protocols, imports, and
  module globals are mapped into TypeFlow, including subscript assignment;
  unsupported HIR surfaces such as full associated-type surface metadata,
  future HIR expression forms, and runtime sidecar metadata remain explicit
  unsupported nodes.
- Callable/closure:
  lambda capture and invoke are implemented; `nonlocal` reference-capture
  assignment write-back is implemented for visible lambda invocation, and
  lambda return-parameter alias identity is materialized at call sites;
  escaping callable values propagate escape through actual captured objects and
  ref targets without escaping unrelated variables from the creation
  environment; active callable captures now block ownership transfer for
  captured names/ref targets/object identities, while full closure
  lifetime/region safety is still not modeled.
- Callable signatures:
  overload unions and local recursive type-parameter binding are implemented;
  callable storage effect annotations are implemented for mutation/escape
  invocation and assignability compatibility; callable-local generic
  parameters can be instantiated per invoke, while full higher-rank constraint
  solving beyond callable storage signatures is not modeled.
- Generics:
  recursive binding through list/dict/tuple/callable-shaped annotations and
  type-parameter bounds are implemented; constrained interface associated
  bindings are implemented for filtering and dispatch, and generic methods are
  implemented for direct class method calls; associated type defaults and
  inherited interface requirements are implemented; associated constraint keys
  are validated against the interface surface, and first-order variance policy
  is implemented for containers, refs, vrefs, readonly shapes, and callables,
  while higher-rank constraints are not yet modeled.
- Containers:
  list/set/tuple/dict/array element inference, fixed-size array constructors,
  precise constant tuple indexing,
  alias-aware static list position facts for constant index assignment and
  static slice assignment plus list append/insert/remove/pop/reverse/clear,
  including conservative position/length preservation for dynamic-index
  `list.pop`, prefix-position preservation for dynamic `list.extend`, and
  static `list.index` / `list.count` constant-result facts; static set membership and length
  facts across add/update/remove/discard/clear plus static set union/intersection/
  difference result facts and issubset/isdisjoint bool facts; static primitive-key dict lookup /
  `dict.get` / membership precision across index assignment and dict
  update/remove/pop/setdefault/clear; explicit empty list/set/dict literals can
  be checked against declared container annotations; list/dict/set `copy()`
  preserves static facts while allocating a fresh abstract container identity,
  while dynamic `**kwargs` expansion supports both statically known string-key
  dict shapes and unknown-shape `dict[str, T]` values in conservative
  target-aware calls; common mutation/access methods plus
  indexed assignment checks are implemented; list/string/tuple slice access
  and list slice assignment are implemented; string startswith/endswith,
  find/index/count, replace/lower/upper/strip, and split have type checks plus
  static constant/list facts where inputs are known;
  dict keys/values/items have saved view typing for iteration, `len`, and
  membership; static `len(...)` facts feed branch pruning, but complete Cy
  built-in container API coverage is not yet implemented.
- Sequence protocol:
  `len(obj)`, direct `obj[index]`, `for`, `enumerate`, `iter`, and membership
  inference are implemented for classes with `__len__` / `__getitem__`;
  sequence-protocol `__setitem__` assignment checks and basic iterator protocol
  `__iter__` / `__next__` element inference are implemented; `StopIteration`
  raised directly inside `for` bodies is lowered to break, and function-summary
  StopIteration effects add conservative break edges for statement and linear
  expression contexts inside `for` bodies; vref target surface validation,
  associated-type closed-target validation, and declared interface method
  gating are implemented, while full keyed vtable slot identity and precise
  intra-expression effect ordering are still pending.

## Not Yet Implemented

- `docs/typeflow-grammar-coverage.md` maps `docs/grammar.md` surfaces to the
  independent TypeFlow implementation; golden fixtures still cover
  representative rather than exhaustive grammar scenarios.
- Complete effect system for allocator region effects, path-sensitive region
  effects, richer region/lifetime checking beyond direct returned/escaped local
  refs/closures, and precise effect ordering for any future expression forms
  not yet represented in the independent model.
- Full generic constraint solving across higher-rank constraints beyond
  callable-local generic storage signatures.
- Complete built-in method/operator surface for Cy beyond the covered core set.
