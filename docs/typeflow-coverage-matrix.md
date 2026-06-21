# TypeFlow Coverage Matrix

This document tracks the independent `typeflow/` implementation against
`docs/typeflow-complete-implementation-plan.md`.

## Verification

```text
python -m unittest tests.unit.test_typeflow tests.unit.test_typeflow_fixtures tests.unit.test_typeflow_cy_hir_adapter tests.unit.test_typeflow_cy_bridge tests.unit.test_typeflow_gate
python tools/typeflow_gate.py hir-coverage
python tools/typeflow_gate.py --list
python tools/typeflow_gate.py --list-presets
python tools/typeflow_gate.py --preset smoke --dry-run
python tools/typeflow_gate.py --preset ci --dry-run --json
python tools/typeflow_gate.py --preset integration-corpus
python tools/typeflow_gate.py --preset integration-enforce
python tools/typeflow_gate.py unit-core integration-chunk-600 --dry-run
python tools/typeflow_gate.py integration-chunk-600 --dry-run --json
```

Current focused coverage: 2369 TypeFlow unit/golden/gate tests, plus
`tools/typeflow_gate.py` as the pinned pre-integration gate runner for the
documented source and `tests/integration` stable chunk gates. The runner also
supports named gate presets (`smoke`, `smoke-plus`, `source`, `integration`,
`integration-corpus`, `integration-enforce`, `integration-apply`, `ci`) and
structured `--json` output for CI/archive consumers. The lightweight
`hir-coverage` gate checks Cy HIR adapter node-surface classification and is
included in `smoke` / `smoke-plus`, so default CI catches new unclassified HIR
nodes before broader semantic corpus gates run. Strict Python integration
corpus gates use `--skip-unsafe-python-tests` so tests explicitly named
`unsafe` remain available for full corpus enumeration but are not counted as
lowering-ready positive samples. Module-level incremental
coverage now includes `TypeFlowIncrementalSession`, which tracks import reverse
dependencies, module revisions, dirty modules, and summary cache reuse;
module initialization, visibility checks, module summaries, and the reverse
dependency graph are derived from the full `ModuleDef` import metadata,
including `imports`, `import_symbols`, `import_aliases`, and `import_wildcards`,
so from-import, namespace alias, and wildcard import contracts participate in
ordinary analysis and incremental invalidation even when the caller does not
duplicate those edges into `imports`; dotted `import_symbols` targets resolve
their dependency by the longest known module prefix in the active module graph,
so `lib.nested.symbol` can depend on `lib` when `nested.symbol` is an exported
path rather than a separate module; JSON fixtures cover the same from-import
metadata contract without duplicate `imports`; incremental sessions record
prefix candidates for unresolved dotted `import_symbols` dependencies so adding
`lib` later wakes importers that referenced `lib.nested.symbol`; namespace alias
and wildcard imports also wake existing importers when the referenced module is
added after the importer;
`TypeFlowEngine.seed_module_summary(...)` seeds clean solved summaries into fresh
engines, and semantic-HIR report batches reuse a session per report-module set.
Non-module inputs can be replaced through `TypeFlowIncrementalSession.update_definitions(...)`;
no-op definition updates preserve the clean cache, while changed top-level
function/class/interface/type-alias inputs increment a definitions revision and
dirty all current modules before analysis.
Policy and summary-iteration inputs can be replaced through
`TypeFlowIncrementalSession.update_options(...)`; no-op option updates preserve
the clean cache, while changed options increment an options revision and dirty
all current modules before analysis. Omitting `policy` while updating another
option preserves the existing policy; passing `policy=None` explicitly resets to
the default engine policy.
Unchanged `ModuleDef` updates short-circuit without incrementing revision
numbers or marking import dependents dirty, so clean cached summaries remain
reusable when the scheduler observes a no-op edit.
Focused tests verify imported-module edits recompute direct and transitive
dependent importers while unrelated dirty modules remain pending, newly added
previously-missing imported modules wake existing importers through the reverse
import graph, removed
modules invalidate old importers without leaving dirty tombstones after the
importer no longer imports them, public `module_revisions` omits removed modules
while re-added module names keep monotonically increasing revisions, direct
`module_summary(...)` requests refresh reachable dirty dependency summaries in
the session cache, dependency modules whose source revision changes but whose
exported `ModuleSummary` signature remains stable do not force importer
recomputation, cross-module recursive import-cycle SCCs stop at the importer
boundary when their exported summary remains stable and continue recomputing
the importer when the SCC summary changes, static-argument-specialized summaries
can be replayed from scalar, static tuple/`*args`, static `**kwargs`, and generic
actual-side variant branch key signatures so stable rewrites reuse the importer
while changed specialized returns recompute it, top-level function/class/interface/type-alias definition
updates recompute affected modules, policy / max-summary-iterations updates
recompute affected modules, dependency signatures cover the current
`ModuleSummary`, `FunctionSummary`, `AbstractValue`, `BindingFact`, and `TypeEnv` dataclass
semantic state fields including status/iteration metadata, lazy iterator
effects, binding versions, declaration sets, and allocation generation metadata
while ignoring diagnostic-only origins, mixed static/dynamic marker keys in
summary/env/value signatures sort stably without comparing raw key objects, and
semantic-HIR imported entry-declaration aliases
do not hide an updated imported module summary.
External sidecar summary metadata changes also recompute importers while
unrelated dirty modules remain pending. The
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
historical selected last return. Incremental module summary reuse is guarded
by the module's own revision and reachable dependency summary signatures. A
cached importer is rejected when dependency signatures change even if the dirty
set was not populated; no-op module updates keep revision vectors stable and
reuse the existing clean cache.
Returned summary heap-field graphs also include object roots reachable through
static child values, so a function returning a static container of objects
preserves those child objects' field lifetime/region facts at call sites.
Lowering validation also checks local-ref and deallocated-region field facts on
dynamic containers' contained object roots with `[*]` paths when no static child
layout is available. Field writes now have a separate maybe-fact channel across
branch/loop joins and function summaries, so lowering validation can see
possible contained-object field writes from loop bodies without treating them as
definite field reads; explicit `Escape` and effect-escape boundaries use the
same dynamic-contained field-root rule when preserving escaped local-ref risks,
and escaped object field facts are downgraded into maybe facts so freed-region
risks remain visible without making later field reads definite. Unknown
declared function/method and callable mutation effects also downgrade prior
object-field facts into maybe facts, preserving local-ref and freed-region risks
while ordinary field reads fall back to declared storage; effect-driven ref
parameter mutation of field/index lvalues preserves the overwritten location's
previous risk as maybe, while direct ref assignment remains a definite
overwrite. Top/unknown receiver method-call and protocol effects, including
`len`, `getitem`, `setitem`, and `next`, also preserve prior field risks as
maybe when invalidating receiver field facts.
Dynamic container append/index-assignment paths preserve contained-object field
risks through `contained_object_ids`, so later escapes or returns still report
`[*].field` lifetime/region issues.
Explicit, callable-effect, declared-effect, and policy-controlled unknown
external escape of a dynamic container also mark contained object bindings
escaped and invalidate their definite field facts, matching static aggregate
escape semantics.
`.github/workflows/typeflow.yml`
runs the `smoke-plus` preset for push/pull-request checks and allows manual
`workflow_dispatch` runs of `smoke`, `source`, `integration`,
`integration-corpus`, `integration-enforce`, `integration-apply`, or the full `ci` preset. The current `unit-core` gate
passes with `2369 tests OK`; the current `hir-coverage` gate passes as a
single-test adapter surface audit; the current `smoke` preset passes with
`hir-coverage`, `unit-core`, `report-builtins`, and `report-root-cy` all green;
`builtins/` is at `3 files / 1 report / 0 failures /
1 same`, and repository-root `.cy` at `2 files / 5 reports / 0 failures / 5 same`.
The current `tests/unit` Python embedded Cy corpus passes report mode with
`755 files / 2012 reports / 0 failures / 2006 same / 6 typeflow_more_precise`;
the `tests/unit/test_codegen_eh.py` subset passes with `744 files / 1998
reports / 0 failures / 1994 same / 4 typeflow_more_precise`. This coverage
includes module-initializer same-module function calls, empty-dict contextual
typing, module namespace function values that invoke underlying summaries/effects,
bare function-name values with generic callable storage pinning,
higher-rank-style callable storage and generic function values that instantiate
after outer generic parameters are bound by ordinary arguments, plus callable-local
return generics that instantiate from expected return signatures, function
return annotations, nested conditional/tuple/list/set/dict/array return contexts,
static tuple/list/dict index-access return contexts, static tuple/list
slice-access return contexts,
generic constructor field/method-access return contexts, first-class
type-object constructor `Call` / `Invoke` member-access return contexts,
literal/tuple/class pattern-match subjects, dedicated `IsInstance` / `TypeIs`,
builtin `isinstance(...)` value predicate subjects, and builtin `issubclass(...)`
type-object predicate subjects, type-of / `type(...)`
comparison subjects, variant constructors, unsafe-cast wrappers, deref wrappers, rvalue-ref
wrappers, type-of / `type(...)` wrappers, primitive unary wrappers,
primitive binary wrappers, plain generic function calls, single-dispatch
generic instance method calls, and expected-concrete-class generic constructor
calls through `NewObject`, first-class type-object `Call`, and type-object
`Invoke`,
where rvalue-ref wrapper propagation filters ref-like variant expected members
by the actual wrapper kind before falling back to single `ref`-to-`cref`
readonly compatibility,
ordinary function/method/constructor positional, explicit keyword, and static
`*args` / `**kwargs` unpacked parameter annotations,
single-signature callable-invoke and unique lambda/local-function callable-invoke
parameter signatures including static `*args` unpacked parameters specialized
from expected-return-bound
callable-local generics, or declared initializer/assignment/destructuring receiving types,
and expected callable storage fills missing lambda/local-function parameter and
return annotations before body summary solving,
and side-effect-free function/method/constructor call arguments, including static index/field reads, type literals, type-of expressions, bool literals, overload-free static unary/binary operators, branch-sensitive conditional expressions with condition narrowing, short-circuit bool operators, variant/unsafe-cast wrappers, isinstance/type-is/hasattr predicates, static array literals, and slice expressions, can pre-bind
outer generic parameters before expected callable storage is propagated into
lambda/local-function bodies,
fixed-size array `index(...)` / `count(...)` method surfaces over static facts
and declared dynamic storage,
function generic default type-parameter specialization and class generic default
completion with closed value/type-object/storage annotation surfaces, including
imported generic class module-qualified surfaces and partial semantic-HIR
mangled names, and class defaults inside function/method-receiver generic
specialization, generic base substitution with default completion for
assignability and `issubclass`, generic class `implements(...)` associated-type
bindings closed through instance type arguments and default type parameters for
assignability and `issubclass`, including module-qualified imported implementor
and interface constraint surfaces, plus
constructor/type-object/storage annotation bounds validation,
resolved bare imported-call recovery,
storage-variant assignment and parameter matching, variant receiver method
dispatch including mixed built-in/class receiver members and mutating built-in
effect invalidation, plus keyword-call diagnostics when any possible receiver
member cannot dispatch, variant type-object constructor dispatch with branch-joined
constructor effects, overloaded constructor
candidate selection, ordinary function/method/type-object static method overload effect branch joining,
type-object interface static witness effect branch joining,
callable invoke diagnostics for non-callable variant members,
lambda/type-object invoke result and constructor-effect joining, and overload-applicability pruning for function/method/
callable-invoke/constructor StopIteration split checks, including type-object
static methods and type-object invoke constructors. Type-object callable invoke
constructors and name-bound type-object call constructors also materialize
constructor effects on normal and StopIteration split-prefix paths while
reusing constructor overload applicability pruning. Statement-context
expression inference now stops immediately on unreachable environments, so
conditional-expression branches that are statically unreachable do not evaluate
or retain name-bound type-object constructor StopIteration edges, while
reachable constructor branches still route to handlers/break edges. Iterator
protocol `next(obj)` now reuses the selected `__next__` summary for
StopIteration split pruning and materializes `__next__` receiver effects on
normal and split-prefix paths, with split-prefix environments filtering out
applicable `__next__` candidates that cannot raise `StopIteration`;
`next(obj, default)` keeps those effects while pruning outer StopIteration
handler edges. For-loop iterator protocol body edges and possible
StopIteration exit edges also carry selected `__next__` receiver effects, with
StopIteration exit edges using the same raising-candidate-only materialization.
Field, index, and ref assignment split carriers preserve the
same statement-context left-to-right prefix order used by normal execution, so
receiver/ref/index expression effects can affect RHS value applicability before
handler routing is pruned. Tuple/list destructuring and for-loop field/index/ref
targets use the same target-evaluation path, so target receiver/index effects
are applied before the target write and before later targets are processed.
The current `smoke-plus` preset also passes, adding the optimization CLI embedded
corpus at `56 files / 188 reports / 0 failures / 187 same / 1 typeflow_more_precise`
plus `integration-chunk-0` at `100 files / 116 reports / 0 failures / 116 same`,
`integration-chunk-100` at `100 files / 115 reports / 0 failures / 115 same`,
and `integration-chunk-200` at
`100 files / 112 reports / 0 failures / 111 same / 1 typeflow_more_precise`,
plus `integration-chunk-300` at `100 files / 159 reports / 0 failures / 159 same`
and `integration-chunk-400` at `100 files / 219 reports / 0 failures /
214 same / 5 typeflow_more_precise`, plus `integration-chunk-500` at
`100 files / 153 reports / 0 failures / 153 same`, plus `integration-chunk-600`
at `100 files / 159 reports / 0 failures / 158 same / 1 typeflow_more_precise`,
plus `integration-chunk-700` at `100 files / 158 reports / 0 failures / 158 same`,
plus `integration-chunk-800` at `100 files / 162 reports / 0 failures / 162 same`,
plus `integration-chunk-900` at `100 files / 112 reports / 0 failures /
108 same / 4 typeflow_more_precise`, plus `integration-chunk-1000` at
`100 files / 117 reports / 0 failures / 116 same / 1 typeflow_more_precise`,
plus `integration-chunk-1100` at
`100 files / 169 reports / 0 failures / 168 same / 1 typeflow_more_precise`,
plus `integration-chunk-1200` at `79 files / 151 reports / 0 failures / 151 same`.
The current `integration-enforce` preset also passes as the first selected
TypeFlow-authoritative integration migration gate under all-return-site
coverage. These selected Python embedded chunks count successfully loaded
report entries for enforcement; historical unloadable embedded snippets remain
outside TypeFlow accepted/violation decisions. Offset `0` accepts 96 entries,
`100` accepts 103, `200` accepts 97, `300` accepts 150, `500` accepts 164,
`700` accepts 101, `800` accepts 173, and `1200` accepts 143, all with 0
violations, 0 pending writes, 0 manual reviews, and 0 blocked decisions.
Offsets `400`, `600`, `900`, `1000`, and `1100` are intentionally outside that
stable preset for now: all-return-site enforcement exposes 6, 1, 4, 2, and 1
pending TypeFlow-more-precise return writes respectively, making them
apply/annotation candidates rather than green authoritative gates.
The current `integration-apply` preset validates those candidates with
in-memory annotation application: offset `400` applies 6 pending writes and
rechecks 259 accepted entries with 0 after-violations; offset `600` applies 1
pending write and rechecks 168 accepted entries with 0 after-violations; offset
`900` applies 4 pending writes and rechecks 179 accepted entries with 0
after-violations; offset `1000` applies 2 pending writes and rechecks 151
accepted entries with 0 after-violations; offset `1100` applies 1 pending write
and rechecks 178 accepted entries with 0 after-violations. All five apply
validation chunks now run with the same skip-unsafe Python corpus boundary as
strict report/enforcement gates and report 0 diagnostics / 0 lowering issues.
The current `integration-corpus` preset also passes with per-file timeout,
diagnostic, and lowering-readiness failure gates enabled across 12 focused
integration test files: 879 embedded Cy files, 1193 reports, 0 failures, 0
diagnostics, 0 lowering issues, 1187 `same`, and 6 `typeflow_more_precise`.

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
  captured bindings, are visible to caller-side return/escape validation. Escape
  propagation now walks static child values too, so object identities contained in
  tuple/list/dict-style static facts lose stale field precision when the aggregate escapes. Static
  list/set/tuple/
  array/dict construction, saved built-in iterator/enumerate/zip/map/filter static entries,
  static set binary result entries, dynamic set binary results, static list/set
  pop result values, and dynamic-key dict get/pop/setdefault result values over
  static dict entries and dynamic dict receiver lifetime risks
  now record recursive element lifetime summaries. Dynamic/unknown list/set
  mutations such as `list.extend`, `list.insert`, list slice assignment,
  dynamic-key dict assignment, `dict.update`, `dict.setdefault`, `set.add`, and
  `set.update` also retain possible element local-ref risks when precise
  element facts are no longer available; dynamic `set.add` / `set.update`
  over static sets additionally preserve known-present membership facts and
  only mark the dynamic addition as maybe-present, so known prior members can
  still prune branches while length and absent-member membership stay
  conservative; dynamic `set.remove` / `set.discard` over static sets preserve
  disjoint no-op facts and mark possible matches as maybe-present instead of
  clearing unrelated members, including through function summary
  field-held list/dict/set mutations, so containers, iterator values, and
  dynamic index reads, tuple destructuring assignment, tuple/rest pattern
  binding, class-pattern field matching/binding through object-valued subjects,
  value-carrying iteration including tuple-target value slots, and extracted
  element values still carry local-ref risks even if later escape effects clear
  the underlying object field facts. Dynamic `list.clear`, `dict.clear`, and
  `set.clear` are treated as deterministic empty-container rewrites, so stale
  element local-ref and allocation-region risks are dropped after the clear.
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
- Branch join, constant branch pruning, bool subject and `bool(subject)` true/false constant fact write-back
  plus bool literal equality/inequality constant fact write-back for variables,
  static index slots, and field facts, `isinstance` narrowing, and nested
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
  `__pow__`, `__rpow__`, `__lt__`, `__neg__`, `__invert__`, and `__abs__` reuse the
  same operator inference through both direct TypeFlow IR and Cy HIR adapter
  method-call adaptation; `hasattr` exposes the same primitive operator method
  surface while still rejecting Python-style division aliases such as
  `__truediv__` / `__floordiv__`.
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
- Equality/inequality and identity condition refinement for `None` comparisons, so
  `x == None` / `x != None` narrows optional/variant/ref-like nullable values
  without unsoundly subtracting non-singleton literal types; static
  `x[index] == None` / `x[index] != None` and `x[index] is None` / `is not None`
  write the refined optional member back to the addressed index slot, and
  `x.field == None` / `x.field != None` plus identity `None` checks write the
  refined optional member back to field facts.
- Equality/inequality condition refinement for bool literals writes true/false
  constants back to bool variables, static index slots, and field facts, so
  nested bool conditions can prune impossible branches without re-checking.
- Class value binary operator overload summary resolution for special method
  overload sets such as `__add__` and comparison methods, including variant
  argument splitting/joining, bool-return validation for comparison overloads,
  reflected arithmetic/bitwise methods such as `__radd__`, reflected
  comparison direction swaps such as `int64 < Point` resolving to
  `Point.__gt__(int64)`, normal-path summary effect materialization for
  unary/binary/reflected operator overloads, raising-candidate-only
  StopIteration prefix effects for operator handler/break environments, top
  binary operands treated as unknown external operator boundaries under the
  allow policy, and Cy HIR `HirBinOp` adapter coverage.
- Class value unary operator overload summary resolution for `__pos__`,
  `__neg__`, and `__invert__`, including variant operand splitting/joining and
  summary effect propagation.
- Class value truthiness protocol checks via `__bool__(self) -> bool` for
  conditions, short-circuit boolean operators, and unary `not`, with condition
  evaluation materializing `__bool__` summary effects before branch refinement,
  StopIteration split/prefix effects for raising `__bool__` candidates before
  true/false or short-circuit RHS routing, and static, lazy-iterator, or
  sequence/iterator-protocol `all(...)` / `any(...)` plus `filter(None, ...)` element truthiness consumption materializing
  the same class `__bool__` effects and StopIteration prefix paths,
  and non-bool
  protocol results rejected.
- Sequence protocol expression support for class `__len__(self) -> int64` via
  `len(obj)` and `__getitem__(self, index)` via `obj[index]`, including
  ref-like item read-through, `__getitem__` returning `ref[T]` as an
  addressable lvalue for `ref(obj[index])`, `__len__` receiver effects and
  StopIteration split pruning/prefix effects filtered to raising-capable
  candidates, `__getitem__` receiver effects and StopIteration split
  pruning/prefix effects filtered to raising-capable candidates with
  receiver/index statement-context ordering before overload applicability, slice-index
  protocol dispatch, and Cy HIR subscript adapter coverage.
- Sequence protocol iterable element inference for `for item in obj`,
  `enumerate(obj)`, `iter(obj)`, and `value in obj`, reusing the
  `__len__`/`__getitem__` item type; protocol membership also materializes
  normal-path `__len__`/`__getitem__` receiver effects and raising-candidate
  StopIteration prefix effects for handler/break environments, keeping a
  raising `__len__` edge separate from a normal-`__len__` then raising
  `__getitem__` edge.
- Sequence protocol indexed assignment checks through `__setitem__(self,
  index, value)`, including receiver/index/value statement-order evaluation,
  `__setitem__` summary effects on normal and StopIteration split-prefix
  paths filtered to raising-capable candidates, with fallback to writable
  ref-like `__getitem__` return types. The
  fallback now writes through the returned ref into the mapped caller lvalue,
  including parameter-body refs, fields, and nested index targets; dynamic index
  parameter refs are recovered to a precise caller slot when the statement-context
  index value is statically known, preserving written local-ref lifetime facts.
  If fallback `__getitem__` routes to a
  StopIteration edge before returning the ref, only `__getitem__` prefix
  effects are applied and the fallback assignment write-back is not applied.
  Ref/cref/vref/uref receivers dispatch through the referenced object surface
  before falling back to pointer-style indexing.
- Iterator protocol element inference for classes with `__iter__` /
  `__next__`, covering `for`, `enumerate`, explicit `iter(obj)` return typing,
  membership checks, ref/cref/vref iterator receivers, and annotated iterator
  methods whose body has only exception exits; explicit `next(obj)` also uses
  `__next__` summary effects and StopIteration pruning, and `for` loop body /
  stop edges materialize `__next__` receiver effects, with a focused regression
  covering non-raising receiver filtering on the StopIteration stop edge.
  Protocol membership materializes `__iter__` receiver effects and normal-path
  `__next__` receiver effects for the returned iterator, and StopIteration
  handler/break prefix paths now include the non-raising `__iter__` effects
  before applying raising-candidate-only `__next__` prefix effects.
- Unary operator surface for `not`, numeric `+`/`-`, and integer bitwise `~`,
  with Cy HIR `HirUnaryOp` adaptation coverage.
- Membership operators `in`/`not in` and container `.contains(...)` over core list/set/array/tuple/dict-key,
  range, and string containers, including static membership facts that can prune
  control-flow branches, item-side branch narrowing for variables, static index slots,
  field facts, and unique deref targets on the actual membership branch,
  dynamic item disjoint-false folding for ordinary static list/set/tuple/array
  facts while preserving type-object static-container narrowing, preserved-list-prefix
  membership / `.contains(...)` known-hit true folding without absent-value false folding,
  lazy `map(...)` / `filter(...)` iterator callback
  effects with static short-circuit prefixes and full-exhaustion effects for
  definite missing targets, top/unknown membership containers treated as
  unknown external boundaries under the allow policy, and Cy HIR `HirBinOp`
  adaptation.
- `range(...)` abstract iterable calls for `for` loop element binding, with
  arity/type checks, static zero-step rejection, static length/membership facts,
  and `range.index` / `range.count` result facts for constant positive and
  negative-step bounds, with definite diagnostics for missing static
  `range.index` targets and empty-range dynamic int targets, plus Cy HIR loop
  adaptation coverage.
- `iter(...)`, `enumerate(...)`, and `next(...)` abstract iterator calls using
  `iter[T]` / `iter[tuple[int64, T]]`, including optional `enumerate` start
  offsets, tuple-target loop binding, policy-bounded static length and
  membership facts for statically sized inputs, for-loop variable binding from static iterator entries where
  available, static empty-iterable body pruning, static non-empty iterable
  zero-iteration pruning, static `next(...)` first-item/default facts and
  fixed-length dynamic `iter_len` default pruning,
  StopIteration CFG split for one-argument `next(...)` with static-empty
  ordinary-path pruning and static-nonempty / nonzero-`iter_len` false-edge pruning, plus
  protocol-iterator `__next__` summary pruning/effects for explicit
  `next(obj)` calls and for-loop protocol body/stop edges, lazy
  `map(...)` / `filter(...)` callback effects for explicit `next(...)`
  advancement, consuming built-ins, and for-loop body/stop edges without
  applying callbacks on statically empty sources, `iter(...)` / `enumerate(...)` lazy provenance preservation,
  exact static `iter(...)` / `enumerate(...)` result child-fact computation from
  actual entries so static-empty sources prune unwritten local-ref/region risks,
  and fixed-length dynamic `enumerate(...)` entries preserving static index
  facts with unknown item constants,
  `zip(...)` bounded lazy provenance preservation with argument-order stop-attempt effects,
  fixed-length dynamic `zip(...)` entries preserving tuple shape with unknown
  element constants,
  saved static and fixed-length dynamic iterator cursor advancement for statement-context `next(it)`,
  saved prefix iterator cursor advancement for `iter(...)` / `enumerate(...)` / `zip(...)`
  over preserved dynamic list-prefix tails where known prefix items are returned
  before falling back to the unknown tail/default join, preserving unresolved tail
  child-fact metadata while pruning consumed-prefix item risks, plus `map(...)` /
  `filter(...)` / `zip(...)` prefix-wrapper tail metadata so consumed mapped,
  filtered, or zipped prefix entries do not keep polluting returned remaining
  iterator lifetime/region facts or fresh `list(...)` / `set(...)` containers
  copied from that remaining iterator, plus nested `enumerate(...)` / `iter(...)`
  wrappers over those prefix wrappers preserving object-field child facts after
  prefix consumption, branch joins where both sides advance the same saved prefix
  wrapper pruning consumed-prefix risks after the join, and saved prefix-lazy
  `filter(...)` normal `for` after-loop exhaustion dropping consumed-prefix risks,
  while mixed
  static-shortest `zip(...)` remains exactly exhausted when the complete shortest
  input is known,
  including saved `iter(...)` / `enumerate(...)` / `zip(...)` static cursor coverage,
  for-loop target binding advancing saved static/lazy iterator cursors and
  normal after-loop stop edges exhausting them, plus fixed-length dynamic
  `iter_len` after-first repeat-edge pruning for saved iterator lvalues,
  full-consuming built-ins/methods exhausting saved static iterator cursors,
  and `all(...)` / `any(...)` plus membership / `.contains(...)` preserving saved
  static/lazy iterator tails after short-circuit prefix consumption,
  and saved static `map(...)` / `filter(...)` callback argument groups that advance with the
  iterator cursor, including direct and saved lazy iterator `for` after-first repeat edges,
  static `filter(...)` rejected-prefix scan batches, trailing rejected predicate
  or `filter(None, ...)` item-truthiness effects on exhaustion, and static `map(...)` remaining callback batches before
  after-loop joins,
  `next(obj.field)`, `next(xs[index])`, `next(*ref_to_iter)`, and equivalent
  keyword/static `**kwargs` layouts,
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
  bool facts for branch pruning when the receiver and item are statically known,
  lazy receiver callback/predicate effects with the same short-circuit and
  StopIteration prefix behavior as `in` / `not in`, and item-side branch
  narrowing for variables, static index slots, field facts, and unique deref targets
  on the true branch; keyword method calls such as `.contains(value=...)` reuse
  the same folding and saved-iterator cursor effects.
- `array[T, N]` type identity, array constructors from explicit element lists
  and default initialization, including static zero-value element facts for
  primitive/`str`/`NoneType` default arrays, fixed-size assignability, static len/index/
  membership, `index(...)` / `count(...)`, iteration, JSON fixtures, and Cy HIR `HirArrayType` /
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
- `type(expr)` type-object facts, storage variant member expansion,
  type-identity constant witnesses, `type(name) == T` / `type(name) != T`
  plus `type(name) is T` / `is not T` exact branch narrowing, static
  `type(name[index]) == T` / `!= T` / `is T` / `is not T` slot narrowing,
  including nested static index receivers such as `type(matrix[0][1]) == T`,
  `type(name.field) == T` / `!= T` / `is T` / `is not T` field-fact narrowing, exact `TypeIs`
  branch narrowing over variables, static index slots, and field facts while preserving ref-like storage members,
  `type(subject) in (A, B, ...)` / `not in` and `.contains(type(subject))`
  multi-target type-object branch narrowing for variables, static index slots,
  field facts, and unique deref targets,
  ordinary `type(...)` call forms sharing the same equality/identity branch narrowing,
  exact type-object value identity checks such as `ctor is T` / `ctor is not T`
  narrowing variables, static index slots, and field facts before constructor invoke dispatch,
  unique static `*ref`/`*cref` deref subjects feeding those same branch facts back
  to the referenced target while multi-target references stay conservative,
  `isinstance(expr, T)` and `isinstance(expr, (A, B, ...))` static-entry type-object
  target refinement/static bool folding plus variable/static-index/field-fact branch narrowing,
  including nested static index slots,
  `callable(expr)` static reflection plus variable/static-index/field-fact branch narrowing,
  `hasattr(expr, name)` variable/static-index/field-fact/deref-target branch narrowing, and
  `issubclass(type[A], type[B])` and `issubclass(type[A], (type[B], type[C], ...))`
  static bool facts and type-object variable/static-index/field-fact branch narrowing,
  including expected-container branch narrowing while dynamic classinfo containers
  and static iterator/dict-view containers are rejected instead of narrowed from
  declared item bounds or generic iterable facts,
  including ordinary call forms `type(x)`, `isinstance(x, TypeLiteral(...))`,
  `issubclass(TypeA, TypeB)`, `callable(x)`, and `hasattr(x, "name")`; ref/cref annotation-surface reflection and
  known-target vref runtime-target reflection; soft interface class and hard
  Protocol targets; constrained associated-type filtering; ref
  member-annotation reflection; exact `type is` narrowing and static bool
  folding over ordinary, ref/cref annotation-surface, and known-vref
  runtime-target subjects; and `hasattr`
  class/interface, type-object builtin/static method, primitive `__str__`, container/string built-in method, plus
  storage variant member expansion, variable/static-index/field-fact branch narrowing, and
  ref/cref/vref annotation/expression-surface narrowing, preserving unknown
  results for mixed variant surfaces.
- `type[T]` constructor witness calls for statically known class actuals,
  soft interface and hard Protocol bounded type-object storage, imported module
  actual classes, imported interface-target direct construction and static
  dispatch with module-qualified actual result identity, generic class instances, dynamic type-object variables,
  variant type-object storage, `type[A | B]` union-target storage with concrete
  constructor witness preservation, static method dispatch through type-object
  witnesses with interface static witness effects joined across possible
  actual classes, finite joined actual sets, and primitive/`str`/`NoneType`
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
  that effect inside `for` bodies add a break edge only for applicable
  overload/signature candidates while preserving normal fallthrough for
  may-effect modeling.
- StopIteration split edges are checked again against the current `TypeEnv`
  during CFG propagation, so environment-bound method receivers and callable
  values can add the needed loop-break edge while non-effectful bindings prune
  the speculative edge.
- Function, method, type-object static method, callable invoke, and constructor
  split checks use the same overload/signature argument completion and
  annotation-narrowing applicability filter as normal calls, with positional,
  keyword, and unpacked arguments evaluated left-to-right in statement context
  before candidate filtering. Statically inapplicable raising overloads do not
  add false exception-handler or loop-break edges, while prior argument summary
  effects can affect later argument types and make the correct raising
  candidate applicable. Function, method, callable invoke, constructor, and
  type-object static method prefix-effect materialization filters out
  applicable candidates that cannot raise `StopIteration`, so handler/break
  environments do not inherit impossible non-raising writes. Built-in protocol
  prefix paths for `len(obj)`, `next(obj)`, `obj[index]`, and
  `obj[index] = value` apply the same filter to selected `__len__`,
  `__next__`, `__getitem__`, `__setitem__`, and assignment-fallback
  `__getitem__` summaries. Type-object callable invokes also route constructor
  StopIteration effects through the same split checks and materialize
  constructor summaries/effects before handler/break routing; name-bound
  type-object constructor calls use a speculative build-time edge that is
  pruned against the current `TypeEnv` during propagation and then filtered
  through constructor overload applicability.
- Conditional and boolean short-circuit expression StopIteration checks use
  statement-context reachability, so statically skipped branches do not add
  false loop-break or exception edges, including name-bound type-object
  constructor calls that were conservatively given speculative build-time
  edges.
- StopIteration split edges now apply left-to-right prefix effects before the
  first possible raising subexpression, including call argument effects and
  compound literal element effects, variant/unsafe-cast payloads, constructor
  summaries/effects, type-object callable invoke/name-bound call constructor
  effects, and placement new/array initializer effects, so
  break/handler environments retain mutations that happened before the abstract
  raise. Class construction and placement-new initializer construction select
  all applicable overloaded `__init__` candidates for prefix-effect materialization;
  placement target writes remain normal-completion behavior and are not applied
  on constructor exception edges.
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
  route to enclosing `for` break or exception handlers; class `__bool__`
  truthiness StopIteration uses a condition-specific split so normal value reads
  are not treated as raising outside condition contexts. The public
  `analyze(...)` entry point now reuses the same CFG worklist path as
  `analyze_cfg(...)`, so condition, loop, match, try/except, and abrupt-edge
  effects are checked through one control-flow implementation.
- `match` pattern-test and guard condition expressions participate in the same
  StopIteration split before matched/unmatched edges, preserving effect-aware
  routing for guarded pattern control flow; nested tuple/class pattern literal
  expressions are evaluated in statement context on normal pattern-test paths
  and recursively included in the StopIteration scan.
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
  dereference, ref-like rvalue and indexed reference targets,
  type/hasattr/isinstance tests, and tuple/class pattern-test expressions,
  ternary conditions, short-circuit bool operands, and ordinary
  call/method/constructor/callable-invoke argument lists. This makes mutation,
  escape, StopIteration, ownership consume, and raw allocation delete effects
  visible to later subexpressions in the same expression while preserving
  skipped-effect paths.
- Tuple-target `for` binding for iterable tuple elements.
- `try/except`, normal `finally`, typed `except ... as name` payload binding,
  and statically known exception handler routing, including subclass payloads
  caught by base-class handlers, class constructor call payloads with
  arguments, module import-alias constructor payloads, direct `TypeLiteral`
  exception classes, `type[T]` exception-class values saved in variables, and
  `raise e` handler edge pruning when the current abstract environment gives
  `e` a known exception type while respecting first-matching handler order,
  including narrowing `e` inside matching typed handler bodies.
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
  diagnostics. Direct literal-pattern conditions can also write narrowing and
  bool literal constants back to statically addressed index slots, including nested index receivers, field facts, or unique deref targets. Direct tuple-pattern
  conditions expand storage variants and can write tuple narrowing back to
  statically addressed index slots, field facts, or unique deref targets; direct class-pattern conditions do the same
  for class member narrowing. Tuple pattern binding, including rest binding, distributes
  dynamic tuple local-ref risks to the matching value-carrying slots; case
  bindings are unbound on normal exits and abrupt exits including return,
  break, StopIteration-for-break, and exception-handler transfer. Non-name
  subject temporaries follow the same cleanup rule, so subject-side evaluation
  remains single-evaluation without leaking synthetic bindings. Class pattern
  field matching/bindings can read precise field facts through object-valued
  subject expressions, and tuple/class pattern literal expression effects are
  visible on normal pattern-test paths. Type-case matching over a storage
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
  call-site argument type. Expected-return generic `NewObject` rewrites keep the
  original constructor expression as the allocation-site key, so summary fixed
  points converge on stable heap object identity instead of accumulating fresh
  internal object ids across iterations.
- Small generated function-call soundness checks enumerate concrete boolean
  inputs for summary-backed calls, nested calls, bounded loops inside callees,
  and finite recursion, then assert runtime return type sets are covered by
  TypeFlow summary results.
- Summary-backed nested independent branch stress checks keep exponential path
  growth collapsed to a fixed-point summary result instead of enumerating
  concrete branch paths.
- Function summary parameter binding erases ordinary value-level const facts at
  the type-only summary boundary, preventing literal call values from
  unsoundly specializing cached recursive/module summaries. Variant and union
  constraint scalar parameters preserve statically compatible literal facts so
  selected tags and constructor-written field constants remain visible across
  method/constructor summaries without value-specializing ordinary primitive
  recursion. Incremental module replay restores those scalar, static
  tuple/`*args`, static `**kwargs`, and generic actual-side variant branch
  summary keys for previously solved cross-module call shapes.
  Summary cache keys and unannotated parameter binding preserve the
  call-site argument's declared storage upper bound, so calls with the same
  current narrow fact but different writable/container storage do not reuse an
  over-narrow summary.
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
- Function, method, and local callable summaries materialize returned
  `ref(param.field)` / `ref(self.field)` lvalue targets to caller-side object
  identities, so later `RefAssign` operations write through the returned ref
  into the actual caller field instead of retaining summary-local parameter
  names. Nested field chains such as `ref(param.inner.field)` preserve their
  owner graph and write back through caller-side object field facts. Returned
  `ref(param[index])` / `ref(self.field[index])` and deeper
  `ref(param.inner.items[index])` lvalue targets also recover caller-side
  container object facts: static list/dict indexes update the addressed slot
  precisely, dynamic index parameters whose call-site value is statically known
  are materialized to that addressed slot, and still-unknown dynamic indexes
  conservatively clear static container entries. Direct or static-container-
  nested `return *param` / `return *cref_param` summaries read through the
  caller's ref/lvalue target at materialization time, so stabilized dynamic-
  index arguments can return the exact addressed slot value instead of only the
  declared inner type.
- Summary effects for parameter mutations now find the root parameter through
  nested field/index receivers such as `param[index][...]`, and applying those
  effects at call sites clears caller static container entries before later
  reads can reuse stale element constants. Mutating effects applied to nested
  lvalue arguments such as `matrix[0]` write the invalidated argument value
  back into the parent container, preventing stale nested-slot constants from
  surviving the call.
- Function and method summaries materialize visible parameter-object field
  writes at call sites, so explicit `param.field = value` / `self.field =
  value` bodies refine caller-visible field facts for normal functions,
  methods, and constructor `__init__` calls, including recursive field graphs
  reachable through freshly allocated values written into those fields.
- Direct getter-shaped summaries materialize return values from caller-side
  object field facts: functions support `return param.field` and nested
  `return param.inner.field` paths plus static `return param[index]`,
  dynamic-parameter `return param[index_param]`,
  static `return param[index].field`,
  dynamic-parameter `return param[index_param].field`,
  static `return param.field[index]`,
  dynamic-parameter `return param.field[index_param]`, and
  static `return param.field[index].field` plus dynamic-parameter
  `return param.field[index_param].field`
  list/tuple/dict lookups, including field-held dict key parameters and
  call-site local variables whose static index/key facts are known, while methods support `return self.field`, nested
  `return self.inner.field`, static `return self.field[index]`,
  static `return self.field[index].field`, `return self[index].field`,
  and dynamic-parameter `return self[index_param].field`
  paths including calls through object-valued field receivers and
  sequence-protocol `__getitem__` summaries. Declared-field
  sidecar metadata in fixtures accepts both numeric parameter indexes and
  parameter names for returned container parameters, dynamic index/key
  parameters, declared effect parameter sets, and definite/maybe
  param-field/index/contained-field write facts, matching the Cy HIR adapter
  boundary.
  fallback is preserved for partially known object identities.
- Function and method keyword argument reordering plus static/dynamic tuple
  `*args` using declared tuple storage for dynamic element bounds,
  fixed-length dynamic iterable `*args` with source consumption effects,
  statically known string-key
  dict-backed `**kwargs`, and target-aware unknown-shape
  `dict[str, T]` dynamic `**kwargs` expansion using declared key/value storage
  for dynamic value bounds and string-key validation, including unknown-shape
  unpacks mixed with explicit positional/keyword arguments to fill remaining
  parameters. Possible overlap between unknown-shape dicts or with explicit
  arguments is surfaced as a diagnostic; multiple dynamic unpack value types are
  joined conservatively. Explicit keyword values and direct string-key
  dict-literal `**kwargs` preserve each keyword's
  statement-context-stabilized value expression/lvalue for `cref[T]`
  auto-binding across function, method, constructor, name-bound type-object
  constructor calls, type-object invoke constructors, placement-new
  initializers, and callable invocation, so dynamic index values are not re-evaluated during
  binding; summary effect materialization also reads those caller-side values
  through the call-site env. Static tuple/list literal `*args` preserves each
  expanded element expression/lvalue as well, so `cref` parameters can bind
  through star expansion without re-evaluating dynamic index expressions.
  Statically shaped kwargs include dicts built
  incrementally through static string-key
  index assignment after explicit dict annotation, through the Cy HIR adapter.
- Class constructor expressions carry positional, keyword, defaulted, `*args`,
  statically known `**kwargs`, and target-aware `dict[str, T]` dynamic
  `**kwargs` arguments through `NewObject`; constructor calls check the class
  `__init__` signature via the same summary/narrowing machinery as methods,
  including applicable overloaded `__init__` candidates when materializing
  constructor effects on normal and StopIteration split paths,
  and Cy HIR `HirNewExpr` / `HirGenericClassConsExpr` plus JSON golden fixtures
  preserve constructor arguments instead of dropping them. Module-qualified
  constructor expressions also participate in import visibility checks and can
  resolve class definitions carried as `ClassDef(name="Box", module="lib")`.
  Placement `new (place) T(...)` is represented by dedicated TypeFlow IR nodes:
  class placement evaluates constructor arguments, writes the constructed
  object into a writable class lvalue or `ref[T]` target, and returns a
  `ref[T]` pointing at the placement location; array placement evaluates the
  `array[T, N]` initializer, writes it into a writable array lvalue or
  `ref[array[T, N]]` target, and returns the corresponding placement ref.
  Placement targets are evaluated in statement context after the initializer,
  so ref-returning target calls materialize their summary effects and dynamic
  index lvalue targets are stabilized once for both the write and returned
  placement ref, while leaving destructor/allocation lowering to the compiler layer. JSON golden
  fixtures now cover both placement class construction and placement array
  construction through the independent fixture runner. Constructor keyword
  values use the same statement-context lvalue stabilization for ordinary
  construction, name-bound type-object constructor calls, type-object invoke
  constructors, and placement-new initializers.
- Function and method default arguments, including Cy HIR `HirParam.default`
  adaptation, default type checking, summary specialization with completed
  argument lists, and interface implementation arity compatibility for extra
  defaulted parameters.
- Module-qualified function summary calls, module-relative sibling function
  lookup inside module function bodies, import visibility checks, and
  same-short-name function isolation across modules, including summary-only
  import cycles for cross-module recursive function summaries with
  module-scoped solved summary keys for each side of the cycle; incremental
  sessions cover both stable recursive-SCC edits that reuse importers and
  recursive-SCC return changes that recompute importers.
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
  function bodies that call same-module generic siblings and cross-module
  generic parameter aliases resolved in the callee's declaring module. Function-body IR type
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
  call argument escape invalidation for positional/keyword arguments across
  expression statements, initializers, conditions, explicit `Escape(...)`
  expressions, `del` target expressions, and `for` iterable expressions,
  dynamic/top receiver method calls, and top/unknown callable invokes under the
  same allow policy; top/unknown protocol `getitem` / `setitem` also treat
  index/value expressions as unknown callee arguments, including named ref-like
  arguments that may be stored by the unknown callee.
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
  assignment, `ref[T] +/- int64` pointer arithmetic with allocation-region and
  local-ref lifetime facts preserved but concrete write-back targets and static
  pointer-identity proofs dropped, field/index lvalue
  reference creation with owner-borrow tracking and write-back through existing
  field/index assignment transfers, including nested field assignment through
  object-valued field receivers, field/index-held container index/method mutation write-back,
  static list/array element and dict key fact updates, tuple index lvalue read
  coverage with immutable write rejection, explicit `Deref` read-through for
  lvalue targets, single-evaluated dynamic index targets for ref/cref reads and
  writes, visible function-body `param[index] = value`, `param.field[index] = value`,
  `param[index].field_path = value`, and `param.field[index].field_path = value` summary extraction with definite/maybe branch joins,
  and conservative fact invalidation for dynamic-index writes, and
  `cref`/ref-like container read-through for
  `len`, iteration, membership, indexed reads, and
  read-only container/string/class methods, including supported list/string/set
  built-ins through `ref[T]` targets. Class method overload sets on `cref`
  receivers filter out mutating/consuming receiver overloads and select
  applicable readonly overloads, while preserving rejection when only mutating
  or consuming candidates apply.
  `cref[T]` function, method, constructor, lambda-call, and declared
  `callable[[cref[T]], R]` storage parameters automatically bind addressable
  name/field/index and nested field/index lvalue arguments while rejecting
  non-lvalue expressions; effectful index lvalue arguments are stabilized
  before binding so the same evaluated slot is used by the `cref` parameter,
  including summaries that directly return `*cref_param`.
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
  checks instead of stopping at `unknown interface`; soft-interface `Self.Item`
  associated returns are also ignored by generic expected-return prefilters
  until slot substitution can bind the associated type from defaults or vref
  constraints.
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
  variant/length facts including shortened preserved-prefix facts, `list.extend` precision for static iterables including
  tuple and dict values views plus fixed-length dynamic iterable sources,
  dynamic `list.extend` prefix-position preservation
  plus static nonnegative index assignment and tail slice assignment prefix
  preservation plus negative index assignment tail-safe prefix facts,
  static slice assignment inside preserved list prefixes plus fixed-length
  dynamic replacement facts and saved iterator exhaustion, positive/negative-start
  slice assignment safe-prefix preservation,
  static nonnegative `list.insert` updates, full-static dynamic-index
  `list.insert` length/position variant facts, preserved-prefix dynamic-index
  `list.insert` position variant facts, static nonnegative
  `list.pop` tail-prefix preservation and preserved-prefix return values,
  and `list.remove` safe-prefix preservation over those preserved prefixes,
  declared-storage source element validation for dynamic `list.extend`,
  static `list.insert` / `list.remove` / `list.reverse` / `list.sort` fact
  updates, including `list.sort(key=..., reverse=...)` keyword layout with key callable
  checking, static key/reverse folding, dynamic key/reverse fact clearing, key
  callback and reverse class `__bool__` statement effects/StopIteration break
  edges, and mixed variant receiver keyword dispatch preserving those key/reverse
  effects, plus fact preservation when a fully static `list.remove`
  target is absent, empty-list dynamic `list.insert` exact single-element fact
  preservation, list-prefix static index assignment including negative-index
  tail-safe prefix facts, tail slice assignment
  prefix preservation, and static slice assignment inside preserved prefixes,
  list-prefix static `list.insert` update/preservation including negative-index
  tail-safe prefix facts, list-prefix
  dynamic-index `list.pop` shortened-prefix facts, `list.pop(-k)` tail-safe
  prefix facts, static nonnegative `list.pop`
  tail-prefix preservation and return-value precision, list-prefix
  `list.remove` safe-prefix preservation, list-prefix membership / `.contains(...)`
  known-hit true folding, list-prefix `list.index(...)` known-first-hit folding,
  bounded list-prefix `list.index(...)` definite-missing diagnostics,
  `list(...)` constructor fresh prefix facts from preserved list prefixes and
  prefix iterators produced by `iter(...)` / `enumerate(...)` / `zip(...)`, including
  saved prefix-iterator source exhaustion after the fresh result facts are copied
  by `list(...)` and after other full-consuming built-ins such as `set(...)`,
  `sorted(...)`, and `sum(...)`, consuming method exhaustion through
  `str.join(...)`, empty fixed-length dynamic `str.join(...)` source folding
  plus saved iterator exhaustion, and exact-list `list.extend(...)` appending known prefix
  source facts while preserving the unresolved tail, plus `set(...)` /
  `set.update(...)` / `set.union(...)` preserving known-present prefix members
  and representing the unresolved tail or fixed-length dynamic source entries
  as maybe-present, saved static-length set result-method and
  in-place update-method iterator source exhaustion, including
  symmetric-difference, plus `dict(...)` /
  `dict.update(...)` over prefix pair sources preserving known key membership
  while treating unresolved tail writes as possible value overwrites, and saved
  static-length pair iterator updates preserving dynamic-key/value facts while
  exhausting the source cursor, plus
  `dict.fromkeys(...)` over prefix key sources preserving known key membership
  and modeling unresolved tail keys dynamically, plus `sum(...)` folding known
  prefix items before joining unresolved tail additions, plus non-empty prefix
  `min(...)` / `max(...)` pruning unreachable default returns while joining
  unresolved tail candidates, plus `map(...)` over prefix sources carrying mapped
  prefix facts, preserving callback-derived unresolved output-tail child facts,
  and advancing lazy callback effects one consumed entry at a time,
  plus `filter(...)` over prefix sources carrying known kept prefix items,
  scanning rejected-before-kept predicate batches, and materializing trailing
  rejected pending batches before entering unresolved tails without treating
  those tails as exhausted while keeping output-tail child facts separate from
  consumed kept prefix facts, plus `zip(...)` preserving those pending batches
  for prefix-lazy sources before a later complete shortest input stops and
  carrying tuple-tail child facts separately from consumed prefix tuple facts, and
  membership / `.contains(...)` scanning known prefix and pending batches before
  dynamic tails, plus `all(...)` / `any(...)` scanning those pending batches on
  non-short-circuit prefix-lazy reductions without applying dynamic tail item
  effects to known prefix objects, plus saved prefix-lazy `filter(...)`
  iterators writing back exhausted on normal `for` after-loop so later
  `next(filtered, default)` cannot replay consumed prefix/pending entries,
  static slice access inside preserved list prefixes, and tail-reaching static
  / negative-stop slice access returning fresh preserved-prefix facts,
  `iter(...)` / `enumerate(...)` / `zip(...)` over preserved list prefixes returning and
  advancing known prefix items without manufacturing static length/exhaustion
  facts for the unknown tail, plus exact exhaustion for mixed static-shortest
  zip inputs, and prefix-iterator membership / `.contains(...)` known-hit true
  folding with saved cursor advancement through the scanned prefix, plus
  `all(...)` / `any(...)` prefix truthiness short-circuit facts and saved cursor
  advancement through the scanned prefix without exhausting unresolved tails,
  dynamic `list.remove` full-fact preservation when the target
  type is disjoint from all static slots, dynamic `list.remove` safe-prefix
  preservation before the first possibly matching slot, `list.index`, fixed
  `tuple.index`, and static `array.index` constant-result facts
  with optional start/end bounds plus definite missing-target diagnostics,
  dynamic disjoint-target `index(...)` definite missing diagnostics, and
  `list.count` / fixed `tuple.count` / static `array.count` constant-result
  facts including dynamic disjoint-target `count(...) -> 0`, while
  dynamic/unknown `list.extend` and slice assignments that may touch known prefixes preserve
  possible written element lifetime risks; dict key and set element declared
  storage/check-mode, literal, constructor, subscript read/write/ref,
  membership / `contains`, and built-in method paths reject runtime callable
  values, and class values require `__hash__(self) -> int64`
  plus `__eq__(self, other: cref[SameClass]) -> bool`; static set membership/length precision across
  `add`/`update`/`intersection_update`/`difference_update`/
  `symmetric_difference_update`/`remove`/`discard`/`pop`/`clear`, including duplicate
  `set.add` length preservation, static `remove`/`discard`
  boolean result facts, conservative non-empty `set.pop` length/fact updates
  without false membership constants, static empty `list.pop` / `set.pop`
  diagnostics, and fresh alias identity for set binary result containers, with
  unknown-element set binary operands preserve precise disjoint facts for
  `difference(...)`, `intersection(...)`, `symmetric_difference(...)`,
  in-place `intersection_update(...)`, in-place `difference_update(...)`, and
  in-place `symmetric_difference_update(...)`
  while degrading only possible matches to maybe-present, with dynamic
  `set.add`/`set.update` preserving known-present members but treating dynamic
  additions as maybe-present, dynamic `set.remove` / `set.discard` preserving
  exact facts on disjoint targets and degrading only possible matches to
  maybe-present, and dynamic set binary results preserving possible
  element lifetime risks; and static primitive-key dict lookup /
  `dict.get` / `dict.pop` / `dict.popitem` / `dict.setdefault` / `dict.remove` / membership
  precision across index assignment and common mutating methods, including
  `dict.remove` boolean result facts, definite static missing-key `pop` /
  empty `popitem` diagnostics, and `dict.clear()` static empty facts,
  dynamic disjoint-key `dict.pop` / `dict.remove` no-op fact preservation with
  `dict.pop(key, default)` returning the default and no-default pop reported as
  a definite miss, dynamic possible-match `dict.pop` / `dict.remove` effects
  preserving disjoint static entries while marking same-key-type lookups
  conservative through a separate dynamic-remove marker, with possibly deleted
  existing-key membership unknown and absent same-key-type probes still false,
  `dict.items()` static-key pair membership using the same ordered trivalent
  state so dynamic removals do not create absent pairs and dynamic writes make
  overwritten pairs possible rather than definite,
  `dict.values()` membership using ordered trivalent value-state simulation so
  dynamic removals do not create removed values and dynamic writes degrade
  overwritten values instead of leaving them definite,
  dict and dict-view iteration/list construction falling back to declared
  dynamic storage when a dynamic-remove marker is present instead of exposing
  the marker as an exact static entry,
  `dict.update(...)` from a dynamic-remove-marked source preserving the target
  old value as possible when the source key may be absent,
  exact dynamic-remove markers keeping those possible writes limited to actual
  static source keys instead of inventing absent same-type keys,
  `dict.copy()` and `dict(source)` preserving dynamic-remove marker semantics
  so copied actual keys stay possible while absent same-type keys stay false,
  `dict.popitem()` after broad/exact dynamic-remove markers removing the last
  definitely popped key and keeping prior keys maybe-absent when an earlier
  dynamic delete could have made the last key unavailable,
  dynamic-key `dict.get` / `dict.pop` / `dict.setdefault`
  possible result values filtered by matching static entry key types and
  static-key reads after dynamic-key markers excluding unrelated same-primitive-type
  static keys, direct dynamic `dict` index reads using the same key-aware
  filtering before falling back to declared value storage, dynamic disjoint-key `dict.setdefault` returning the default
  and dynamic disjoint-key index assignment preserving known static keys while
  recording a dynamic-key marker for conservative length / same-key-type
  lookups, and dynamic disjoint-key `dict.get` / direct membership
  / `dict.keys()` membership folding to default / `NoneType` and false
  membership respectively, dynamic disjoint-value `dict.values()` membership
  folding to false, dynamic disjoint-pair `dict.items()` membership folding to
  false when no static key/value pair can match, with `.contains(value=...)`
  sharing those paths,
  with `dict.update(...)` accepting static dicts, `dict.items()` views, and
  key/value pair iterables including fixed-length dynamic pair sources while preserving primitive-key facts and value
  lifetime risks where possible; dynamic source dicts, dynamic `**kwargs`, and
  marker-bearing source dicts also preserve known receiver facts when their key
  type is disjoint from every current receiver key and append a dynamic update
  marker, and possible-overwrite dynamic source paths preserve receiver entries
  whose key type is disjoint from the dynamic source key type while appending a
  marker; dynamic-key index assignment preserves static receiver entries whose
  key type is disjoint from the dynamic key while appending a marker for
  possible same-key lookups; and
  `dict.fromkeys(...)` over type objects
  constructing typed/static primitive-key dict facts with explicit-value lifetime preservation
  and dynamic key markers for disjoint dynamic key iterable elements;
  dynamic-key assignment, unknown-shape `update`, and
  dynamic-key `setdefault` preserving written value lifetime risks and static
  facts through dynamic-key markers; `dict.fromkeys(...)`, `dict(...)` pair-iterable constructors including fixed-length
  dynamic pair sources and
  positional-source-plus-dynamic-`**kwargs` constructors emit dynamic key
  markers when pair/source key types are disjoint from prior static keys; dict iteration / `dict.keys()` /
  `dict.items()` expose dynamic key markers as unknown key values of the
  recorded key type rather than leaking internal marker objects; `**kwargs`
  expansion supports statically known string-key dict shapes, unknown-shape
  `dict[str, T]` values, and mixed static/dynamic string-key facts in
  conservative target-aware calls.
- Variadic function parameters preserve Cy HIR `is_args` / `is_kwargs` markers
  across ordinary functions, methods, constructors, and callable/lambda invokes:
  `*args: T` is bound as a fixed tuple fact and `**kwargs: T` as a string-key
  dict fact inside TypeFlow summaries, with empty `**kwargs: T` preserving the
  declared value type and summary keys distinguishing variadic parameter shapes
  from ordinary parameters. JSON golden fixtures can express those markers and
  cover static `*args` tuple/list-like values, dynamic declared-storage tuple `*args`,
  and fixed-length dynamic iterable `*args` from sources such as sized arrays
  and `iter_len`, with non-literal `*args` sources materializing iterable
  consumption effects and exhausting saved iterator cursors,
  plus `**kwargs` dict binding through
  the independent fixture runner and unit suite; static `*args` entries reuse
  tuple/list/array static-entry facts, so expanded arguments preserve known
  constants, local-ref facts, and element types; static tuple/list literal
  `*args` additionally preserves each element expression for lvalue-sensitive
  parameter binding.
- Raw-buffer built-ins cover `alloc(T, count)` and `dealloc(ptr)` at the
  TypeFlow boundary: `alloc` validates a static type object plus `int64` count
  and returns `ref[T]`, including generic type-parameter type objects after
  function-body annotation substitution; expected `ref[T]` returns propagate
  `type[T]` / `int64` context into `alloc` arguments. `alloc` now attaches a stable
  allocation-site/generation region identity to the returned ref, unsafe
  ref/uref casts and `ref[T] +/- int64` pointer arithmetic preserve that region
  identity without treating the region as exact pointer identity, and statement-context
  `dealloc` marks every live binding sharing the deallocated region as deleted
  while also recording definite/maybe deleted region sets in `TypeEnv`. Reusing
  the same alloc site after deletion advances to a fresh generation, so newly
  allocated refs are not polluted by old tombstones while old aliases remain
  deallocated; loop widening folds growing allocation generations into a stable
  widened generation so CFG fixed points still converge, while version-only
  binding metadata widening is treated as an internal convergence step and does
  not emit user-facing TypeFlow diagnostics. Static tuple/list/dict/set
  entries, static enumerate/zip/filter entries, tuple rest/constant-index/assignment projections, copied/sliced/view/constructor/list-concat/tuple-concat/set-binary/map/filter-derived containers and
  iterators, advanced saved-iterator cursors, `dict.fromkeys(...)` default-value containers,
  variadic argument containers, dynamic container reads,
  dynamic iteration/iterator reads after unknown mutations, and object-field facts that later yield a definitely-deleted region
  are rejected as use-after-free. Unknown list/dict/set mutations retain possible
  contained allocation-region summaries so stale freed refs are not lost when
  precise static entries are cleared; if only some paths
  delete the region, lowering-readiness reports returned containers or returned
  refs that may still contain the freed-region alias, while return-site validation
  uses each matched return site's path environment so deallocation on a separate
  return branch does not taint values returned before that branch executes.
  Escape-site validation similarly records the path environment at each
  `Escape(...)` explicit boundary and declared/callable/summary effect
  `escapes_params` call boundary, plus policy-controlled unknown external call
  boundaries, so local-ref or freed-region capture diagnostics survive
  immediate returns while unrelated branch deallocations do not taint the
  escaped value; visible function bodies that explicitly escape parameter
  fields or index entries, pass them to an effect-escaped parameter, or pass
  them through a policy-controlled unknown external call boundary,
  conservatively surface as root-parameter escape summary effects at the
  caller. Visible function bodies that deallocate `param.field`,
  `param[index]`, or static field/index combinations such as
  `param.field[index]`, `param[index].field`, and
  `param.field[index].field`, including through declared delete effects,
  surface as summary child-delete facts and delete the caller's actual
  field/static-index/field-index allocation region. Visible summary
  `dealloc(param)` and child-delete facts are branch-sensitive: all paths
  produce definite delete effects, while partial-path deletes become
  maybe-deleted caller regions reported by lowering-readiness without marking
  the binding definitely deleted. Function summary return materialization maps
  parameter direct-object and contained-object region placeholders separately, so returned containers
  and reads from parameter containers preserve the caller's freed-region identity. Dynamic `**kwargs`
  value extraction preserves local-ref and contained-region summaries before function summary solving. Lambda/local-function
  callable values recursively retain captured local-ref and contained allocation-region summaries, and callable bodies that
  directly construct refs to captured local bindings retain those local capture targets even when the callable is returned
  inside a static container or through nested lambda/local-function return values, with parameter shadowing preserved.
  Function-returned
  callable captures materialize parameter regions at the call site. Visible function summaries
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
- Slice expressions for list/tuple access and list slice assignment,
  including Cy HIR `HirSlice` adaptation. `hasattr` exposes the modeled `slice`
  field surface (`start`/`stop`/`step` and
  `has_start`/`has_stop`/`has_step`) consistently with field reads. Static
  slice field facts preserve known integer bounds, Cy runtime omitted-bound
  defaults (`start`/`stop` as `0`, `step` as `1`), and boolean `has_*` values,
  while unknown bound fields remain numeric `int64` facts. Slice constants are preserved through
  slice-parameter summaries for protocol `__getitem__` / `__setitem__` bodies,
  so checks such as `sl.has_start == False` can prune control-flow branches.
  Static zero-step slice values are allowed to exist, but applying them as
  list/tuple indexes or list slice-assignment targets is diagnosed before
  host Python slicing can leak. Extended list-slice assignment replacement
  length checks stay in runtime lowering; TypeFlow clears static position facts
  when a static mismatch is visible.
- Callable storage types, lambda/local-function expressions, closure capture,
  callable invocation, and local function self-recursion through captured
  callable self binding. Semantic-HIR captured synthetic lambdas/local
  functions are invoked through their callable bindings and captured
  environments rather than as standalone environment-free report entries.
  Lambda and local-function callable summaries retain their defining module, so
  returned callables invoked from importer modules resolve parameter and return
  type aliases in the module where they were created.
- Module namespace function values register their concrete function definitions
  as callable summary candidates, so `Invoke` on a module function value
  preserves body-derived return precision and parameter write-back effects
  instead of falling back to the callable storage signature alone, while still
  using the function's declaring-module initialized global environment.
- Bare function names also resolve to static function values when no local,
  global, or captured binding shadows them; generic function values can be
  pinned to concrete callable storage by solving their callable summary against
  the expected signature.
- Callable invocation preserves positional, keyword, static tuple/list-like
  `*args`, and `**kwargs` layouts for local callable summaries, including
  no-argument indexed callable calls such as `pair[1]()` and returned
  `ref(param.field)` / `ref(param[index])` lvalue materialization through the
  callable summary.
- Explicit callable storage check-mode validates duck-typed lambda/local
  function/function-alias parameters by solving the captured callable summary
  against the expected `callable[[...], R]` signature, then pins the stored
  value to that callable storage.
- Callable overload unions and local recursive generic callable parameter
  binding for nested container annotations.
- Higher-rank-style generic callable parameters such as `callable[[T], T]`
  instantiate callable-local type parameters independently at each `invoke`,
  including when passed through function parameters; unbound callable-local
  generic return members such as `callable[[], T]` now conservatively lower to
  `unknown` instead of a phantom concrete `T` type, and known class/interface
  names plus global/module-scoped type alias names inside callable signatures
  are no longer mistaken for callable-local generics, including invocation,
  assignment/check-mode, and function-parameter compatibility paths. Actual
  `variant[...]` / `union_constraint[...]` argument members are expanded as
  runtime candidates for callable-local binding, while invariant nested
  container/ref positions such as `list[T]` require same-call repeated generic
  bindings to stay equivalent instead of widening silently, and invariant-sourced
  bindings also constrain later scalar `T` parameters.
- Higher-order callback validation for callable storage and visible generic
  function callbacks binds structural generic parameters against all possible
  declared source item types, so `callable[[list[T]], T]` and
  `def f(x: list[T])` are rejected for `map(...)` / `filter(...)` sources that
  may also yield non-list elements. Visible generic callbacks also expand
  actual-side variant source candidates before binding nested `list[T]`
  parameters.
- Direct generic function calls, instance method calls, interface slot method
  fallbacks, type-object static method calls, direct constructors, name-bound
  type-object constructor calls, and type-object invoke constructors with actual-side variant mutable
  containers, such as `variant[list[A], list[B]]` passed to `list[T]`, now split
  into concrete branch summaries and join the branch return/effect values
  instead of unsafely coercing the argument to `list[variant[A, B]]`.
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
- Escaping aggregate and callable values conservatively propagate escape to static
  child object identities, captured object identities, and captured ref targets,
  invalidating caller-visible field facts.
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
  constructors/casts with parameter expected-context from constructor returns, direct `NoneType()` construction, direct `bool(...)`
  construction through numeric primitive coercion or class `__bool__`, direct
  `str(...)` constructor/`__str__` calls, dunder-backed `abs(...)`,
  `bool(...)`, `str(...)`, `hash(...)`, `repr(...)`, and `ascii(...)` calls with class return/effect
  summaries plus StopIteration handler/break prefix effects,
  `round(...)`, two-argument `pow(...)`, three-argument integer modulo `pow(...)`
  with `mod=` keyword layout and modulo-by-zero diagnostics, `divmod(...)`
  through Cy trunc-division/modulo inference with static integer divide-by-zero diagnostics,
  `hash(...)` over hashable values with class `__hash__` summary facts,
  `repr(...)` / `ascii(...)` over primitive/static constants and class
  `__repr__(self) -> str` summaries, including `obj=` keyword layout and
  static ASCII backslash escaping for `ascii(class_value)`,
  `ord(...)` / `chr(...)` Unicode-scalar conversion with static invalid-scalar
  diagnostics,
  `is` / `is not` identity comparisons with static facts for `NoneType`,
  type objects, and known ref-like targets,
  `print(...)` with per-argument stringification checks/effects, ordered
  `__str__` StopIteration handler/break prefix effects, `sep=` / `end=` `str` or
  `NoneType` validation, and non-escaping expression-statement behavior, `len` over core containers, `slice(...)`,
  `all(...)` / `any(...)` bool-like iterable reductions with static bool facts
  and lazy callback/predicate effects materialized only through static short-circuit prefixes,
  including condition-control-flow evaluation,
  `iterable=` aliases, and declared-storage dynamic item validation,
  `sum(...)` numeric iterable reduction with static numeric facts,
  non-empty prefix accumulator folding, fixed-length dynamic empty/non-empty
  source pruning with saved iterator exhaustion, and declared-storage dynamic item typing,
  `min(...)` / `max(...)` ordered primitive iterable/value reductions with
  static candidate facts, single-iterable keyword layout, `key`/`default`
  expected-return propagation, non-empty prefix iterable default pruning,
  support, key callback statement effects/StopIteration break edges, and declared-storage dynamic item typing, `map(...)` callable iterator transformation with single-iterable keyword layout and
  lazy source/callback effect provenance that runs only when the returned
  iterator is consumed, `filter(...)` predicate iterator filtering with declared-storage dynamic
  item bounds, lazy non-`None` predicate effect provenance, and static entry facts where item calls are statically decidable,
  `zip(...)` iterator tuples with declared-storage item typing and static shortest-length
  facts, zero-length folding when any input is statically empty, `strict=` bool
  validation plus class `__bool__` statement effects/StopIteration prefix routing
  and static length-mismatch diagnostics for definite `strict=True`, dynamic `for`
  binding plus nested tuple/list target distribution over declared iterable storage,
  `str.join(...)` declared-storage string-element validation, and `next(...)` over iterator values with
  expected-return propagation into default arguments plus
  static first-item/default facts, lazy `map(...)` / `filter(...)` callback
  effect materialization on explicit advancement, statically empty lazy-source
  StopIteration routing without callback effects, saved static `map(...)` / `filter(...)`
  callback argument groups that advance per `next(...)`, static `filter(...)`
  rejected-prefix scan batches plus trailing rejected predicate effects on exhaustion,
  static `map(...)` / `filter(...)` full-batch materialization for consuming built-ins
  and short-circuit batch materialization for `all(...)` / `any(...)`,
  `iter(...)` / `enumerate(...)` wrapper preservation of lazy callback/predicate provenance,
  `zip(...)` shortest-length bounded lazy provenance with prefix stop-attempt effects,
  direct and saved lazy iterator `for` after-first repeat/after-loop batch materialization,
  including prefix-lazy `filter(...)` trailing pending rejected batches and
  first-iteration StopIteration false-edge pruning for non-empty prefix lazy
  iterators,
  saved name/field/index/deref static iterator cursor advancement, including
  saved `iter(...)` / `enumerate(...)` / `zip(...)` static cursor coverage, full-consuming
  built-ins/methods exhausting saved static iterator cursors, for-loop target binding
  advancing saved static/lazy/fixed-length dynamic iterator cursors with after-loop exhaustion, and `all(...)` /
  `any(...)` plus membership / `.contains(...)` preserving saved static/lazy iterator tails
  after short-circuit prefix consumption, with fixed-length dynamic `iter_len`
  membership scans joining possible remaining cursors or exhausted state,
  including keyword and static `**kwargs` layouts plus static-empty/static-nonempty
  StopIteration routing,
  `list(...)` / `set(...)` / `dict(...)` / statically sized `tuple(...)`
  container constructors, including static `dict(...)` facts from existing
  dict values, `dict.items()` views, key/value pair iterables, explicit
  keywords, static/dynamic `**kwargs`, expected-return value context for
  explicit keyword/static `**kwargs` entries, fixed-length dynamic iterable
  `tuple(...)` construction from sources such as sized arrays and `iter_len`,
  fixed-length dynamic `enumerate(...)` list/next results preserving static
  index facts over unknown items,
  fixed-length dynamic `zip(...)` list/next results preserving tuple entry
  shape,
  fixed-length dynamic iterable `list(...)` construction that preserves
  exact list length with unknown element constants, fixed-length dynamic
  iterable `set(...)` construction that preserves maybe-present member facts
  and saved iterator exhaustion, fixed-length dynamic
  iterable `sorted(...)` / `reversed(...)` fresh-list construction with the
  same exact length / unknown element constants and saved iterator exhaustion,
  fixed-length dynamic
  pair-source `dict(...)` construction that preserves dynamic-key markers and
  value storage facts, saved static-length pair iterator `dict.update(...)`
  preserving dynamic-key markers and exhausting the source cursor, and `dict.fromkeys(...)`
  over fixed-length dynamic key sources that preserves dynamic-key markers, plus
  statement-context consumption effects for lazy pair iterators passed to
  `dict(...)`,
  `sorted(...)` / `reversed(...)` iterable-to-list calls with static facts,
  `sorted(key=..., reverse=...)` callable/bool-like checking with static key/reverse
  folding, dynamic key/reverse fact clearing, key callback and reverse class
  `__bool__` statement effects, key/reverse StopIteration break edges,
  saved-iterator exhaustion, and freed-region child-fact preservation,
  and statement-context consumption effects for protocol iterable arguments to
  `list(...)` / `set(...)` / `dict(...)` / `tuple(...)` / `sorted(...)` / `reversed(...)` /
  `all(...)` / `any(...)` / `sum(...)` plus single-iterable `min(...)` /
  `max(...)`, including raising-candidate-only StopIteration prefix effects,
  statement-context consumption effects for lazy/protocol iterable arguments to
  built-in methods such as `str.join(...)`, including empty fixed-length
  dynamic source folding and saved iterator exhaustion, `list.extend(...)`,
  type-object `dict.fromkeys(...)`, `dict.update(...)`, and set
  update/binary/relation methods, including left-to-right prefix preservation
  across multiple consumed iterable arguments when a later iterable raises
  and saved static-length iterator source exhaustion including update,
  intersection/difference update, and symmetric-difference paths,
  StopIteration,
  update/query/result methods,
  list append/extend/insert/remove/pop/reverse/index/count,
  array index/count,
  range index/count,
  string startswith/endswith/find/rfind/index/rindex/count with optional
  start/end bounds and definite static missing-substring diagnostics for
  `index`/`rindex`, replace with optional count, lower/upper/casefold/capitalize/title/swapcase,
  center/ljust/rjust with static fill-character diagnostics, zfill, expandtabs,
  strip/lstrip/rstrip, removeprefix/removesuffix,
  split/rsplit with optional maxsplit and static empty-separator diagnostics,
  splitlines with optional keepends, partition/rpartition with static empty-separator diagnostics,
  string predicates such as isalpha/isdigit/isspace/isascii/isidentifier/isprintable/istitle, join plus UTF-8
  byte/codepoint/grapheme method surface,
  container contains/copy including `.contains(value=...)` keyword layout, sequence `count(value=...)` keyword layout, type-object `dict.fromkeys(...)` including keyword layout, receiver `type[dict]` expected-context, and expected-return source-shaped key/value context from `dict[K, V]`, builtin method argument expected-context from receiver storage for list/set/dict/contains direct, keyword, static `*args`, and static `**kwargs` arguments, dict view receiver expected-context from expected `dict_keys[K]` / `dict_values[V]` / `dict_items[K, V]` returns, `dict.popitem()` receiver expected-context from expected `tuple[K, V]` returns, list/ilist/dict/set `copy()` receiver expected-context from expected container returns, layout-sensitive `pop()` receiver expected-context from expected element/value returns, `dict.get(...)` / `dict.setdefault(...)` receiver expected-context from expected value returns when default/key shape is statically visible, string-method receiver expected-context from string/list/tuple/bool/index-shaped returns, set relation receiver expected-context from statically visible source iterable element storage plus expected `bool` returns, set in-place mutation receiver expected-context from statically visible source iterable element storage plus expected `NoneType` returns, set result-method receiver expected-context from expected `set[T]` returns with source iterable element context propagation, string search/replace/split/partition/padding/UTF-8 index method parameter expected-context, `list.sort(key=..., reverse=...)` key callable element-parameter and bool reverse expected-context, fixed builtin `range(...)` / `slice(...)` / `ord(...)` / `chr(...)` parameter expected-context, direct primitive constructor numeric/bool parameter expected-context, `type(...)` expected `type[T]` to subject `T` context including keyword/static `**kwargs`, `print(...)` output argument printable expected-context plus sep/end keyword expected-context, `hasattr(...)` attribute-name expected-context from expected `bool`, `abs(...)` numeric/class-overload expected-context, `str(...)` primitive/class-overload argument expected-context from expected `str`, `hash(...)` hashable primitive/class argument expected-context from expected `int64`, `len(...)` sized primitive/container/view/class argument expected-context from expected `int64`, `dealloc(...)` ptr ref/uref expected-context from expected `NoneType`, `round(...)` number/ndigits expected-context, three-argument `pow(...)` modulo expected-context, `divmod(...)` tuple-return operand expected-context, `alloc(...)` expected `ref[T]` to `type[T]` / `int64` argument context, `str.join(...)`, `list.extend(...)`, and set update/union/intersection/difference-family source iterable expected-context from receiver storage, builtin `list(...)` / `set(...)` / `tuple(...)` constructor source expected-context from outer container returns, `sorted(...)` / `reversed(...)` source expected-context from expected `list[T]`, `sorted(key=..., reverse=...)` key callable element-parameter and bool reverse expected-context, `sum(...)` source/start expected-context from expected numeric returns, `min(...)` / `max(...)` source/candidate/default expected-context from expected returns plus `key=` callable candidate/element-parameter expected-context, `map(...)` callback-return/source-parameter expected-context from expected `iter[T]`, `filter(...)` source/predicate expected-context from expected `iter[T]` including `filter(None, ...)` source-only context, `zip(...)` source iterable expected-context from expected `iter[tuple[...]]` including keyword alias/strict/static `*args` layouts, `iter(...)` source expected-context from expected `iter[T]`, `enumerate(...)` source/start expected-context from expected `iter[tuple[int64, T]]`, `all(...)` / `any(...)` source expected-context from expected `bool`, `dict(...)` source dict/pair-iterable expected-context from expected `dict[K, V]`, expected-return propagation into `dict.get(...)` / `dict.pop(...)` defaults, dict get/update/remove/pop/popitem/setdefault/keys/values/items with `dict.update(...)` supporting `source=...`, explicit keyword updates, static/dynamic `**kwargs`, receiver-storage value expected-context for explicit keyword/static `**kwargs` entries, and receiver-storage `dict[K, V]` / `iter[tuple[K, V]]` expected-context for source dicts/pair iterables, and
  set add/update/remove/discard/pop/union/intersection/difference/symmetric_difference/issubset/issuperset/isdisjoint.
  Static keyword layouts for modeled built-in calls and methods are normalized
  before dispatch, so keyword calls reuse the same folding, region effects, and
  mutation facts.
  `hasattr` static method-surface checks are aligned with these supported
  list/dict/set/string built-ins and type-object builtin/static methods.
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
  a call-site argument or receiver, including type-object callable invoke
  constructors; CFG condition edges evaluate condition
  expression effects before true/false narrowing, including short-circuit
  skipped-effect paths; the public `analyze(...)` entry point uses the same CFG
  worklist path as `analyze_cfg(...)`, including field/index/ref assignment,
  escape, expression statements, loop/match/try routing, and abrupt edges; core compound expression subeffects are evaluated
  left-to-right in statement context, including ordinary call, method,
  constructor, and callable invoke arguments plus `ref`/`cref`/`vref`
  rvalue, indexed lvalue target expressions, and fields reached through
  sequence-protocol indexed lvalues, so `ref(seq[i])` and
  `ref(seq[i].field)` apply selected `__getitem__` summary effects before the
  reference value escapes, while dynamic index expressions are evaluated once
  and reused for the resulting lvalue owner/read/write-back target, including
  summary-returned nested index lvalue owners; `RefAssign`
  evaluates its ref expression in statement context before the RHS value
  expression, so calls that return refs apply their summary effects before the
  value is read and before the write, and StopIteration split-prefix effects
  preserve the same order; bare returned ref parameters are materialized back
  to caller ref/lvalue targets; `del` over parameter field/index and nested
  field-index-field ref lvalues records child-delete summary paths without
  treating unrelated aliases as deallocated regions, writes those definite
  deletes back to caller field/static-index slots, and rejects later reads while
  maybe-deleted joins remain conservative; allocator region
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
  signatures/effects plus return-param, return-param-contained, return-param-index,
  return-param-index-param, return-param-index-param-field, return-param-index-field, return-param-field,
  return-param-field-path, return-param-field-index, return-param-field-index-param,
  return-param-field-index-param-field, return-param-field-index-field, return-param-contained-field, return-deref, definite/maybe
  param-field write facts, definite/maybe param-index, param-field-index,
  param-index-field, and param-field-index-field write facts including explicit
  `param:` dynamic index-param shorthand with precise static-index write-back and
  unknown-index static-candidate joins, plus visible function-body `param[index] = value`,
  `param.field[index] = value`, `param[index].field_path = value`, and
  `param.field[index].field_path = value` extraction into definite/maybe param-index,
  param-field-index, param-index-field, and param-field-index-field write summaries,
  definite/maybe contained-field write facts,
  definite/maybe param child-delete facts for field/index/static or dynamic-param field-index combinations,
  including compact string/key shorthand such as `box.field`, `box[index]`,
  `box[param:index]`, and `box.field[param:index].field`, with equivalent
  dict/list item sidecar `index: "param:index"` normalized to the same dynamic marker;
  compact-key integer literals such as `box[1]` normalize to static integer slots; dynamic child-delete
  index parameters recover precise caller slots when static and mark static-container
  candidates maybe-deleted when unknown,
  static return-summary field/index getter facts accept the same compact path forms, and dynamic
  index-param return-summary getter facts accept explicit `param:` shorthand such as
  `box.items[param:index]` and `box.items[param:index].value`, including equivalent
  dict/list item sidecar `index: "param:index"` forms,
  recursive returned-object field write facts, and definite/maybe module-global write facts; generic
  external summary specialization preserves return-param/dynamic-index getter
  metadata and substitutes sidecar annotations alongside function signatures and
  body IR, and external/generic summary `generic_bindings` sidecar metadata is
  accepted by fixtures and the Cy HIR adapter so already-resolved type
  parameters can be materialized in function summary environments. The Cy HIR adapter
  consumes TypeFlow effect, return-summary including return-param-contained, return-param-index-param, return-param-index-param-field, return-param-index-field, return-param-field-path, return-param-field-index, return-param-field-index-param, return-param-field-index-param-field, return-param-field-index-field, and return-param-contained-field with compact static field/index shorthand and explicit `param:` dynamic index-param shorthand, param-field write, definite/maybe param-index/param-field-index/param-index-field/param-field-index-field write including `param:` dynamic index-param shorthand, definite/maybe contained-field write, definite/maybe param child-delete facts including compact string/key shorthand plus `param:` dynamic index-param shorthand, recursive returned-object field graph, and definite/maybe global-write
  sidecar metadata from function nodes. This is the independent-module
  integration contract; wiring a concrete Cy module-loader sidecar format is a
  later compiler-layer task.
  Cross-object/linkable module lifecycle and ABI materialization remain
  compiler-layer.
- Cy HIR adapter:
  core expressions, statements, functions, classes, protocols, imports, and
  module globals are mapped into TypeFlow, including subscript assignment,
  module-scoped function/class/protocol summaries that retain their declaring
  module environment,
  semantic-analysis `HirResolvedImport` symbol metadata,
  `HirFunction.is_ellipsis_body` external summary stubs plus declared-effect,
  return-param, return-param-contained, return-param-index, return-param-index-param, return-param-index-param-field, return-param-index-field, return-param-field, return-param-field-path, return-param-field-index, return-param-field-index-param, return-param-field-index-param-field, return-param-field-index-field, return-param-contained-field, return-deref, param-field write, definite/maybe param-index/param-field-index/param-index-field/param-field-index-field write, definite/maybe contained-field write, definite/maybe param child-delete facts, recursive returned-object field graph, and definite/maybe global-write sidecar
  metadata on function nodes,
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
  raw member declarations; nested Cy type syntax for refs, containers,
  callables, type objects, generic class arguments, variants, unions, and
  constrained protocols preserves the TypeFlow spelling and degrades missing
  child types to `unknown` rather than fabricating `None` type names; nested
  TypeFlow tuple/list destructuring targets and
  Cy HIR tuple/list literal destructuring assignment/for targets are adapted into
  the independent `TupleAssign` / `For` lvalue target surfaces, including attr,
  subscript, and no-argument ref-call targets; `cy_hir_node_coverage()`
  classifies all current `cyc.hir.nodes` `Hir*` classes into direct
  statement/expression/type coverage, call-argument unpack surface, module
  surface, or metadata, and the adapter unit suite fails if a future HIR node is
  unclassified or a declared node becomes stale. Future HIR expression forms
  still require concrete transfer rules once the coverage audit exposes them,
  and richer runtime sidecar metadata remains to be expanded.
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
  passes report mode with 194 extracted source snippets, 242 reports, zero
  failures, 238 same-result entries, and 4 TypeFlow-more-precise entries. That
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
  parameter local-ref and contained allocation-region facts per call instead of reusing cached call-site state,
  and local callable invoke results freshen returned heap identities per call;
  escaping callable values propagate escape through actual captured objects and
  ref targets without escaping unrelated variables from the creation
  environment; active callable captures now block ownership transfer for
  captured names/ref targets/object identities; returned or escaped local
  function by-value captures are allowed, while captured values that themselves
  carry local-ref targets or freed allocation regions still participate in lowering
  lifetime/region diagnostics; richer closure effect ordering is still not modeled.
- Callable signatures:
  overload unions and local recursive type-parameter binding are implemented;
  callable storage effect annotations are implemented for mutation/escape
  invocation and assignability compatibility; callable-local generic
  parameters can be instantiated per invoke, and higher-rank-style callable
  arguments can instantiate to concrete signatures after shared outer generic
  parameters are bound by ordinary arguments or expected return signatures,
  while full higher-rank constraint solving beyond callable storage signatures
  is not modeled.
- Generics:
  recursive binding through list/dict/tuple/callable-shaped annotations and
  function type-parameter bounds/defaults plus class type-parameter bounds/defaults
  are implemented; constrained interface associated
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
  preserved-list-prefix membership known-hit true facts, `list.index(...)`
  known-first-hit and bounded definite-missing facts, `list(...)` constructor fresh prefix facts, and static
  slice access facts including tail-reaching and negative-stop preserved-prefix results,
  duplicate known constants in set literals and `set(...)` constructors are
  normalized for static cardinality and membership facts, duplicate static dict
  keys are normalized to live key/value entries with the last written value,
  including dict literals, `dict(...)` pair-iterable constructors, and
  `dict.fromkeys(...)`,
  static equality/inequality bool folding for list/tuple/set/dict,
  `dict.keys()`, and `dict.items()` entries while dynamic entries stay unknown,
  alias-aware static list position facts for constant index assignment and
  static slice assignment plus list append/insert/remove/pop/reverse/sort/clear,
  including field-held list/dict/set fact write-back for index and mutating
  method updates across direct execution and function summary boundaries,
  including conservative position/length preservation for dynamic-index
  `list.pop` including shortened preserved-prefix facts and `pop(-k)` tail-safe
  prefix facts, prefix-position preservation for dynamic `list.extend`, fixed-length
  dynamic iterable `list.extend` length preservation, static
  nonnegative index assignment, negative index assignment tail-safe prefix facts,
  and tail slice assignment prefix preservation,
  static slice assignment inside preserved list prefixes and positive/negative-start
  slice assignment safe-prefix preservation,
  static nonnegative `list.insert` update/preservation, dynamic-index
  `list.insert` position variants over preserved prefixes, negative-index
  `list.insert` tail-safe prefix facts, static nonnegative `list.pop` tail-prefix
  preservation and return-value precision, and `list.remove` safe-prefix preservation over those prefixes, fully
  static missing-target `list.remove` fact preservation, dynamic `list.remove`
  disjoint-target full-fact preservation and possible-target safe-prefix facts,
  static `list.index`, fixed `tuple.index`, and static `array.index`
  constant-result facts with optional start/end bounds, dynamic disjoint-target
  `index(...)` definite missing diagnostics, and static `list.count` /
  fixed `tuple.count` / static `array.count` constant-result facts including
  dynamic disjoint-target `count(...) -> 0`, with
  direct dict membership and dynamic list pop/search/remove paths using declared storage when static facts
  are not decisive;
  `sorted(...)` and
  `reversed(...)` accept `iterable=` aliases and return fresh list values using declared iterable storage for
  dynamic result element bounds while retaining static iterable position facts,
  fixed-length dynamic source length facts, exhausted saved-iterator write-back, and freed-region child facts
  where inputs are known; exact static `zip(...)` output child facts are computed
  from actual tuple entries, so an empty static shortest input prunes freed-region
  risks from inputs that zip will not consume; `map(...)` preserves shortest static lengths and prefix
  facts for preserved-prefix sources, supports
  the single-iterable `function`/`iterable` keyword layout, rejects
  callbacks that accept only a narrowed subset of declared dynamic item storage,
  folds static lambda/callable item results, and delays callback effects until
  iterator consumption, including StopIteration prefix effects through consuming
  built-ins, explicit `next(...)` advancement, and for-loop body/stop edges;
  static `map(...)` output child facts are computed from mapped entries so
  ignored source-item freed-region facts are pruned while identity/field-return
  callbacks still preserve returned risks; `filter(...)` keeps filtered
  prefix facts for preserved-prefix sources when predicate results are statically
  known before the unresolved tail, scans rejected-before-kept predicate batches
  and trailing rejected pending batches before dynamic tails,
  keeps static entries when predicate results are known, and applies the same
  declared-storage callback validation for non-`None` predicates while also
  preserving freed-region child facts on the lazy result and on `next(filter(...))`
  static entries, pruning rejected child facts from exact static and known
  preserved-prefix filter outputs while leaving unresolved tails conservative,
  including tail aliases of rejected prefix objects across prefix-preserving
  list method mutations, index/slice assignment writes, `list(...)` constructors,
  `.copy()` fresh prefix containers, and tail-reaching slice-access fresh prefix results,
  and delaying predicate effects until iterator consumption; `all(...)` / `any(...)` consume bool-like iterables,
  fold definite static short-circuit results without checking unreachable tail items,
  while unknown static prefixes keep later reachable tail items validated,
  validate declared dynamic item storage, materialize sequence/iterator-protocol
  item `__bool__` effects, and produce static bool facts for
  known entries and empty fixed-length dynamic iterables; `sum(...)` consumes numeric iterables, validates declared
  dynamic item storage, uses fixed-length dynamic source length to prune
  empty-source starts or non-empty dynamic additions, exhausts saved static-length
  iterator sources, and folds known entries with existing numeric promotion
  rules; `min(...)` / `max(...)` consume ordered primitive candidates, validate
  declared dynamic item storage, select known static extrema, and use
  fixed-length dynamic iterable lengths to prune unreachable defaults or reject
  statically empty inputs; these
  consuming built-ins also materialize selected sequence/iterator protocol
  effects in statement context and route StopIteration handler/break edges
  through only the raising-capable protocol summaries; dynamic `for`
  binding and nested tuple/list target distribution use declared iterable storage while
  dict key iteration avoids value-lifetime false positives; `list.extend` and
  list slice assignment validate declared dynamic source element storage; list
  slice assignment also consumes non-literal replacement iterables and supports
  fixed-length dynamic replacement facts;
  static set membership and length
  facts across add/update/remove/discard/clear plus static `remove`/`discard`
  bool-result facts, dynamic disjoint `set.remove` / `set.discard`
  false-result/no-op facts, dynamic possible-match remove degrading only
  affected members to maybe-present, static set union/intersection/
  difference result facts over zero or more static iterable arguments,
  symmetric_difference result facts over one static iterable argument when all
  participating constants are known, including duplicate input de-duplication
  for set length facts; unknown static operands conservatively
  clear precise set facts for both result containers and in-place updates, fresh
  result-container identity, dynamic set binary result lifetime preservation,
  set update and in-place intersection/difference precision over zero or more
  static iterable arguments, symmetric-difference update precision over one
  static iterable argument, and argument-storage hashability
  validation, conservative static `set.pop` length/fact updates,
  issubset/issuperset/isdisjoint bool facts over static iterable arguments,
  one-sided empty-set relation folding when the opposite iterable side is dynamic,
  empty fixed-length dynamic relation operands with saved iterator exhaustion,
  dynamic disjoint-element `isdisjoint` folding, and dynamic definitely-missing
  member `issubset` / `issuperset` false folding;
  static primitive-key dict lookup /
  `dict.get` / membership precision across index assignment and dict
  update/remove/pop/popitem/setdefault/clear, including storage-aware
  `dict.setdefault(key)` default-`None` validation, storage-aware dynamic
  `dict.popitem`, `dict.remove`, and dict value/item views, storage-aware
  `dict(...)` and `dict.update` source dict / pair iterable key-value checks, explicit keyword
  updates and static/dynamic `**kwargs`, no-argument
  `dict.update()` no-op facts, static `dict.update`
  facts from dict, keyword, `**kwargs`, key/value pair iterable arguments, and
  prefix pair iterables whose unknown tail can conservatively overwrite prefix values, storage-aware
  `dict.fromkeys(...)` key iterable checks and duplicate-normalized facts from static
  keys, including static-empty key sources that prune unwritten default-value
  freed-region facts from the result,
  and prefix key iterables, static `dict.remove`
  bool-result facts, dynamic disjoint-key `dict.remove` false-result/no-op facts,
  dynamic disjoint-key `dict.pop` default-result/no-op facts and no-default
  missing-key diagnostics, dynamic possible-match `dict.pop` / `dict.remove`
  dynamic-remove marker facts for disjoint static keys and membership trivalence,
  dynamic-remove-aware `dict.items()` pair membership,
  dynamic-remove-aware `dict.values()` membership,
  dynamic-remove-aware dict view iteration fallback,
  dynamic-remove-aware `dict.popitem()` side effects for broad and exact
  maybe-absent tail entries,
  dynamic key-type-filtered
  direct `dict` index reads and `dict.get` / `dict.pop` / `dict.setdefault`
  result values without joining defaults when static key presence is definite,
  dynamic disjoint-key `dict.get` default/`NoneType`
  facts, direct dict / `dict.keys()` membership false facts, `.contains(value=...)`
  keyword membership false facts, dynamic disjoint-value `dict.values()`
  membership false facts, dynamic disjoint-pair `dict.items()` membership false
  facts, and static `dict.popitem`
  tuple/result-removal facts; explicit empty list/set/dict literals can
  be checked against declared container annotations; built-in call/method keyword
  calls for modeled ordinary built-ins and string/list/dict/set/range/tuple
  methods share the same static folding, region effect, and container mutation
  write-back paths; list/dict/set `copy()` preserve shallow element
  lifetime/region risks across the fresh container identity,
  list/set/dict constructors, including `list(...)` over preserved list prefixes,
  and list/ilist slice results preserve declared storage and static facts while allocating a fresh abstract container identity,
  and `ilist.copy()` returns a fresh mutable `list[T]` with static facts,
  while dynamic `**kwargs` expansion supports both statically known string-key
  dict shapes and unknown-shape `dict[str, T]` values using declared
  key/value storage in conservative
  target-aware calls; dynamic list/dict index reads and direct dict membership use declared storage when
  no static key/index fact is decisive; common mutation/access methods plus
  indexed assignment checks are implemented; list/tuple direct slice
  access, saved slice values and `slice(...)` calls used as indexes, and list
  slice assignment are implemented, with static list/tuple slice access and list
  slice assignment preserving element facts, tuple runtime constants, and
  zero-step application diagnostics while clearing facts for runtime extended-slice
  length checks for downstream inference/lifetime validation; precise
  static container mutations and deterministic dynamic `clear()` calls recompute
  element lifetime/region facts so removed entries do not leave stale escape
  diagnostics, while dynamic/unknown
  mutations conservatively retain possible element lifetime risks, including
  dynamic index reads, dynamic dict `get` / `pop` / `popitem` / `setdefault` reads, and
  value-carrying `for` iteration after such writes, including tuple-target
  distribution for `dict.items()` / `enumerate(...)`; string startswith/endswith,
  find/rfind/index/rindex/count with optional start/end bounds, replace with
  optional count, lower/upper/casefold/capitalize/title/swapcase,
  center/ljust/rjust with static fill-character diagnostics, zfill, expandtabs,
  strip/lstrip/rstrip, removeprefix/removesuffix,
  split/rsplit with optional maxsplit and static empty-separator diagnostics,
  splitlines with optional keepends, partition/rpartition with static empty-separator diagnostics, string predicates
  (`isascii`, `isalnum`, `isalpha`, `isdecimal`, `isdigit`, `isnumeric`,
  `isspace`, `islower`, `isupper`, `isidentifier`, `isprintable`, `istitle`),
  join, byte_at, byte_slice, codepoint_at,
  codepoint_len, and grapheme_len have type/arity checks plus
  static constant/list facts where inputs are known; `len(str)` folds to UTF-8
  byte length rather than Unicode scalar count. Grapheme constant folding is
  deliberately limited to ASCII/CRLF cases so TypeFlow does not diverge from the
  compiler runtime's full Unicode grapheme implementation;
  dict keys/values/items have saved view typing for iteration, `len`, and
  membership, including disjoint-false pruning for dynamic `dict.items()`
  candidates whose whole `tuple[K, V]` storage cannot match any static item;
  dict view lifetime facts distinguish `keys()` from value-carrying
  `values()` / `items()` views; static `len(...)` facts feed branch pruning, but
  complete Cy built-in container API coverage is not yet implemented.
- Sequence protocol:
  `len(obj)`, direct `obj[index]`, slice-index `obj[a:b:c]`, `for`,
  `enumerate`, `iter`, and membership inference are implemented for classes
  with `__len__` / `__getitem__`; `len(obj)` applies `__len__` summary effects
  and StopIteration pruning/prefix effects filtered to raising-capable
  candidates, `abs(obj)` applies class `__abs__` summary effects on normal
  statement paths and raising-candidate-only StopIteration prefix/break paths,
  while `obj[index]` applies `__getitem__` summary effects and
  StopIteration pruning/prefix effects filtered to raising-capable candidates,
  including receiver-before-index statement effects for split applicability;
  sequence-protocol `__setitem__` assignment checks and effects, including
  StopIteration pruning/prefix effects filtered to raising-capable candidates,
  `__getitem__ -> ref[T]` lvalue fallback write-back to caller lvalues,
  including precise caller-slot recovery
  for statically known dynamic index parameters, while keeping getter-raise
  StopIteration prefix paths write-free, ref-like receiver protocol dispatch,
  and iterator protocol
  `__iter__` / `__next__` element inference are implemented. `StopIteration`
  raised directly inside `for` bodies is lowered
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
