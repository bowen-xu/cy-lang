# TypeFlow Coverage Matrix

This document tracks the independent `typeflow/` implementation against
`docs/typeflow-complete-implementation-plan.md`.

## Verification

```text
python -m unittest tests.unit.test_typeflow tests.unit.test_typeflow_fixtures tests.unit.test_typeflow_cy_hir_adapter
```

Current focused coverage: 776 unit and golden fixture tests.

Current semantic-HIR corpus gates:

- `tests/integration/test_container_integration.py`: 110 embedded Cy files,
  131 reports, 0 failures, 131 `same`.
- `tests/integration/test_sequence_iterator_integration.py`: 60 embedded Cy
  files, 74 reports, 0 failures, 74 `same`.
- `tests/integration/test_ref_uref_integration.py`: 14 embedded Cy files,
  13 reports, 0 TypeFlow failures, 13 `same`; one positive corpus item still
  fails before TypeFlow at Cy semantic-HIR load time with `cref parameter
  requires an addressable lvalue`.
- `tests/integration/test_class_assign_integration.py`: 26 embedded Cy files,
  26 reports, 0 failures, 26 `same`.
- `tests/integration/test_cref_integration.py`: 17 embedded Cy files,
  27 reports, 0 failures, 27 `same`.
- `tests/integration/test_operator_overload_integration.py`: 5 embedded Cy
  files, 5 reports, 0 failures, 5 `same`.
- `tests/integration/test_string_integration.py`: 4 embedded Cy files,
  5 reports, 0 failures, 5 `same`.
- `tests/integration/test_tuple_integration.py`: 46 embedded Cy files,
  53 reports, 0 failures, 53 `same`.
- `tests/integration/test_reflection_integration.py`: 65 embedded Cy files,
  106 reports, 0 failures, 100 `same`, 6 `policy_difference`.
- `tests/integration/test_heap_lifecycle_integration.py`: 31 embedded Cy
  files, 34 reports, 0 failures, 33 `same`, 1 `current_more_precise`.
- `tests/integration/test_scope_semantics_integration.py`: 192 embedded Cy
  files, 235 reports, 0 failures, 231 `same`, 4 `typeflow_more_precise`.
- `tests/integration/test_exception_integration.py`: 187 embedded Cy files,
  216 reports, 0 failures, 215 `same`, 1 `typeflow_more_precise`.
- `tests/integration/test_ref_model_integration.py`: 220 embedded Cy files,
  337 reports, 0 failures, 333 `same`, 2 `policy_difference`, 2
  `typeflow_more_precise`.

Current exploratory semantic-HIR corpus, not yet a green gate:

- `tests/integration/test_vref_integration.py`: 157 embedded Cy files,
  326 successful reports, 4 failures, 321 `same`, 3 `policy_difference`, 1
  `current_more_precise`, 1 `typeflow_more_precise`. The soft-interface effect
  path, generic vref method surfaces, overload/trap slot fallback, nested
  associated/default generic slots, and generic type-object static slots are now
  covered; remaining failures are concentrated in concrete parent-helper/default
  body modeling, ordinary return constraint concrete override fields,
  multiple-nominal-base method surface recovery, and one second-base ref upcast
  case.

## Implemented

- Incremental CFG/worklist analysis with per-block input/output environments.
- Bounded `TypeSet.top(bound)` facts for conservative states that exceed finite
  member caps, preserving declared storage/interface/class bounds for later
  analysis while still failing lowering-readiness validation until resolved.
- Loop header fixed points also respect the finite variant-member cap: monotonic
  type-set growth through a `while` body widens to bounded top once the cap is
  exceeded, preserving the declared storage bound.
- Basic lifetime escape facts for ref-like and callable values, preserving
  known local reference/capture targets through joins, declared storage,
  variant construction, unsafe casts, lambda creation, and local function
  creation, with
  lowering-readiness diagnostics when a returned or explicitly/effect-escaped
  value may outlive local storage it references or captures.
- Lowering-readiness lifetime validation follows known field facts through
  returned and explicitly/effect-escaped heap objects, including nested object
  fields that contain local refs or callable captures. Function, method, and
  local callable summaries carry recursive returned heap field graphs,
  parameter-field-written heap graphs, and global/captured binding-written heap
  graphs across call-site object freshening, so fields written inside a callee,
  including nested object fields reachable from the returned object, from
  values written into parameter fields, or from values assigned to global /
  captured bindings, are visible to caller-side return/escape validation. Static
  list/set/tuple/
  array/dict construction, saved built-in iterator/enumerate static entries,
  static set binary result entries, static list/set pop result values, and
  dynamic-key dict get/pop/setdefault result values over static dict entries
  and dynamic dict receiver lifetime risks
  now record recursive element lifetime summaries. Dynamic/unknown list/set
  mutations such as `list.extend`, `list.insert`, list slice assignment,
  dynamic-key dict assignment, `dict.update`, `dict.setdefault`, `set.add`, and
  `set.update` also retain possible element local-ref risks when precise
  element facts are no longer available, including through function summary
  field-held list/dict/set mutations, so containers, iterator values, and
  dynamic index reads, tuple destructuring assignment, tuple/rest pattern
  binding, class-pattern field matching/binding through object-valued subjects,
  value-carrying iteration including tuple-target value slots, and extracted
  element values still carry local-ref risks even if later escape effects clear
  the underlying object field facts.
- Branch join, constant branch pruning, `isinstance` narrowing, and nested
  independent-branch pressure coverage to guard against runtime-path
  enumeration. Chained `elif`-style negative `isinstance` narrowing is covered
  with nested `If` branches that successively remove prior variant members,
  and repeated assignment invalidates prior `isinstance` narrowing before later
  expression checks.
- Parameterized generated control-flow soundness checks enumerate concrete
  boolean inputs for nested `if` and bounded `while` program families and assert
  the runtime return type set is covered by TypeFlow's abstract return type.
- Conditional expressions with true/false environment splitting, branch result
  join, and Cy HIR `HirTernary` adaptation.
- Boolean `and`/`or` short-circuit expression inference, including RHS
  narrowing and skipped-branch effect avoidance.
- Primitive arithmetic operator surface for signed/unsigned integer widths
  `int8`/`int16`/`int32`/`int64` and `uint8`/`uint16`/`uint32`/`uint64`,
  preserving exact width for same-type `+`, `-`, `*`, `//`, `%`, `**`,
  bitwise, shift, unary `+`/`-`/`~`, and ordering comparisons. Mixed integer
  arithmetic follows Cy's primitive grounding width table, including
  bool-numeric operators, mixed signed/unsigned max-width results, integer
  true division returning `float64`, and float trunc-division returning the
  participating float width. Mixed integer/float arithmetic promotes to the
  participating float width, and mixed numeric comparisons return `bool`.
  Primitive/string constant folding now feeds branch pruning for safe
  arithmetic, unary, comparison, and string-concatenation cases, while
  runtime-trap or overflow-prone cases stay as unknown constants.
- Comparison operator resolver for primitive equality/ordering and tuple
  equality/lexicographic ordering, with unordered container ordering rejected.
- Equality/inequality condition refinement for `None` comparisons, so
  `x == None` / `x != None` narrows optional/variant/ref-like nullable values
  without unsoundly subtracting non-singleton literal types.
- Class value binary operator overload summary resolution for special method
  overload sets such as `__add__` and comparison methods, including variant
  argument splitting/joining, bool-return validation for comparison overloads,
  reflected arithmetic/bitwise methods such as `__radd__`, reflected
  comparison direction swaps such as `int64 < Point` resolving to
  `Point.__gt__(int64)`, and Cy HIR `HirBinOp` adapter coverage.
- Class value unary operator overload summary resolution for `__pos__`,
  `__neg__`, and `__invert__`, including variant operand splitting/joining.
- Class value truthiness protocol checks via `__bool__(self) -> bool` for
  conditions, short-circuit boolean operators, and unary `not`, with non-bool
  protocol results rejected.
- Sequence protocol expression support for class `__len__(self) -> int64` via
  `len(obj)` and `__getitem__(self, index)` via `obj[index]`, including
  ref-like item read-through, `__getitem__` returning `ref[T]` as an
  addressable lvalue for `ref(obj[index])`, slice-index protocol dispatch, and
  Cy HIR subscript adapter coverage.
- Sequence protocol iterable element inference for `for item in obj`,
  `enumerate(obj)`, `iter(obj)`, and `value in obj`, reusing the
  `__len__`/`__getitem__` item type.
- Sequence protocol indexed assignment checks through `__setitem__(self,
  index, value)`, with fallback to writable ref-like `__getitem__` return
  types and ref/cref/vref/uref receivers dispatching through the referenced
  object surface before falling back to pointer-style indexing.
- Iterator protocol element inference for classes with `__iter__` /
  `__next__`, covering `for`, `enumerate`, explicit `iter(obj)` return typing,
  membership checks, ref/cref/vref iterator receivers, and annotated iterator
  methods whose body has only exception exits.
- Unary operator surface for `not`, numeric `+`/`-`, and integer bitwise `~`,
  with Cy HIR `HirUnaryOp` adaptation coverage.
- Membership operators `in`/`not in` over core list/set/array/tuple/dict-key,
  range, and string containers, including static membership facts that can prune
  control-flow branches, with Cy HIR `HirBinOp` adaptation.
- `range(...)` abstract iterable calls for `for` loop element binding, with
  arity/type checks, static length/membership facts for constant bounds, and Cy
  HIR loop adaptation coverage.
- `iter(...)` and `enumerate(...)` abstract iterable calls using
  `iter[T]` / `iter[tuple[int64, T]]`, including tuple-target loop binding,
  policy-bounded static length and membership facts for statically sized
  inputs, for-loop variable binding from static iterator entries where
  available, static empty-iterable body pruning, static non-empty iterable
  zero-iteration pruning, and Cy HIR loop coverage.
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
  runtime-target reflection; soft interface class and hard Protocol targets;
  constrained associated-type filtering; ref member-annotation reflection;
  exact `type is` narrowing; and `hasattr` class/interface plus ref/cref/vref
  annotation/expression-surface narrowing, preserving unknown results for
  mixed variant surfaces.
- `type[T]` constructor witness calls for statically known class actuals,
  soft interface and hard Protocol bounded type-object storage, imported module
  actual classes, generic class instances, dynamic type-object variables,
  variant type-object storage, static method dispatch through type-object
  witnesses, and finite joined actual sets, using the same constructor summary
  validation as direct `new` expressions; Cy HIR type-object expressions,
  report-mode reflection corpus, and JSON fixtures cover this path.
- `while`, `for`, `break`, `continue`, `return`, `raise`, including
  `raise StopIteration` / `raise StopIteration()` inside `for` bodies lowered
  as loop break without dispatching to local `except` handlers. Annotated
  functions/methods with no normal reachable return still expose their declared
  return type at call sites, while exception flow remains modeled separately.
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
  caught by base-class handlers, class constructor call payloads with
  arguments, module import-alias constructor payloads, and `raise e` handler
  edge pruning when the current abstract environment gives `e` a known
  exception type while respecting first-matching handler order, including
  narrowing `e` inside matching typed handler bodies.
  `except ... as name` bindings also consume exception-edge payload types, so
  bare handlers can bind a known raised value type when available. Unhandled
  `raise e` edges propagate to outer handlers and narrow `e` to the remaining
  uncaught exception members. `raise expr` payload expressions are evaluated in
  statement context before exception propagation, so constructor/call effects
  are visible to handlers. Unknown payload routing stays conservative.
  `return`/`break`/`continue` lowering through `finally` includes
  branch-local abrupt exits, handler-body abrupt exits, and `finally` return
  overriding pending returns; unhandled try-body raises execute `finally`
  before propagating to outer exception handlers or remaining unhandled.
- `match` type, literal, guarded, binding, fixed/rest-arity tuple, and class
  field pattern cases lowered to narrowing/control-flow branches. Literal
  patterns use dedicated pattern-match semantics, so variant subjects with
  non-matching member types, including nested tuple/class field literal
  patterns, are filtered without triggering ordinary cross-type equality
  diagnostics. Tuple pattern binding, including rest binding, distributes
  dynamic tuple local-ref risks to the matching value-carrying slots, and class
  pattern field matching/bindings can read precise field facts through
  object-valued subject expressions. Match inside loop bodies is covered with
  abrupt loop exit state joining. Finite residual paths without an unconditional
  default emit a non-exhaustive match diagnostic.
- Variant candidate inference, storage variant facts, current tag certainty.
- Explicit `VariantCons("variant[...]", value)` construction checks payload
  assignability, preserves storage-variant identity, and records a known
  current tag when the selected member is statically determined; Cy HIR
  `HirVariantConsExpr` adapts to this independent IR node, and JSON golden
  fixtures can express explicit variant construction through `variant_cons`.
- Research/Cy-strict implicit variant policy.
- Function summaries, direct recursion, mutually recursive summary fixed points,
  and explicit non-convergence failure when the configured summary iteration
  limit is exhausted. Recursive summaries check explicit return annotations
  without widening away more precise inferred returns, reject incompatible
  recursive branches, and top-level recursive generic functions specialize by
  call-site argument type.
- Small generated function-call soundness checks enumerate concrete boolean
  inputs for summary-backed calls, nested calls, bounded loops inside callees,
  and finite recursion, then assert runtime return type sets are covered by
  TypeFlow summary results.
- Function summary parameter binding erases value-level const facts at the
  type-only summary boundary, preventing literal call values from unsoundly
  specializing cached recursive/module summaries.
- Function and method summaries preserve return-parameter alias identity by
  using summary-local parameter object placeholders and call-site
  materialization, including annotated return values. Function summaries also
  use summary-local parameter lifetime placeholders and call-site return-object
  freshening for direct function calls, method calls, and local callable
  invokes, so cached summaries do not leak one call site's local-ref facts or
  heap escape state into another call site. Recursive field graphs for fresh
  returned objects, for fresh objects written into parameter fields, and for
  fresh objects assigned through global/captured binding write-back are
  materialized with the corresponding fresh object graph at the caller.
- Function and method summaries materialize visible parameter-object field
  writes at call sites, so explicit `param.field = value` / `self.field =
  value` bodies refine caller-visible field facts for normal functions,
  methods, and constructor `__init__` calls, including recursive field graphs
  reachable through freshly allocated values written into those fields.
- Direct getter-shaped function and method summaries (`return param.field` /
  `return self.field`) materialize return values from caller-side object field
  facts, including method calls through object-valued field receivers while
  preserving declared-field fallback for partially known object identities.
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
  preserve constructor arguments instead of dropping them. Module-qualified
  constructor expressions also participate in import visibility checks and can
  resolve class definitions carried as `ClassDef(name="Box", module="lib")`.
- Function and method default arguments, including Cy HIR `HirParam.default`
  adaptation, default type checking, summary specialization with completed
  argument lists, and interface implementation arity compatibility for extra
  defaulted parameters.
- Module-qualified function summary calls, module-relative sibling function
  lookup inside module function bodies, import visibility checks, and
  same-short-name function isolation across modules, including summary-only
  import cycles for cross-module recursive function summaries with
  module-scoped solved summary keys for each side of the cycle.
- Module global initialization in import order, with cyclic module initialization
  detection for cycles that require global initializer execution.
- Module function access to module global storage, explicit `global`
  declarations for function-local assignment to existing module globals,
  local-shadowing behavior without `global`, propagation of global write
  effects back to caller environments, module-relative sibling call effects,
  and Cy HIR `HirGlobal` plus JSON fixture coverage.
- Class and interface methods inherit their declaring class/interface module
  metadata when absent, so method summaries can read module globals/imports
  through the same module environment as functions; imported class method calls
  from another module preserve the callee class's declaring-module global
  environment.
- Sidecar-only external function summaries via explicit `external` declarations
  and Cy HIR ellipsis-body functions: declared return annotations and declared
  effects are consumed without source bodies, including cross-module generic
  specialization.
- `nonlocal` declaration binding over captured outer variables, lambda
  reference-capture assignment write-back to caller-visible bindings, Cy HIR
  `HirNonlocal` adaptation, and JSON fixture coverage.
- Type aliases, alias normalization, cyclic alias detection, module-scoped alias
  summaries, qualified imported alias visibility checks, Cy HIR `HirTypeAlias`
  adaptation, and JSON fixture coverage.
- Class fields, methods, interface conformance, interface dispatch.
- Constrained interface associated type binding for assignability,
  `isinstance` narrowing, interface dispatch filtering, Cy HIR adaptation, and
  fixture input, with associated constraint key validation across annotations,
  class `implements`, and `vref` interface surfaces.
- Interface inheritance for inherited method requirements and associated type
  defaults, including Cy HIR `HirProtocol.base_types` adaptation and JSON
  fixture coverage; module-scoped inherited protocol requirements/defaults are
  resolved through qualified interface identity so same-short-name protocols in
  different modules do not collapse into one surface.
- Class inheritance surface for assignability, field lookup, method lookup, and
  `isinstance` narrowing.
- Generic function specialization, type parameter bounds, recursive container
  generic binding for list/dict/tuple-style annotations, and incremental
  specialization-count termination diagnostics, including imported module
  function bodies that call same-module generic siblings.
- Generic method specialization, type parameter bounds, and Cy HIR class-method
  generic adapter coverage, with the same incremental specialization-count
  termination diagnostics as free functions.
- Explicit variance policy for generic assignability: mutable containers and
  writable refs are invariant, readonly tuple/iterator/view shapes are
  covariant, `vref` preserves interface-surface assignability, and callable
  parameters are contravariant while returns are covariant.
- Overload candidate filtering and variant argument splitting.
- Object identity based field facts, alias field mutation, escaped heap
  invalidation, and declared-field fallback joins when only some possible
  object identities have precise field facts.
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
  nonlocal/global alias identity after assignments such as `slot = param`;
  fresh heap objects assigned to those bindings bring their recursive field
  graphs with them.
- Interface method effect compatibility for declared mutation/escape summaries,
  with visible implementation bodies inferred and checked as effect subsets of
  the protocol method contract.
- `ref`, `cref`, `vref`, and bare `uref` creation, dereference, mutable ref
  assignment, `ref[T] +/- int64` pointer arithmetic, field/index lvalue
  reference creation with owner-borrow tracking and write-back through existing
  field/index assignment transfers, including nested field assignment through
  object-valued field receivers, field-container index/method mutation write-back,
  static list/array element and dict key fact updates, tuple index lvalue read
  coverage with immutable write rejection, and conservative fact invalidation
  for dynamic-index writes, and
  `cref`/ref-like container read-through for
  `len`, iteration, membership, indexed reads, and
  read-only container/string/class methods, including supported list/string/set
  built-ins through `ref[T]` targets. Class method overload sets on `cref`
  receivers filter out mutating/consuming receiver overloads and select
  applicable readonly overloads, while preserving rejection when only mutating
  or consuming candidates apply.
  `cref[T]` function, method, constructor, lambda-call, and declared
  `callable[[cref[T]], R]` storage parameters automatically bind addressable
  name/field/index lvalue arguments while rejecting non-lvalue expressions.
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
  `vref[Interface]` storage-surface coercion, explicit `RefOf.target_type` /
  Cy HIR `HirVrefExpr.target_type` surface preservation, and direct vref
  method dispatch restricted to the interface surface before resolving concrete
  implementation summaries.
- `vref[Interface]` associated-type closed-surface validation, requiring
  explicit bindings or interface defaults for required associated types, with
  bound interface targets participating in direct vref dispatch, including
  imported module-qualified interface bounds.
- Soft-interface method effect inference performs associated annotation
  substitution for `class`/`@interface` surfaces as well as hard Protocol
  interfaces, so structural vref dispatch validation can reach method surface
  checks instead of stopping at `unknown interface`.
- Constructor-written field recovery from Cy HIR direct `self.field = value`
  assignments feeds generic class field summaries even when semantic HIR does
  not expose `_field_types`.
- Interface/vref slot fallback uses declared slot signatures for partial,
  overloaded, default, and trap slots, preserving all overload entries and
  substituting nested generic/associated bindings such as `Consumer__int64` and
  `Bag[Item=int64]`.
- Type-object storage coercion preserves actual witnesses for subclass/interface
  bounds while allowing bare generic class objects to close to the declared
  generic storage surface, and type-object static method dispatch substitutes
  generic target arguments.
- `del` statements over `ref[class]` / `ref[array]`-shaped values with
  definite-deleted diagnostics, reassignment recovery, all-branch join
  propagation, loop non-propagation, JSON fixture coverage, and Cy HIR
  `HirDel` adaptation.
- List, set, tuple, dict literals and index access, including explicit
  annotation check-mode for empty list/set/dict literals, precise constant
  tuple indexing, alias-aware static list position facts for constant index
  assignment, static slice assignment, dynamic-index `list.pop` position
  variant/length facts, dynamic `list.extend` prefix-position preservation,
  static `list.insert` / `list.remove` / `list.reverse` / `list.sort` fact
  updates, and `list.index` / `list.count` constant-result facts, while
  dynamic/unknown `list.extend`, `list.insert`, and slice assignment preserve
  possible written element lifetime risks; static set membership/length precision across
  `add`/`remove`/`discard`/`clear`, with unknown-element `add`/`update`
  preserving possible element lifetime risks; and static primitive-key dict lookup /
  `dict.get` / `dict.pop` / `dict.setdefault` / membership precision across
  index assignment and common mutating methods, including `dict.clear()` static
  empty facts, with dynamic-key assignment, unknown-shape `update`, and
  dynamic-key `setdefault` preserving written value lifetime risks; `**kwargs` expansion supports
  statically known string-key dict shapes and unknown-shape `dict[str, T]`
  values in conservative target-aware calls.
- Tuple comparison over same-arity comparable elements.
- Index assignment for list/dict/set/reference-like indexed storage, with value
  checking and mutation-effect propagation. For annotated containers, writes
  are checked against declared storage such as `list[variant[A, B]]` /
  `dict[str, variant[int64, float64]]` even when the current static element
  facts are more precise.
- Slice expressions for list/string/tuple access and list slice assignment,
  including Cy HIR `HirSlice` adaptation.
- Callable storage types, lambda/local-function expressions, closure capture,
  callable invocation, and local function self-recursion through captured
  callable self binding. Semantic-HIR captured synthetic lambdas/local
  functions are invoked through their callable bindings and captured
  environments rather than as standalone environment-free report entries.
- Callable invocation preserves positional, keyword, `*args`, and `**kwargs`
  layouts for local callable summaries, including no-argument indexed callable
  calls such as `pair[1]()`.
- Explicit callable storage check-mode validates duck-typed lambda/local
  function/function-alias parameters by solving the captured callable summary
  against the expected `callable[[...], R]` signature, then pins the stored
  value to that callable storage.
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
  from `cyc`. A small differential-style corpus compares direct TypeFlow IR
  analysis with Cy HIR-adapted analysis for control-flow, narrowing, and
  function-summary cases, module imports with generic sibling summaries, plus
  module protocol/vref dispatch, ref-like readonly built-in method
  read-through, resolved associated-type metadata, and lowering-readiness
  lifetime diagnostics.
- Basic built-in operator/function/method surface for bool operators, integer
  bitwise/shift operators, unary
  numeric plus/minus and integer bitwise not, `len` over core containers, `slice(...)`,
  list append/extend/insert/remove/pop/reverse/index/count,
  string startswith/endswith/find/index/count/replace/lower/upper/strip/split/join plus UTF-8
  byte/codepoint/grapheme method surface,
  container contains/copy, dict get/update/remove/pop/setdefault/keys/values/items, and
  set add/update/remove/discard/pop/union/intersection/difference/issubset/isdisjoint.
  `hasattr` static method-surface checks are aligned with these supported
  list/dict/set/string built-ins.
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
  effect-escape local ref/lambda/local-function capture escapes are diagnosed at lowering
  boundaries; returned and escaped object field graphs plus static
  list/set/tuple/array/dict container element graphs are checked through known
  facts, but precise alias sets and richer path-sensitive region/lifetime
  checking are not yet implemented.
- Module graph:
  import visibility is implemented for functions, qualified type annotations,
  module-qualified constructor expressions, namespace import aliases for
  qualified functions/types/constructors/type aliases, symbol-level from-import
  aliases for functions/types/constructors/type aliases, wildcard import
  resolution with ambiguity diagnostics, and imported vref/interface bounds;
  imported module-scoped interface definitions such as
  `InterfaceDef(name="Readable", module="lib")` can be used through qualified
  `vref[lib.Readable]` surfaces, including qualified associated-type references
  such as `lib.Readable.Item`, inherited associated-type defaults through
  `lib.Readable` bases, module-scoped type aliases, and same-short-name
  interface/class/type-alias definitions in different imported modules;
  import-order module global initialization and function-local `global`
  declarations are implemented for the independent model; summary-only import
  cycles can be analyzed for cross-module recursive function summaries, while
  cycles that require global initializer execution are rejected conservatively;
  read-only `ModuleSummary` exposes initialized module env/imports/globals plus
  solved module-scoped function summaries;
  sidecar-style external function summary stubs are modeled for declared
  signatures/effects, but not yet connected to Cy's concrete module loader.
  Cross-object/linkable module lifecycle and ABI materialization remain
  compiler-layer.
- Cy HIR adapter:
  core expressions, statements, functions, classes, protocols, imports, and
  module globals are mapped into TypeFlow, including subscript assignment,
  module-scoped function/class/protocol summaries that retain their declaring
  module environment,
  semantic-analysis `HirResolvedImport` symbol metadata,
  `HirFunction.is_ellipsis_body` external summary stubs,
  no-argument ref-call lvalue assignment targets as `RefAssign`,
  nested `HirFunction` statements as local callable bindings, and calls through
  function-typed variables or function-typed fields as `Invoke`; semantic
  sidecar aliases for function values, class aliases, and local/module type
  aliases are consumed for direct alias calls, alias constructors, and alias
  annotations; typed
  `try/except` handler routing and `except ... as name` binding are covered
  through the adapter; resolved semantic-analysis metadata for protocol
  `_all_associated_types` / `_all_methods` and class
  `_associated_type_bindings` is consumed when present, so inherited protocol
  surfaces and class associated bindings do not have to be reconstructed from
  raw member declarations; future HIR expression forms and richer runtime
  sidecar metadata remain explicit unsupported nodes.
- Differential testing:
  direct TypeFlow IR and Cy HIR-adapted TypeFlow are compared on a small corpus
  that includes control flow, narrowing, summary calls, module imports with
  generic sibling summaries, module protocol/vref dispatch, and ref-like
  readonly built-in method read-through, plus resolved associated-type metadata
  and lowering-readiness lifetime diagnostics.
  `typeflow.differential` provides reusable classification for same-result,
  TypeFlow-more-precise, current-inferrer-more-precise, policy-difference, and
  bug categories, including optional expected-runtime-type coverage checks,
  labeled batch reports, category counts, category filtering, Cy HIR
  `resolved_type` normalization, and a labeled comparison entry point for
  semantic HIR nodes already processed by the current `TypeInferrer`.
  `typeflow.reporting` provides reusable report-mode helpers for semantic HIR
  module collection, nested return discovery, TypeFlow adapter analysis, and
  current-vs-TypeFlow return comparison without importing `cyc` internals,
  including module-level and imported-module function selection,
  parameter-initialized function-body analysis, batch reports with category
  counts, category filtering, strict failure behavior by default, and optional
  continue-on-error failure collection for broader report-mode suites. The
  `tools/typeflow_report_semantic_hir.py` audit entry point loads `.cy` files
  through semantic HIR, compares selected or all source functions in text or
  JSON form, expands directories, reads newline-delimited path lists through
  `--paths-from`, supports `--limit` for controlled batches, records file-level
  load failures without aborting by default, and can run each file in an
  isolated worker with `--per-file-timeout` so slow semantic-HIR loads become
  structured timeout failures instead of blocking the whole report. The CLI can
  now whitelist known semantic-loader rejected files with `--allow-load-failure`
  while still failing on TypeFlow function-level report failures, so
  `--fail-on-bug --fail-on-failure` is usable as an executable migration gate
  over broad source batches. It can also extract positive embedded Cy snippets
  from Python integration tests through `--python-test-corpus`, skipping
  snippets inside `unittest` `assertRaises` / `assertRaisesRegex` blocks, so
  existing integration tests can become report-mode corpus without hand-copying
  `.cy` files. It can include imported semantic HIR modules while filtering
  entry-declaration aliases by default. The CLI injects the Cy runtime
  `_print(str) -> NoneType` intrinsic summary for report-mode execution. A
  report-mode smoke test now loads real Cy source through `load_semantic_hir`,
  compares a current `resolved_type` with the TypeFlow result for the same HIR
  body, and verifies the same-result category without entering codegen. A small
  real-Cy report batch covers arithmetic/container, explicit storage variant,
  class-field, function-call, tuple-subscript, `for range`, and literal `match`
  return samples, plus ref load, `cref` parameter binding, type-object
  constructor witness calls, and from-import function/class samples exercising
  multi-module report context. Report-mode helpers inject the minimal built-in
  exception class surface needed to compare exception HIR, and the real-Cy
  batches cover built-in exception handling, user exception handling, and
  first-matching handler order. These batches cover same-result and
  TypeFlow-more-precise classifications. Focused integration-corpus gates now
  also cover class assignment, `cref`, operator overload, string, tuple, and
  reflection/type-object samples. The scope-semantics embedded corpus now also
  passes report mode with 192 extracted source snippets, 235 reports, zero
  failures, 231 same-result entries, and 4 TypeFlow-more-precise entries. That
  corpus covers synthetic call-unpack temporaries, default constructors through
  `ref[T]`, placement-new ref receivers, non-first-base ref parameter upcasts,
  and repeated callable-subscript match subjects. The combined focused
  report-mode gate over class-assign/cref/operator/string/tuple/reflection
  currently covers 163 embedded Cy files, 222 reports, 0 failures, 216
  same-result entries, and 6 policy-difference entries.
  Exception integration report mode now passes 187 extracted source snippets,
  216 reports, zero failures, 215 same-result entries, and one
  TypeFlow-more-precise no-return entry. That corpus covers built-in exception
  record fields, `ExceptionRecord` parameters, user exception `ref[T]` except
  bindings from semantic HIR metadata, payload recovery through `uref`,
  runtime exception type reflection, typed handler routing, finally/raise
  override paths, and operator overloads that raise through `cref` parameters.
  The full `examples/` report batch currently covers 46 files with 81
  same-result entries and 2 collected load-level failures. Newly passing real examples
  include class-field constructor writes, `hasattr` over inferred fields,
  class operator overloads, inherited overload methods keyed by source names,
  RAII field reads, placement `new`, `ref[array]` initialization/deref, ref
  parameter write-back, temporary-object `vref` construction, and concrete
  semantic-HIR import-cycle report context through
  `class.cy`, `hasattr2.cy`, `opover.cy`, `raii.cy`, `placement_new.cy`,
  `ref.cy`, `ref_model.cy`, and
  `overload_model/inherited_method_latest.cy`,
  `overload_model/import_cycle_a.cy`, and
  `overload_model/import_cycle_b.cy`, in addition to the earlier
  arithmetic/import/function samples. Remaining full-examples failures are
  limited to semantic-loader rejected source examples (`nonlocal.cy`,
  `try.cy`), and the full examples batch now passes the strict report gate with
  those two load-stage failures explicitly allowlisted. The earlier semantic-HIR load-time
  varargs deepcopy hot path in `examples/arith.cy` is covered by the real
  arithmetic CLI regression. The embedded positive corpus from
  `tests/integration/test_tuple_integration.py` now passes the same strict
  report gate with 46 extracted source snippets, 53 same-result entries, zero
  failures, and zero bug classifications. That corpus covers tuple membership
  operator normalization (`notin` -> `not in`), empty tuple `not in` pruning,
  explicit variant storage inside list/dict tuple elements while preserving
  ordinary mutable generic invariance, tuple element refs/write-back through
  static and homogeneous dynamic indexes, tuple destructuring lvalues, and dict
  static-entry updates without confusing dict entry tuples with tuple runtime
  constants. The embedded positive corpus from
  `tests/integration/test_ref_model_integration.py` now passes report mode with
  220 extracted source snippets, 337 reports, zero failures, 333 same-result
  entries, 2 policy-difference entries, and 2 TypeFlow-more-precise entries.
  That corpus covers captured lambda/local-function invocation, callable
  aliases and duck callable pinning, generic class constructor defaults and
  receiver substitution, explicit storage-variant container assignment, class
  union `isinstance` narrowing, and callable values held in tuple/list
  positions. Broader report-mode execution over more Cy integration tests and
  selected enforcement-mode migration remain pending.
- Callable/closure:
  lambda and local function capture/invoke are implemented; local function
  values carry a named self binding for recursive nested-def summaries;
  `nonlocal` reference-capture assignment write-back is implemented for visible
  callable invocation, and lambda return-parameter alias identity is
  materialized at call sites; function-returned callable captures materialize
  parameter local-ref facts per call instead of reusing cached call-site state,
  and local callable invoke results freshen returned heap identities per call;
  escaping callable values propagate escape through actual captured objects and
  ref targets without escaping unrelated variables from the creation
  environment; active callable captures now block ownership transfer for
  captured names/ref targets/object identities; returned or escaped local
  function captures participate in lowering lifetime diagnostics, while full
  closure lifetime/region safety is still not modeled.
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
  static slice assignment plus list append/insert/remove/pop/reverse/sort/clear,
  including field-held list/dict/set fact write-back for index and mutating
  method updates across direct execution and function summary boundaries,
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
  indexed assignment checks are implemented; list/string/tuple direct slice
  access, saved slice values and `slice(...)` calls used as indexes, and list
  slice assignment are implemented, with static list/tuple slice access
  preserving element facts and tuple runtime constants for downstream inference/lifetime validation; precise
  static container mutations recompute element lifetime facts so removed
  entries do not leave stale escape diagnostics, while dynamic/unknown
  mutations conservatively retain possible element lifetime risks, including
  dynamic index reads, dynamic dict `get` / `pop` / `setdefault` reads, and
  value-carrying `for` iteration after such writes, including tuple-target
  distribution for `dict.items()` / `enumerate(...)`; string startswith/endswith,
  find/index/count, replace/lower/upper/strip, split/join, byte_at, byte_slice,
  codepoint_at, codepoint_len, and grapheme_len have type/arity checks plus
  static constant/list facts where inputs are known. Grapheme constant folding is
  deliberately limited to ASCII/CRLF cases so TypeFlow does not diverge from the
  compiler runtime's full Unicode grapheme implementation;
  dict keys/values/items have saved view typing for iteration, `len`, and
  membership; dict view lifetime facts distinguish `keys()` from value-carrying
  `values()` / `items()` views; static `len(...)` facts feed branch pruning, but
  complete Cy built-in container API coverage is not yet implemented.
- Sequence protocol:
  `len(obj)`, direct `obj[index]`, slice-index `obj[a:b:c]`, `for`,
  `enumerate`, `iter`, and membership inference are implemented for classes
  with `__len__` / `__getitem__`; sequence-protocol `__setitem__` assignment
  checks, `__getitem__ -> ref[T]` lvalue fallback, ref-like receiver protocol
  dispatch, and iterator protocol `__iter__` / `__next__` element inference are
  implemented. `StopIteration` raised directly inside `for` bodies is lowered
  to break, and function-summary StopIteration effects add conservative break
  edges for statement and linear expression contexts inside `for` bodies; vref
  target surface validation, associated-type closed-target validation, and
  declared interface method gating are implemented, while full keyed vtable slot
  identity remains compiler-layer.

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
- Full Cy-side semantic-HIR load parity for the remaining positive ref/cref
  raw-buffer corpus case that currently fails before TypeFlow with `cref
  parameter requires an addressable lvalue`.
- Selected enforcement-mode migration after report-mode gates are broad enough
  to cover the intended Cy compiler entry points without HIR mutation.
