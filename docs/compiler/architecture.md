> **Language**: **English** · [简体中文](architecture.zh-CN.md)

# Cy Compiler Architecture

This document describes the architecture of the current Cy compiler implementation. To build a systematic understanding of the codebase, follow [`code-reading-order.md`](code-reading-order.md) first; for a concise pipeline reference, see [`pipeline.md`](pipeline.md); for unified `.cylib` packaging, `.cyd` caches, and standard library decoupling, see [`cylib-and-stdlib.md`](cylib-and-stdlib.md).

## 1. Overall Architecture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                               Cy Compiler                               │
│                                                                         │
│  ┌────────────┐   ┌────────────┐   ┌────────────────────────────────┐   │
│  │   Lexer    │──▶│   Parser   │──▶│          HIR Builder           │   │
│  │  (ANTLR)   │   │  (ANTLR)   │   │          (CST -> HIR)          │   │
│  └────────────┘   └────────────┘   └───────────────┬────────────────┘   │
│                                                    │                    │
│  ┌─────────────────────────────────────────────────▼──────────────────┐ │
│  │                        HIR Semantic Analysis                       │ │
│  │  Std Prelude (stdlib/std.cylib) / Builtins / Imports (.cy, .cylib) │ │
│  │  -> NameResolver -> TypeInferrer -> ConstEvaluator                 │ │
│  │  -> Monomorphizer -> NameResolver -> TypeInferrer                  │ │
│  └─────────────────────────────────────────────────┬──────────────────┘ │
│                                                    │                    │
│  ┌─────────────────────────────────────────────────▼──────────────────┐ │
│  │                           MIR Lowering                             │ │
│  │  HIR expressions/statements -> CFG + three-address MIR             │ │
│  │  primitive ops -> grounded CALLs; ptr/type_desc intrinsics;        │ │
│  │  optional --cylib-dynamic forced truncation                        │ │
│  └─────────────────────────────────────────────────┬──────────────────┘ │
│                                                    │                    │
│  ┌─────────────────────────────────────────────────▼──────────────────┐ │
│  │                           LLVM Codegen                             │ │
│  │  MIR -> LLVM IR via pluggable IR provider (native_ir_provider)     │ │
│  │  inline primitives (alwaysinline) + type_desc[T] descriptors       │ │
│  └─────────────────────────────────────────────────┬──────────────────┘ │
└────────────────────────────────────────────────────┼────────────────────┘
                                                     │
                                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│     Provider IR Linking, Interface ABI Validation & Runtime Policy      │
│  main LLVM IR + std.cylib / static .cylib provider IRs                  │
│  -> interface ABI manifest validation & table materialization           │
│  -> lljit.link_ir_modules() + native support runtime symbol checks      │
│  (6 support/*.cpp sources compiled directly into lljit; no IR fallback)│
└────────────────────────────────────────────────────┬────────────────────┘
                                                     │
                    ┌────────────────────────────────┴────────────────────────────────┐
                    ▼                                                                 ▼
   ┌───────────────────────────────────────┐         ┌────────────────────────────────────────────┐
   │             JIT (cy run)              │         │             Build (cy build)               │
   │  lljit native ORC LLJIT + JITLink     │         │  In-process object emit & linker (lljit)   │
   │  zero-cost EH + dlopen dynamic        │         │  -> executable / object / static-archive / │
   │  .cylib / .cyd images -> call main()  │         │     shared-library / .cylib (+ .cyi)       │
   └───────────────────────────────────────┘         └────────────────────────────────────────────┘
```

## 2. Current Compilation Pipeline

### Stage 1: Lex/Parse

- Input: `.cy` source file string.
- Output: ANTLR4 CST.
- Grammar definition: `cyc/grammar/definition/Cy.g4`.
- Custom indentation lexer support: `cyc/grammar/definition/CyLexerBase.py`.
- Generated code: `cyc/grammar/antlr/*`.
- Entry point: `parse()` in `cyc/grammar/lexer.py`.
- Prediction: ANTLR's SLL mode first. The Cy grammar has no parser actions or
  predicates, so SLL either returns the tree LL would return or reports a syntax
  error; only a program with an error is parsed again with LL. The same holds for
  `parse_collecting_errors()`, which the editor diagnostics use.

### Stage 2: HIR Build

- Input: ANTLR CST.
- Output: `HirModule`.
- Implementation: `cyc/hir/builder.py`.
- HIR node definitions: `cyc/hir/nodes.py`.

Key responsibilities:

- Convert CST nodes into HIR nodes.
- Construct expression nodes such as `HirLiteral`, `HirNameRef`, `HirBinOp`, and `HirCall`.
- Construct declaration nodes such as `HirFunction`, `HirClass`, and `HirVarDecl`.
- Fold negative literals such as `-16`.
- Decode string escape sequences.
- Construct type expressions including primitive, tuple, `ref`, `cref`, `const`, `ptr`, `uref`, `vref`, array, variant, and generic class types (`HirGenericClassType`); parameter-only `ilist[T]` parses to `HirParam(type_annotation=HirGenericClassType("list", [T]), literal_list_only=True)`, and built-in fixed-array/tuple iterators use first-class `HirArrayIteratorType` and `HirTupleIteratorType`.

### Stage 3: Standard Library Prelude, Builtins, and Imports

Implementation: `cyc/hir/modules.py`, `cyc/hir/std_prelude.py`, and `cyc/cylib/loader.py`.

In `load_semantic_hir()`, the frontend performs:

- `inject_std_prelude()`, which loads public declarations (`slice`, `str`, `list`, `dict`, `set`, views, and iterators) from the precompiled binary `stdlib/std.cylib` archive (skipped when `--no-std` / `load_std_prelude=False` is active, such as during `tools/build_stdlib.py` bootstrap). Declaration `SourceSpan`s are remapped to `stdlib/std.cyi` from the verified `.cylib` manifest without ever reading `.cyi` text.
- `inject_builtin_declarations()`, which injects compilable builtin HIR from `builtins/*.cy` (such as `print.cy`).
- Recursive import resolution via `find_module()`: within each search directory, a `.cy` source file takes precedence over a `.cylib` provider; a `.cylib` provider is cryptographically verified and rematerialized from its embedded `template` section into `<CY_CACHE_DIR>/cylib-templates/<fingerprint>/` (never reading `.cyi`).
- Excluding an imported module's `main` function from the current executable module.

The source import model still merges resolved declarations into the compilation graph rather than implementing full Python-style package namespaces; for reusable binary distribution, modules can be packaged as `.cylib` artifacts (see [`cylib-and-stdlib.md`](cylib-and-stdlib.md)).

### Stage 4: HIR Semantic Analysis

Implementation: `cyc/hir/semantic_analysis/__init__.py`, `cyc/hir/const_eval.py`, and `cyc/hir/semantic_analysis/monomorphize.py`.

Current pass order:

```text
NameResolver
-> TypeInferrer
-> ConstEvaluator
-> Monomorphizer
-> NameResolver
-> TypeInferrer
```

`NameResolver` binds `HirNameRef` nodes to concrete definition nodes such as parameters, local variables, functions, classes, builtins, and grounded functions.

`TypeInferrer` performs expression type inference and core type checking. Primitive arithmetic type inference queries grounding:

```text
+  -> __add__
-  -> __sub__
*  -> __mul__
// -> __truncdiv__
/  -> __div__
```

`Monomorphizer` currently handles:

- Static `*args` function instantiation, such as `print__va_2_str_int64`.
- Generic function and generic class instantiation (including `Hashable` constraints and container-neutral intrinsics in `cyc/hir/semantic_analysis/ptr_generic_intrinsics.py` such as `sizeof[T]`, `alignof[T]`, `ptr[T]`, `ptr_init[T]`, `ptr_destroy[T]`, and `type_desc[T]`).
- Expansion related to default and keyword arguments.

The second pass of `NameResolver` and `TypeInferrer` is necessary because monomorphization synthesizes new HIR functions and expressions.

Post-inference no longer performs benchmark-specific canonicalization. Adjacent Fibonacci base cases are optimized uniformly by LLVM O1/O2/O3 and verified by the backend optimization gate. The frontend retains only transformations with language-level semantics or general proofs, keeping source-shape whitelists out of the HIR mainline.

Stable contracts from HIR to the backend include:

- `CanonicalTypeKey`: distinguishes semantic identity from storage ABI identity; `repr()` is reserved for diagnostics.
- `structural_type_key()`: structural identity of a type for the per-type memo tables of MIR lowering and codegen; equal types built apart share one key.
- `HirProvenance` and resolved call/runtime dispatch metadata: declare ownership, write phase, and copy semantics.
- `ExceptionEffectSummary`: composes unwind, cleanup, payload, and dynamic-call effects across sequences, branches, loops, and `try` blocks.
- `FunctionSymbolIdentity`: propagates source name, owner, origin module, instance kind, and capabilities; ABI names are produced exclusively by a centralized encoder.

`MirFunction` carries `source_name`, `owner_type_name`, `is_entrypoint`, and `is_constructor` downstream so LLVM codegen neither parses method spellings nor guesses constructors by name.

### Stage 5: MIR Lowering

Implementation: `cyc/mir/ir.py`, `cyc/mir/lower.py`.

Input: resolved and type-inferred HIR.

Output: `MirModule`, containing `MirFunction`, `MirBasicBlock`, and `MirInstr`.

Key responsibilities:

- Lowering functions, class methods, and recursive `CallableStorageAbi` metadata (`callable`, `ref`, `array`, `tuple`, `variant`, and cycle-guarded class `fields`) uniformly across stdlib and user generic classes. The ABI of a type is resolved once per class table (`CallableStorageAbiResolver`), and the runtime vref targets a module can mention are collected once per module (`cyc/mir/runtime_vref_targets.py`).
- Lowering the prelude definitions of the module on demand (`cyc/mir/prelude_definition_demand.py`, `cyc/mir/mir_references.py`). A function or method of the standard-library prelude has internal linkage and is lowered only when the MIR lowered so far names it, or when codegen resolves it from a type, which it does for `__del__`, `__hash__`, `__eq__` and `__assign__` of a class the module uses and for the witness table of a `vref`. User definitions and external declarations are always lowered, in place and with their linkage. [`pipeline.md`](pipeline.md) describes what counts as a reference.
- Lowering expressions into three-address code.
- Lowering `if`, `while`, `for`, `break`, and `continue`.
- Basic lowering of tuples, class fields, and method calls.
- Basic insertion of RAII destructor calls.
- Lowering primitive operators to grounded calls; inline primitives such as arithmetic, comparison, bitwise, and shift operations emit internal `alwaysinline` LLVM bodies rather than falling back to external runtime support symbols.

Primitive arithmetic currently queries grounding in `MirLowerer._primitive_binop_target()` and emits `Opcode.CALL`, for example:

```text
i8 + i16 -> _add_int8_int16
i16 - u8 -> _sub_int16_uint8
u16 // i8 -> _truncdiv_uint16_int8
f64 / f32 -> _div_float64_float32
```

`Opcode.ADD/SUB/MUL/DIV` still exist for compiler-internal temporaries, inline builtin bodies, unmigrated paths, or operations outside the current primitive grounding scope. For new user-visible primitive operator semantics, the default path should be overload / grounding -> MIR `CALL` -> internal always-inline body, rather than emitting numeric opcodes directly.

### Stage 6: LLVM Codegen

Implementation: `cyc/codegen/llvm_gen.py` (with pluggable IR emission via `cyc/codegen/ir_backend_provider.py` and `cyc/codegen/native_ir_provider.py`).

Input: `MirModule`.

Output: LLVM IR module text (plus optional DWARF debug info and sidecar `CyDebugManifest` when `-g` is enabled).

Key responsibilities:

- Declare all MIR functions.
- Declare all grounded/native support functions.
- Translate MIR basic blocks and instructions (including zero-cost EH `invoke` / `landingpad` / `resume`, pointer/slot intrinsics in `cyc/codegen/ptr_primitives_codegen.py`, and deduplicated 48-byte `StdTypeDesc` runtime descriptors in `cyc/codegen/type_descriptor_codegen.py`).
- Translate `Opcode.CALL` into LLVM `call` (or `invoke` inside active EH scopes).
- Emit `-g` DWARF debug metadata via `cyc/codegen/debug_info_types.py` using generic `HirPtrType` pointer mappings and real source-level class names and fields (`str`, `list[T]`, `dict[K, V]`, `set[T]`, and user generic classes).
- Map Cy primitive and composite types to LLVM types.

Both grounded runtime declarations and inline primitive definitions come from:

```python
cyc.grounding.grounding_space.all_grounded_functions()
```

Typical output falls into two categories. Runtime support functions remain external declarations, for example:

```llvm
declare void @"_print"({i8*, i64})
```

`GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)` is not declared as an external runtime symbol; instead, it emits an internal always-inline body, for example:

```llvm
define internal i16 @"_add_int8_int16"(i8 %lhs, i16 %rhs) alwaysinline ...
```

After O1/O2/O3, the residual checker in `cyc/optimization.py` rejects any remaining call, invoke, or declaration referencing these inline primitive symbols.

### Stage 7: Native Support Runtime and Support Tiering

Native C++ support sources reside in `support/` (`basic_types.cpp`, `_print.cpp`, `_time.cpp`, `eh.cpp`, `memory.cpp`, `vref.cpp`, paired with their headers—6 implementation sources exporting 45 native runtime symbols) and are compiled directly into the native `lljit` backend (`lljit/`). `cyc/support_runtime_policy.py` enforces a three-tier support boundary:

- **Tier A — Inline Primitives**: `GroundedFunction(kind=INLINE_PRIMITIVE, inline_policy=ALWAYS)` emitted by `cyc/codegen/inline_builtins.py` as internal `alwaysinline` IR and verified eliminated after O1–O3 by `cyc/optimization.py`.
- **Tier B — Bitcode Fragments**: Explicit policy boundary (not yet implemented); no hidden legacy precompiled support IR fallback is permitted.
- **Tier C — Native Runtime Symbols**: Compiled into `lljit` and exposed through `lljit.cy_support_runtime_symbols()` (for JIT ORC symbol resolution) and the native support archive (for in-process linking). `cyc/jit_backend.py` checks `lljit`'s embedded support source hash against `support/`, and `cyc/support.py` explicitly refuses any legacy precompiled support IR fallback.

### Stage 8: LLVM Linking, `.cylib` Providers, and Interface ABI Materialization

Implementation: `link_support_into_module()` in `cyc/support.py` and `CylibLinkPlan` in `cyc/cylib/link_plan.py`.

Rather than linking a legacy precompiled support IR file via `llvmlite`, `link_support_into_module()` performs:

1. **On-demand `stdlib/std.cylib` linking**: If the compiled module declares unresolved `std__*` symbols (and `std` is not forced onto the `.cyd` dynamic rail via `--cylib-dynamic std`), `std_provider_ir_for_linking()` appends `stdlib/std.cylib`'s precompiled `provider_ir`.
2. **Interface ABI validation & table materialization**: Collects `@interface` manifests across the main IR, dependency IRs, and `.cylib` provider IRs (`cyc/interface_abi.py`), materializing linked `vref` witness lookup indices, static/constructor tables, and result-layout tables.
3. **Native IR module linking**: Calls `lljit.link_ir_modules()` to merge the main module with dependency / static `.cylib` provider LLVM IR modules at the requested optimization level.
4. **Runtime policy & residual checks**: Validates all declared external runtime symbols against `lljit.cy_support_runtime_symbols()` via `validate_native_runtime_symbols()`, and runs `assert_no_inline_primitive_calls()` to reject leaked Tier A calls after O1–O3.

### Stage 9: Native ORC LLJIT Execution and In-Process Build

**JIT path (`cy run`)**: `execute_linked_ir()` in `cyc/support.py` -> `execute_linked_ir_with_lljit()` in `cyc/jit_backend.py`:

```text
linked LLVM IR
  -> CylibLinkPlan.bind_jit_lifecycle()   (runs static .cylib global ctors/dtors around @main)
  -> CylibLinkPlan.load_dynamic_images()  (dlopen dynamic .cylib and forced-dynamic .cyd caches)
  -> lljit.run_ir()                       (ORC LLJIT + JITLink + native zero-cost EH)
  -> @main() exit code
```

**Build driver (`cyc/cache/`)**: before either path compiles, `build_file()` / `run_file()` ask `BuildTarget` whether the previous artifacts are still current. The compiler reports what a compilation consumed through `compile_file(..., input_sink=...)` (`cyc/compilation_inputs.py`); the driver stores that report, the target key (options, compiler distribution fingerprint, native toolchain digests), and the artifact digests in a build stamp under `CY_CACHE_DIR/targets/`, and re-verifies every recorded file, import resolution, and artifact on the next build. A current target prints `Up to date:` and skips the compile stages; `--force-build` bypasses the check, `--explain` names the check that made a target stale, `--verify-cache` rebuilds a current target and compares the result, and `cy cache` maintains the store. See [`caching.md`](caching.md).

**Build path (`cy build`)**: `cyc/support_artifacts.py`, `cyc/build_backend.py`, and `cyc/cylib/builder.py`:

- `--emit executable` (default), `--emit object`, `--emit static-archive`, `--emit shared-library`: emits native object files via `lljit` (`emit_object`) and links final executables, archives, and shared libraries **in-process** through `lljit`'s embedded linker (`link_executable_in_process`, `create_static_archive_in_process`, `link_shared_library_in_process`) without spawning external `clang++` / system `ld` subprocesses. Static `.cylib` objects and converged `.cyd` objects are linked directly, while dynamic `.cylib` images are linked dynamically.
- `--emit cylib` (`--cylib-linkage static|dynamic`): invokes `CylibBuilder` to package a unified `.cylib` archive (plus read-only `.cyi` stub), converging any `--cylib-dynamic` dependencies so distributed libraries never depend on local `.cyd` caches. See [`cylib-and-stdlib.md`](cylib-and-stdlib.md).

### Process-Wide State: Recursion Headroom

The compiler's traversals recurse with the shape of the program, so their depth follows the program. At CPython's default limit of 1,000 frames:

- Building HIR overflows at about 14 nested calls in one expression, at about 70 interpreter frames per level of nesting.
- Type inference follows the call graph, because inferring a call infers the callee's body first: about 34 interpreter frames per function when the functions annotate their return types and about 25 when they do not, so a chain overflows at about 29 or about 40 functions.
- MIR lowering takes about 8 frames per nested call and overflows at about 130 of them.

These are valid programs, so three entry points ask for headroom themselves: `build_hir()` and `load_semantic_hir()` in `cyc/hir/modules.py`, and `compile_file()` together with its two variants in `cyc/compiler.py`. Each one calls `ensure_recursion_headroom()` from `cyc/recursion_limit.py`, which raises the recursion limit of the whole process to 100,000 and leaves a limit that is already higher alone. Raising the limit costs nothing until a program needs it. Nothing lowers it again: a process that embeds the compiler inherits the raised limit from the first module it loads or compiles. The language server is such a process; the debug adapter runs `cy build` in a subprocess, where the raise stays.

This is headroom, not a fix. It moves the overflow from a chain of about 29 functions to about 2,900 and keeps the recursion. A deeper program still fails with CPython's `maximum recursion depth exceeded`, which names no place in the program. A limit of the compiler's own, reported as a diagnostic, needs the recursive traversals from the HIR builder to type inference to keep explicit work stacks.

## 3. Grounding Architecture

Grounding is split across two sides:

```text
cyc/grounding/
  Compiler-side metadata: Cy name / magic method / primitive types -> native C++ symbol

support/
  Native support implementation: C++ ABI types and function implementations
```

Core files:

- `cyc/grounding/grounded.py`
- `cyc/grounding/grounding_space.py`
- `cyc/grounding/primitive_types.py`
- `generate_basictype_ops.py`
- `support/basic_types.hpp`
- `support/basic_types.cpp`
- `cyc/codegen/inline_builtins.py`
- `support/_print.cpp`

`GroundedFunction` describes a native symbol that the compiler can reference:

```python
GroundedFunction(
    name="__add__",
    params=("int8", "int16"),
    return_type="int16",
    c_symbol="_add_int8_int16",
    support_source="support/basic_types.cpp",
)
```

`GroundingSpace` determines which grounded functions are visible to a given module and performs primitive method overload resolution.

## 4. Print Architecture

`print` is currently a Cy builtin rather than a MIR special case.

Relevant path:

```text
builtins/print.cy
  -> Monomorphizer generates print__va_*
  -> print__va_* calls value.__str__()
  -> primitive __str__ grounds to _int64_to_str / _bool_to_str / ... (returning std.str); str.__str__ is an ordinary method on std.str
  -> _print(str)  (16-byte {ptr, len} ABI matching std.str)
```

`_print` is visible only to `print` and `print__va_*`, preventing user code from calling the low-level `_print` symbol directly.

## 5. Primitive Arithmetic Architecture

Primitive arithmetic currently supports:

- `+`
- `-`
- `*`
- `//`
- `/`

Core flow:

```text
HIR TypeInferrer
  -> look up __add__/__sub__/... by operand primitive types
  -> obtain return_type

MIR Lowerer
  -> query the same grounding entry
  -> emit Opcode.CALL to c_symbol

LLVM Codegen
  -> emit internal alwaysinline body via cyc/codegen/inline_builtins.py
  -> eliminated by LLVM O1/O2/O3 and verified by assert_no_inline_primitive_calls()
```

`examples/arith.cy` can be used to verify that these operations all flow through magic-function grounding.

## 6. Module System and Library Artifacts

- Search paths primarily include the directory of the file being compiled and `.` (plus `stdlib/std.cylib` loaded automatically as the default prelude unless `--no-std` is passed).
- Within each search directory, plain `.cy` source files take precedence over `.cylib` providers.
- Source imports recursively compile target modules to HIR and merge declarations into the current compilation graph (an imported module's `main` is not merged).
- Packaged libraries use unified `.cylib` archives (`--cylib-linkage static|dynamic`), read-only `.cyi` stubs (never read by the compiler), and optional local `.cyd` incremental dynamic caches (`--cylib-dynamic MODULE`); see [`cylib-and-stdlib.md`](cylib-and-stdlib.md).
- Full Python-style package namespaces and a cross-process persistent `CacheManager` for arbitrary `.cy` source modules are not yet implemented (in-process `compiled` dictionaries are used for source modules, while `.cylib` templates, `std` prelude HIR, and `.cyd` images use content-addressed disk caches under `CY_CACHE_DIR`; target-level build stamps under `cyc/cache/` additionally let `cy build` / `cy run` skip unchanged targets).

## 7. Incomplete Features and Divergences from Earlier Designs

Several items described in earlier design documents are not yet implemented in the current codebase:

- No unified `CompilationContext` object spanning all stages.
- No full cross-process persistent `CacheManager` / `DepGraph` / `TemplateCache` for arbitrary source modules (persistent caching currently covers `.cylib` templates, `std` prelude HIR, dependency object artifacts, `.cyd` caches, and target-level build stamps; a changed source still recompiles the whole program).
- No Tier B support bitcode fragment materializer (Tier A inline primitives and Tier C native `lljit` runtime symbols cover the current mainline).
- No full Python-style package namespace or complete automatic multi-object split across arbitrary source graphs.
- No full escape analysis pass or custom mid-level optimizer pipeline beyond LLVM O0–O3.
- Cross-object `@interface` type-object constructor results whose concrete layout is unknown to the calling module remain a bounded follow-up (see [`interface-abi.md`](interface-abi.md)).
- `support/` functions primarily as a minimal native support / grounding layer embedded in `lljit`, while high-level types (`slice`, `str`, `list`, `dict`, `set`, views, iterators) live in `stdlib/std.cylib`.
- No recursion depth limit of the compiler's own: the recursive passes rely on the interpreter headroom that the entry points raise for the whole process (see *Process-Wide State: Recursion Headroom* in section 2).

## 8. 2026-10-03 Modular Refactoring Boundary Snapshot

The current implementation treats the following responsibility boundaries as stable architectural constraints rather than transitional naming:

- HIR `TypeInferrer`: `TypeInferenceSession` owns module/function state; module orchestration and declaration-level function, class, protocol, and variable dispatch connect through explicit orchestrators and host contracts. Type aliases continue to be resolved during module preprocessing.
- MIR `MirLowerer`: `MirLoweringSession` owns module, function, analysis, cleanup, EH, callable-storage, and loop state; feature lowerers may only consume narrow contracts and resolved metadata.
- LLVM `LLVMCodeGen`: `CodegenSession` owns module/ABI/declaration state; module orchestration, instruction dispatch, and runtime ABI type construction connect through explicit collaborators, while the provider/native IR boundary remains narrow.
- TypeFlow summary: binding, delete, and write/materialization stages are composed through standalone modules and typed host contracts; these modules do not back-import the solver composition root.
- TypeFlow return gate: the gate modes and their normalization live in `cyc/typeflow_return_gate.py`, which imports nothing from the `typeflow` package, and `typeflow.cy_bridge` re-exports them. A compile with the gate off (the default) therefore never loads the engine, whose import takes roughly a tenth of the time of a small build.

These boundaries preserve HIR -> MIR -> LLVM semantic ownership, zero-cost EH, payload ownership, cleanup, and native/provider ABI invariants. Migrating all feature collaborators across the three composition roots, splitting remaining oversized functions/modules, and closing the final BasedPyright warning gate remain ongoing refactoring work and are not considered complete by this snapshot.
