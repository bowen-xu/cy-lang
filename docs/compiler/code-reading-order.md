> **Language**: **English** · [简体中文](code-reading-order.zh-CN.md)

# Cy Compiler Code Reading Order

This guide takes you from zero context to being able to modify mainline Cy compiler code. Do not read directories in alphabetical order; first trace one working compilation path end to end, then fill in specialized subsystems.

After each section, run a minimal `.cy` example through `python -m cyc.main ir examples/hello.cy` or the corresponding test suite. Because the implementation spans many layers, tracing source -> HIR -> MIR -> LLVM IR together prevents fragmented understanding.

## 0. Establish Language Semantic Boundaries First

Start by reading:

- [`docs/language/grammar.md`](../language/grammar.md)
- [`docs/compiler/architecture.md`](architecture.md)
- [`docs/compiler/pipeline.md`](pipeline.md)
- [`docs/compiler/cylib-and-stdlib.md`](cylib-and-stdlib.md)

Keep these anti-regression rules in mind:

- `A | B` in storage type positions (variables, fields, return values, container elements) means `variant[A, B]`; in function parameters and generic constraints it is a static union constraint.
- `class C(A, B, ...)` has full multi-base inheritance semantics and must not regress to the older "one class + multiple protocols" model.
- Reference-capturing closures are allowed to escape; lifetime safety is the user's responsibility.
- The exception mainline targets zero-cost EH; legacy hidden explicit state may exist only at explicitly marked unsupported/inventory boundaries and must never become a default fallback again.
- `slice`, `str`, `list[T]`, `dict[K, V]`, `set[T]`, views, and iterators live in `stdlib/std.cylib` as ordinary Cy classes built on container-neutral primitives (`sizeof[T]`, `alignof[T]`, `ptr[T]`, `ptr_init[T]`, `ptr_destroy[T]`, `type_desc[T]`), with no compiler-internal HIR container or primitive-string type nodes (`ilist[T]` is represented via `HirParam.literal_list_only` on `list[T]`, and language-core array/tuple iterators use first-class `HirArrayIteratorType` and `HirTupleIteratorType`).

Read this section before diving into code so implementation details are not mistaken for language design.

## 1. Trace from CLI Entry to Compiler Entry

Read:

- `cyc/main.py`
- `cyc/main_options.py`
- `cyc/main_cache.py` & `cyc/cache/`
- `cyc/compilation_inputs.py`
- `cyc/cylib/cli.py`
- `cyc/cylib/link_plan.py`
- `cyc/support.py`
- `cyc/jit_backend.py`
- `cyc/compiler.py`

Reading goals:

- Understand how `run`, `build` (including `--emit cylib`, `--cylib-linkage`, `--cylib-dynamic`, and `--no-std`), `ir`, `inspect`, `lljit-status`, and `cache` share argument parsing and dispatch.
- Follow the build driver: how `build_file()` / `run_file()` consult a build stamp before compiling, where the compiler reports consumed inputs (`input_sink`), and what makes a stamp stale. The check runs before the compiler and linker are imported, which is what keeps an up-to-date build fast.
- Locate `compile_file()` and treat it as the master index for all subsequent reading.
- Identify the stage boundaries inside `compile_file()`: semantic HIR (including `std` prelude), post-inference HIR, MIR lowering, LLVM codegen, and optimization.
- Follow one JIT execution path in `cyc/support.py` and `cyc/jit_backend.py`: how main IR links with `std.cylib` / dependency provider IRs via `lljit.link_ir_modules()`, validates native runtime symbols, opens dynamic `.cylib`/`.cyd` images if any, and executes via native ORC LLJIT.

Recommended jump sequence:

```text
cyc.main.main()
  -> run_file() / build_file() / emit_ir() / run_inspect()
  -> discover_cylib_link_plan()
  -> cyc.compiler.compile_file()
  -> cyc.support.link_support_into_module()
  -> cyc.support.execute_linked_ir() / cyc.support_artifacts.*
```

## 2. Frontend: How Source Becomes HIR

Read:

- `cyc/grammar/definition/Cy.g4`
- `cyc/grammar/definition/CyLexerBase.py`
- `cyc/grammar/lexer.py`
- `cyc/hir/nodes.py`
- `cyc/hir/builder.py`

Reading goals:

- In `Cy.g4`, start with `module`, `stmt`, `expr`, and `type_expr`, then review extensions such as `class`, `match`, and `try`.
- Understand the HIR data structures in `nodes.py` before reading all visitor methods in `builder.py`.
- Trace a simple statement in `builder.py`, such as `x: int64 = 1 + 2`, to see how the CST translates into `HirVarDecl`, `HirBinOp`, and `HirPrimitiveType`.

Recommended jump sequence:

```text
parse(source)
  -> HirBuilder.visit(...)
  -> HirModule / HirFunction / HirClass / HirExpression nodes
```

## 3. Module Loading, Stdlib Prelude, Builtins, and `.cylib` Imports

Read:

- `cyc/hir/modules.py`
- `cyc/hir/std_prelude.py`
- `cyc/hir/hir_artifact_cache.py`
- `cyc/hir/location_pickle.py`
- `cyc/hir/module_imports.py`
- `cyc/hir/module_dependencies.py`
- `cyc/recursion_limit.py`
- `cyc/cylib/loader.py`
- `builtins/print.cy`
- `builtins/range.cy`
- `stdlib/std.cy` & `stdlib/std.cyi`

Reading goals:

- Understand why `load_semantic_hir()` builds HIR first, then injects `stdlib/std.cylib` prelude declarations (unless `--no-std`), builtins, `__name__`, and entrypoint declarations.
- See where a process gets the declarations of the prelude and of the builtins from: the first process of a compiler derives them from the files it ships with and stores them under the cache root, and every later one loads them. Each prelude declaration is stored as bytes of its own, and every module loads its own copies from those bytes, because name binding and type inference annotate nodes in place; the copies share their source locations.
- See how `.cylib` imports are cryptographically verified and rematerialized from the archive's `template` section (never reading `.cyi`), while `remap_hir_provenance_to_cyi()` rewrites HIR `SourceSpan`s to the sibling `.cyi` for LSP navigation.
- See how recursive imports use a shared `compiled` cache to avoid cyclic loading.
- See where the loader asks for interpreter recursion headroom: building HIR, loading a module, and compiling a file each raise the recursion limit of the whole process, because their traversals recurse with the shape of the program. It is headroom, not a fix (see *Process-Wide State: Recursion Headroom* in [`architecture.md`](architecture.md)).
- Distinguish the entrypoint module from imported modules: the entrypoint injects `__name__ = "__main__"`, while imported modules do not execute their own `main`.
- Understand why import dependency metadata continues to be consumed during MIR and codegen.

## 4. HIR Semantic Analysis Mainline

Read:

- `cyc/hir/semantic_analysis/__init__.py`
- `cyc/hir/semantic_analysis/name_resolution.py`
- `cyc/hir/semantic_analysis/type_inference.py`
- `cyc/hir/call_resolution.py`
- `cyc/hir/semantic_analysis/calls.py`
- `cyc/hir/semantic_analysis/statements.py`
- `cyc/hir/semantic_analysis/expressions.py`
- `cyc/hir/semantic_analysis/classes.py`
- `cyc/hir/semantic_analysis/ptr_generic_intrinsics.py`
- `cyc/hir/semantic_analysis/protocol_sequence_iterators.py`

Reading goals:

- Understand the responsibility boundary between `NameResolver` and `TypeInferrer`: the former binds names, while the latter determines types and checks compatibility.
- Trace variable declarations, function calls, method calls, class construction, `variant` boxing, `isinstance` narrowing, container-neutral pointer/layout intrinsics (`sizeof[T]`, `alignof[T]`, `ptr[T]`, `ptr_init[T]`, `ptr_destroy[T]`, `type_desc[T]`), and generic class protocols (`__len__`, `__contains__`, `Hashable`, `__for_iter__`/`__next_opt__`).
- For every `resolved_*` field you encounter, check where MIR lowering consumes it.

Recommended jump sequence:

```text
HirNameRef / HirCall / HirMethodCall
  -> name resolution sets binding/resolved target
  -> type inference sets resolved_type/resolved_call/resolved_func
  -> MIR lowering trusts these resolved fields
```

## 5. Post-Inference Passes

Read:

- `cyc/hir/const_eval.py`
- `cyc/hir/semantic_analysis/monomorphize.py`
- `cyc/hir/type_identity.py`
- `cyc/hir/exception_effects.py`
- `cyc/hir/symbol_identity.py`
- `typeflow/cy_bridge.py`
- `typeflow/reporting.py`

Reading goals:

- Understand why `ConstEvaluator` runs once semantic information is largely available.
- Understand how `Monomorphizer` instantiates generics, default arguments, `*args`, and builtin `print` into lowerable HIR.
- Understand how semantic/storage type keys, exception effects, and symbol capabilities propagate across HIR, MIR, and codegen.
- Note that Fibonacci source-shape rewrites have been removed; optimization is verified by the O1/O2/O3 backend gate.
- Understand that the TypeFlow return gate is an optional audit/execution gate rather than a replacement for the mainline type system.

## 6. Grounding and Primitive Support

Read:

- `cyc/grounding/grounded.py`
- `cyc/grounding/grounding_space.py`
- `cyc/grounding/primitive_types.py`
- `generate_basictype_ops.py`
- `cyc/codegen/inline_builtins.py`
- `support/basic_types.cpp`
- `support/_print.cpp`

Reading goals:

- Understand that primitive operations are not ad-hoc special cases scattered through MIR, but resolved through the grounding registry to runtime or inline targets (`PRIMITIVE_TYPES` covers only machine scalars—`int8`..`uint64`, `float32`, `float64`, `bool`, and `NoneType`—while `str` is an ordinary `stdlib/std.cylib` class).
- When changing primitive operation rules, update the generator and registry rather than hand-patching generated entries.
- Distinguish external support functions from internal always-inline primitive bodies.

## 7. MIR Data Structures and Lowering Dispatch

Read:

- `cyc/mir/ir.py`
- `cyc/mir/lower.py`
- `cyc/mir/functions.py`
- `cyc/mir/expressions.py`
- `cyc/mir/expression_calls.py`
- `cyc/mir/assignments.py`
- `cyc/mir/control_flow.py`
- `cyc/mir/lifetimes.py`
- `cyc/mir/cleanup.py`
- `cyc/mir/function_module_orchestration.py`
- `cyc/mir/prelude_definition_demand.py`
- `cyc/mir/mir_references.py`

Reading goals:

- Understand `MirModule`, `MirFunction`, `MirBasicBlock`, `MirInstr`, and `Opcode`.
- Inspect `MirLowerer`'s mixin composition: `lower.py` acts as the dispatch hub while feature semantics live in focused mixins.
- Trace a single function through parameter lowering, local variable slots, expression temporaries, and return cleanup.
- Understand how HIR-resolved metadata is consumed; MIR should not re-guess overloads or typing rules.
- See which definitions a module ends up with: `MirModuleLoweringOrchestrator.run()` lowers the declarations, the function values and the lifecycle functions, then asks `PreludeDefinitionDemand.resolve()` for the prelude definitions that MIR refers to. `MirReferenceScanner` is the one place that decides what a lowered function refers to; the methods codegen resolves from a type and the methods a `vref` witness table can call are the exceptions `PreludeDefinitionDemand` has to know about.

## 8. Feature-Specific MIR Subsystems

Read as needed:

- Standard library containers & container-neutral primitives: `slice`, `str`, `list[T]`, `dict[K, V]`, `set[T]`, views, and iterators are implemented in `stdlib/*.cy` (`raw_containers.cy`, `iterators.cy`, `list.cy`, `dict.cy`, `set.cy`, `str.cy`, `slice.cy`) and packaged into `stdlib/std.cylib`; compiler-side support consists of `cyc/mir/ptr_primitives.py`, `cyc/mir/std_container_literals.py`, `cyc/mir/iterator_loops.py`, `cyc/codegen/ptr_primitives_codegen.py`, and `cyc/codegen/type_descriptor_codegen.py`. Language-core aggregates live in `cyc/mir/tuples.py`, `cyc/mir/tuple_*`, and `cyc/mir/array_*`.
- References: `cyc/mir/lvalues.py`, `cyc/mir/ref_owner_tracking.py`, and `cyc/mir/assignment_destructure_and_refs.py`, with related semantics appearing across expression and lvalue helpers.
- Variants: `cyc/mir/variants.py`, `cyc/codegen/variant.py`.
- Match and narrowing: `cyc/mir/match_control_flow.py`, `cyc/mir/match_pattern_lowering.py`, `cyc/hir/match_narrowing.py`.
- Class and object lifecycle: `cyc/mir/constructors.py`, `cyc/mir/class_assign.py`, `cyc/codegen/classes.py`, `cyc/codegen/objects.py`.
- Callable clean ABI: `cyc/mir/callable_storage_abi.py`, `cyc/codegen/callable_storage_meta.py` (orthogonal recursive `CallableStorageAbi` constructors—`callable`, `ref`, `array`, `tuple`, `variant`, and cycle-guarded `HirClass` `fields`—covering both stdlib containers and user generic classes uniformly). `CallableStorageAbiResolver` in the same module memoizes the ABI of a type for lowering and codegen; `cyc/mir/runtime_vref_targets.py` holds the walk that finds the vref targets a type mentions and its per-class-table resolver; `cyc/mir/walk_class_entries.py` holds the answer both walks keep for a class they entered, for every path that reaches none of the classes its walk came to.
- Exceptions: `cyc/mir/exceptions.py`, `cyc/mir/exception_abi.py`, `cyc/mir/exception_context.py`, `cyc/codegen/eh.py`, [`docs/research/exception-handling-report.tex`](../research/exception-handling-report.tex).

Reading goals:

- Do not try to read every subsystem at once. Pick one syntax example and trace it end to end from HIR -> MIR -> LLVM.
- Feature code often contains both the migrated mainline and anti-regression boundaries; check the corresponding design docs under `docs/` before reading.

## 9. LLVM Codegen

Read:

- `cyc/codegen/llvm_gen.py`
- `cyc/codegen/native_ir_provider.py`
- `cyc/codegen/types.py`
- `cyc/codegen/functions.py`
- `cyc/codegen/calls.py`
- `cyc/codegen/memory.py`
- `cyc/codegen/classes.py`
- `cyc/codegen/ptr_primitives_codegen.py`
- `cyc/codegen/type_descriptor_codegen.py`
- `cyc/codegen/debug_info_types.py`
- `cyc/codegen/eh.py`

Reading goals:

- Understand how MIR opcodes map to LLVM IR through the pluggable IR provider (`native_ir_provider.py`).
- Focus on type lowering, function declaration/definition, `call`/`invoke`, `alloca`/`load`/`store`, and struct layout.
- On exception paths, distinguish normal `call`, `invoke`, `landingpad`, `cleanup`, and `resume`.
- On generic container paths, distinguish `type_desc[T]()` 48-byte descriptors (`__std_typedesc_*` / `__std_td_*`) emitted by `type_descriptor_codegen.py` from precompiled `@interface` `std_raw_*` cores in `stdlib/std.cylib`.

## 10. Optimization, `.cylib` / `.cyd`, Support, and Testing

Read:

- `cyc/optimization.py`
- `cyc/support.py`
- `cyc/support_runtime_policy.py`
- `cyc/jit_backend.py`
- `cyc/build_backend.py`
- `cyc/cache/` (`compiler_identity.py`, `linked_libraries.py`, `target_stamp.py`, `target_store.py`, `build_target.py`, `dependency_target.py`), `cyc/compiler_identity.py` & `cyc/cache_root.py`
- `cyc/atomic_file.py` (the one writer that publishes a cache entry, a library archive, or a generated source file by replacing the file in a single step)
- `cyc/cylib/` (`container.py`, `archive.py`, `builder.py`, `cyi_exporter.py`, `cyd_cache.py`, `forced_truncation.py`, `link_plan.py`)
- `tools/build_stdlib.py`
- `tools/audit_exception_abi_residuals.py`
- `tools/compiler_runtime_optimization_gate.py`
- `tests/unit/*`
- `tests/integration/*`

Reading goals:

- Understand the residual checks enforced after O1/O2/O3 (for example, no leftover inline primitive calls).
- Understand native `lljit` runtime symbol validation, `stdlib/std.cylib` on-demand linking, `.cyd` incremental caching and convergence, and in-process native build linking.
- Locate integration tests for each language feature and use them to verify design boundaries.

## 11. Recommended Hands-On Trace Sequence

Trace these examples from simplest to most complex:

1. `examples/hello.cy`: entrypoint, `print`, support linking.
2. `examples/arith.cy`: primitive grounding, MIR `call`, inline primitives.
3. `examples/ifelse.cy` and `examples/for.cy`: control-flow blocks and branches.
4. `examples/class.cy`: class fields, constructors, method calls, RAII cleanup.
5. `examples/ref.cy`: `ref` / `cref` lvalues and pointer views.
6. `examples/try.cy`: zero-cost exception path.
7. `examples/overload.cy`: overload resolution and monomorphization.
8. `examples/advanced/variants.cy` in the standalone `cy-lang-web` repository (the former `web/` directory): explicit storage variants and narrowing.

Ask the same set of questions for every example:

- Which HIR nodes does the parser/builder produce?
- Which names does `NameResolver` bind?
- Which `resolved_type` / `resolved_*` fields does `TypeInferrer` populate?
- Does `Monomorphizer` synthesize new functions?
- Which basic blocks, cleanups, and `call`/`invoke` instructions appear in MIR?
- Do the expected support symbols, inline bodies, or EH blocks appear in LLVM IR?
- Which tests lock in this behavior?

## 12. Pre-Edit Checklist

- Confirm whether your change belongs in language semantics, HIR semantics, MIR lowering, LLVM codegen, runtime support, or test/audit gates.
- For syntax changes, update `Cy.g4` first, then update the HIR builder and semantic analysis.
- For typing rule changes, have HIR produce explicit resolved metadata for MIR/codegen to consume rather than re-guessing in the backend.
- For primitive changes, inspect the grounding registry and generator first.
- For exception or callable ABI changes, review the relevant design docs and residual audits; never reintroduce legacy hidden-state fallbacks.
- For standard library changes (`slice`, `str`, `list`, `dict`, `set`, views, iterators), edit `stdlib/*.cy` and regenerate `stdlib/std.cylib` + `stdlib/std.cyi` via `python tools/build_stdlib.py` (never hand-edit `.cyi`).
- For container or class value changes, verify all five lifecycle paths: copy, destroy, assignment, return, and exception cleanup.
- Finish by running the narrowest relevant tests, followed by audit tests covering residuals and gates.
