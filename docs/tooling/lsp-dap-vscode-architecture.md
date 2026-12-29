> **Language**: **English** · [简体中文](lsp-dap-vscode-architecture.zh-CN.md)

# Cy Language Server (LSP), Debug Adapter (DAP), and VS Code Extension Architecture

This document describes the implemented Cy IDE language service and source-level debugging architecture across the compiler frontend, `cy-lang-server` (`lsp/`), `cy-lang-dap` (`dap/`), and `cy-vscode-extension` (`vscode-extension/`).

## 1. Five-Repository Topology and Responsibility Boundaries

```text
cy-lang/ (main repository)
├── cyc/                  Pure compiler core: frontend SourceSpan/DiagnosticSink + backend DWARF/-g/.cy-debug.json
├── lljit/                Git submodule: native LLVM C++ ABI, including cy_debug_info_api.cpp (llvm::DIBuilder wrapper)
├── lsp/                  Git submodule (cy-lang-server): static language service, HIR reverse-query index, and edit-time virtual recovery
├── dap/                  Git submodule (cy-lang-dap): self-hosted Cy debug adapter, background lldb-dap orchestration, and built-in formatters
└── vscode-extension/     Git submodule (cy-vscode-extension): TextMate grammar generation, one-click run/debug, and inline variable previews
```

### Core Design Constraint: Pure Compiler Boundary

The `cyc` compiler core **does not host any editor or debugging UI reverse-index logic** (no `(line, col) -> HirNode` lookup tables, no Markdown hover assembly, no completion-item assembly, and no DAP JSON-RPC logic). It exposes only stable compiler infrastructure downstream:

1. **Source coordinates and multi-error frontend contract**:
   - `cyc/hir/source_location.py`: `SourcePosition` / `SourceSpan` with 1-based line numbers and 0-based Unicode code point columns, `SYNTHETIC_SOURCE_SPAN` (`line = 0`), and converters for UTF-16 (LSP) and UTF-8 byte columns (DWARF).
   - `cyc/hir/diagnostics.py` & `cyc/hir/modules.py`: `load_semantic_hir(..., source_overrides=..., diagnostic_sink=...)` supports unsaved in-memory buffer overlays and non-aborting multi-error collection across functions and statements.
   - `cyc/hir/type_identity.py`: `format_cy_source_type` formats canonical user-facing Cy source type spellings.
2. **MIR debug locations and explicit user variable tables**:
   - `cyc/mir/debug_location.py`: `MirDebugLocationTracker` and `MirInstructionList` automatically tag instructions and terminators with active source locations during MIR lowering; compiler-synthesized RAII destructors and exception cleanup regions uniformly push `SYNTHETIC_SOURCE_SPAN` to prevent line-number jumps when stepping out of scopes.
   - `MirFunction` derives `is_synthetic_helper`, `debug_user_param_names`, and `debug_local_slots` from explicit HIR declarations and provenance, completely avoiding reverse-parsing mangled symbol prefixes in codegen or debug manifests.
3. **DWARF emission and `.cy-debug.json` sidecar manifest**:
   - `lljit/src/native/cy_debug_info_api.cpp`: exposes `llvm::DIBuilder` through a narrow C ABI (compile units, struct `DIType`s aligned to exact `DataLayout` offsets, `DISubprogram`, `DILocation`, and `insertDeclare`).
   - `cyc/codegen/debug_info_types.py` & `cyc/codegen/debug_info_emitter.py`: activated only when `emit_debug_info=True` (`cy build -g / --debug`, defaulting to `-O0`). `DwarfTypeBuilder` constructs exact DWARF types for structs, classes, generic `HirPtrType` pointers, and variants according to `DataLayout`, emitting real source-level class names and fields (`str`, `list[T]`, `dict[K, V]`, `set[T]`, and user generic classes) without synthetic container impersonation; `ModuleDebugInfoSession` uniformly emits static `alloca` instructions at `line = 0` (attaching the variable declaration line only to `dbg.declare`), avoiding backward stepping jumps caused by ARM64 `-O0` `FastISel` reusing `alloca` `!dbg` locations when materializing stack-slot offsets.
   - `cyc/support_artifacts.py` & `cyc/codegen/debug_manifest.py`: accommodates macOS Mach-O `OSO` symbol-table references to `.o` debug sections by persisting object files under `<exe_dir>/.cy-debug/<exe>.o`, and emits `<exe>.cy-debug.json` alongside the executable (recording human-readable function names, local-variable Cy type tables, ordered class field layouts, `variant` tag member mappings, and built-in exception 63-bit `type_id` mappings).
4. **Located compile failures and stage progress**:
   - `cyc/_main_diagnostics.py` & `cyc/main.py`: `cy run`, `ir`, and `build` collect frontend errors through `DiagnosticSink` and, on failure, print one `<path>:<line>:<column>: error: <message>` line per error with 1-based positions. This covers multiple errors of the entry file, errors inside imported modules (located at the import site), and syntax errors. `--diagnostics-json FILE` additionally writes the same list as JSON for tooling. Exception messages and the output of successful runs are unchanged.
   - `cyc/profiler.py`: `CY_PROGRESS=1` selects `StreamProgressCompilerProfiler`, which prints one `##cy-progress##{"stage": ...}` line to stderr when each top-level pipeline stage starts. The stream is opt-in and is consumed by the debug adapter.
5. **Consumed-input report**:
   - `cyc/compilation_inputs.py` & `cyc/hir/modules.py`: `compile_file(..., input_sink=...)` records every source file, `.cylib` archive, and import resolution a compilation consumes, at the places that read them. The build driver in `cyc/cache/` compares that report with the filesystem to decide whether a `cy build`/`cy run` target is still current (`docs/compiler/caching.md`).
6. **Process-wide recursion headroom**:
   - `cyc/recursion_limit.py`: `load_semantic_hir()` raises the interpreter's recursion limit to 100,000 for the whole process on its first call, because the frontend recurses with the shape of the program, and nothing lowers it again. The language server calls the loader in its own process and therefore runs with the raised limit; the debug adapter runs `cy build` in a subprocess, where the raise stays. This is headroom rather than a fix (`docs/compiler/architecture.md`, *Process-Wide State: Recursion Headroom*).

---

## 2. `dap/` Self-Hosted Cy Debug Adapter (Parity with Python Debugger)

`dap/` (`cy_lang_dap`) provides native `"type": "cy"` debugging sessions without requiring third-party C++ extensions such as CodeLLDB:

- **Automatic build and full-duplex bridging** (`compiler_driver.py`, `backend_session.py`, `server.py`): runs `build -g` on the target `.cy` file upon every `launch` request; when the compiler's build driver finds the target unchanged it skips the compile stages (see `docs/compiler/caching.md`) and reports the outcome as described under *Streamed build progress* below, then spawns the local `lldb-dap --no-lldbinit --repl-mode command` in the background, and forwards `runInTerminal` (supporting interactive `stdin`/`stdout` in `integratedTerminal`). To handle `lldb-dap`'s handshake ordering—where the `launch` response completes only after `configurationDone`—the adapter uses an asynchronous `launch` callback paired with breakpoint replay on the `initialized` event.
- **Streamed build progress, located failures, and cancellation** (`compiler_driver.py`, `build_progress.py`, `server.py`): `launch` is acknowledged at once and toolchain discovery, the `build -g`, and the backend start-up run on a dedicated thread, so `cancel`, `disconnect`, and `terminate` stay actionable while the compiler runs. The compiler is spawned in its own process group with `CY_PROGRESS=1` and `--diagnostics-json`; every top-level compiler stage becomes a `progressUpdate`, which VS Code shows as a cancellable status-bar indicator. When the build driver finds the target up to date, the compiler emits the single stage `build.up_to_date` instead, which the adapter reports as `已是最新，跳过编译`; the adapter never decides for itself whether a build is needed. A `cancel` request for progress id `cy-build` (or for the pending `launch` request) kills the process group, so no orphaned compiler outlives the session, and the session ends quietly with `showUser: false`. On a compile error the adapter emits `progressEnd`, one `output` event per located diagnostic (with `source`, `line`, and `column`, rendered as links in the Debug Console), and a custom `cyBuildFailed` event carrying `{ message, diagnostics }`; it then fails `launch` with a short summary and sends `terminated`.
- **Call stack and scope purification** (`manifest_loader.py`, `dap_purifier.py`): hides `_dyld`, `start`, `cy_throw`, and `is_internal` helper frames; restores readable `ClassName.method` and `<module>` frame names; retains only the `Locals` and `Globals` scopes (hiding CPU `Registers`); filters out synthesized temporaries; and replaces raw DWARF types with source-level Cy type names.
- **Built-in LLDB Python formatters, exception breakpoints, and safe Watch evaluation** (`formatters/lldb_memory.py`, `formatters/containers.py`, `formatters/exceptions_and_watch.py`, and facade `lldb_formatters.py`):
  - Automatically registers summary and synthetic tree-expansion providers inside `lldb-dap` directly against real stdlib DWARF class names and inline fields—`str` (`data`, `len`), `list[T]` (`__data`, `__len`, `__cap`), `dict[K, V]` (`__keys`, `__values`, `__states`, `__len`, `__cap`), and `set[T]` (`__elems`, `__states`, `__len`, `__cap`), deriving element/key/value byte stride from pointer pointee `SBType`—alongside `cy_tuple`, `cy_variant` (dynamically projecting the active branch value based on the runtime `tag`), and `cy_vref` (using `GetNonSyntheticValue()` when dereferencing underlying `storage` to prevent synthetic providers from recursively shadowing struct fields).
  - Exposes only two exception filters—`Raised Exceptions` and `Uncaught Exceptions`—mapped to internal breakpoint callbacks on `cy_throw` / `cy_terminate` (automatically skipping exceptions caught by `try...except` when `Raised` is unchecked), and returns the true exception type name and message text via `exceptionInfo`.
  - Implements zero-side-effect Cy Watch expression evaluation using Python `ast` and read-only `SBFrame` memory reads (supporting local variables, nested attributes, positive/negative list and tuple indexing, dictionary key lookup, and `len()`).

---

## 3. `lsp/` HIR Query Index Layer and Edit-Time Recovery

`lsp/` (`cy_lang_server`, built on `pygls 3.0` + `lsprotocol`) constructs the editor semantic index entirely within the submodule:

- **In-memory overlay table and two-level cache** (`document_store.py`): maintains unsaved in-memory overlays across `didOpen` / `didChange` / `didSave` / `didClose`; caches inferred `HirModule`s for cross-module imports and `builtins/*.cy` keyed by SHA-256 digests; protects `_last_good_index` from being overwritten by broken modules during incomplete edits; and optionally attaches non-intrusive TypeFlow static audit hints on save when `cy.analysis.typeflowDiagnostics` is enabled.
- **Reverse spatial and reference index** (`hir_symbol_views.py`, `hir_index.py`): performs a single traversal over declarations and statements in the active file (strictly isolating cross-file internal nodes of namespace-imported `HirModule`s to prevent line-space crosstalk), powering `publishDiagnostics`, `hover` (including flow-sensitive `isinstance` branch narrowing types and overload lists), cross-module and `builtins/*.cy` `definition`, `references`, `documentSymbol`, and `semanticTokens/full`.
- **Edit-time virtual source recovery, completion, and overload signature help** (`incomplete_recovery.py`, `builtin_member_specs.py`, `completion_items.py`, `signature_help.py`, and facade `completion_and_signature.py`):
  - Dot-member completion (`expr.`): first patches a virtual copy with an indentation- and scope-preserving parenthesized expression `<indent>(<receiver>)` (preventing bare identifiers from being parsed by the Cy grammar as unannotated variable declarations), falling back when necessary to stripping the dot and closing unmatched same-line parentheses or querying `_last_good_index`. Accurately covers namespace modules, classes and inheritance chains (including `stdlib/std.cylib` classes such as `str`, `slice`, `list[T]`, `dict[K, V]`, `set[T]`, views, and iterators resolved directly from their `HirClass` declarations with go-to-definition landing in `stdlib/std.cyi`, automatically filtering by `cref` `@const`, `vref` interfaces, and static methods), protocols, the intersection of common members across `variant` branches, `ExceptionRecord` fields, and compiler-core `array`/`tuple` and scalar `PRIMITIVE_TYPES` methods in `builtin_member_specs.py`.
  - Overload signature help (`signatureHelp`): scans backward across lines for the innermost unclosed call `(` while counting top-level commas, displaying all candidate signatures for overloaded free functions, overloaded class constructors (with `self` stripped), instance/protocol methods, and built-in methods, while dynamically highlighting the active parameter.

---

## 4. `vscode-extension/` Frontend Integration

- **Grammar-synced syntax highlighting** (`tools/generate-tm-grammar.mjs`): parses `cyc/grammar/definition/Cy.g4` directly to generate and validate `syntaxes/cy.tmLanguage.json`.
- **Python-extension-parity UX** (`src/extension.ts`, `src/debugProvider.ts`, `src/inlineValuesProvider.ts`, `src/lspClient.ts`): provides one-click Run/Debug buttons in the `.cy` editor title bar, zero-`launch.json` debugging via `F5` (auto-saving dirty files before launch), inline end-of-line variable and `self.<field>` value previews while stepped/paused (`InlineValuesProvider`), and a bottom-right language server status bar item with one-click restart.
- **Build feedback** (`src/buildFeedback.ts`, `src/buildFeedbackCore.ts`): the build progress itself arrives as standard DAP progress events, so VS Code renders it without extension code. When the adapter reports `cyBuildFailed`, the extension reveals the Debug Console, which lists every located compile error as a link to its source line, while the launch error popup only shows the first error.
