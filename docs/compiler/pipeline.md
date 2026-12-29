> **Language**: **English** · [简体中文](pipeline.zh-CN.md)

Below are the primary code paths to read and modify, organized along the compilation pipeline. For a structured learning sequence, see [`code-reading-order.md`](code-reading-order.md); for `.cylib` packaging, `.cyd` incremental dynamic caches, and `stdlib/std.cylib` decoupling, see [`cylib-and-stdlib.md`](cylib-and-stdlib.md); this document serves as a pipeline quick reference.

**Main Entry Points**
- `cyc/main.py` & `cyc/main_options.py`: CLI subcommands (`run`, `build`, `ir`, `inspect`, `lljit-status`, `cache`) and shared flags (`-O0`..`-O3`, `-g`, `--typeflow-return-gate`, `--cylib-dynamic MODULE`, `--no-std`, `--force-build`)
- `cyc/cylib/cli.py` & `cyc/cylib/link_plan.py`: `build --emit cylib [--cylib-linkage static|dynamic]`, `inspect [--json | --emit-cyi | --check-cyi]`, and `.cylib` / `.cyd` link planning
- `cyc/compiler.py`: `compile_file(filepath)` and `compile_file_with_debug_manifest(filepath)`
- `cyc/support.py` & `cyc/jit_backend.py`: `link_support_into_module(main_ir)` and `execute_linked_ir(ir_str, module_name)` (ORC LLJIT)
- `cyc/support_artifacts.py` & `cyc/build_backend.py`: in-process native object emission and linking (`executable`, `object`, `static-archive`, `shared-library`, `cylib`)
- `cyc/compilation_inputs.py` & `cyc/cache/` with `cyc/main_cache.py`: the consumed-input report and the target-level build driver; `cy build` / `cy run` skip a target whose build stamp still matches (see [`caching.md`](caching.md))

Core flow:

```text
python -m cyc.main run [--cylib-dynamic MODULE] [--no-std] examples/arith.cy
  -> cyc.main.run_file()
  -> discover_cylib_link_plan()
  -> compile_file()
     -> load_semantic_hir()
        -> parse() -> HirBuilder
        -> inject_std_prelude() (stdlib/std.cylib) + inject_builtin_declarations() + imports
        -> NameResolver -> TypeInferrer -> ConstEvaluator
     -> Monomorphizer -> NameResolver -> TypeInferrer
     -> MirLowerer (within forced_dynamic_session when --cylib-dynamic is active)
     -> LLVMCodeGen -> optimize_ir()
  -> link_support_into_module() (std.cylib provider IR + interface ABI + lljit.link_ir_modules())
  -> CylibLinkPlan.bind_jit_lifecycle() + load_dynamic_images() (dynamic .cylib / .cyd)
  -> execute_linked_ir() (lljit native ORC LLJIT + zero-cost EH)
```

Library packaging and inspection CLI shortcuts:

```bash
./cy build --emit cylib [--cylib-linkage static|dynamic] [--cylib-dynamic MODULE] [--no-std] foo.cy [-o foo.cylib]
./cy inspect foo.cylib [--json]
./cy inspect --emit-cyi foo.cylib [-o out.cyi]
./cy inspect --check-cyi foo.cyi foo.cylib
```

**Frontend**
- `cyc/grammar/definition/Cy.g4`
- `cyc/grammar/definition/CyLexerBase.py`
- `cyc/grammar/antlr/*`
- `cyc/grammar/lexer.py`
- `cyc/hir/builder.py`
- `cyc/hir/nodes.py`

Key places to read:

- `Cy.g4`: grammar rules including `expr`, `arith`, `term`, `unary`, and `literal`.
- `cyc/grammar/lexer.py`: parses source text into an ANTLR CST.
- `HirBuilder`: translates ANTLR CST into HIR.
- `HirBinOp` / `HirUnaryOp` / `HirCall` / `HirLiteral`: core HIR expression nodes.

Negative literal folding lives in:

```python
cyc/hir/builder.py
def visitUnary(...)
```

`-16` is folded into `HirLiteral(value=-16, kind='int')` rather than `HirUnaryOp('-', 16)`.

**HIR Semantic Analysis**
- `cyc/hir/modules.py` & `cyc/hir/std_prelude.py` (prelude loading from `stdlib/std.cylib` and `.cylib` import rematerialization)
- `cyc/hir/semantic_analysis/__init__.py`
- `cyc/hir/semantic_analysis/monomorphize.py`
- `cyc/hir/semantic_analysis/ptr_generic_intrinsics.py` & `ptr_intrinsic_calls.py`
- `cyc/hir/semantic_analysis/protocol_sequence_iterators.py`
- `cyc/hir/const_eval.py`
- `cyc/hir/type_identity.py`
- `cyc/hir/exception_effects.py`
- `cyc/hir/symbol_identity.py`

Key symbols to read:

```python
NameResolver
TypeInferrer
TypeInferrer._infer_expr()
TypeInferrer._binop_type()
TypeInferrer._primitive_method_target()
TypeInferrer._grounded_call_type()
```

Primitive arithmetic type inference lives in:

```python
TypeInferrer._binop_type()
```

Logic:

```text
HirBinOp('+', left, right)
  -> infer left/right types
  -> if primitive + primitive
  -> map operator to magic function name
  -> query GroundingSpace.primitive_method_function(...)
  -> use GroundedFunction.return_type as the expression type
```

Operator-to-magic-function mapping:

```python
'+': '__add__'
'-': '__sub__'
'*': '__mul__'
'//': '__truncdiv__'
'/': '__div__'
```

Post-inference no longer contains an HIR rewrite targeting Fibonacci source shapes. Adjacent base cases are left directly to LLVM O1/O2/O3; `tests/unit/test_fibonacci_backend_optimization.py` verifies that all three gate levels produce an unsigned `n < 2` hot path, keeping benchmark-specific patterns out of the language frontend.

Cross-stage contracts are centered on three models: `CanonicalTypeKey` provides semantic and storage ABI identity, `ExceptionEffectSummary` uniformly describes unwind, cleanup, payload, and dynamic-call effects, and `FunctionSymbolIdentity` explicitly propagates source name, owner, origin module, instance kind, and capabilities. MIR and codegen consume this metadata instead of reverse-engineering semantics from `repr(type)` or final mangled spellings.

Per-type memo tables are keyed by `structural_type_key()` from the same module: plain tuples that are equal for structurally equal types. That is what a walk can rely on, because type nodes are unhashable and one type is usually many equal objects (every generic instance owns copies of its type arguments). The modules a root reaches through its imports are resolved before inference starts; `TypeInferenceModuleSession.reachable_modules` collects them once per inference pass, because every class inference looks the origin module up there and module preparation asks for every pair of classes.

**Print**
- `builtins/print.cy`
- `cyc/hir/modules.py` & `cyc/hir/module_load_setup.py`
- `cyc/hir/semantic_analysis/monomorphize.py`
- `cyc/mir/lower.py`
- `cyc/grounding/grounding_space.py`
- `support/_print.cpp`
- `support/basic_types.cpp`

`print` is a regular Cy builtin rather than a MIR special case.

Flow:

```text
compile_file()
  -> load_semantic_hir()
  -> inject_builtin_declarations() (builtins/print.cy)
  -> Monomorphizer
  -> statically expand print(...) into a varargs instance tagged with VARIADIC_PRINT capability
  -> MirLowerer lowers the function call normally
  -> print__va_* internally calls _print and x.__str__()
```

`_print` visibility is configured in:

```python
cyc/grounding/grounding_space.py
MODULE_FUNCTIONS = {
    "print": {
        "_print": GroundedFunction(...)
    }
}
```

The base `print` builtin receives this visibility via provenance; varargs instances explicitly inherit it through `FunctionSymbolIdentity.grounding_module="print"` without parsing instance names.

Scalar primitive `__str__` entries live in `cyc/grounding/primitive_types.py` (with `"str"` return types resolving to `std.str`), while `str.__str__` is an ordinary method on `std.str` in `stdlib/std.cylib`.

Support implementations live in:

```cpp
support/basic_types.cpp
_int8_to_str(...) .. _int64_to_str(...)
_uint8_to_str(...) .. _uint64_to_str(...)
_float32_to_str(...) / _float64_to_str(...)
_bool_to_str(...)
```

The underlying output function lives in `support/_print.cpp` (`_print`), accepting the 16-byte `{ptr, len}` string ABI struct layout matching `std.str`.

**Grounding**
- `cyc/grounding/grounded.py`
- `cyc/grounding/grounding_space.py`
- `cyc/grounding/primitive_types.py`
- `generate_basictype_ops.py`
- `support/basic_types.hpp`
- `support/basic_types.cpp`
- `cyc/codegen/inline_builtins.py`

Data structures:

```python
GroundedFunction
GroundedPrimitiveType
GroundingSpace
```

Key entry points:

```python
GroundingSpace.function(...)
GroundingSpace.primitive_method(...)
GroundingSpace.primitive_method_function(...)
all_grounded_functions()
support_sources()
```

The primitive operator registry lives in:

```python
cyc/grounding/primitive_types.py
```

Example entry:

```python
GroundedFunction(
    "__add__",
    ("int8", "int16"),
    "int16",
    "_add_int8_int16",
    support_source="support/basic_types.cpp",
)
```

Generator source:

```python
generate_basictype_ops.py
```

It generates:

```text
cyc/grounding/primitive_types.py
```

For systematic changes to primitive operator rules, update `generate_basictype_ops.py` and regenerate rather than hand-editing generated registry entries. Native bodies for primitive arithmetic and comparison operations are no longer provided by C++ support headers; instead, LLVM codegen emits them as internal `alwaysinline` functions via `cyc/codegen/inline_builtins.py`.

**MIR Lowering**

Name resolution may replace ambiguous statements with bound HIR nodes; all nested statement bodies must preserve replacement results for type inference and downstream stages. When generic forms share syntax with subscripting, name resolution and type inference apply the same conversion rule recursively based on lexical bindings to restore nested expressions. Zero-argument dereferencing of reference fields resolves against the field type; constructing a `vref` from an addressable class subobject borrows its original address; when the source is `ref[T]`, the reference value is evaluated first and the `vref` is constructed from the pointee object address and `T` rather than the reference variable's own storage slot. MIR preserves the original object address when projecting class members to avoid writing into temporary copies, while `cref` remains read-only. Post-write expression narrowing must preserve the types of address-chain subexpressions; rebinding a reference loads the reference value from its slot first. Native opaque pointer pointee metadata must stay consistent with the MIR-resolved layout, and forward placeholders for recursive types must not overwrite the actual layout.

HIR runtime syntax traversal must cover reference targets, deletion targets, slice bounds, evaluated expressions in reflection, arrays, and generic construction arguments; it must not recurse through resolved definitions, scopes, or other semantic back-links. Function default values and `match` arms preserve existing caller traversal contracts and must not pull uncalled default expressions into runtime dependencies.

Before a module is lowered, MIR collects the functions that a callable value may still store with the legacy ABI (`cyc/mir/function_callable_scan_core.py`). The collection scans each expression under the type it is expected to have. The rules for calls, constructors, and containers hand an expected type to their arguments and elements; an expression expected to be a callable is a boundary and records its target. Every other descendant, including the callee of a call, is reached by a walk that scans it with no expected type. Which functions are collected depends only on the set of `(expression, expected type, allow clean callable ABI)` combinations that is scanned, so each combination is scanned once per module; a walk stays out of a subtree that an earlier walk reached, and an expression that a walk reaches does not walk again. The cost therefore grows linearly with the number of expressions.

Fixed-size stack slots for regular local declarations are allocated in the function entry block so they dominate all subsequent accesses across branches and loops; initialization, construction, and cleanup still execute in their original control flow and scopes. When materializing a `match` rvalue subject into a slot, loading the subject from a slot, or writing a tuple-bound value into a slot, recursive `CallableStorageAbi` metadata (`callable`, `ref`, `array`, `tuple`, `variant`, and cycle-guarded class `fields` in `cyc/mir/callable_storage_abi.py`) is propagated from the actual source; this metadata does not carry ownership or cleanup state and must not be guessed from incomplete types.

Lowering asks for the storage ABI of a type once per MIR value and codegen once more per LLVM type. `CallableStorageAbiResolver` (`cyc/mir/callable_storage_abi.py`) resolves a type once against one class table and memoizes it under its structural key and cycle-guard path; the lowering session and the codegen session keep one resolver each and replace it when the class table is replaced. `clean_callable_storage_abi_for_type()` still starts every call with an empty memo, for one-shot callers. For the same reason module preparation collects the runtime vref targets of every declared type and every expression type once, with `RuntimeVrefTargetResolver` in `cyc/mir/runtime_vref_targets.py`, and shares the set between its three consumers instead of walking the module once per consumer.

Both walks also keep one answer for each class they enter, with `ClassWalkEntries` in `cyc/mir/walk_class_entries.py`. A walk stops where it meets a class that is already on its path, which is what ends a recursive class, so the answer for a class depends on that path. The kept answer carries the classes its walk came to, entered or stopped at, and is used again only on a path that holds none of them; an answer whose walk stopped on a class of its own path is kept for that path only. The vref target walk keeps its frames on a list rather than on the interpreter stack, so a deeply nested type is not walked recursively.

The cost of these two stages per emitted instruction must stay independent of how deeply types are nested: a walk that starts again from the root type for every value makes it grow with the depth, and so does entering the class of a level once more for every level above it.

Module lowering lowers the standard-library prelude definitions of a module on demand. The prelude is copied into every module and lowering emits its functions and methods with internal linkage, so nothing outside the module can reach them, and most of them are never called. `MirModuleLoweringOrchestrator.run()` creates a `PreludeDefinitionDemand` (`cyc/mir/prelude_definition_demand.py`) after module preparation and hands it to the declaration sites. A definition that is not a prelude one is lowered in place, with its linkage unchanged. A prelude definition is left out, unless its symbol is read before any body is lowered: a target stored in legacy callable storage, or a method that a runtime `vref` call dispatches to. After the function values and the module lifecycle functions are lowered, `resolve()` reads the MIR with `MirReferenceScanner` (`cyc/mir/mir_references.py`) and lowers what it refers to. A definition is lowered when any of these holds:

- Its symbol or its `HirFunction` is written in a function, in a global or in a dispatch table.
- It is the `__del__`, `__hash__`, `__eq__` or `__assign__` method of a class the MIR uses. Codegen resolves these four methods from the type of a value and no instruction names them, so a class brings in its base classes, its field types and its type arguments, which codegen reaches the same way.
- It is an interface method of a `vref` target that a `VREF_CONSTRUCT` or a `TYPE_OBJECT_OWNED_RESULT_VREF` instruction names, the specialization made for one of those slots, or a method of any class that is named like one. Codegen fills the witness table of a `vref` from the HIR class behind the construction rather than from the MIR, and a table that is looked up by the type of a value at run time tries every class of the module as the actual class, so this rule does not tell one class from another.

A definition lowered late can refer to another one, so this goes on until nothing new is asked for; `mir.functions` is then put back in the order of the declaration walk. Signatures are resolved as before, so type inference and the zero-cost exception eligibility of the callers do not depend on a body being lowered. Only the lowering and the codegen of an unreached body are skipped, together with what that body would have made: its destructor body, its throw helper and the inline builtins that only it calls. A reference that `MirReferenceScanner` does not report ends as `Unknown function during LLVM codegen` or as a missing symbol at link time, a `__hash__` or `__eq__` that is not demanded as a null descriptor callback, and a method missing from a witness table that is looked up at run time as a trap that codegen does not report. So a new way for the MIR to name a function, or a new way for codegen to resolve one from a type, has to be added there.

When a function parameter has allocated local storage, name reads must load from the currently bound storage rather than reusing the function-entry SSA value directly, so reassignments to parameters remain visible to subsequent reads. The entry value is read directly only when the name still binds directly to the entry variable without materialized storage. When cleanup falls back to locating the original owner due to narrowing bindings such as `match`, it must also prefer the materialized storage slot rather than selecting a stale parameter SSA value still recorded in `locals`. References, aggregates, and method receivers continue to follow their respective storage and ABI rules.

The cross-module class layout dependency closure must include base classes and field types of resolved classes so independently compiled consumers and definers agree on inherited field order. Multiple-inheritance base-view adjustment computes addresses via GEP to the target field of the derived class's complete LLVM struct rather than manually summing field sizes (which would miss alignment padding); trailing empty base classes use the end address of the struct.

Class methods record the symbol identity of their declaring class during HIR name binding; generic class instantiation updates the template owner to the concrete class. Call diagnostics for inherited methods may display the actual receiver, while dependency collection and ABI symbols continue to use the declaring identity.

May-unwind calls and the cleanup they trigger are specified in `mir.md` §4.6. In a function lowered without the runtime cleanup stack, a call site outside an exception region that has owned values alive unwinds to a landing pad that destroys all live cleanup entries, and call sites that have the same values alive share one pad. A call site that owns those values plus newer ones gets a pad that destroys only the newer values and continues into the earlier pad, so nested owned temporaries such as `g([g([…])])` leave one small pad per level and the cleanup code grows with the nesting depth, not with its square. A by-value class argument snapshot is guarded only until the call takes ownership of it, except in the `try` block of a `finally` clause, where the calls share one landing pad.

Whether a function supports zero-cost exception lowering and whether a `try` statement has one of the shapes with a zero-cost lowering are decided by analyses of the HIR that ask each other recursively: a function is analyzed for every call site that may reach it, and every `try` statement is analyzed by each analysis of the statements that enclose it. While the outermost analysis runs, a question asked a second time gets its earlier answer: the eligibility of a function and the shape analyses of `try` statements (`cyc/mir/zero_cost_analysis_memo.py`) are remembered until that analysis returns, and nothing is kept for the next one. An answer that relied on a function being assumed eligible, because that function was already being checked, is not remembered, and an analysis whose argument carries state beyond its content, such as the unwind visiting state with its static callable targets, is computed every time it is asked.

- `cyc/mir/ir.py`
- `cyc/mir/lower.py`

Key symbols to read:

```python
MirInstr
Opcode
MirLowerer._lower_expr()
MirLowerer._primitive_binop_target()
MirLowerer._get_operator_method()
MirLowerer._emit_grounded_call()
```

Primitive arithmetic lowering lives in:

```python
cyc/mir/lower.py
elif isinstance(expr, HirBinOp):
```

The lowering order is roughly:

```text
lower left/right
-> if HIR resolved a class operator overload, emit a method CALL using HirBinOp.resolved_func
-> if primitive binop, query grounding
-> emit Opcode.CALL to _add_* / _sub_* / _mul_* / _truncdiv_* / _div_* or other grounded inline builtin
-> user-visible primitive operators should not add new paths that lower directly to Opcode.ADD/SUB/MUL/DIV...
```

Accordingly, expressions in `examples/arith.cy` such as:

```cy
a = i8 + i16
b = i16 - u8
c = u8 * u16
d = u16 // i8
e = i16 / u8
```

lower to MIR `CALL` instructions rather than MIR `Opcode.ADD`, etc.

**LLVM Codegen**
- `cyc/codegen/llvm_gen.py`

Key symbols to read:

```python
LLVMCodeGen.generate()
LLVMCodeGen._declare_externs()
LLVMCodeGen._declare_function()
LLVMCodeGen._generate_function()
LLVMCodeGen._translate_instr()
LLVMCodeGen._llvm_type()
LLVMCodeGen._llvm_type_name()
LLVMCodeGen._get_operand()
```

Grounded runtime support functions are declared in:

```python
LLVMCodeGen._declare_externs()
```

It iterates over:

```python
all_grounded_functions()
```

and emits declarations such as:

```llvm
declare void @"_print"({i8*, i64})
```

For primitive operators marked `GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)`, `_declare_externs()` does not emit an external declaration; `_emit_grounded_call()` generates an internal `alwaysinline` definition on demand via `cyc/codegen/inline_builtins.py` when the primitive is actually used. O0 IR may retain `call` instructions to these used internal functions, while after O1/O2/O3 the residual checker requires all such calls, invokes, and external declarations to be eliminated.

MIR `CALL` to LLVM `call` translation lives in:

```python
LLVMCodeGen._translate_instr()
elif instr.opcode == Opcode.CALL:
```

At O0, primitive arithmetic emits an internal always-inline call, for example:

```llvm
%"popcall19" = call i16 @"_add_int8_int16"(i8 %"load17", i16 %"load18")
```

rather than:

```llvm
add i8 ...
sub ...
mul ...
sdiv ...
fdiv ...
```

After O1+ optimization, the call above must be inlined into native LLVM instructions. Note: `Opcode.ADD/SUB/MUL/DIV` still exist, but their use is narrowed to compiler-internal low-level constructs, inline builtin bodies, or explicitly marked legacy fallbacks. Do not lower new user-visible primitive operator semantics directly to these numeric opcodes.

**Native Support Runtime, `.cylib` / `.cyd` Linking, and LLJIT**
- `cyc/support.py`
- `cyc/support_runtime_policy.py`
- `cyc/jit_backend.py`
- `cyc/build_backend.py` & `cyc/support_artifacts.py`
- `cyc/compilation_inputs.py`, `cyc/compiler_identity.py`, `cyc/cache_root.py` & `cyc/cache/` (`compiler_identity.py`, `target_stamp.py`, `target_store.py`, `build_target.py`)
- `cyc/cylib/` (`archive.py`, `builder.py`, `cyd_cache.py`, `cyi_exporter.py`, `forced_truncation.py`, `link_plan.py`, `loader.py`)
- `stdlib/` (`std.cylib`, `std.cyi`, `std.cy`, `slice.cy`, `str.cy`, `unicode_tables.cy`, `raw_containers.cy`, `iterators.cy`, `list.cy`, `dict.cy`, `set.cy`) and `tools/build_stdlib.py`
- `support/*.cpp` / `support/*.hpp` (compiled directly into `lljit`)

Support linking lives in:

```python
cyc.support.link_support_into_module(main_ir, ...)
```

Current logic:

```text
main_ir + dependency_ir_modules + static .cylib provider_ir
  -> auto-append stdlib/std.cylib provider_ir if unresolved std__* symbols remain
     (skipped when --cylib-dynamic std routes std to std.cyd)
  -> validate & materialize @interface ABI manifests / lookup tables
  -> check lljit native capabilities & cy_support_runtime_symbols() (6 support/*.cpp sources, 45 exported symbols; no legacy support IR fallback)
  -> lljit.link_ir_modules(main_ir, linked_modules, opt_level=...)
  -> validate_native_runtime_symbols() + assert_no_inline_primitive_calls()
```

**JIT and Native Build**
- JIT: `cyc/support.py` (`execute_linked_ir`) -> `cyc/jit_backend.py` (`execute_linked_ir_with_lljit`)
- Build: `cyc/support_artifacts.py` (`compile_to_exe`, `compile_to_object`, `compile_to_static_archive`, `compile_to_shared_library`, `compile_to_cylib`) and `cyc/build_backend.py`

JIT flow:

```text
linked LLVM IR
  -> CylibLinkPlan.bind_jit_lifecycle()   (wrap @main with static .cylib ctors/dtors)
  -> CylibLinkPlan.load_dynamic_images()  (dlopen dynamic .cylib and forced-dynamic .cyd)
  -> lljit.run_ir()                       (ORC LLJIT + JITLink + native zero-cost EH)
  -> @main() exit code
```

Therefore, `run` currently requires the module to define:

```cy
def main() -> int64:
    ...
```

**Suggested Reading Order**
1. `cyc/main.py` & `cyc/compiler.py`
2. `cyc/hir/modules.py` & `cyc/hir/std_prelude.py`
3. `cyc/hir/nodes.py` & `cyc/hir/builder.py`
4. `cyc/hir/semantic_analysis/__init__.py` & `ptr_generic_intrinsics.py`
5. `cyc/hir/semantic_analysis/monomorphize.py`
6. `cyc/grounding/grounded.py`, `grounding_space.py`, and `primitive_types.py`
7. `cyc/mir/ir.py`, `cyc/mir/lower.py`, `cyc/mir/ptr_primitives.py`, and `cyc/mir/std_container_literals.py`
8. `cyc/codegen/llvm_gen.py`, `inline_builtins.py`, `ptr_primitives_codegen.py`, and `type_descriptor_codegen.py`
9. `cyc/cylib/archive.py`, `builder.py`, `loader.py`, `cyi_exporter.py`, `cyd_cache.py`, and `link_plan.py`
10. `cyc/support.py`, `cyc/support_runtime_policy.py`, `cyc/jit_backend.py`, and `cyc/build_backend.py`
11. `stdlib/*.cy` and `tools/build_stdlib.py`
12. `support/basic_types.hpp`, `support/basic_types.cpp`, `support/_print.cpp`, and `generate_basictype_ops.py`

**Common Modification Points**
- Add syntax: edit `Cy.g4`, regenerate ANTLR sources, and update `HirBuilder`.
- Add an HIR node: edit `cyc/hir/nodes.py`.
- Add typing rules or generic protocols: edit `TypeInferrer` (and `ptr_generic_intrinsics.py` / `protocol_sequence_iterators.py`).
- Change `slice`, `str`, `list`, `dict`, `set`, views, or iterators: edit `stdlib/*.cy` and rebuild `stdlib/std.cylib` + `stdlib/std.cyi` via `python tools/build_stdlib.py` (never hand-edit `stdlib/std.cyi`).
- Change `.cylib` packaging, `.cyi` rendering, or `.cyd` caching: edit `cyc/cylib/`.
- Add a primitive magic function: edit `generate_basictype_ops.py` first and regenerate `primitive_types.py`; if it is an inline primitive, also add its LLVM body in `cyc/codegen/inline_builtins.py`.
- Add a grounded support function: edit `grounding_space.py` or `primitive_types.py`, update `support/*.cpp`, and rebuild `lljit`.
- Change `print` behavior: check `builtins/print.cy` and `monomorphize.py` first.
- Change operator lowering: check `MirLowerer._lower_expr()` and `_primitive_binop_target()`.
- Change LLVM ABI/type mapping: check `LLVMCodeGen._llvm_type_name()`, `_llvm_type()`, `type_descriptor_codegen.py`, and `support/basic_types.hpp`.

Cleanup emitted at function exit belongs to the current control-flow path and must not clear lexical cleanup stacks still needed by other branches; emitted ranges are recorded on successor basic blocks to prevent duplicate cleanup upon leaving scopes. When the entrypoint function executes module finalizers after local cleanup, neither its normal nor exception path may clean up those local values again. Function-exit cleanup runs after all active `finally` blocks and `end_catch` calls complete, masking ended `catch_cleanup_landing` pads and intra-function `try` regions (retaining only `main_uncaught`) so exit destruction does not accidentally enter handlers within the exiting function.

Python-style non-throwing `__del__` semantics are closed across all compiler stages: HIR removes restrictions on calls, construction, callables, and `raise` inside `__del__`; MIR exception-effect analysis treats `__del__` externally as `no_effect()` (`nothrow`). If a `__del__` body is statically proven not to unwind, it lowers directly to `ClassName____del__` (zero wrapper, zero personality, zero overhead). If the body may unwind, it lowers as an ordinary internal method `__cy_dtor_body__ClassName____del__` and `ClassName____del__` is generated as a thin wrapper that `invoke`s the body and, in a catch-all landingpad, emits a CPython-style `stderr` report via `MirReportUnraisableInstr` (backed by standard libc `write(2, ...)`), releases the user exception payload, calls `cy_end_catch`, and returns `void`. All containers, aggregates, closures, class fields, and the dynamic cleanup stack maintain a single non-terminating destruction path (passing `active_unwind=0` and the same `dtor` to the existing `lljit/` runtime ABI, without generating duplicate `_active_unwind` thunks or `cy_terminate` branches). Meanwhile, `MirRethrowTerminator` rethrows at function exit via `invoke @cy_rethrow` + cleanup `cy_end_catch` + `resume`, and rethrows to an enclosing intra-function landingpad by reading the four exception fields, calling `cy_end_catch`, and then `invoke @cy_throw`, strictly maintaining Itanium C++ ABI catch-stack pairing so an unmatched `try`/`except` inside a destructor during active unwinding never corrupts outer exception state.

User variables declared in control-flow blocks (`if`/`match`/`for`/`while`/`try`/`except`/`finally`) and `match` pattern bindings uniformly belong to function scope: HIR uses `HirScope.is_lexical_subscope` / `binding_scope()` only to isolate `except ... as e` and implicit `match` subject narrowing in subscopes, while regular user variable declarations, `for` loop targets, `match` pattern bindings, and join-point pre-declarations bind to function scope (with no isolated-binding exception for early-exit `return`/`raise` branches). In MIR, `_leave_scope()`, loop `break`/`continue` cleanup, and intra-function `try` exception propagation clean up only `%`-prefixed compiler temporaries (including non-lvalue `match` subject temporaries), whereas user variables and `match` pattern binding slots are destroyed in true reverse construction order by the unified dynamic cleanup stack on redefinition, loop overwrite, and function exit (including uncaught exception unwind and `main_uncaught`).

Scoped temporaries produced during `while` condition evaluation belong to the enclosing lexical scope; the loop body's `break`/`continue` cleanup boundary must be recorded after condition lowering so condition temporaries are neither destroyed prematurely nor are the loop body's own temporary resources skipped. `range` loops separate the internal incrementing counter slot from the user target variable slot, guaranteeing that zero iterations do not overwrite an outer variable of the same name and that normal completion retains the last yielded value.

A directly constructed local class slot must carry the concrete type resolved by the construction expression rather than substituting an inheritance constraint for the concrete object layout; materialized class return values must preserve the MIR function return type for downstream ownership and ABI stages.

When the native provider loads a `str` value, a field GEP may preserve the `{ptr, i64}` aggregate shape while losing pointee metadata on the inner byte pointer. The MIR-resolved `str` type establishes its fixed ABI; when the source address has a structurally equivalent aggregate layout, codegen re-annotates the address with that ABI before emitting the load so subsequent byte and Unicode operations can consume it. Other aggregates with unknown or incomplete callable ABI cannot infer layout this way and continue through existing paths.

`and` / `or` emit conditional branches based on the left operand, evaluating the right operand only when needed, with the result slot placed in the function entry block; `&` / `|` evaluate both sides. For boolean literals, static `isinstance`, and boolean combinations that can be safely proven to short-circuit, the left side is still evaluated to preserve side effects and exceptions, while the unreachable right side is not lowered; numeric arithmetic or dynamic reflection retains dynamic branching. If a right-hand side that may be evaluated at runtime produces owned temporaries whose lifetime must extend to the enclosing lexical scope, MIR currently rejects it explicitly: such temporaries may be constructed only on one branch or multiple times in a loop and require runtime ownership registration for construction-order and exception-path cleanup rather than a single static cleanup.

For containers, tuples, arrays, variants, and callables with recursively owned resources, overwriting existing storage must first retain or move the right-hand value into an independent temporary owner so target cleanup cannot destroy resources aliased with the source; during the overwrite, this temporary owner is registered on the MIR exception cleanup stack, and ownership transfers to the target once the write commits. When the target is registered on the dynamic cleanup stack and its cleanup may call a user destructor, the write that commits the right-hand value is emitted once, in a block shared by the path that retires the old value and the path that registers an uninitialized slot: codegen moves an owned temporary into its first `STORE` and copies it at every later one, so one `STORE` per path left the copy on the second path owned by the temporary owner and never destroyed. Because user `__del__` methods catch exceptions at their own boundary and report them to `stderr` in CPython style, all destructors are externally `nothrow`, so destructor exception-propagation edges and active-unwind termination wrappers are no longer emitted. For whole-value assignment to containers/aggregates whose cleanup may invoke user destructor callbacks (custom `__del__`, unknown external classes, or callables that may capture destructible objects), the old value is moved to an independent retirement slot and the new value is committed before cleaning up the old slot; similarly, for `list` slice replacement of the same kind, replacement values are retained and removed elements are transferred out before committing the new slice and cleaning up removed elements in original slice order, ensuring destructor callbacks always observe the committed target. When cleanup is statically proven free of user destructor callbacks, the in-place cleanup path is preserved. Element cleanup for `list`, `dict`, `set`, `tuple`, `array`, and `variant` completes all remaining elements and container deallocation in their defined order. Variants pre-allocated across branches remain uninitialized until their first actual write, and exception/loop paths clean up only constructed values. Dynamic type-object owned results integrate uniformly into the dynamic cleanup stack (when enabled for the function) and clean up via runtime destroy, with unconstructed and already-destroyed headers safely idempotent.

Hash-container resizing recomputes slots in an independent candidate buffer; the new buffer is committed only after all hash and equality callbacks succeed, and on failure only the candidate buffer is freed while existing entries remain owned by the original container. `dict`/`set` removal marks the slot deleted and decrements the length before starting element destruction, so even if a destructor reports an unraisable exception the entry is never destroyed again as a live item.

Recursive aggregate types in external function signatures may reference classes only indirectly; HIR dependency collection must retain these class declarations and their provenance for layout and lifetime analysis. For external class cleanup, codegen references a destructor symbol only when the resolved declaration explicitly defines `__del__`; if the declaration is missing, codegen rejects generation rather than guessing a symbol or silently skipping destruction.

Class cleanup for container values and `tuple`/`array`/`variant` elements uses a shared recursive wrapper: it invokes the object's own destructor first (which internally isolates uncaught exceptions) and then cleans up fields in reverse order; destructor wrappers cache function shells per class to support recursive type references.

When explicitly deleting a class or array reference whose destructor may raise, MIR explicitly wires the enclosing unwind path and codegen resumes the original exception after freeing heap storage; array elements complete their remaining cleanup. For local or module/global names, destructor callbacks still observe the original reference while executing, and the storage slot is cleared afterward on both normal and exceptional paths; other aliases are not automatically cleared.

A class's custom `__assign__` may manage resources behind references, so shallow copies of aggregate classes cannot be assumed safe for recursive destruction; until recursive value copying is complete, field cleanup boundaries must also check copy methods on the concrete class and its inheritance chain, behaving conservatively when declarations are missing. This does not replace full copy and destruction semantics.

The destructor callback of a dynamic type-object owned result may raise; in normal cleanup, MIR must wire destruction to remaining scope cleanup and existing zero-cost unwind. Runtime storage deallocation and concrete object field cleanup after a throwing callback remain to be closed.

Cross-module copied HIR declarations must not rely on Python object identity to compare provenance. Module loading records source file path, parsed text digest, and declaration order to identify the same source declaration across the compilation graph, falling back conservatively when provenance is missing. Semantic paths that check template origin for generic class templates may use this identity, but distinct concrete instantiations still require their structured type arguments and must not be merged by template origin identity; this internal identity is never used as a linkable ABI name.

Standalone dependency objects determine public function/global exports, module lifecycle hooks, and result-destructor providers before running LLVM optimization at the requested optimization level; otherwise internal globals referenced only by other objects could be eliminated prematurely. Dependency preparation uses an isolated HIR/IR compilation graph to avoid cross-polluting the shared compilation cache with preparation callbacks; provider-local aliases for fresh constructors are still bound after optimization completes. The interface and caching behavior of regular `compile_file` remain unchanged.

When re-assigning an already-bound local class variable directly with a same-type constructor call, constructor arguments are evaluated first, the old value is destroyed conditionally based on its initialization flag, and the new value is constructed in place; the flag is cleared before old destruction begins and re-registered only after new construction succeeds. First-time direct construction of an uninitialized local class uses a flag initialized to `false`. Construction failure preserves already-written state without invoking full destruction on an incomplete object. Existing `__assign__` resolution priority is unchanged; ordinary shallow-copy initialization and address-level state through references, fields, and container elements are not yet closed.

Generic functions, classes, interface slots, and post-monomorphization instances must substitute type parameters inside independently copied parameter default expressions, reusing syntax traversal for nested constructs such as constructors, reflection, and arrays without mutating the template itself. This substitution does not replace definition-site binding of default expressions, nor does it expand existing support boundaries for parameterized type-object construction, generic variadic combinations, or interface wrapper default parameters.

Function exception effects must include resolved class value-parameter copy hooks executed before entering the function body along with their actual default arguments; catches inside the function body do not intercept parameter-copy exceptions. HIR records default expressions following the copy source, and MIR evaluates them in parameter order, registering target cleanup only after copying succeeds. Inherited copy hooks receive the base-class subobject address of their declaring owner, and the value-parameter copy source is adjusted to the corresponding base view according to the hook's resolved reference parameter, reusing class-base address adjustment to preserve alignment and trailing empty-base layout. Ordinary assignment sources continue using HIR-resolved conversions without double adjustment. Default expressions retain their declaration-site bindings, and their global and call dependencies must be preserved prior to module lowering; same-named functions inlined across modules are distinguished by provenance without changing external ABI naming. Recursive call analysis and callable parameter-binding paths share exception summarization, conservatively treating unknown or declaration-only targets as potentially unwinding. Full default-argument evaluation contracts for ordinary calls, complex default-value ownership, and complete class copying remain to be closed separately.
