# TypeFlow Coverage Matrix

This document tracks the independent `typeflow/` implementation against
`docs/typeflow-complete-implementation-plan.md`.

## Verification

```text
python -m unittest tests.unit.test_typeflow tests.unit.test_typeflow_fixtures tests.unit.test_typeflow_cy_hir_adapter tests.unit.test_typeflow_cy_bridge tests.unit.test_typeflow_gate
python tools/typeflow_gate.py --list
python tools/typeflow_gate.py --list-presets
python tools/typeflow_gate.py --preset smoke --dry-run
python tools/typeflow_gate.py --preset ci --dry-run --json
python tools/typeflow_gate.py --preset integration-corpus
python tools/typeflow_gate.py --preset integration-enforce
python tools/typeflow_gate.py unit-core integration-chunk-600 --dry-run
python tools/typeflow_gate.py integration-chunk-600 --dry-run --json
```

Current focused coverage: 1238 unit and golden fixture tests, plus
`tools/typeflow_gate.py` as the pinned pre-integration gate runner for the
documented source and `tests/integration` stable chunk gates. The runner also
supports named gate presets (`smoke`, `smoke-plus`, `source`, `integration`,
`integration-corpus`, `integration-enforce`, `integration-apply`, `ci`) and
structured `--json` output for CI/archive consumers. Module-level incremental
coverage now includes `TypeFlowIncrementalSession`, which tracks import reverse
dependencies, module revisions, dirty modules, and summary cache reuse;
`TypeFlowEngine.seed_module_summary(...)` seeds clean solved summaries into fresh
engines, and semantic-HIR report batches reuse a session per report-module set.
Focused tests verify imported-module edits recompute dependent importers while
unrelated dirty modules remain pending, and that semantic-HIR imported
entry-declaration aliases do not hide an updated imported module summary. The
Cy compiler-entry return gate now explicitly creates and passes the same
incremental session shape into report-mode analysis; a bridge test verifies
`compile_file(..., typeflow_return_gate="audit")` goes through that session
factory. Return-site coverage now records `TypeFlowResult.return_site_values`
for each TypeFlow `Return` statement; semantic-HIR return reports use the
matched return site instead of only the whole-function joined return, so
multi-return functions can surface per-return precision improvements.
Compiler-entry return gates enable all-return-site report coverage, so audit,
enforce, and apply modes cover every resolved return expression in a
multi-return function.
The report CLI also exposes `--all-return-sites`, and the pinned
source/integration suggestion and enforcement gates use it so TypeFlow
annotation audits cover every resolved return expression instead of only the
historical selected last return.
`.github/workflows/typeflow.yml`
runs the `smoke-plus` preset for push/pull-request checks and allows manual
`workflow_dispatch` runs of `smoke`, `source`, `integration`,
`integration-corpus`, `integration-enforce`, `integration-apply`, or the full `ci` preset. The current `unit-core` gate
passes with `1238 tests OK`, `builtins/` at `3 files / 1 report / 0 failures /
1 same`, and repository-root `.cy` at `2 files / 5 reports / 0 failures / 5 same`.
The current `tests/unit` Python embedded Cy corpus passes report mode with
`755 files / 2012 reports / 0 failures / 2006 same / 6 typeflow_more_precise`;
the `tests/unit/test_codegen_eh.py` subset passes with `744 files / 1998
reports / 0 failures / 1994 same / 4 typeflow_more_precise`. This coverage
includes module-initializer same-module function calls, empty-dict contextual
typing, module namespace function values, resolved bare imported-call recovery,
storage-variant assignment and parameter matching, variant receiver method
dispatch, variant type-object constructor dispatch, and overloaded constructor
candidate selection.
The current `smoke-plus` preset also passes, adding the optimization CLI embedded
corpus at `56 files / 188 reports / 0 failures / 187 same / 1 typeflow_more_precise`
plus `integration-chunk-0` at `100 files / 116 reports / 0 failures / 116 same`,
`integration-chunk-100` at `100 files / 115 reports / 0 failures / 115 same`,
and `integration-chunk-200` at
`100 files / 112 reports / 0 failures / 111 same / 1 typeflow_more_precise`,
plus `integration-chunk-300` at `100 files / 164 reports / 0 failures / 164 same`
and `integration-chunk-400` at `100 files / 212 reports / 0 failures /
207 same / 5 typeflow_more_precise`, plus `integration-chunk-500` at
`100 files / 157 reports / 0 failures / 157 same`, plus `integration-chunk-600`
at `100 files / 155 reports / 0 failures / 154 same / 1 typeflow_more_precise`,
plus `integration-chunk-700` at `100 files / 162 reports / 0 failures / 162 same`,
plus `integration-chunk-800` at `100 files / 151 reports / 0 failures / 151 same`,
plus `integration-chunk-900` at `100 files / 112 reports / 0 failures /
108 same / 4 typeflow_more_precise`, plus `integration-chunk-1000` at
`100 files / 117 reports / 0 failures / 116 same / 1 typeflow_more_precise`,
plus `integration-chunk-1100` at
`100 files / 182 reports / 0 failures / 181 same / 1 typeflow_more_precise`,
plus `integration-chunk-1200` at `74 files / 135 reports / 0 failures / 135 same`.
The current `integration-enforce` preset also passes as the first selected
TypeFlow-authoritative integration migration gate under all-return-site
coverage: offset `0` accepts 139 entries, `100` accepts 121, `200` accepts
139, `300` accepts 213, `500` accepts 166, `700` accepts 180, `800` accepts
203, and `1200` accepts 158, all with 0 violations, 0 pending writes, 0 manual
reviews, and 0 blocked decisions. Offset `200` includes one TypeFlow `never`
refinement; because current Cy HIR has no bottom-type return annotation to
write, TypeFlow records the refinement fact but keeps the existing annotation
as accepted.
Offsets `400`, `600`, `900`, `1000`, and `1100` are intentionally outside that
stable preset for now: all-return-site enforcement exposes 6, 1, 4, 2, and 1
pending TypeFlow-more-precise return writes respectively, making them
apply/annotation candidates rather than green authoritative gates.
The current `integration-apply` preset validates those candidates with
in-memory annotation application: offset `400` applies 6 pending writes and
rechecks 249 accepted entries with 0 after-violations; offset `600` applies 1
pending write and rechecks 167 accepted entries with 0 after-violations; offset
`900` applies 4 pending writes and rechecks 172 accepted entries with 0
after-violations; offset `1000` applies 2 pending writes and rechecks 157
accepted entries with 0 after-violations; offset `1100` applies 1 pending write
and rechecks 193 accepted entries with 0 after-violations.
The current `integration-corpus` preset also passes with per-file timeout,
diagnostic, and lowering-readiness failure gates enabled across 12 focused
integration test files: 872 embedded Cy files, 1179 reports, 0 failures, 0
diagnostics, 0 lowering issues, 1173 `same`, and 6 `typeflow_more_precise`.

The Cy compiler-entry bridge is covered by
`tests/unit/test_typeflow_cy_bridge.py`: `compile_file(...,
typeflow_return_gate="off")` preserves the existing default path,
`"audit"` records the TypeFlow return enforcement plan without mutating HIR,
`"enforce"` rejects pending TypeFlow-write decisions before MIR/LLVM, and
`"apply"` writes pending TypeFlow-more-precise return annotations before
lowering, then re-audits and returns the converged enforcement plan. `apply`
mode also enables a pre-TypeInferrer missing-return bootstrap inside
`load_semantic_hir(..., typeflow_return_bootstrap=True)`: TypeFlow can infer a
missing `HirFunction.return_type` such as `variant[int64, str]` for
multi-branch value returns before the current Cy TypeInferrer would otherwise
reject the second branch, while the default path still raises the original type
error. This is covered for entry modules and recursively loaded imported
modules, for missing-return propagation through ordinary function calls, and
for class methods. Direct recursion and mutual recursion are also covered: the
bootstrap relies on TypeFlow function-summary fixed points to infer missing
returns such as `variant[int64, str]` before handing the HIR back to the current
Cy TypeInferrer. The HIR loader now also attaches a transitive TypeFlow
report-module set before bootstrap, so entry-module functions calling imported
missing-return functions through either `from dep import f` or namespace
`dep.f(...)` can be inferred during bootstrap rather than only by the later Cy
TypeInferrer. The direct HIR-loader bootstrap path can still keep failed
decisions for debugging, while compiler `apply` mode passes
`typeflow_return_bootstrap_strict=True` so failed TypeFlow bootstrap decisions
stop before the current Cy TypeInferrer can mask them. The bootstrap also covers
local variable variant annotation in apply mode: for initialized, unannotated
local `HirVarDecl` nodes, including those nested inside control-flow bodies,
TypeFlow can write a finite `variant[...]` `type_annotation` before Cy
TypeInferrer performs assignment checking. This is covered when the enclosing
function has an explicit return annotation, when its return type is also
bootstrapped by TypeFlow, and when both branches first declare the same local
before a joined read. It is also covered for no-value-return functions, where
local storage bootstrap runs even though return bootstrap is skipped, including
default-failing local reassignments inside `while`, `for`, `match` case,
`match` cross-case first declarations followed by a joined read,
visible-raise `try/except` bodies, and visible raise-before-declaration
`try/except` bodies that compile under explicit apply mode after TypeFlow writes
`variant[int64, str]` local storage annotations. When a visible raise edge can
occur before the joined local declaration in the try body, the try joined-local
predecl is consumed by both HIR flow and MIR lowering, so apply-mode exception
paths allocate the joined local address before lowering branch writes; no-visible-raise
try handlers are not forced into storage predecls. A focused bridge regression
pins the no-visible-raise policy: TypeFlow bootstraps the ordinary `int64`
return, leaves handler-only local variant annotations unset, and explicit apply
still fails under the legacy TypeInferrer branch check. That keeps the
TypeFlow/legacy TypeInferrer reachability difference explicit until Cy chooses
the production policy. The Cy CLI bridge is covered through `python -m cyc.main ir
--typeflow-return-gate=enforce|apply`: entry-file and explicit
`--dependency-source` pending-write decisions fail in enforce mode and compile
in apply mode, while the default mode remains `off`. `CY_TYPEFLOW_RETURN_GATE`
provides the same off/audit/enforce/apply choices as an opt-in process default
when compiler calls or CLI invocations do not pass an explicit gate, and
explicit `off` still overrides the environment. The explicit write-back bridge is covered by
`cy_hir_type_from_typeflow_type(...)` and
`apply_cy_typeflow_return_gate_writes(...)`: supported TypeFlow type strings
materialize as real Cy HIR type nodes, pending writes mutate only the selected
return `resolved_type`, and unsupported `never`/unknown-like results remain
non-writable facts instead of fabricating a HIR annotation. The reusable
`cyc.support.compile_to_exe(..., typeflow_return_gate=...)` path is covered with
a cache-hit mock test to verify it forwards the gate into `compile_file` when it
must compile `main_ir` itself.

Current semantic-HIR corpus gates:

- `tests/integration/test_container_integration.py`: 110 embedded Cy files,
  131 reports, 0 failures, 131 `same`.
- `tests/integration` through directory-level `--python-test-corpus` stable
  chunks:
  `--offset 0 --limit 100`: 100 embedded Cy files, 116 reports, 0 failures,
  116 `same`;
  `--offset 100 --limit 100`: 100 embedded Cy files, 115 reports, 0 failures,
  115 `same`;
  `--offset 200 --limit 100`: 100 embedded Cy files, 112 reports, 0 failures,
  111 `same`, 1 `typeflow_more_precise`;
  `--offset 300 --limit 100`: 100 embedded Cy files, 164 reports, 0 failures,
  164 `same`, 0 diagnostics, 0 lowering issues;
  `--offset 400 --limit 100`: 100 embedded Cy files, 212 reports, 0 failures,
  207 `same`, 5 `typeflow_more_precise`, 0 diagnostics,
  0 lowering issues;
  `--offset 500 --limit 100`: 100 embedded Cy files, 157 reports, 0 failures,
  157 `same`, 0 diagnostics,
  0 lowering issues;
  `--offset 600 --limit 100`: 100 embedded Cy files, 155 reports, 0 failures,
  154 `same`, 1 `typeflow_more_precise`, 0 diagnostics, 0 lowering issues;
  `--offset 700 --limit 100`: 100 embedded Cy files, 162 reports, 0 failures,
  162 `same`, 0 diagnostics, 0 lowering issues;
  `--offset 800 --limit 100`: 100 embedded Cy files, 151 reports, 0 failures,
  151 `same`, 0 diagnostics, 0 lowering issues;
  `--offset 900 --limit 100`: 100 embedded Cy files, 112 reports, 0 failures,
  108 `same`, 4 `typeflow_more_precise`, 0 diagnostics, 0 lowering issues;
  `--offset 1000 --limit 100`: 100 embedded Cy files, 117 reports,
  0 failures, 116 `same`, 1 `typeflow_more_precise`, 0 diagnostics, 0 lowering
  issues;
  `--offset 1100 --limit 100`: 100 embedded Cy files, 182 reports,
  0 failures, 181 `same`, 1 `typeflow_more_precise`, 0 diagnostics, 0 lowering
  issues;
  `--offset 1200 --limit 100`: 74 embedded Cy files, 135 reports,
  0 failures, 135 `same`, 0 diagnostics, 0 lowering issues.
- `tests/integration/test_sequence_iterator_integration.py`: 60 embedded Cy
  files, 74 reports, 0 failures, 74 `same`.
- `tests/integration/test_ref_uref_integration.py`: 14 embedded Cy files,
  15 reports, 0 failures, 15 `same`.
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
  105 reports, 0 failures, 105 `same`.
- `tests/integration/test_heap_lifecycle_integration.py`: 31 embedded Cy
  files, 34 reports, 0 failures, 34 `same`.
- `tests/integration/test_scope_semantics_integration.py`: 194 embedded Cy
  files, 242 reports, 0 failures, 238 `same`, 4 `typeflow_more_precise`.
- `tests/integration/test_scope_overloader_integration.py`: 64 embedded Cy
  roots extracted from tempfile/path-load positive tests with companion-file
  materialization, 112 reports, 0 failures, 112 `same`.
- `tests/integration/test_exception_integration.py`: 189 embedded Cy files,
  221 reports, 0 failures, 220 `same`, 1 `typeflow_more_precise`.
- `tests/integration/test_ref_model_integration.py`: 220 embedded Cy files,
  337 reports, 0 failures, 333 `same`, 2 `policy_difference`, 2
  `typeflow_more_precise`.
- `tests/integration/test_vref_integration.py`: 157 embedded Cy files,
  294 reports, 0 failures, 293 `same`, 1 `typeflow_more_precise`.
- `examples/`: 46 Cy files, 82 reports, 0 failures, 82 `same`, under
  `--fail-on-failure --fail-on-bug`; also passes
  `--include-typeflow-diagnostics --include-lowering-issues
  --fail-on-typeflow-diagnostic --fail-on-lowering-issue` with 0 diagnostics
  and 0 lowering issues, and `--suggest-annotations
  --fail-on-annotation-suggestion --all-return-sites` with 83 `unchanged`
  suggestions; selected all-return-site enforcement audit accepts all 83
  entries with 0 violations.
- `examples/overload_model/`: 16 Cy files, 41 reports, 0 failures, 41
  `same`, under `--fail-on-failure --fail-on-bug`; also passes the
  diagnostics/lowering gate with 0 diagnostics and 0 lowering issues, and
  `--suggest-annotations --fail-on-annotation-suggestion --all-return-sites`
  with 41 `unchanged` suggestions; selected all-return-site enforcement audit
  accepts all 41 entries with 0 violations.
- repository-root `*.cy`: 2 Cy files, 5 reports, 0 failures, 5 `same`, under
  `--fail-on-failure --fail-on-bug`; also passes the diagnostics/lowering gate
  with 0 diagnostics and 0 lowering issues, and `--suggest-annotations
  --fail-on-annotation-suggestion --all-return-sites` with 7 `unchanged`
  suggestions; selected all-return-site enforcement audit accepts all 7 entries
  with 0 violations.
- `tests/integration/test_optimization_cli.py`: 56 embedded Cy files, 188
  reports, 0 failures, 187 `same`, 1 `typeflow_more_precise`, under
  `--fail-on-failure --fail-on-bug`; `--suggest-annotations` classifies same
  entries as `unchanged` and the TypeFlow-more-precise entry as an automatic
  write candidate.
- `builtins/`: 3 Cy files, 1 report, 0 failures, 1 `same`, under
  `--fail-on-failure --fail-on-bug`; also passes the diagnostics/lowering gate
  with 0 diagnostics and 0 lowering issues, and `--suggest-annotations
  --fail-on-annotation-suggestion --all-return-sites` with 1 `unchanged`
  suggestion; selected all-return-site enforcement audit accepts the entry with
  0 violations.
- `web/examples/`: 33 Cy files, 53 reports, 0 failures, 53 `same`, under
  `--fail-on-failure --fail-on-bug`; also passes the diagnostics/lowering gate
  with 0 diagnostics and 0 lowering issues, and `--suggest-annotations
  --fail-on-annotation-suggestion --all-return-sites` with 65 `unchanged`
  suggestions; selected all-return-site enforcement audit accepts all 65
  entries with 0 violations.

Additional integration suites currently pass through `unittest`:

- `tests.integration.test_scope_overloader_integration`: 112 tests.
- `tests.integration.test_ref_model_integration`: 273 tests.
- `tests.integration.test_vref_integration`: 207 tests.
- The real Cy source globs from
  `tests.integration.test_exception_abi_audit_integration` are represented in
  report mode by the `examples/`, `examples/overload_model/`, `builtins/`,
  repository-root `*.cy`, and `web/examples/` gates above.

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
  array/dict construction, saved built-in iterator/enumerate/zip static entries,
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
- Parameter-boundary ref-like values now carry a separate parameter-reference
  provenance fact through assignment, declared storage coercion, unsafe
  `uref` erasure/restoration, summary solving, and report-mode direct function
  analysis. Writes through aliases whose concrete caller lvalue is not known
  are recorded as parameter mutation effects instead of being rejected as
  unknown reference targets.
- `ilist[T]` has a distinct TypeFlow type identity instead of collapsing to
  `list[T]`. Semantic-HIR `HirIListType`, differential type normalization,
  summary parameter coercion, readonly list-like indexing/iteration/len/
  membership, and `contains`/`index`/`count` are modeled, while list mutation
  methods remain unavailable on `ilist` parameters.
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
  bitwise, shift, unary `+`/`-`/`~`, and ordering comparisons. Static negative
  shift counts are diagnosed rather than widened to unknown constants. Mixed integer
  arithmetic follows Cy's primitive grounding width table, including
  bool-numeric operators, mixed signed/unsigned max-width results, integer
  true division returning `float64`, and float trunc-division returning the
  participating float width. Mixed integer/float arithmetic promotes to the
  participating float width, and mixed numeric comparisons return `bool`.
  Integer modulo follows Cy's dedicated signedness rule: signed/signed and
  unsigned/unsigned return the max-width matching signedness, while mixed
  signed/unsigned modulo is rejected.
  Static `//` and `%` constants match Cy trunc-div/rem runtime semantics,
  including negative operands, instead of Python floor/mod semantics; static
  integer `/`, integer `//`, `%`, and `divmod(...)` divide-by-zero cases are
  diagnosed rather than widened to unknown constants, while floating divide by
  zero remains conservative for runtime NaN/Inf behavior.
  Explicit primitive operator dunder method calls such as `__add__`, `__div__`,
  `__truncdiv__`, `__mod__`, `__radd__`, `__rdiv__`, `__rtruncdiv__`, `__rmod__`,
  `__pow__`, `__rpow__`, `__lt__`, `__neg__`, and `__invert__` reuse the
  same operator inference through both direct TypeFlow IR and Cy HIR adapter
  method-call adaptation; `hasattr` exposes the same primitive operator method
  surface without claiming unsupported primitive `__abs__` or Python-style
  division aliases such as `__truediv__` / `__floordiv__`.
  Bool unary operator support follows Cy grounding: `+bool` and `~bool` are
  valid and fold static constants, while `-bool` / `bool.__neg__()` are rejected.
  Bool modulo is also rejected for direct `%`, explicit `bool.__mod__(...)`,
  and `hasattr(bool, "__mod__")`, matching the absence of bool modulo grounding.
  Primitive/string constant folding now feeds branch pruning for safe
  arithmetic, unary, comparison, and string-concatenation cases, while
  runtime-trap or overflow-prone cases stay as unknown constants.
- Declared primitive numeric conversions are modeled at storage, parameter,
  return, and callable-invocation boundaries. Integer literal fit checks remain
  precise for narrower declared integer types; non-literal or cross-family
  conversions produce the declared primitive type with unknown constant value.
- Comparison operator resolver for primitive equality/ordering and tuple
  equality/lexicographic ordering, including static prefix-based tuple
  ordering folds when an earlier tuple slot decides the result, with unordered
  container ordering rejected.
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
  arity/type checks, static zero-step rejection, static length/membership facts,
  and `range.index` / `range.count` result facts for constant positive and
  negative-step bounds, with definite diagnostics for missing static
  `range.index` targets, plus Cy HIR loop adaptation coverage.
- `iter(...)`, `enumerate(...)`, and `next(...)` abstract iterator calls using
  `iter[T]` / `iter[tuple[int64, T]]`, including optional `enumerate` start
  offsets, tuple-target loop binding, policy-bounded static length and
  membership facts for statically sized inputs, for-loop variable binding from static iterator entries where
  available, static empty-iterable body pruning, static non-empty iterable
  zero-iteration pruning, static `next(...)` first-item/default facts,
  StopIteration CFG split for one-argument `next(...)` with static-empty
  ordinary-path pruning, saved static iterator cursor advancement for statement-context `next(it)`,
  `next(obj.field)`, `next(xs[index])`, and `next(*ref_to_iter)`,
  and Cy HIR loop coverage.
- First-class tuple destructuring assignment through `TupleAssign`, including
  name, field, index, and dereference targets, Cy HIR tuple assignment target
  adaptation, and JSON fixture coverage.
- JSON golden fixtures can assert selected static return constants via
  `expect_return_const`, including tuple/list-like static facts represented by
  the independent abstract domain, so fixture coverage can verify value-sensitive
  inference and not only storage types.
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
  and default initialization, including static zero-value element facts for
  primitive/`str`/`NoneType` default arrays, fixed-size assignability, static len/index/
  membership, iteration, JSON fixtures, and Cy HIR `HirArrayType` /
  `HirArrayConsExpr` adaptation.
- `len(...)` produces static integer facts for tuple literals/types, static
  list position facts, static primitive-key dict facts, saved dict views, and
  string literals, so equality checks can prune control-flow branches.
- `dict.remove(...)` plus `set.remove/discard(...)` return `bool`, with
  static key/member presence folded to boolean facts; `dict.pop(...)`,
  `dict.popitem(...)`, and `dict.setdefault(...)` update static primitive-key
  facts incrementally, and statically definite empty `list.pop()` / `set.pop()`,
  `dict.pop(missing_key)` without a default, plus `dict.popitem()` on an empty
  static dict are rejected instead of widened into ordinary returns.
- `type(expr)` type-object facts, `isinstance(expr, T)` refinement and static
  bool folding,
  `callable(expr)` static reflection, and
  `issubclass(type[A], type[B])` static bool facts,
  including ordinary call forms `type(x)`, `isinstance(x, TypeLiteral(...))`,
  `issubclass(TypeA, TypeB)`, `callable(x)`, and `hasattr(x, "name")`; ref/cref annotation-surface reflection and
  known-target vref runtime-target reflection; soft interface class and hard
  Protocol targets; constrained associated-type filtering; ref
  member-annotation reflection; exact `type is` narrowing and static bool
  folding over ordinary, ref/cref annotation-surface, and known-vref
  runtime-target subjects; and `hasattr`
  class/interface, primitive `__str__`, container/string built-in method, plus
  ref/cref/vref annotation/expression-surface narrowing, preserving unknown
  results for mixed variant surfaces.
- `type[T]` constructor witness calls for statically known class actuals,
  soft interface and hard Protocol bounded type-object storage, imported module
  actual classes, imported interface-target direct construction and static
  dispatch with module-qualified actual result identity, generic class instances, dynamic type-object variables,
  variant type-object storage, `type[A | B]` union-target storage with concrete
  constructor witness preservation, static method dispatch through type-object
  witnesses, finite joined actual sets, and primitive/`str`/`NoneType`
  type-object calls that reuse direct constructor argument semantics, using the same constructor summary
  validation as direct `new` expressions; Cy HIR type-object expressions,
  report-mode reflection corpus, and JSON fixtures cover this path.
- `while`, `for`, `break`, `continue`, `return`, `raise`, including
  `raise StopIteration` / `raise StopIteration()` inside `for` bodies lowered
  as loop break without dispatching to local `except` handlers; implicit and
  direct StopIteration break edges still execute enclosing `finally` cleanup
  before leaving the loop. Annotated functions/methods with no normal reachable
  return still expose their declared return type at call sites, while exception
  flow remains modeled separately.
- Function summary and declared effects can carry `raises StopIteration`;
  statement calls, method calls, and statically known callable invokes with
  that effect inside `for` bodies add a conservative break edge while
  preserving normal fallthrough for may-effect modeling.
- StopIteration split edges are checked again against the current `TypeEnv`
  during CFG propagation, so environment-bound method receivers and callable
  values can add the needed loop-break edge while non-effectful bindings prune
  the speculative edge.
- Conditional and boolean short-circuit expression StopIteration checks use
  statement-context reachability, so statically skipped branches do not add
  false loop-break or exception edges.
- StopIteration split edges now apply left-to-right prefix effects before the
  first possible raising subexpression, including call argument effects and
  compound literal element effects, variant/unsafe-cast payloads, and placement
  new/array initializer effects, so break/handler environments retain mutations
  that happened before the abstract raise.
- Visible function bodies are recursively scanned for statically recognizable
  StopIteration effects, so wrapper calls inherit callee `raises
  StopIteration` behavior without requiring an explicit declared effect;
  the scan includes linear expressions plus `if`/`while` conditions, `for`
  iterable expressions, and `match` subject/literal/guard expressions.
- StopIteration effects in declaration initializers, assignments, returns, and
  other linear expression statements split CFG flow before the expression,
  routing to a `for` break edge, a surrounding exception handler, or an
  unhandled raise-effect block while preserving normal completion flow.
- `if` and `while` condition expressions also participate in StopIteration
  CFG split before true/false condition edges, so condition-side effects can
  route to enclosing `for` break or exception handlers.
- `match` pattern-test and guard condition expressions participate in the same
  StopIteration split before matched/unmatched edges, preserving effect-aware
  routing for guarded pattern control flow; nested tuple/class pattern literal
  expressions are recursively included in the StopIteration scan.
- Non-name `match` subjects are materialized once through statement-context
  inference before case testing, so subject-side effects and StopIteration
  routing are preserved even for wildcard-only matches and are not repeated per
  case.
- `for` iterable expressions are evaluated in statement context before
  non-empty/empty edges: iterable construction effects are visible on both
  body and after-loop paths, and iterable-side StopIteration effects can route
  to enclosing `for` break or exception handlers.
- Statement-context expression inference recursively applies effects
  left-to-right through core compound expressions, including list/set/tuple/
  dict/array literals, unary/binary expressions, field/index/slice access,
  dereference, type/hasattr/isinstance tests, and tuple/class pattern-test
  expressions, ternary conditions, short-circuit bool operands, and ordinary
  call/method/constructor/callable-invoke argument lists. This makes mutation,
  escape, StopIteration, ownership consume, and raw allocation delete effects
  visible to later subexpressions in the same expression while preserving
  skipped-effect paths.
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
  are visible to handlers; payload-side StopIteration effects split before the
  payload exception is raised, routing to enclosing `for` break or matching
  handlers. Unknown payload routing stays conservative.
  `return`/`break`/`continue` lowering through `finally` includes
  branch-local abrupt exits, `match` case abrupt exits, `return` exits nested
  under `while`/`for`, handler-body abrupt exits, nested `try/finally` abrupt
  exits with inner-before-outer cleanup order, expression/direct
  StopIteration-for-break exits, and `finally` return overriding pending
  returns; normal nested `try` completion does not run an outer `finally`
  early, inner-loop-local `break`/`continue`/StopIteration-for-break exits do
  not run an outer `finally` early, and unhandled try-body raises execute
  `finally` before propagating to outer exception handlers or remaining
  unhandled; if that `finally` returns, the same cleanup frame is not executed
  a second time.
- `match` type, literal, guarded, binding, fixed/rest-arity tuple, and class
  field pattern cases lowered to narrowing/control-flow branches. Literal
  patterns use dedicated pattern-match semantics, so variant subjects with
  non-matching member types, including nested tuple/class field literal
  patterns, are filtered without triggering ordinary cross-type equality
  diagnostics. Tuple pattern binding, including rest binding, distributes
  dynamic tuple local-ref risks to the matching value-carrying slots; case
  bindings are unbound on normal exits and abrupt exits including return,
  break, StopIteration-for-break, and exception-handler transfer. Non-name
  subject temporaries follow the same cleanup rule, so subject-side evaluation
  remains single-evaluation without leaking synthetic bindings. Class pattern
  field matching/bindings can read precise field facts through object-valued
  subject expressions. Type-case matching over a storage
  `variant[...]` expands the variant members before `isinstance` narrowing, so
  exhaustiveness is checked against concrete members instead of the wrapper
  storage type. Match inside loop bodies is covered with abrupt loop exit state
  joining. Finite residual paths without an unconditional default emit a
  non-exhaustive match diagnostic.
- Variant candidate inference, storage variant facts, current tag certainty.
- Explicit `VariantCons("variant[...]", value)` construction checks payload
  assignability, preserves storage-variant identity, and records a known
  current tag when the selected member is statically determined. Selected-index
  mapping uses the normalized source-order tag sequence, including nested
  `optional`/`variant` members. Cy HIR `HirVariantConsExpr` adapts to this
  independent IR node, and JSON golden fixtures can express explicit variant
  construction through `variant_cons`.
- `optional[...]` type sugar is normalized by the independent parser to
  `variant[..., NoneType]`; nested `variant`, `optional`, and `A | B` members
  flatten in source order for explicit storage/tag identity, while inferred
  `TypeSet` storage reports remain sorted for deterministic diagnostics.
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
- Function summary parameter binding erases ordinary value-level const facts at
  the type-only summary boundary, preventing literal call values from
  unsoundly specializing cached recursive/module summaries. Variant and union
  constraint scalar parameters preserve statically compatible literal facts so
  selected tags and constructor-written field constants remain visible across
  method/constructor summaries without value-specializing ordinary primitive
  recursion.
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
  value types are joined conservatively. Direct string-key dict-literal
  `**kwargs` preserves each keyword's value expression for `cref[T]` lvalue
  auto-binding across function, method, constructor, placement-new initializer,
  and callable invocation. Statically shaped kwargs include dicts built
  incrementally through static string-key
  index assignment after explicit dict annotation, through the Cy HIR adapter.
- Class constructor expressions carry positional, keyword, defaulted, `*args`,
  statically known `**kwargs`, and target-aware `dict[str, T]` dynamic
  `**kwargs` arguments through `NewObject`; constructor calls check the class
  `__init__` signature via the same summary/narrowing machinery as methods,
  and Cy HIR `HirNewExpr` / `HirGenericClassConsExpr` plus JSON golden fixtures
  preserve constructor arguments instead of dropping them. Module-qualified
  constructor expressions also participate in import visibility checks and can
  resolve class definitions carried as `ClassDef(name="Box", module="lib")`.
  Placement `new (place) T(...)` is represented by dedicated TypeFlow IR nodes:
  class placement evaluates constructor arguments, writes the constructed
  object into a writable class lvalue or `ref[T]` target, and returns a
  `ref[T]` pointing at the placement location; array placement evaluates the
  `array[T, N]` initializer, writes it into a writable array lvalue or
  `ref[array[T, N]]` target, and returns the corresponding placement ref while
  leaving destructor/allocation lowering to the compiler layer. JSON golden
  fixtures now cover both placement class construction and placement array
  construction through the independent fixture runner.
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
  function bodies that call same-module generic siblings. Function-body IR type
  annotations are substituted during specialization, so local declarations,
  type-object/new/variant targets, and return/callable annotations using `T`
  are analyzed under the concrete monomorphized storage type; generic
  `T(args...)` calls reuse the same concrete primitive/`str` constructor
  argument semantics as ordinary type-object calls.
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
- Function and callable `deletes_params` effects release raw allocation regions
  across call boundaries: visible `dealloc(param)` bodies infer delete effects,
  declared/external delete contracts mark all caller aliases to the same `alloc`
  region deleted, and callable storage `effects[deletes=...]` applies the same
  region deletion through `invoke`. The same delete effects propagate across
  imported module functions, and `module_summary(...)` exposes both the public
  delete effect and the inferred `param_deletes` summary fact.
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
- Function summary effects for parameter field mutation, escape, consume, and delete,
  including propagation through simple call chains and call expressions used as
  initializers.
- Function-declared mutation/escape/consume/delete effect contracts participate in summary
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
  this independent IR node, and JSON golden fixtures cover both erased-ref
  recovery and non-reference rejection.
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
  variant/length facts, `list.extend` precision for static iterables including
  tuple and dict values views, dynamic `list.extend` prefix-position preservation,
  static `list.insert` / `list.remove` / `list.reverse` / `list.sort` fact
  updates, including fact preservation when a fully static `list.remove`
  target is absent, `list.index` and fixed `tuple.index` constant-result facts
  with optional start/end bounds plus definite missing-target diagnostics, and
  `list.count` / fixed `tuple.count` constant-result facts, while
  dynamic/unknown `list.extend`, `list.insert`, and slice assignment preserve
  possible written element lifetime risks; dict key and set element declared
  storage/check-mode, literal, constructor, subscript read/write/ref,
  membership / `contains`, and built-in method paths reject runtime callable
  values, and class values require `__hash__(self) -> int64`
  plus `__eq__(self, other: cref[SameClass]) -> bool`; static set membership/length precision across
  `add`/`update`/`intersection_update`/`difference_update`/
  `symmetric_difference_update`/`remove`/`discard`/`pop`/`clear`, including duplicate
  `set.add` length preservation, static `remove`/`discard`
  boolean result facts, conservative non-empty `set.pop` length/fact updates
  without false membership constants, and static empty `list.pop` / `set.pop`
  diagnostics, with unknown-element `add`/`update` preserving possible
  element lifetime risks; and static primitive-key dict lookup /
  `dict.get` / `dict.pop` / `dict.popitem` / `dict.setdefault` / `dict.remove` / membership
  precision across index assignment and common mutating methods, including
  `dict.remove` boolean result facts, definite static missing-key `pop` /
  empty `popitem` diagnostics, and `dict.clear()` static empty facts,
  with `dict.update(...)` accepting static dicts, `dict.items()` views, and
  key/value pair iterables while preserving primitive-key facts and value
  lifetime risks where possible, and `dict.fromkeys(...)` over type objects
  constructing typed/static primitive-key dict facts with explicit-value lifetime preservation;
  dynamic-key assignment, unknown-shape `update`, and
  dynamic-key `setdefault` preserving written value lifetime risks; `**kwargs` expansion supports
  statically known string-key dict shapes and unknown-shape `dict[str, T]`
  values in conservative target-aware calls.
- Variadic function parameters preserve Cy HIR `is_args` / `is_kwargs` markers
  across ordinary functions, methods, constructors, and callable/lambda invokes:
  `*args: T` is bound as a fixed tuple fact and `**kwargs: T` as a string-key
  dict fact inside TypeFlow summaries, with empty `**kwargs: T` preserving the
  declared value type and summary keys distinguishing variadic parameter shapes
  from ordinary parameters. JSON golden fixtures can express those markers and
  cover static `*args` tuple/list-like values plus `**kwargs` dict binding through
  the independent fixture runner and unit suite; static `*args` entries reuse
  tuple/list/array static-entry facts, so expanded arguments preserve known
  constants, local-ref facts, and element types.
- Raw-buffer built-ins cover `alloc(T, count)` and `dealloc(ptr)` at the
  TypeFlow boundary: `alloc` validates a static type object plus `int64` count
  and returns `ref[T]`, including generic type-parameter type objects after
  function-body annotation substitution. `alloc` now attaches a stable
  allocation-site/generation region identity to the returned ref, unsafe
  ref/uref casts preserve that region identity, and statement-context
  `dealloc` marks every live binding sharing the deallocated region as deleted
  while also recording definite/maybe deleted region sets in `TypeEnv`. Reusing
  the same alloc site after deletion advances to a fresh generation, so newly
  allocated refs are not polluted by old tombstones while old aliases remain
  deallocated; loop widening folds growing allocation generations into a stable
  widened generation so CFG fixed points still converge. Static tuple/list/dict
  entries and object-field facts that later yield a definitely-deleted region
  are rejected as use-after-free; if only some paths
  delete the region, lowering-readiness reports returned containers or returned
  refs that may still contain the freed-region alias. Visible function summaries
  export `dealloc(param)` as parameter region deletion, so wrappers around
  raw-buffer freeing propagate definite and maybe deleted-region facts to
  call-site aliases; borrowed refs
  without an `alloc` region are still not treated as heap ownership.
- Tuple comparison over same-arity comparable elements.
- Index assignment for list/dict/set/reference-like indexed storage, with value
  checking and mutation-effect propagation. For annotated containers, writes
  are checked against declared storage such as `list[variant[A, B]]` /
  `dict[str, variant[int64, float64]]` even when the current static element
  facts are more precise.
- Slice expressions for list/string/tuple access and list slice assignment,
  including Cy HIR `HirSlice` adaptation. `hasattr` exposes the modeled `slice`
  field surface (`start`/`stop`/`step` and
  `has_start`/`has_stop`/`has_step`) consistently with field reads. Static
  slice field facts preserve known integer bounds, Cy runtime omitted-bound
  defaults (`start`/`stop` as `0`, `step` as `1`), and boolean `has_*` values,
  while unknown bound fields remain numeric `int64` facts. Slice constants are preserved through
  slice-parameter summaries for protocol `__getitem__` / `__setitem__` bodies,
  so checks such as `sl.has_start == False` can prune control-flow branches.
  Static zero-step slice values are allowed to exist, but applying them as
  list/string/tuple indexes or list slice-assignment targets is diagnosed before
  host Python slicing can leak. Extended list-slice assignment replacement
  length checks stay in runtime lowering; TypeFlow clears static position facts
  when a static mismatch is visible.
- Callable storage types, lambda/local-function expressions, closure capture,
  callable invocation, and local function self-recursion through captured
  callable self binding. Semantic-HIR captured synthetic lambdas/local
  functions are invoked through their callable bindings and captured
  environments rather than as standalone environment-free report entries.
- Callable invocation preserves positional, keyword, static tuple/list-like
  `*args`, and `**kwargs` layouts for local callable summaries, including
  no-argument indexed callable calls such as `pair[1]()`.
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
  `effects[mutates=...;escapes=...;consumes=...;deletes=...]`
  participate in `invoke` and callable assignability, including overload
  filtering, mutation field-fact invalidation, escape propagation, ownership
  consume propagation, raw allocation region deletion, and effect subset
  compatibility checks.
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
  bitwise/shift operators with static negative-shift diagnostics, unary
  numeric plus/minus and integer bitwise not, direct numeric primitive
  constructors/casts, direct `NoneType()` construction, direct `bool(...)`
  construction through numeric primitive coercion or class `__bool__`, direct
  `str(...)` constructor/`__str__` calls, `abs(...)`,
  `round(...)`, `pow(...)`, `divmod(...)` through Cy trunc-division/modulo inference
  with static integer divide-by-zero diagnostics,
  `hash(...)` over hashable values with class `__hash__` summary facts,
  `ord(...)` / `chr(...)` Unicode-scalar conversion with static invalid-scalar
  diagnostics,
  `is` / `is not` identity comparisons with static facts for `NoneType`,
  type objects, and known ref-like targets,
  `print(...)` with per-argument stringification checks and non-escaping
  expression-statement behavior, `len` over core containers, `slice(...)`,
  `all(...)` / `any(...)` bool-like iterable reductions with static bool facts,
  `sum(...)` numeric iterable reduction with static numeric facts,
  `min(...)` / `max(...)` ordered primitive iterable/value reductions with
  static candidate facts, `map(...)` callable iterator transformation and
  `filter(...)` predicate iterator filtering with static entry facts where
  item calls are statically decidable, `zip(...)` iterator tuples with static shortest-length
  facts, zero-length folding when any input is statically empty, and
  tuple-target distribution, `next(...)` over iterator values with
  static first-item/default facts and saved name/field/index/deref static iterator cursor advancement,
  `list(...)` / `set(...)` / `dict(...)` / statically sized `tuple(...)`
  container constructors, including static `dict(...)` facts from existing
  dict values, `dict.items()` views, and key/value pair iterables,
  `sorted(...)` / `reversed(...)` iterable-to-list calls with static facts,
  list append/extend/insert/remove/pop/reverse/index/count,
  range index/count,
  string startswith/endswith/find/rfind/index/rindex/count with optional
  start/end bounds and definite static missing-substring diagnostics for
  `index`/`rindex`, replace with optional count, lower/upper/casefold/capitalize/title/swapcase,
  center/ljust/rjust with static fill-character diagnostics, zfill,
  strip/lstrip/rstrip, removeprefix/removesuffix,
  split/rsplit with optional maxsplit and static empty-separator diagnostics,
  splitlines with optional keepends, partition/rpartition with static empty-separator diagnostics,
  string predicates such as isalpha/isdigit/isspace/isascii, join plus UTF-8
  byte/codepoint/grapheme method surface,
  container contains/copy, dict get/update/remove/pop/popitem/setdefault/keys/values/items, and
  set add/update/remove/discard/pop/union/intersection/difference/symmetric_difference/issubset/issuperset/isdisjoint.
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
  left-to-right in statement context, including ordinary call, method,
  constructor, and callable invoke arguments; allocator region
  identity/deallocation is modeled for direct calls and visible function
  summaries over `alloc`/`dealloc`, while richer path-sensitive region effects
  and complete effect ordering across every future expression form remain
  pending.
- Heap/alias model:
  allocation-site object identity, explicit escape, and policy-controlled
  external-call argument escape are implemented; parameter mutation/escape
  effects propagate through function summaries, consume effects move caller
  bindings at call sites, return-parameter alias identity and visible
  parameter-object field writes are materialized at call sites, `del` tracks
  definite deleted ref slots, and heap-origin ownership
  facts expose unique/shared/escaped ownership from current object-id aliases;
  raw `alloc` refs carry object-id region aliases, `dealloc` marks every alias
  to the freed region deleted, and visible summary wrappers preserve that region
  deletion effect;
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
  module runtime metadata such as `__name__` is available as initialized string
  state for report-mode and top-level entry analysis;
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
  including a comparison-only local-module type view that strips the current
  module prefix from TypeFlow and current HIR return types while preserving
  imported module identities, module-level and imported-module function selection,
  parameter-initialized function-body analysis, batch reports with category
  counts, category filtering, strict failure behavior by default, optional
  continue-on-error failure collection for broader report-mode suites, and an
  independent annotation-suggestion bridge that can preview TypeFlow
  `resolved_type` write-back candidates and apply only TypeFlow-more-precise
  suggestions when an embedding compiler supplies a type factory. The
  `tools/typeflow_report_semantic_hir.py` audit entry point loads `.cy` files
  through semantic HIR, compares selected or all source functions in text or
  JSON form, expands directories, reads newline-delimited path lists through
  `--paths-from`, supports `--limit` for controlled batches, records file-level
  load failures without aborting by default, and can run each file in an
  isolated worker with `--per-file-timeout` so slow semantic-HIR loads become
  structured timeout failures instead of blocking the whole report; timeout
  cleanup terminates the worker and escalates to `kill()` if it remains alive.
  The CLI can
  now whitelist known semantic-loader rejected files with `--allow-load-failure`
  while still failing on TypeFlow function-level report failures, so
  `--fail-on-bug --fail-on-failure` is usable as an executable migration gate
  over broad source batches. `--offset` and `--limit` slice expanded path
  lists after Python corpus materialization, so large integration directories
  can be scanned as stable chunks. `--summary-only` supports large-batch gates by
  emitting aggregate counts plus non-same entries and failures; with `--json`
  it emits one aggregate object instead of full per-file reports. The
  `--suggest-annotations` option exposes the annotation-suggestion bridge in
  ordinary JSON output and carries non-unchanged suggestions into summary
  output with action counts and a `--fail-on-annotation-suggestion` gate,
  without mutating HIR. This gives selected enforcement-mode migration a
  reviewable write-back candidate list and an executable "no pending
  write-back suggestions" check. `--validate-annotation-apply` applies pending
  TypeFlow-more-precise return annotations to the in-memory semantic HIR and
  re-runs report/enforcement, iterating to a fixed point, to prove the proposed
  writes converge before any compiler path performs real mutation;
  `--fail-on-annotation-apply-validation`
  turns failed convergence into a gate failure. Diagnostics and lowering-readiness issues can
  also be emitted in report/summary JSON through `--include-typeflow-diagnostics`
  and `--include-lowering-issues`, with executable gates
  `--fail-on-typeflow-diagnostic` and `--fail-on-lowering-issue`. The
  independent selected enforcement bridge exposes `SemanticHIREnforcementPlan`
  and CLI `--enforce-annotations`, which turns return `resolved_type`
  comparisons into accepted/pending-write/manual-review/blocked decisions and
  fails the audit without mutating HIR when TypeFlow-authoritative selected
  nodes are not already accepted. The apply helper is covered directly and
  mutates only `pending_write` decisions, leaving accepted, current-more-precise,
  manual-review, and blocked decisions untouched. It can also
  extract positive embedded Cy snippets from Python integration tests through
  `--python-test-corpus`, skipping
  snippets inside `unittest` `assertRaises` / `assertRaisesRegex` blocks. It
  accepts individual files, multiple paths after one flag, repeated flags, and
  directories that are walked recursively in stable order. It
  also recognizes tempfile/path-load positive tests where sources are written
  with `open(path).write(...)` and then a root path is passed to `compile_file`
  or `load_semantic_hir`; companion files written in the same temporary
  directory are materialized alongside the root, including dotted submodule
  paths and package `__init__.cy` files discovered from directory path vars.
  Non-`.cy` tempfile writes such as helper C++ runners are ignored so
  they cannot be misclassified as Cy roots. This means existing integration tests can become report-mode corpus
  without hand-copying `.cy` files. It can
  include imported semantic HIR modules while filtering entry-declaration
  aliases by default. The Cy HIR adapter skips `_imported_dependency` synthetic
  functions in entry modules and resolves calls to their `origin_module.source_name`,
  so report-mode and incremental sessions consume the imported module summary
  instead of a stale entry alias. The compiler-entry return gate attaches the same semantic
  HIR report module set, so ordinary imported modules are audited/applied with
  the entry module; a focused bridge test verifies imported pending-write
  returns fail in `enforce` and pass in `apply`. The CLI injects the Cy runtime `_print(str) -> NoneType`
  and `_time() -> float64` intrinsic summaries for report-mode execution. A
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
  The full `examples/` report batch now passes as a strict gate with 46 files,
  82 reports, zero failures, and 82 same-result entries. Newly passing real
  examples include class-field constructor writes, `hasattr` over inferred
  fields, class operator overloads, inherited overload methods keyed by source
  names, RAII field reads, placement `new`, `ref[array]`
  initialization/deref, ref parameter write-back, temporary-object `vref`
  construction, concrete semantic-HIR import-cycle report context,
  from-import overload aliases, local function calls, closure captures,
  `nonlocal` write-back, and scope-sensitive overload shadowing through
  `class.cy`, `hasattr2.cy`, `opover.cy`, `raii.cy`, `placement_new.cy`,
  `ref.cy`, `ref_model.cy`, `capture.cy`, `closure.cy`, `nonlocal.cy`,
  `overload_model/import_overload_alias.cy`,
  `overload_model/scope_sensitive.cy`,
  `overload_model/inherited_method_latest.cy`,
  `overload_model/import_cycle_a.cy`, and
  `overload_model/import_cycle_b.cy`, in addition to the earlier
  arithmetic/import/function samples. The earlier semantic-HIR load-time
  varargs deepcopy hot path in `examples/arith.cy` is covered by the real
  arithmetic CLI regression. The remaining real-source globs exercised by the
  exception ABI audit are also green in report mode: `examples/overload_model/`
  contributes 16 files and 41 same-result reports, while repository-root
  `*.cy` contributes 2 files and 5 same-result reports. The embedded positive
  corpus from
  `tests/integration/test_scope_overloader_integration.py` now contributes a
  tempfile/path-load strict report gate with 64 extracted roots, 112 reports,
  zero failures, and 112 same-result entries. That corpus covers print varargs,
  `time.time()` runtime intrinsic summaries, decorated import alias overloads,
  package/dotted-submodule imports, imported module globals, inherited overload
  fallback from child to base method candidates, `__name__` module metadata
  reads, dotted submodule sidecar call lookup, and annotated module-global
  zero-initialization facts. The embedded positive corpus from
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
  positions. Broader focused report-mode execution over the major checked-in
  Cy integration files is now pinned by the `integration-corpus` preset;
  Cy-side production enforcement/write-back migration remains pending.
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
  function by-value captures are allowed, while captured values that themselves
  carry local-ref targets still participate in lowering lifetime diagnostics;
  full closure lifetime/region safety is still not modeled.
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
  dict key and set element hashability checks for runtime callable rejection
  and class `__hash__`/`__eq__` contracts across definition-level
  function/module/class/interface annotations, declared storage/check-mode,
  literal, constructor, subscript read/write/ref, membership / `contains`, and
  built-in method paths,
  precise constant tuple indexing, mixed static/dynamic tuple slot facts for
  indexing, membership, and `index`/`count`,
  mixed static/dynamic list/set/array/iterator and dict-view membership facts,
  duplicate known constants in set literals and `set(...)` constructors are
  normalized for static cardinality and membership facts, duplicate static dict
  keys are normalized to live key/value entries with the last written value,
  static equality/inequality bool folding for list/tuple/set/dict,
  `dict.keys()`, and `dict.items()` entries while dynamic entries stay unknown,
  alias-aware static list position facts for constant index assignment and
  static slice assignment plus list append/insert/remove/pop/reverse/sort/clear,
  including field-held list/dict/set fact write-back for index and mutating
  method updates across direct execution and function summary boundaries,
  including conservative position/length preservation for dynamic-index
  `list.pop`, prefix-position preservation for dynamic `list.extend`, fully
  static missing-target `list.remove` fact preservation, static `list.index`
  and fixed `tuple.index` constant-result facts with optional start/end bounds,
  and static `list.count` / fixed `tuple.count` constant-result facts, with
  dynamic list pop/search/remove paths using declared storage when static facts
  are not decisive;
  `sorted(...)` and
  `reversed(...)` return fresh list values with static iterable position facts
  where inputs are known; `map(...)` preserves shortest static lengths and
  folds static lambda/callable item results, while `filter(...)` keeps filtered
  static entries when predicate results are known; `all(...)` / `any(...)` consume bool-like iterables
  and produce static bool facts for known entries; `sum(...)` consumes numeric
  iterables and folds known entries with existing numeric promotion rules;
  `min(...)` / `max(...)` consume ordered primitive candidates and select
  known static extrema; static set membership and length
  facts across add/update/remove/discard/clear plus static `remove`/`discard`
  bool-result facts, static set union/intersection/
  difference/symmetric_difference result facts over static iterable arguments,
  set update and in-place intersection/difference/symmetric-difference
  precision for static iterable arguments, conservative static `set.pop` length/fact updates, and
  issubset/issuperset/isdisjoint bool facts over static iterable arguments;
  static primitive-key dict lookup /
  `dict.get` / membership precision across index assignment and dict
  update/remove/pop/popitem/setdefault/clear, including storage-aware
  `dict.setdefault(key)` default-`None` validation, storage-aware dynamic
  `dict.popitem`, `dict.remove`, and dict value/item views, static `dict.update`
  facts from dict and key/value pair iterable arguments, `dict.fromkeys(...)`
  facts from static key iterables, static `dict.remove`
  bool-result facts, and static `dict.popitem` tuple/result-removal facts; explicit empty list/set/dict literals can
  be checked against declared container annotations; list/dict/set `copy()`,
  list/set/dict constructors, and list/ilist slice results preserve declared storage
  and static facts while allocating a fresh abstract container identity,
  and `ilist.copy()` returns a fresh mutable `list[T]` with static facts,
  while dynamic `**kwargs` expansion supports both statically known string-key
  dict shapes and unknown-shape `dict[str, T]` values in conservative
  target-aware calls; dynamic list/dict index reads use declared storage when
  no static key/index fact is decisive; common mutation/access methods plus
  indexed assignment checks are implemented; list/string/tuple direct slice
  access, saved slice values and `slice(...)` calls used as indexes, and list
  slice assignment are implemented, with static list/tuple slice access and list
  slice assignment preserving element facts, tuple runtime constants, and
  zero-step application diagnostics while clearing facts for runtime extended-slice
  length checks for downstream inference/lifetime validation; precise
  static container mutations recompute element lifetime facts so removed
  entries do not leave stale escape diagnostics, while dynamic/unknown
  mutations conservatively retain possible element lifetime risks, including
  dynamic index reads, dynamic dict `get` / `pop` / `popitem` / `setdefault` reads, and
  value-carrying `for` iteration after such writes, including tuple-target
  distribution for `dict.items()` / `enumerate(...)`; string startswith/endswith,
  find/rfind/index/rindex/count with optional start/end bounds, replace with
  optional count, lower/upper/casefold/capitalize/title/swapcase,
  center/ljust/rjust with static fill-character diagnostics, zfill,
  strip/lstrip/rstrip, removeprefix/removesuffix,
  split/rsplit with optional maxsplit and static empty-separator diagnostics,
  splitlines with optional keepends, partition/rpartition with static empty-separator diagnostics, string predicates
  (`isascii`, `isalnum`, `isalpha`, `isdecimal`, `isdigit`, `isnumeric`,
  `isspace`, `islower`, `isupper`), join, byte_at, byte_slice, codepoint_at,
  codepoint_len, and grapheme_len have type/arity checks plus
  static constant/list facts where inputs are known; `len(str)` folds to UTF-8
  byte length rather than Unicode scalar count. Grapheme constant folding is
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
- Complete effect system beyond the current `alloc`/`dealloc` region identity:
  richer region/lifetime checking beyond direct returned/escaped local
  refs/closures and definite/maybe freed-region facts, plus precise effect
  ordering for any future expression forms not yet represented in the
  independent model.
- Full generic constraint solving across higher-rank constraints beyond
  callable-local generic storage signatures.
- Complete built-in method/operator surface for Cy beyond the covered core set.
- Cy-side selected enforcement-mode migration after report-mode and independent
  `--enforce-annotations` gates cover the intended compiler entry points
  without default HIR mutation.
