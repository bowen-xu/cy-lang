> **Language**: **English** · [简体中文](caching.zh-CN.md)

# Caching and Incremental Compilation Design

> **Implementation status: Not yet implemented.** Currently, `compile_file()` / `load_semantic_hir()` only maintains an in-memory `compiled` dictionary cache scoped to a single compilation run; the dependency object artifact cache is also not equivalent to the persistent module, template, and dependency-graph cache designed in this document. Entry points and completion evidence are tracked in the persistent incremental cache roadmap (not yet implemented).

## 1. Cache Hierarchy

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

---

## 2. Module Cache

### 2.1 Cache Key

```python
@dataclass
class ModuleCacheKey:
    source_hash: str          # SHA256 of source file content
    cyc_version: str          # Compiler version
    dep_hashes: frozenset[tuple[str, str]]  # (dep_name, dep_hash)
    compile_flags: tuple      # Compilation flags
```

### 2.2 Cache Value

```python
@dataclass
class ModuleCacheValue:
    hir_module: HirModule       # Semantically analyzed HIR
    mir_module: MirModule | None # Lowered MIR
    exported_symbols: dict[str, HirNode]  # Public symbols
    dependencies: list[str]     # Direct dependency module names
```

### 2.3 Cache Storage

- Local filesystem: `~/.cache/cyc/modules/<hash>.pickle`
- Or an SQLite database (for higher efficiency)
- In-memory hot cache: keeps the N most recently used modules in memory

### 2.4 Invalidation Conditions

Any of the following triggers module recompilation:
1. Source file content changes (`source_hash` changes)
2. Any direct dependency's `dep_hash` changes
3. Compiler version changes
4. Compilation flags change

---

## 3. Template Instance Cache

### 3.1 Cache Key

```python
@dataclass
class TemplateCacheKey:
    generic_id: str             # Unique identifier of generic function/class (module::name)
    concrete_types: tuple[HirType, ...]  # Concrete type arguments
```

### 3.2 Cache Value

```python
@dataclass
class TemplateCacheValue:
    instantiated: HirFunction | HirClass  # Monomorphized entity
    mir: MirFunction | None               # Lowered MIR
```

### 3.3 Lifecycle

The template instance cache is tied to the module cache:
- When a module is recompiled, all template instance cache entries belonging to that module are invalidated.
- Cross-module template instantiations (e.g., `add(1, 2)` used across multiple modules) share cached entries.

---

## 4. Dependency Graph

### 4.1 Graph Structure

```python
class DependencyGraph:
    # node → set of direct dependencies
    edges: dict[str, set[str]]

    # node → current hash
    versions: dict[str, str]

    # node → compilation status
    status: dict[str, Status]  # UNCOMPILED, COMPILED, DIRTY
```

### 4.2 Dirty Propagation

When module A's source file changes:
1. Mark A as `DIRTY`.
2. Traverse all modules in `edges` that depend on A and recursively mark them as `DIRTY`.
3. On the next compilation, recompile only `DIRTY` modules and their downstream dependents.

### 4.3 Import Handling

```
On encountering `import B`:
  1. Query dependency graph: is B already compiled and CLEAN?
     ├─ Yes → use cache
     └─ No  → recursively compile B
  2. Add edge A → B to the dependency graph
  3. Record B's hash in A's cache key
```

---

## 5. Incremental Compilation Flow

```
cyc compile main.cy
  │
  ├─[1] Resolve import graph: recursively discover all dependencies starting from main.cy
  │
  ├─[2] For each module:
  │     ├─ Compute source_hash
  │     ├─ Query module cache
  │     │   ├─ HIT & CLEAN → skip, reuse cache
  │     │   └─ MISS or DIRTY → [3]
  │     └─ Update dependency graph
  │
  ├─[3] Recompile DIRTY modules:
  │     ├─ Lex/Parse → CST
  │     ├─ HIR Build
  │     ├─ Semantic Analysis (passes)
  │     │   └─ On template call → query/write template instance cache
  │     ├─ MIR Lowering
  │     ├─ Write module cache
  │     └─ LLVM Codegen → .o
  │
  ├─[4] Link all .o files + runtime library → executable
  │
  └─ Done
```

---

## 6. Cache Manager Interface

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

---

## 7. On-Disk Layout

```
~/.cache/cyc/
  modules/
    <hash_1>.pickle      # Compiled HirModule
    <hash_2>.pickle
  templates/
    <key_hash_1>.pickle  # Monomorphized entities
  objects/
    <module>.o           # LLVM compiled object files
  depgraph.pickle        # Persisted dependency graph
  manifest.db            # SQLite: hash → metadata mapping
```
