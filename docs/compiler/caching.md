> **Language**: **English** · [简体中文](caching.zh-CN.md)

# Caching and Incremental Compilation

Cy caches at three levels with different owners:

1. **Target-level build cache — implemented.** `cy build` and `cy run` skip a target whose recorded inputs, options, compiler, and toolchain are unchanged (§1).
2. **Front-end artifacts of the compiler itself — implemented.** Results that depend only on files shipped with the compiler are computed once and loaded by every later process (§2).
3. **Module, template, and object caches — designed, not yet implemented.** They would make a single compilation reuse per-module results; the design is kept in §3 and tracked in the persistent incremental cache roadmap (UR-001).

## 1. Target-Level Build Cache

### 1.1 Ownership

| Layer | Responsibility |
|---|---|
| Compiler core (`cyc/compilation_inputs.py`) | Mechanism: report every file a compilation reads and how each import resolved |
| Build driver (`cyc/cache/`) | Policy: is the target current, where stamps live, invalidation rules, cleanup |
| Debug adapter, VS Code extension | Invoke `cy build` only; they never decide whether a build is needed |

The compiler reports inputs at the places that actually read files and resolve imports
(`_build_hir`, `_resolve_imports`), so the report cannot drift from the real input set. A `.cylib`
import is recorded as its archive, not as the materialized template in the cache.

### 1.2 Build Stamp

After a successful build the driver writes a small versioned JSON document under
`CY_CACHE_DIR/targets/`:

| Field | Content |
|---|---|
| identity | Command kind, entry path, output path, working directory. One stamp per identity. |
| key | Digest of every non-content factor: `-O`, `-g`, `--emit`, `--no-std`, `--typeflow-return-gate`, explicit link inputs, `--cylib-dynamic`, `CY_LLJIT_PRODUCER_BACKEND`, the compiler distribution fingerprint, and the native toolchain fingerprint (`liblljit_native.dylib`, the support runtime archive, and the system libraries the native library loads) |
| inputs | Every consumed file with its SHA-256 and every import resolution (module name, search paths, resolved path) |
| artifacts | The executable and its sidecars (`-g`: `.cy-debug/<exe>.o`, `<exe>.cy-debug.json`), or the linked IR image of a `cy run` target, each with its SHA-256 |

Files that ship with the compiler (`cyc/`, `typeflow/`, `stdlib/`, `builtins/`, `support/`,
`lljit/src/lljit/`) are not tracked per target; a single digest of the whole distribution
(`cyc/compiler_identity.py`) is part of every key.

### 1.3 Freshness Check

Before compiling, the driver loads the stamp and rebuilds unless all of the following hold. The
checks run in this order, so a stale target is rejected before the last one loads the compiler
frontend:

1. The stamp parses and has the current schema.
2. Its key equals the current key.
3. Every recorded file still has its recorded digest.
4. Every recorded artifact still exists with its recorded digest. This covers a deleted or
   hand-edited binary and a link that was killed halfway.
5. Every recorded import resolves to the same file again. This covers a newly added module that
   shadows an earlier import.

A failed build leaves the previous stamp untouched: the old artifacts still match it, so
restoring the source to its earlier content is a cache hit.

### 1.4 Command-Line Behavior

- `cy build` always prints `Built: <artifact>`; when the target is current it additionally prints
  `Up to date: <artifact>` to stderr and reports the `build.up_to_date` stage to a
  `CY_PROGRESS=1` stream instead of the compile stages.
- `--force-build` rebuilds even when the target is current. What the rebuild produces
  is recorded like that of any other build, so the next build without it finds the
  target up to date. `CY_BUILD_CACHE=0` turns off the target-level cache and the
  front-end artifacts of §2 for a whole shell session, which is the quickest way to
  rule them out when diagnosing a build problem. `--profile` records what actually
  ran, so add `--force-build` to profile a full build of an unchanged target.
- `--explain` makes `build` and `run` say why they did what they did. A kept target
  prints `Inputs, options, toolchain, and artifacts are what the build stamp recorded.`
  after its `Up to date:` line; a rebuilt one prints `Rebuilding <target>: <reason>`.
  The reason names the first check of §1.3 that failed, such as `input changed: <file>`
  or `build options changed: opt_level`, or says that the cache is off, that a rebuild
  was forced, or that there is no stamp yet.
- `--verify-cache` rebuilds a target the cache would keep, as if the cache were off,
  and compares what comes out with what the cache recorded: `Verified:` when every
  artifact, or the image of `cy run`, is the same; `Cache mismatch:` and exit status 1
  when one differs. The rebuild writes the artifacts in place and leaves the stamp
  alone, so a verified stamp stays current and a mismatching one makes the next build
  rebuild. Run it on a real project after a change to the compiler or to the cache: it
  is the test of §1.3. It refuses `--force-build`, a cache that is off, and
  `--emit static-archive`, whose bytes differ between identical builds.
- `cy cache status` shows the cache root and the size of each directory; `cy cache prune
  [--days N]` drops stamps whose targets or dependency sources are gone, together with
  their artifacts, and entries of the caches keyed by content (`cylib-templates`,
  `cylib-objects`, `cyd`, `dependency-objects`) that were not used for `N` days
  (default 30). Using an entry refreshes its recorded time, at most once a day. A stored
  run image or dependency object that no stamp refers to is dropped at the same age: a
  build that stops between writing it and recording its stamp leaves one behind.
  `cy cache clear` removes every cache directory. The same prune also runs automatically
  at most once a day after a stamp is written, so builds in temporary directories do not
  accumulate.
- `cy run` executes the previously linked image of an unchanged target and prints
  `Up to date:` instead of `Compiling`. Programs with an active `.cylib` plan always take the
  full path, because their JIT images depend on dynamic provider loading.

Limits that are deliberate:

- The working directory is part of the target identity, because relative `.` is on the import
  search path. Building the same output from two directories keeps two stamps.
- `--emit cylib` is not cached; it packages through its own builder.
- The system libraries that `liblljit_native.dylib` loads, such as LLVM and lld, take
  part by path, size, and modification time rather than by content: reading the 170 MB of
  LLVM on every build would cost about 85 ms, close to two thirds of an up-to-date check.
  A tool that replaces one of them while keeping the size and the modification time of the
  old file leaves the cache stale, and so does a library that only another one loads. In
  both cases `cy build --force-build` or `cy cache clear` drops what the previous
  toolchain produced. On platforms other than macOS and Linux no library is covered.

### 1.5 On-Disk Layout

```
CY_CACHE_DIR/                   # default: <repo>/.cache/cy
  targets/
    build/<id>.json             # one build stamp per `cy build` target
    run/<id>.json               # one build stamp per `cy run` target
    run/<id>.ll                 # linked IR image a `cy run` target executes
    dependency/<id>.json        # one stamp per dependency source (§1.6)
    dependency/<id>.o           # the object emitted for that source
    dependency/<id>.interface.ll  # interface ABI IR linked beside the object
    .last-trim                  # modification time of the last automatic prune
  hir-artifacts/                  # front-end results derived from compiler-owned inputs (§2)
  cylib-templates/<fingerprint>/  # `.cy` templates materialized from `.cylib` archives
  cylib-objects/<fingerprint>/    # native objects extracted from `.cylib` archives
  cyd/<module>-<fingerprint>/     # dynamic (`.cyd`) images derived from `.cylib` archives
  dependency-objects/<digest>/    # objects of `--dependency-source` inputs while the cache is off
```

### 1.6 Dependency Sources

`--dependency-source FILE` and `--dependency-source-imports` make a build compile dependency
sources once more, each as a module of its own, and emit it as an object
(`cyc/cache/dependency_target.py`). Each dependency source is a target of its own: one stamp
per source and working directory, recording what its compile read, the options that change
the object (optimization level, TypeFlow gate, externalized and module-qualified symbols),
the compiler, the toolchain, and the digests of the object and of the interface ABI sidecar
beside it. While that stamp is current, the build links the stored object instead of
compiling the source again.

The inputs of the dependency become inputs of the program, so a changed dependency source,
or a changed import of one, makes both stale. Editing only the program therefore costs the
same with `--dependency-source-imports` as without it.

With `CY_BUILD_CACHE=0` nothing is recorded: the object is written below
`dependency-objects/` and emitted again by every build.

## 2. Front-End Artifacts Derived From the Compiler

Two front-end results depend only on files that ship with the compiler:

- the public declarations of the `std` prelude, read from `stdlib/std.cylib`;
- the compiled declarations of the `builtins/` modules, such as `print`.

Every process needs them, and no user source can change them, so each is computed once and
stored under `CY_CACHE_DIR/hir-artifacts/`. A later process loads the stored entry instead of
compiling it again (`cyc/hir/hir_artifact_cache.py`).

The prelude entry stores every declaration on its own. A module that is loaded takes its own
copies of the prelude declarations from those bytes, because name binding and type inference
annotate the nodes of a module in place and two modules must never share one. Loading a copy
from bytes is several times faster than deep-copying the node. The bytes store source
locations by value, and every copy takes them from one table per process
(`cyc/hir/location_pickle.py`): a location is immutable, and it is more than half of the
objects of a copy. The entry of the builtin declarations is stored the same way, which halves
the time it takes to load.

An entry's file name carries everything that can change its content: which artifact it is, a
digest of what it was derived from (the fingerprint of the archive and the paths its
declarations point at, such as `stdlib/std.cyi`), a format version, and the compiler
distribution fingerprint of §1.2. A missing, unreadable, or outdated entry is a miss: the
artifact is recomputed and stored, replacing the entry of the previous compiler for the same
input. That fallback is safe only because each artifact is a pure function of the inputs in its
name. At most four entries of each kind are kept, the least recently used one being dropped
first.

The first build of a compiler installation, the first one after `cy cache clear`, and the first
one after any file of the compiler distribution changes recomputes both artifacts once. Every
later build of the same compiler loads them.

## 3. Module, Template, and Object Caches (Design, Not Implemented)

> **Implementation status: not yet implemented.** Today `compile_file()` / `load_semantic_hir()`
> only keep an in-memory `compiled` dictionary scoped to one process, and a module that a
> changed target still imports is compiled again with it. The target-level cache in §1 makes
> unchanged *targets* free, §1.6 reuses the objects of dependency sources, and the design
> below would make changed targets cheaper.

**Evaluated in 2026-12, and deferred.** The second layer was measured before it was designed
in detail. Loading one imported module of a 21-module test program takes about 70 ms in
process: about 21 ms for the copy of the standard prelude the module is given, 27 ms for its
type inference, 6 ms for name binding, 4 ms for parsing and building its HIR, and about 12 ms
for the rest of loading it. An entry that spared a module its parse and build would save
about 5 percent of that. One that spared it name binding and type inference would have to keep
every reference from the module into its own copy of the prelude valid, be keyed on the
content of each direct import, because Cy consumes the bodies of imported declarations, and
be compared with a cache-bypassed build after every compiler change. Nearly a third of the
cost is the prelude, which most modules never mention. The fixed cost of a module was
therefore cut first, from about 260 ms to about 70 ms, and per-module reuse of semantic
results is worth its risk only once a module's own analysis is what remains.

### 3.1 Cache Hierarchy

```
┌─────────────────────────────────────────────────┐
│                Cache Hierarchy                  │
│                                                 │
│  ┌───────────────────────────────────────────┐  │
│  │  Module Cache (module-level)              │  │
│  │  key: (source_hash, dep_hashes...)        │  │
│  │  value: compiled HirModule + MirModule    │  │
│  └───────────────────────────────────────────┘  │
│                        │                        │
│  ┌───────────────────────────────────────────┐  │
│  │  Template Cache (template-instance-level) │  │
│  │  key: (generic_id, concrete_types)        │  │
│  │  value: monomorphized HirFunction         │  │
│  └───────────────────────────────────────────┘  │
│                        │                        │
│  ┌───────────────────────────────────────────┐  │
│  │  Object Cache (object-file-level)         │  │
│  │  key: module_hash                         │  │
│  │  value: .o file path                      │  │
│  └───────────────────────────────────────────┘  │
└─────────────────────────────────────────────────┘
```

### 3.2 Module Cache

```python
@dataclass
class ModuleCacheKey:
    source_hash: str          # SHA256 of source file content
    cyc_version: str          # Compiler distribution fingerprint
    dep_hashes: frozenset[tuple[str, str]]  # (dep_name, dep_hash)
    compile_flags: tuple      # Compilation flags
```

```python
@dataclass
class ModuleCacheValue:
    hir_module: HirModule       # Semantically analyzed HIR
    mir_module: MirModule | None # Lowered MIR
    exported_symbols: dict[str, HirNode]  # Public symbols
    dependencies: list[str]     # Direct dependency module names
```

A module is recompiled when its `source_hash` changes, when any direct dependency's `dep_hash`
changes, when the compiler distribution changes, or when compilation flags change.

### 3.3 Template Instance Cache

```python
@dataclass
class TemplateCacheKey:
    generic_id: str             # Unique identifier of generic function/class (module::name)
    concrete_types: tuple[HirType, ...]  # Concrete type arguments
```

The template instance cache is tied to the module cache: when a module is recompiled, every
template instance belonging to it is invalidated; cross-module instantiations share entries.

### 3.4 Dependency Graph

```python
class DependencyGraph:
    edges: dict[str, set[str]]      # node → direct dependencies
    versions: dict[str, str]        # node → current hash
    status: dict[str, Status]       # UNCOMPILED, COMPILED, DIRTY
```

When module A changes it is marked `DIRTY`, everything reachable from A through the edges is
marked `DIRTY` too, and the next compilation recompiles only those modules. On `import B` the
graph answers whether B is compiled and clean; either way the edge A → B and B's hash in A's
key are recorded.

### 3.5 Cache Manager Interface

```python
class CacheManager:
    def get_module(self, key: ModuleCacheKey) -> ModuleCacheValue | None: ...
    def put_module(self, key: ModuleCacheKey, val: ModuleCacheValue): ...
    def get_template(self, key: TemplateCacheKey) -> TemplateCacheValue | None: ...
    def put_template(self, key: TemplateCacheKey, val: TemplateCacheValue): ...
    def invalidate_module(self, module_name: str): ...
    def get_dep_graph(self) -> DependencyGraph: ...
    def clear(self): ...
```

### 3.6 Planned On-Disk Layout

```
CY_CACHE_DIR/
  modules/
    <hash>.pickle           # Compiled HirModule, keyed with a versioned schema hash
  templates/
    <key_hash>.pickle       # Monomorphized entities
  objects/
    <module>.o              # LLVM compiled object files
  depgraph.pickle           # Persisted dependency graph
```

Serialization must stay versioned, as the entries of §2 already are; an unversioned pickle is
not acceptable.
