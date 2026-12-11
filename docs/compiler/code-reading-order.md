> **Language**: **English** · [简体中文](code-reading-order.zh-CN.md)

# Cy Compiler Code Reading Order

This guide takes you from zero context to being able to modify mainline Cy compiler code. Do not read directories in alphabetical order; first trace one working compilation path end to end, then fill in specialized subsystems.

After each section, run a minimal `.cy` example through `python -m cyc.main ir examples/hello.cy` or the corresponding test suite. Because the implementation spans many layers, tracing source -> HIR -> MIR -> LLVM IR together prevents fragmented understanding.

## 0. Establish Language Semantic Boundaries First

Start by reading:

- [`docs/language/grammar.md`](../language/grammar.md)
- [`docs/compiler/architecture.md`](architecture.md)
- [`docs/compiler/pipeline.md`](pipeline.md)

Keep these anti-regression rules in mind:

- `A | B` in storage type positions (variables, fields, return values, container elements) means `variant[A, B]`; in function parameters and generic constraints it is a static union constraint.
- `class C(A, B, ...)` has full multi-base inheritance semantics and must not regress to the older "one class + multiple protocols" model.
- Reference-capturing closures are allowed to escape; lifetime safety is the user's responsibility.
- The exception mainline targets zero-cost EH; legacy hidden explicit state may exist only at explicitly marked unsupported/inventory boundaries and must never become a default fallback again.

Read this section before diving into code so implementation details are not mistaken for language design.

## 1. Trace from CLI Entry to Compiler Entry

Read:

- `cyc/main.py`
- `cyc/support.py`
- `cyc/compiler.py`

Reading goals:

- Understand how the `run`, `build`, and `ir` CLI paths share argument parsing.
- Locate `compile_file()` and treat it as the master index for all subsequent reading.
- Identify the stage boundaries inside `compile_file()`: semantic HIR, post-inference HIR, MIR lowering, LLVM codegen, and optimization.
- Follow one JIT execution path in `cyc/support.py`: how main IR links with support IR and executes via llvmlite.

Recommended jump sequence:

```text
cyc.main.main()
  -> run_file() / build_file() / emit ir
  -> cyc.compiler.compile_file()
  -> cyc.support.link_support_into_module()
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

## 3. Module Loading, Builtins, and Imports

Read:

- `cyc/hir/modules.py`
- `cyc/hir/module_imports.py`
- `cyc/hir/module_dependencies.py`
- `builtins/print.cy`
- `builtins/range.cy`

Reading goals:

- Understand why `load_semantic_hir()` builds HIR first, then injects builtins, `__name__`, and entrypoint declarations.
- See how recursive imports use a shared `compiled` cache to avoid cyclic loading.
- Distinguish the entrypoint module from imported modules: the entrypoint injects `__name__ = "__main__"`, while imported modules do not execute their own `main`.
- Understand why import dependency metadata continues to be consumed during MIR and codegen.

## 4. HIR Semantic Analysis Mainline

Read:

- `cyc/hir/semantic_analysis/__init__.py`
- `cyc/hir/semantic_analysis/name_resolution.py`
- `cyc/hir/semantic_analysis/type_inference.py`
- `cyc/hir/semantic_analysis/call_resolution.py`
- `cyc/hir/semantic_analysis/statements.py`
- `cyc/hir/semantic_analysis/expressions.py`
- `cyc/hir/semantic_analysis/classes.py`

Reading goals:

- Understand the responsibility boundary between `NameResolver` and `TypeInferrer`: the former binds names, while the latter determines types and checks compatibility.
- Trace variable declarations, function calls, method calls, class construction, `variant` boxing, and `isinstance` narrowing.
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

- `cyc/hir/semantic_analysis/const_eval.py`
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

- Understand that primitive operations are not ad-hoc special cases scattered through MIR, but resolved through the grounding registry to runtime or inline targets.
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

Reading goals:

- Understand `MirModule`, `MirFunction`, `MirBasicBlock`, `MirInstr`, and `Opcode`.
- Inspect `MirLowerer`'s mixin composition: `lower.py` acts as the dispatch hub while feature semantics live in focused mixins.
- Trace a single function through parameter lowering, local variable slots, expression temporaries, and return cleanup.
- Understand how HIR-resolved metadata is consumed; MIR should not re-guess overloads or typing rules.

## 8. Feature-Specific MIR Subsystems

Read as needed:

- Containers: there is no single `cyc/mir/containers*` module; container logic is split across list/dict/set/tuple/array mixins and codegen helpers. Start with `cyc/mir/list_*`, `dict_*`, `tuple_*`, and `array_*`.
- References: `cyc/mir/lvalues.py` and `cyc/mir/refs.py`, with related semantics appearing across expression and lvalue helpers.
- Variants: `cyc/mir/variants.py`, `cyc/codegen/variant.py`.
- Match and narrowing: `cyc/mir/match_control_flow.py`, `cyc/mir/match_pattern_lowering.py`, `cyc/hir/match_narrowing.py`.
- Class and object lifecycle: `cyc/mir/constructors.py`, `cyc/mir/class_assign.py`, `cyc/codegen/classes.py`, `cyc/codegen/objects.py`.
- Callable clean ABI: `cyc/mir/callable_storage_abi.py`, `cyc/codegen/callable_storage_meta.py`.
- Exceptions: `cyc/mir/exceptions.py`, `cyc/mir/exception_abi.py`, `cyc/mir/exception_context.py`, `cyc/codegen/eh.py`, [`docs/research/exception-handling-report.tex`](../research/exception-handling-report.tex).

Reading goals:

- Do not try to read every subsystem at once. Pick one syntax example and trace it end to end from HIR -> MIR -> LLVM.
- Feature code often contains both the migrated mainline and anti-regression boundaries; check the corresponding design docs under `docs/` before reading.

## 9. LLVM Codegen

Read:

- `cyc/codegen/llvm_gen.py`
- `cyc/codegen/types.py`
- `cyc/codegen/functions.py`
- `cyc/codegen/calls.py`
- `cyc/codegen/memory.py`
- `cyc/codegen/classes.py`
- `cyc/codegen/containers.py`
- `cyc/codegen/eh.py`

Reading goals:

- Understand how MIR opcodes map to llvmlite IR builder calls.
- Focus on type lowering, function declaration/definition, `call`/`invoke`, `alloca`/`load`/`store`, and struct layout.
- On exception paths, distinguish normal `call`, `invoke`, `landingpad`, `cleanup`, and `resume`.
- On container paths, distinguish compiler-generated element cleanup/copy callbacks from support runtime raw-buffer operations.

## 10. Optimization, Support, and Testing

Read:

- `cyc/optimization.py`
- `cyc/support.py`
- `tools/audit_exception_abi_residuals.py`
- `tools/compiler_runtime_optimization_gate.py`
- `tests/unit/*`
- `tests/integration/*`

Reading goals:

- Understand the residual checks enforced after O1/O2/O3 (for example, no leftover inline primitive calls).
- Understand support IR generation, caching, linking, and the JIT vs. build paths.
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
8. `web/examples/advanced/variants.cy`: explicit storage variants and narrowing.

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
- For container or class value changes, verify all five lifecycle paths: copy, destroy, assignment, return, and exception cleanup.
- Finish by running the narrowest relevant tests, followed by audit tests covering residuals and gates.
