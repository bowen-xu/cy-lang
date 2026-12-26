> **Language**: **English** · [简体中文](cylib-and-stdlib.zh-CN.md)

# Unified `.cylib` Artifacts, `.cyd` Dynamic Cache, and Standard Library Decoupling

This document describes Cy's unified library packaging architecture (`.cylib`, `.cyi`, `.cyd`), the container-neutral compiler primitives and generic class protocols that back it, and how the standard library (`slice`, `str`, `list[T]`, `dict[K, V]`, `set[T]`, views, and iterators) is decoupled into `stdlib/std.cylib`.

For overall compiler context, see [`architecture.md`](architecture.md), [`pipeline.md`](pipeline.md), and [`interface-abi.md`](interface-abi.md).

---

## 1. Overview and Design Goals

Cy decouples high-level standard types from the compiler using the same library mechanism available to user libraries:

- **Stays in the compiler core**: machine scalars (`int8`..`int64`, `uint8`..`uint64`, `float32`, `float64`, `bool`, `NoneType`), pointer and reference primitives (`ref[T]`, `cref[T]`, `uref`, `vref[T]`, `ptr[T]`), language-level structural aggregates (`tuple[...]`, `variant[...]` / `A | B`, fixed-size `array[T, N]`), and first-class built-in iterators for fixed arrays and tuples (`HirArrayIteratorType`, `HirTupleIteratorType`).
- **Moved to `stdlib/std.cylib` as ordinary Cy classes**: `slice`, `str`, `list[T]`, `dict[K, V]`, `set[T]`, `dict_values[K, V]`, `dict_items[K, V]`, and their iterators (`list_iterator[T]`, `dict_key_iterator[K, V]`, `dict_value_iterator[K, V]`, `dict_item_iterator[K, V]`, `set_iterator[T]`), with zero legacy compiler-internal container/string HIR type nodes or C++ container runtimes remaining.

Every packaged library—whether `std` or a user module—separates responsibilities across three artifact roles, while **external distribution requires only `.cylib` + `.cyi`**:

```text
Source module (foo.cy / stdlib/*.cy)
   │
   │  cy build --emit cylib [--cylib-linkage static|dynamic]
   ▼
┌──────────────────────────────────────────────────────────────────────┐
│  foo.cylib  (Sole authoritative artifact for compilation & linking)  │
│  ├── manifest:    class layouts, signatures, exception effects,      │
│  │                interface ABI entries, .cyi line/span maps         │
│  ├── template:    sealed Cy source template for HIR rematerialization│
│  ├── provider_ir: prepared provider LLVM IR + interface ABI metadata │
│  ├── object:      precompiled native object (static linkage)         │
│  └── solidified/*: converged .cyd objects/IR from outer packaging    │
└──────────────┬───────────────────────────────────────┬───────────────┘
               │ auto-rendered on build                │ on-demand when caller passes
               │ (bound to .cylib SHA-256)             │ --cylib-dynamic <MODULE>
               ▼                                       ▼
     foo.cyi (read-only stub)                foo.cyd (local dynamic cache)
  - For humans & LSP navigation            - Native shared library anchored to
  - Compiler NEVER reads .cyi                base .cylib SHA-256 + ABI version
  - Verified/regenerated via cy inspect    - Shared across callers; converged
                                             into outer builds / .cylib outputs
```

---

## 2. Unified `.cylib` Binary Library Artifact

Implementation: `cyc/cylib/container.py`, `cyc/cylib/archive.py`, `cyc/cylib/native_image.py`, `cyc/cylib/manifest.py`, `cyc/cylib/builder.py`, `cyc/cylib/source_template.py`.

### 2.1 `cymeta` Section Container

Both `.cylib` metadata and `.cyd` cache indices share the binary `SectionContainer` format (`cyc/cylib/container.py`):

- **Header** (little-endian): 8-byte magic `b"\x89CYMETA\n"`, `format_version` (`u16`, `CYLIB_FORMAT_VERSION = 1`), `kind` (`u16`, `ContainerKind.CYLIB = 1` or `ContainerKind.CYD = 2`), `abi_version` (`u32`, `CYLIB_ABI_VERSION = 1`), `section_count` (`u32`), and a 32-byte SHA-256 `fingerprint`.
- **Sections**: `section_count` records serialized in sorted section-name order, each storing `{u16 name_len, utf8 name, u64 size, 32-byte SHA-256 digest, payload}`.
- **Content fingerprint**: `SectionContainer.fingerprint()` hashes `"cymeta-fingerprint\0"`, the version/kind/ABI header integers, and every sorted section's name and SHA-256 digest. It is independent of native image wrapper bytes and verified on every decode (`CylibIntegrityError` on mismatch).

### 2.2 Archive Sections

`CylibArchive` (`cyc/cylib/archive.py`) stores the following sections inside a `.cylib`:

| Section | Required | Contents |
| --- | --- | --- |
| `manifest` | Yes | Canonical JSON encoding of `CylibManifest`: `module_name`, `linkage`, `source_digest`, `target_triple`, `opt_level`, `classes` (`FieldLayout`, generic params, methods), `functions` (`FunctionSignature` including `literal_list_only` for `ilist[T]` parameters, `ExceptionEffect`, `is_interface`, `is_template`, native symbol), `globals`, `interface_abi`, `dynamic_interfaces`, `cyi_lines`, and `cyi_spans`. |
| `template` | Yes | Sealed Cy source template used to rematerialize provider HIR on import. `@interface` bodies (and, during outer convergence, compiled non-template bodies) are sealed by `seal_function_bodies()`. |
| `provider_ir` | Yes | Prepared provider LLVM IR carrying `@interface` ABI metadata; linked into LLJIT during `cy run` for static `.cylib` providers. |
| `object` | Static linkage | Compiled native object payload linked statically during `cy build`. |
| `solidified/<name>` & `solidified_ir/<name>` | Optional | Native objects and paired LLVM IR modules converged from `.cyd` caches during outer `.cylib` packaging. |

### 2.3 Static and Dynamic Linkage Under One Extension

`cy build --emit cylib` accepts `--cylib-linkage static` (default) or `--cylib-linkage dynamic`, while always emitting a `.cylib` file:

- **Static `.cylib`**: The file itself is a bare `cymeta` container.
  - During `cy run`, `CylibLinkPlan.jit_dependency_irs()` links `provider_ir` (plus any `solidified_irs`) into the LLJIT module, and `CylibLinkPlan.bind_jit_lifecycle()` wraps `@main` to run static provider `@llvm.global_ctors` / `@llvm.global_dtors` consistently with native executables.
  - During `cy build`, `CylibLinkPlan.build_link_inputs()` extracts `object` (and `solidified_objects`) into content-addressed object files and links them statically.
- **Dynamic `.cylib`**: The file is a standard Mach-O 64-bit or ELF64 shared library—system loaders (`dyld` / `ld.so` / `dlopen`) inspect binary headers rather than file extensions. Its `cymeta` container is embedded into a read-only data section via `cymeta_section_ir()` (`cyc/cylib/native_image.py`):
  - Mach-O: segment `__CY`, section `__cymeta` (`__CY,__cymeta`)
  - ELF: section `.cymeta`
  - The object that carries the section also defines a one-instruction private function (`__cymeta_code_anchor`). The Mach-O linker records an unwind entry where the `__text` of every object starts; the `__text` of an object without code is empty, which would put that entry on the first function of the Cy support runtime instead, and a throw through that function could then fail to unwind.
  - `CylibArchive.from_bytes()` transparently accepts both bare static containers and Mach-O/ELF images, and enforces that `manifest.linkage` matches the container's physical form.
  - During `cy run`, `CylibLinkPlan.load_dynamic_images()` opens dynamic `.cylib` images via `ctypes.CDLL(..., mode=ctypes.RTLD_GLOBAL)`; during `cy build`, the dynamic `.cylib` is passed directly to the linker.

### 2.4 Provider-Side `@interface` Truncation

Library authors control compilation truncation boundaries by decorating closed-ABI functions or methods with `@interface`:

- `CylibBuilder` compiles `@interface` symbols into the `.cylib` binary payload and strips their bodies from the embedded `template` section.
- When an importer loads the `.cylib`, `remap_hir_provenance_to_cyi()` stamps `provider_sealed_interface = True`, `provider_exception_may_unwind`, and `symbol_identity.abi_name_override` directly from the verified `manifest`.
- Importers emit external calls to the precompiled symbol without duplicating heavy code across callers (for example, `str.grapheme_len` and all `std_raw_*` container cores in `stdlib/std.cylib`).

---

## 3. Read-Only `.cyi` Stubs, Zero-Trust Security, and IDE Navigation

Implementation: `cyc/cylib/cyi_exporter.py`, `cyc/cylib/loader.py`, `cyc/cylib/cli.py`.

### 3.1 Deterministic Export and Fingerprinting

Building a `.cylib` automatically writes a sibling read-only (`0o444`) `.cyi` stub rendered purely from `CylibManifest` via `render_cyi()`. Every stub begins with a fixed 7-line header (`CYI_HEADER_LINE_COUNT = 7`) so declaration line numbers and column spans can be computed before the final `.cylib` fingerprint is hashed:

```cy
# cy-interface-stub v1
# module: std
# cylib-fingerprint: sha256:<64-hex-chars>
# body-digest: sha256:<64-hex-chars>
# AUTO-GENERATED from std.cylib; the compiler never reads this file.
# Regenerate with: cy inspect --emit-cyi std.cylib
```

Public classes, fields, methods (including double-underscore protocol methods, excluding single-underscore private helpers), top-level functions (rendering `literal_list_only=True` parameters back to `ilist[T]`), globals, docstrings, and surface decorators (`@interface`, `@staticmethod`, `@const`, `@overload`) are rendered deterministically with ellipsis bodies (`...`).

### 3.2 Zero-Trust Compile Boundary

The compiler **never reads or parses `.cyi` files**:

- In `cyc/hir/modules.py`, `find_module()` searches each directory with `.cy` source files taking precedence over `.cylib` archives.
- When an import resolves to a `.cylib`, `materialize_cylib_import()` (`cyc/cylib/loader.py`) opens and cryptographically verifies the archive, then extracts its `template` section into `<CY_CACHE_DIR>/cylib-templates/<fingerprint>/<module>.cy` (with a `.cylib-origin` metadata marker).
- On every import, the cached template file's bytes are compared against the verified archive and atomically rewritten if modified, preventing tampered `.cyi` stubs or modified cache files from corrupting layout, ABI, or exception metadata.

### 3.3 Stub Verification and Regeneration

`verify_cyi()` compares a `.cyi` file against what `render_cyi()` regenerates from the `.cylib` and classifies it into one of four `CyiStatus` values: `current`, `stale` (different `.cylib` fingerprint), `tampered` (matching header fingerprint but hand-edited text), or `malformed` (missing stub header).

```bash
# Inspect manifest summary (or full JSON)
./cy inspect stdlib/std.cylib
./cy inspect stdlib/std.cylib --json

# Check whether a .cyi stub matches its .cylib (exit code 0 = current, 3 = stale/tampered/malformed)
./cy inspect --check-cyi stdlib/std.cyi stdlib/std.cylib

# Regenerate a clean read-only .cyi from a .cylib (use -o - to print to stdout)
./cy inspect --emit-cyi stdlib/std.cylib
./cy inspect --emit-cyi stdlib/std.cylib -o /tmp/std.cyi
```

### 3.4 LSP `SourceSpan` Remapping

Because `CylibManifest.cyi_spans` records exact 1-based line and column spans (`CyiSpan`) for every declaration—including indexed overload keys (`Class.method#0`, `Class.method#1`)—`remap_hir_provenance_to_cyi()` rewrites `provenance.origin_source_path`, `origin_source_digest`, `span`, and `name_span` on loaded HIR declarations to point at the sibling `.cyi` file without reading disk text. LSP go-to-definition, hover, signature help, and completion therefore handle `.cylib` libraries and `stdlib/std.cylib` identically to ordinary Cy modules.

---

## 4. Caller-Forced Dynamic Truncation and `.cyd` Incremental Cache

Implementation: `cyc/cylib/forced_truncation.py`, `cyc/cylib/cyd_cache.py`, `cyc/cylib/cyd_shims.py`, `cyc/cylib/cyd_witness.py`, `cyc/cylib/link_plan.py`.

### 4.1 Two Truncation Rails: Static Default vs. Caller-Forced Dynamic

By default, importing a static `.cylib` instantiates generic templates locally on the **static rail** (enabling full inlining in hot loops while still truncating below provider `@interface` boundaries).

When a caller wants to avoid monomorphization bloat or share one dynamic binary instance across many modules, it can force truncation at the call boundary via `--cylib-dynamic <MODULE>` (repeatable on `cy run`, `cy ir`, and `cy build`):

- `discover_cylib_link_plan()` marks `<MODULE>` as `forced_dynamic=True`.
- `CylibLinkPlan.truncation_session()` activates `forced_dynamic_session()`, causing MIR lowering to externalize eligible generic specializations originating from `<MODULE>` (whose type arguments are visible to the provider) and record structured `ForcedSpecialization` entries instead of emitting local bodies.

### 4.2 `.cyd` Cache Structure and Anchor Rules

A `.cyd` (Compiler Dynamic Cache) is a native Mach-O/ELF shared library derived from a static base `.cylib`, stored by default at:

```text
<CY_CACHE_DIR>/cyd/<module>-<fingerprint[:16]>/<module>.cyd
```

Its `cymeta` section stores a `ContainerKind.CYD` container containing `cyd_index` (JSON index of `base_module`, `base_fingerprint`, `abi_version`, `entries`, `chunks`, `entry_chunks`), compiled chunk objects (`chunk/<name>`), and paired LLVM IR (`chunk_ir/<name>`).

Key invariants enforced by `CydCache` (`cyc/cylib/cyd_cache.py`):

1. **Strict `.cylib` anchor**: `read_cyd_index()` and `open_cyd_for_cylib()` verify that the base `.cylib` still exists on disk, its SHA-256 fingerprint matches `base_fingerprint`, and `abi_version == CYLIB_ABI_VERSION`. A `.cyd` without a matching `.cylib` is always refused; stale caches are discarded and rebuilt.
2. **Multi-caller reuse & incremental growth**:
   - Requests hitting existing entries return immediately (`compiled_chunks=()`, `relinked=False`) so multiple callers share a single dynamic image with zero recompilation.
   - Missing entries compile only one new incremental chunk and relink previously cached chunk objects byte-for-byte alongside the base `.cylib` object.
3. **Three dynamic entry kinds (`DynamicInterfaceKind`)**:
   - `DIRECT`: non-generic callables already exported by the base `.cylib` object.
   - `SPECIALIZED` (`spec-NNNN` chunks): on-demand specializations compiled from the provider template via `render_specialization_shim()`.
   - `WITNESS_GENERIC` (`vw-NNNN` chunks): type-erased value-witness entrypoints compiled once per eligible generic function via `render_witness_generic_shim()` (`cyc/cylib/cyd_witness.py`). Callers pass a 5-field `RuntimeTypeDescriptor` (`{ i64 size, i64 align, ptr copy_fn, ptr drop_fn, ptr proto_vtable }`), and companion runtime IR (`_cyd_vw_rt`) manages per-call witness frames so wrapped values are destroyed via `drop_fn` on both normal return and zero-cost exception unwind.

### 4.3 Convergence During Outer Packaging

`.cyd` files are strictly local build/run caches and are never external distribution dependencies:

- **`cy run --cylib-dynamic M`**: `CylibLinkPlan.load_dynamic_images()` ensures the `.cyd` and `dlopen`s it with `RTLD_GLOBAL` (skipping `M`'s static `provider_ir` in LLJIT).
- **`cy build --cylib-dynamic M`** (executable or shared library): `CylibLinkPlan.build_link_inputs()` calls `CydCache.solidify(requests)` to extract only the base object and chunk objects implementing the entries actually referenced by the importer, linking them into the final binary.
- **`cy build --emit cylib --cylib-dynamic M`**: `CylibBuilder` invokes `plan.solidify_forced()`, embeds the converged objects and LLVM IR under `solidified/` and `solidified_ir/` inside the outer `.cylib`, seals compiled non-template bodies, and prunes internal-only imports of converged providers (`prune_unused_converged_imports()`). The resulting outer `.cylib` + `.cyi` is self-contained and does not require any `.cyd` at runtime.

---

## 5. Container-Neutral Primitives and Generic Class Protocols

To keep `list`, `dict`, `set`, `str`, and `slice` free of special-case compiler magic, the compiler provides generic low-level building blocks and standard class protocols usable by any library.

### 5.1 Layout, Typed Pointer, and Slot-Lifecycle Primitives

Implementation: `cyc/hir/semantic_analysis/ptr_generic_intrinsics.py`, `cyc/hir/semantic_analysis/ptr_intrinsic_calls.py`, `cyc/mir/ptr_primitives.py`, `cyc/codegen/ptr_primitives_codegen.py`.

| Primitive | Signature / Form | Role |
| --- | --- | --- |
| `sizeof[T]()` / `alignof[T]()` | `() -> int64` | Compile-time target ABI storage size and alignment of `T`. |
| `ptr[T]` type & constructors | `ptr[T]()`, `ptr[T].null()`, `ptr[T].from_uref(raw)`, `ptr[T].from_cref(c)`, `ptr[T].alloc(n)` | Typed raw pointer supporting pointer arithmetic (`p + i`), element indexing (`p[i]`), dereference (`p()`), and conversions (`.is_null()`, `.as_uref()`, `.as_ref()`, `.as_cref()`, `.realloc(n)`). |
| Heap allocation | `alloc[T](n) -> ptr[T]`, `alloc(bytes) -> uref`, `realloc[T](p, n) -> ptr[T]`, `dealloc(p)` | Typed and untyped heap buffer allocation/reallocation/deallocation backed by native `cy_alloc` / `cy_dealloc`. |
| `ptr_init[T](dst, val)` | `(ptr[T], T) -> None` | Constructs `val` into an uninitialized `ptr[T]` slot (resolving custom `__assign__` for classes and variant boxing when required). |
| `ptr_destroy[T](dst)` | `(ptr[T]) -> None` | Destroys the initialized `T` at `dst` (elided to a no-op for trivial scalars; invokes full destructor chains for classes/aggregates). |
| `type_desc[T]()` | `() -> uref` | Returns a pointer to a module-internal constant 48-byte `StdTypeDesc` runtime descriptor for `T`. |
| Descriptor & memory helpers | `type_desc_copy_init`, `type_desc_drop`, `type_desc_hash`, `type_desc_eq`, `ptr_memcpy`, `ptr_memmove`, `ptr_trap`, `eh_is_active_unwind`, `eh_terminate` | Type-erased callback invocation, bulk memory movement, explicit trap, and unwind-state primitives used by precompiled container cores. |

### 5.2 Runtime Type Descriptor (`type_desc[T]()`)

Implementation: `cyc/codegen/type_descriptor_codegen.py`.

For each concrete type `T`, `emit_type_descriptor_pointer()` emits at most one deduplicated internal constant global (`__std_typedesc_<key>`) with the 48-byte LLVM layout:

```llvm
{ i64 size, i64 align, ptr copy_init_fn, ptr drop_fn, ptr hash_fn, ptr eq_fn }
```

- Trivial `copy_init_fn` or `drop_fn` slots are emitted as `null`, allowing precompiled cores to take fast `memcpy` / no-op paths.
- Non-trivial copy-init callbacks emit zero-cost `invoke` / `landingpad` rollback for partial field/tuple/array construction failures.
- All generated globals and callback wrappers use the `__std_typedesc_` / `__std_td_` prefixes so they remain outside the reserved `cy_*` and `__cy_typeinfo_*` native runtime namespaces enforced by `cyc/support_runtime_policy.py`.

### 5.3 Generic Class Protocols

Standard library and user-defined generic classes participate in Cy's surface syntax through ordinary compiler protocols:

- **Length (`__len__`)**: `len(x)` dispatches to `x.__len__() -> int64` on classes, `ref[T]`, `cref[T]`, and `vref[T]` (`@const` enforced through `cref`).
- **Membership (`__contains__`)**: `elem in container` and `elem not in container` dispatch to `__contains__` with `cref` const-method checking.
- **Hashability constraint (`Hashable`)**: Generic type parameters constrained with `: Hashable` (such as `class dict[K: Hashable, V]` and `class set[T: Hashable]`) are validated against Cy's runtime hashability rules in `cyc/hir/semantic_analysis/call_generic_classes.py` and `type_assignability.py`.
- **Zero-EH iteration (`__for_iter__` + `__next_opt__`)**: In `for x in obj:`, semantic analysis (`cyc/hir/semantic_analysis/protocol_sequence_iterators.py`) first looks for a lightweight cursor from `__for_iter__()` (falling back to `__iter__()`) and checks for `__next_opt__(self, out: ptr[Elem]) -> bool`. When present, `cyc/mir/iterator_loops.py` lowers the loop directly to stack-slot out-parameter polling with zero `StopIteration` throws, while `__iter__()` / `__next__()` still provide Python-compatible exception-raising iteration for explicit `iter()` / `next()`.
- **Slice & lvalue subscripting**: Overloaded `__getitem__(self, index: int64) -> ref[T]` (and `@const -> cref[T]`) enables in-place lvalue element reads/writes (`xs[i] = v`, `ref(xs[i])`); `__getitem__(self, s: slice)` and `__setitem__(self, s: slice, repl)` power slice expressions and slice assignment; `__setitem__(self, key, value)` handles mapping inserts; `__assign__` and `__del__` implement deep value-copy and deterministic RAII cleanup.

---

## 6. Standard Library Architecture (`stdlib/std.cylib`)

Implementation: `stdlib/*.cy`, `stdlib/std.cylib`, `stdlib/std.cyi`, `tools/build_stdlib.py`, `cyc/hir/std_prelude.py`.

### 6.1 Prelude Injection and On-Demand Linking

- **Frontend (`cyc/hir/std_prelude.py`)**: Unless `--no-std` (`load_std_prelude=False`) is passed, `load_semantic_hir()` calls `inject_std_prelude()` to inject independent copies of the public declarations loaded from `stdlib/std.cylib`. Parsed prelude HIR is cached in memory by `(path, mtime_ns, size)` and on disk as a front-end artifact under `<CY_CACHE_DIR>/hir-artifacts/` (`caching.md` §2); each module loads its own copies from the stored declarations. Any top-level declaration defined by the user's module shadows the prelude name.
- **Provenance**: Prelude declarations have `is_std_prelude = True`, `origin_module_name = "std"`, and their `SourceSpan`s remapped to `stdlib/std.cyi`.
- **Backend (`cyc/support.py`)**: During `link_support_into_module()`, if the compiled module declares any unresolved `std__*` symbols (and `std` is not forced dynamic via `--cylib-dynamic std`), `std_provider_ir_for_linking()` automatically appends `stdlib/std.cylib`'s precompiled `provider_ir`.

### 6.2 Bootstrap Build (`tools/build_stdlib.py`)

`stdlib/std.cylib` and `stdlib/std.cyi` are rebuilt with bootstrap (`--no-std`) mode:

```bash
# Regenerate stdlib/unicode_tables.cy and rebuild stdlib/std.cylib + stdlib/std.cyi (default -O2)
python tools/build_stdlib.py

# Verify stdlib/unicode_tables.cy matches tools/unicode_grapheme_data.py without rebuilding
python tools/build_stdlib.py --check-tables
```

`tools/build_stdlib.py`:
1. Generates `stdlib/unicode_tables.cy` from `tools/unicode_grapheme_data.py` as stateless balanced binary-search predicates for Unicode UAX #29 and UCD InCB properties.
2. Assembles `slice.cy`, `unicode_tables.cy`, `str.cy`, `raw_containers.cy`, `iterators.cy`, `list.cy`, `dict.cy`, and `set.cy` into a single `std` module (`stdlib/std.cy` documents the root exports).
3. Invokes `CylibBuilder` with `linkage=Linkage.STATIC`, `opt_level=2`, `emit_cyi=True`, `load_std_prelude=False`, and `prune_private_template_functions=True`, producing `stdlib/std.cylib` and read-only `stdlib/std.cyi`.

### 6.3 Module Breakdown and Thin-Generic + Truncated-Core Design

| Source File | Exported Types / Entrypoints | Layout & Truncation Strategy |
| --- | --- | --- |
| `stdlib/slice.cy` | `slice` | Plain value class `{ start, stop, step, has_start, has_stop, has_step }` with overloaded 0/1/2/3-argument constructors. |
| `stdlib/str.cy` + `stdlib/unicode_tables.cy` | `str` | 16-byte `{ data: ptr[uint8], len: int64 }`. Fast methods (`__len__`, `byte_at`, `byte_slice`, `__add__`, `__eq__`, `__ne__`, `__hash__`, `__str__`) stay above the truncation line; heavy UTF-8 decoding and UAX #29 grapheme segmentation (`codepoint_at`, `codepoint_len`, `grapheme_len`) are marked `@interface` and precompiled once into `std.cylib`. |
| `stdlib/raw_containers.cy` | 17 `@interface` `std_raw_*` cores (`std_raw_list_*`, `std_raw_dict_*`, `std_raw_set_*`) | Type-erased precompiled cores operating on raw headers + 48-byte `type_desc[T]()` descriptors. Compiled once in `std.cylib` so growth, slicing, open-address probing, rehashing, deep copy, and unwind-safe destruction are never duplicated per `T`. |
| `stdlib/list.cy` | `list[T]` | 24-byte inline `{ __data: ptr[T], __len: int64, __cap: int64 }`. Inlines `__len__`, bounds-checked index GEP, and fast-path `append`; delegates growth, slice/set-slice, concat, contains, copy, and drop to `std_raw_list_*`. |
| `stdlib/dict.cy` | `dict[K: Hashable, V]`, `dict_values[K, V]`, `dict_items[K, V]` | 40-byte inline `{ __keys: ptr[K], __values: ptr[V], __states: ptr[uint8], __len: int64, __cap: int64 }`. Thin generic wrappers over `std_raw_dict_*`, plus ref-counted views (`dict_values`, `dict_items`) with rvalue move hooks (`__values_take__`, `__items_take__`). |
| `stdlib/set.cy` | `set[T: Hashable]` | 32-byte inline `{ __elems: ptr[T], __states: ptr[uint8], __len: int64, __cap: int64 }`. Thin generic wrapper over `std_raw_set_*`. |
| `stdlib/iterators.cy` | `list_iterator[T]`, `dict_key_iterator[K, V]`, `dict_value_iterator[K, V]`, `dict_item_iterator[K, V]`, `set_iterator[T]` | Ref-counted shared-cursor heap iterators supporting both `__next__` (`StopIteration`) and `__next_opt__`, plus zero-alloc borrowed cursors (`_StdListCursor`, `_StdDict*Cursor`, `_StdSetCursor`) returned by `__for_iter__`, and rvalue ownership transfer via `__iter_take__`. |

Container literals (`[1, 2]`, `{"a": 1}`, `{1, 2}`) are lowered in `cyc/mir/std_container_literals.py` into ordinary construction and population calls on `std.list`, `std.dict`, and `std.set`.

### 6.4 End-to-End Decoupling Across ABI, Debug Info, and Tooling

Because `str`, `slice`, `list[T]`, `dict[K, V]`, `set[T]`, views, and iterators are ordinary `std.cylib` classes all the way through the compiler and tooling stack:

- **Parameter-only `ilist[T]`**: Represented via `HirParam.literal_list_only = True` paired with `HirGenericClassType("list", [T])` rather than a dedicated HIR type node, preserving list-literal-only call checking, overload specificity and signature-key separation from `list[T]`, and full `.cylib`/`.cyi` round-trip persistence.
- **Generalized recursive `CallableStorageAbi`**: `cyc/mir/callable_storage_abi.py` and `cyc/codegen/callable_storage_meta.py` use orthogonal recursive constructors (`callable`, `ref`, `array`, `tuple`, `variant`, and cycle-guarded `HirClass` `fields`) instead of container-specific fixed-depth metadata, covering both stdlib containers and user generic classes uniformly.
- **Generic DWARF, DAP, and LSP**: `cyc/codegen/debug_info_types.py` emits generic `HirPtrType` pointers and real source-level class names and fields (`str`, `list[T]`, `dict[K, V]`, `set[T]`, and user generic classes); `dap/` formats real stdlib layouts directly; `lsp/` resolves stdlib members purely from `std.cylib` `HirClass` declarations with go-to-definition landing in `stdlib/std.cyi`.
- **Minimal native support runtime**: `support/` retains only 6 C++ implementation sources (`basic_types.cpp`, `_print.cpp`, `_time.cpp`, `eh.cpp`, `memory.cpp`, `vref.cpp`) compiled into `lljit` with 45 exported runtime symbols (`lljit.cy_support_runtime_symbols()`).

---

## 7. CLI Quick Reference

```bash
# Package a Cy module into a static .cylib + read-only .cyi (default linkage: static)
./cy build --emit cylib mylib.cy -o mylib.cylib

# Package as a native dynamic shared-library .cylib (Mach-O __CY,__cymeta / ELF .cymeta)
./cy build --emit cylib --cylib-linkage dynamic mylib.cy -o mylib.cylib

# Run or build with caller-forced dynamic truncation (derives/reuses .cyd; build converges .cyd)
./cy run --cylib-dynamic mylib app.cy
./cy run --cylib-dynamic std app.cy
./cy build --cylib-dynamic mylib app.cy -o app

# Outer .cylib packaging converging forced-dynamic dependencies (no .cyd needed at runtime)
./cy build --emit cylib --cylib-dynamic mylib wrapper.cy -o wrapper.cylib

# Bootstrap compilation without automatic stdlib/std.cylib prelude
./cy build --no-std --emit cylib raw.cy -o raw.cylib

# Inspect .cylib metadata, verify a .cyi stub, or regenerate a clean .cyi
./cy inspect mylib.cylib [--json]
./cy inspect --check-cyi mylib.cyi mylib.cylib
./cy inspect --emit-cyi mylib.cylib [-o out.cyi]
```
