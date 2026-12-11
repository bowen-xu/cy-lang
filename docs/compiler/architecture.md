> **Language**: **English** · [简体中文](architecture.zh-CN.md)

# Cy Compiler Architecture

This document describes the architecture of the current Cy compiler implementation. To build a systematic understanding of the codebase, follow [`code-reading-order.md`](code-reading-order.md) first; for a concise pipeline reference, see [`pipeline.md`](pipeline.md).

## 1. Overall Architecture

```text
┌─────────────────────────────────────────────────────────────┐
│                         Cy Compiler                         │
│                                                             │
│  ┌────────────┐   ┌────────────┐   ┌────────────────────┐   │
│  │   Lexer    │──▶│   Parser   │──▶│    HIR Builder     │   │
│  │  (ANTLR)   │   │  (ANTLR)   │   │    (CST -> HIR)    │   │
│  └────────────┘   └────────────┘   └───────────┬────────┘   │
│                                                │            │
│  ┌─────────────────────────────────────────────▼──────────┐ │
│  │                  HIR Semantic Analysis                 │ │
│  │  Builtins/Imports -> NameResolver -> TypeInferrer      │ │
│  │  -> ConstEvaluator -> Monomorphizer                    │ │
│  │  -> NameResolver -> TypeInferrer -> Canonicalizer      │ │
│  │  -> conditional NameResolver / TypeInferrer            │ │
│  └─────────────────────────────────────────────┬──────────┘ │
│                                                │            │
│  ┌─────────────────────────────────────────────▼──────────┐ │
│  │                     MIR Lowering                       │ │
│  │  HIR expressions/statements -> CFG + three-address MIR │ │
│  │  primitive ops and grounded calls become MIR CALLs     │ │
│  └─────────────────────────────────────────────┬──────────┘ │
│                                                │            │
│  ┌─────────────────────────────────────────────▼──────────┐ │
│  │                    LLVM Codegen                        │ │
│  │  MIR -> llvmlite IR module                             │ │
│  │  declares grounded/native support functions            │ │
│  └─────────────────────────────────────────────┬──────────┘ │
└────────────────────────────────────────────────┼────────────┘
                                                 │
                                                 ▼
┌─────────────────────────────────────────────────────────────┐
│                 Native Support C++ Sources                  │
│  basic_types.hpp / basic_types.cpp                          │
│  _print.cpp                                                 │
│                                                             │
│  clang -S -emit-llvm -> support LLVM IR cache               │
└────────────────────────────────────────────────┬────────────┘
                                                 │
                                                 ▼
┌─────────────────────────────────────────────────────────────┐
│                    LLVM Module Linking                      │
│  main LLVM IR + support LLVM IR -> linked LLVM IR           │
└────────────────────────────────────────────────┬────────────┘
                                                 │
                       ┌─────────────────────────┴─────────────────────────┐
                       ▼                                                   ▼
              ┌────────────────┐                                  ┌────────────────┐
              │      JIT       │                                  │     Build      │
              │ llvmlite MCJIT │                                  │ emit object +  │
              │ call main()    │                                  │ system linker  │
              └────────────────┘                                  └────────────────┘
```

## 2. Current Compilation Pipeline

### Stage 1: Lex/Parse

- Input: `.cy` source file string.
- Output: ANTLR4 CST.
- Grammar definition: `cyc/grammar/definition/Cy.g4`.
- Custom indentation lexer support: `cyc/grammar/definition/CyLexerBase.py`.
- Generated code: `cyc/grammar/antlr/*`.
- Entry point: `parse()` in `cyc/grammar/lexer.py`.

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
- Construct type expressions including primitive, tuple, `ref`, `cref`, `const`, array, and variant types.

### Stage 3: Builtins and Imports

Implementation: `cyc/support.py`.

In `compile_file()`, the current flow performs:

- `_inject_builtins()`, which injects compilable builtin HIR from `builtins/*.cy`.
- Recursive import compilation to HIR via `_find_module()` and `_compile_hir()`, followed by merging declarations.
- Excluding an imported module's `main` function from the current executable module.

The current import model remains simple: imported declarations are merged into the current module rather than forming a full namespace-based module system.

### Stage 4: HIR Semantic Analysis

Implementation: `cyc/hir/semantic_analysis/__init__.py`, `cyc/hir/semantic_analysis/const_eval.py`, and `cyc/hir/semantic_analysis/monomorphize.py`.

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
- Basic instantiation of generic functions.
- Expansion related to default and keyword arguments.

The second pass of `NameResolver` and `TypeInferrer` is necessary because monomorphization synthesizes new HIR functions and expressions.

Post-inference no longer performs benchmark-specific canonicalization. Adjacent Fibonacci base cases are optimized uniformly by LLVM O1/O2/O3 and verified by the backend optimization gate. The frontend retains only transformations with language-level semantics or general proofs, keeping source-shape whitelists out of the HIR mainline.

Stable contracts from HIR to the backend include:

- `CanonicalTypeKey`: distinguishes semantic identity from storage ABI identity; `repr()` is reserved for diagnostics.
- `HirProvenance` and resolved call/runtime dispatch metadata: declare ownership, write phase, and copy semantics.
- `ExceptionEffectSummary`: composes unwind, cleanup, payload, and dynamic-call effects across sequences, branches, loops, and `try` blocks.
- `FunctionSymbolIdentity`: propagates source name, owner, origin module, instance kind, and capabilities; ABI names are produced exclusively by a centralized encoder.

`MirFunction` carries `source_name`, `owner_type_name`, `is_entrypoint`, and `is_constructor` downstream so LLVM codegen neither parses method spellings nor guesses constructors by name.

### Stage 5: MIR Lowering

Implementation: `cyc/mir/ir.py`, `cyc/mir/lower.py`.

Input: resolved and type-inferred HIR.

Output: `MirModule`, containing `MirFunction`, `MirBasicBlock`, and `MirInstr`.

Key responsibilities:

- Lowering functions and class methods.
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

Implementation: `cyc/codegen/llvm_gen.py`.

Input: `MirModule`.

Output: llvmlite `Module`.

Key responsibilities:

- Declare all MIR functions.
- Declare all grounded/native support functions.
- Translate MIR basic blocks and instructions.
- Translate `Opcode.CALL` into LLVM `call`.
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

### Stage 7: Native Support LLVM IR

Native C++ support sources currently reside in `support/`. The directory name is historical; it provides native grounding/support code rather than a full runtime library.

Relevant files:

- `support/basic_types.hpp`
- `support/basic_types.cpp`
- `support/_print.cpp`
- `support/support.ll`

`ensure_support_ir()` in `cyc/support.py` performs:

```text
support_sources()
  -> support/_print.cpp
  -> support/basic_types.cpp

Generate temporary aggregate .cpp
  -> #include support/_print.cpp
  -> #include support/basic_types.cpp

clang -S -emit-llvm
  -> support/support.ll
```

`support/support.ll` is a generated cache, not a hand-edited source file.

### Stage 8: LLVM Linking

Implementation: `link_support_into_module()` in `cyc/support.py`.

Rather than linking a static `.a` archive, the compiler links the support LLVM IR directly into the main LLVM module:

```python
main_mod = llvm.parse_assembly(main_ir)
runtime_mod = llvm.parse_assembly(runtime_ir)
main_mod.link_in(runtime_mod)
```

This allows support functions to participate as LLVM IR in subsequent optimization and JIT execution.

### Stage 9: JIT or Build

JIT path: `_jit_execute()` in `cyc/support.py`.

```text
linked LLVM IR
  -> llvm.parse_assembly()
  -> mod.verify()
  -> Target.from_default_triple()
  -> create_mcjit_compiler()
  -> finalize_object()
  -> get_function_address("main")
  -> ctypes.CFUNCTYPE(ctypes.c_int64)
  -> main()
```

Build path: `compile_to_exe()`.

```text
linked LLVM IR
  -> target_machine.emit_object()
  -> system linker
  -> executable
```

Darwin currently uses `ld`; other platforms use `cc`.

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
  -> primitive __str__ grounds to _int64_to_str / _bool_to_str / ...
  -> _print(cy_str_t)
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
  -> declare c_symbol
  -> emit LLVM call

Runtime/support LLVM IR
  -> provide c_symbol definition
```

`examples/arith.cy` can be used to verify that these operations all flow through magic-function grounding.

## 6. Module System Status

The module system is currently simplified:

- Search paths are primarily the directory of the file being compiled and `.`.
- Imports recursively compile target modules to HIR.
- Declarations from imported modules are merged into the current module.
- An imported module's `main` function is not merged.
- Full Python-style package namespaces are not yet implemented.
- Caching is primarily an in-process dictionary cache rather than a persistent cache manager.

## 7. Incomplete Features and Divergences from Earlier Designs

Several items described in earlier design documents are not yet implemented in the current codebase:

- No unified `CompilationContext` object spanning all stages.
- No persistent `CacheManager`, `DepGraph`, or `TemplateCache`.
- No full escape analysis pass.
- No full variant dispatch/vtable mechanism.
- No complete exception lowering in earlier stubs; `try`/`raise` began as a minimal flag stub (see [`pipeline.md`](pipeline.md) for current zero-cost EH behavior).
- No static `.a` C++ support library linking; support is linked directly as LLVM IR.
- No full custom optimizer pipeline.
- `support/` functions primarily as a native support / grounding layer rather than a full language runtime library.

## 8. 2026-10-03 Modular Refactoring Boundary Snapshot

The current implementation treats the following responsibility boundaries as stable architectural constraints rather than transitional naming:

- HIR `TypeInferrer`: `TypeInferenceSession` owns module/function state; module orchestration and declaration-level function, class, protocol, and variable dispatch connect through explicit orchestrators and host contracts. Type aliases continue to be resolved during module preprocessing.
- MIR `MirLowerer`: `MirLoweringSession` owns module, function, analysis, cleanup, EH, callable-storage, and loop state; feature lowerers may only consume narrow contracts and resolved metadata.
- LLVM `LLVMCodeGen`: `CodegenSession` owns module/ABI/declaration state; module orchestration, instruction dispatch, and runtime ABI type construction connect through explicit collaborators, while the provider/native IR boundary remains narrow.
- TypeFlow summary: binding, delete, and write/materialization stages are composed through standalone modules and typed host contracts; these modules do not back-import the solver composition root.

These boundaries preserve HIR -> MIR -> LLVM semantic ownership, zero-cost EH, payload ownership, cleanup, and native/provider ABI invariants. Migrating all feature collaborators across the three composition roots, splitting remaining oversized functions/modules, and closing the final BasedPyright warning gate remain ongoing refactoring work and are not considered complete by this snapshot.
