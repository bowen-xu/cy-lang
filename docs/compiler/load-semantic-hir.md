> **Language**: **English** · [简体中文](load-semantic-hir.zh-CN.md)

# `load_semantic_hir` Study Notes

`load_semantic_hir` lives in `cyc/hir/modules.py`. It is the entry point in the Cy compiler for loading a `.cy` source file into a semantically complete HIR module.

Rather than merely parsing the current file, it chains the following steps into one cohesive phase:

- Parse source code and build the initial HIR.
- Inject currently available builtin declarations.
- Inject entry-related declarations such as `__name__` and lambda helper functions.
- Predeclare the current module's signature-level scope so import cycles and function overloads have a visible symbol-table foundation.
- Recursively load import dependencies and resolve imports into concrete HIR bindings.
- Run name resolution, type inference, and constant evaluation.
- Check for global variable initialization cycles.
- Append classes and function declarations transitively depended on by imported functions so downstream lowering and codegen see the complete dependency closure.

Source signature:

```python
def load_semantic_hir(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict | None = None,
    include_entry_declarations: bool = True,
    module_name_override: str | None = None,
) -> HirModule:
```

## Overall Position

In the full compilation pipeline, `load_semantic_hir` is the main entry point from source code into the HIR semantic phase:

```text
compile_file(filepath)
  -> load_semantic_hir(filepath)
       -> parse source
       -> HirBuilder
       -> inject builtins/imports
       -> NameResolver
       -> TypeInferrer
       -> ConstEvaluator
       -> append import dependencies
  -> post-inference HIR passes
  -> MirLowerer
  -> LLVMCodeGen
```

In other words, `load_semantic_hir` does not return raw HIR freshly translated from the syntax tree; it returns an `HirModule` that has already completed name resolution, type inference, and import expansion.

## Parameters

`filepath`

Path to the `.cy` file to load. Internally converted to an absolute path for use in the cache key.

`search_paths`

Import search paths. Defaults to the directory containing the current file and the current working directory:

```python
[os.path.dirname(os.path.abspath(filepath)), "."]
```

`find_module()` later searches these paths as well as the `builtins/` directory.

`compiled`

Shared compilation cache. This dictionary caches both HIR and LLVM IR results. `load_semantic_hir` uses keys of the form:

```text
hir:{abs_path}:{include_entry_declarations}:{module_name}
```

Including `include_entry_declarations` and `module_name` in the key is necessary because the same file has slightly different semantics depending on whether it is loaded as the entry module or as an imported module.

`include_entry_declarations`

Indicates whether the current module is treated as the program entry module:

- `True`: entry module; injects `__name__ = "__main__"`.
- `False`: imported module; injects `__name__ = module_name`.

Recursive import loading passes `False` so imported modules do not behave like the main program.

`module_name_override`

Overrides the module name. Entry files default to the filename stem (without `.cy`); imported modules use the module path from the `import` statement, such as `pkg.math`.

## Main Flow

The function body follows this sequence:

```text
1. Initialize compiled/search_paths
2. Compute abs_path, module_name, cache_key
3. If cache hit, return cached HirModule immediately
4. Parse + HirBuilder to produce initial HirModule
5. Tag module declarations with origin/order metadata
6. Inject builtins
7. Inject __name__ and lambda declarations
8. Predeclare signature scope
9. Store current HirModule in cache and mark _loading=True
10. Resolve and recursively load imports
11. NameResolver
12. TypeInferrer
13. ConstEvaluator
14. Check global initialization cycles
15. Append transitive import dependency declarations
16. Mark _loading=False, update cache, return HirModule
```

The corresponding core snippet in source is:

```python
hir_module, builder = _build_hir(filepath, module_name)
_tag_module_origin(hir_module)
...
inject_builtins(hir_module)

runtime_name = "__main__" if include_entry_declarations else module_name
_inject_entry_declarations(hir_module, module_name, runtime_name, builder)

_predeclare_signature_scope(hir_module)
compiled[cache_key] = hir_module
hir_module._loading = True

_resolve_imports(hir_module, search_paths, compiled)
hir_module = NameResolver().resolve(hir_module)
hir_module = TypeInferrer().infer(hir_module)
hir_module = ConstEvaluator().evaluate(hir_module)
_check_global_initialization_cycles(hir_module)
append_resolved_import_dependencies(hir_module)

hir_module._loading = False
compiled[cache_key] = hir_module
return hir_module
```

## Stage-by-Stage Breakdown

### 1. `_build_hir`

`_build_hir()` reads the source file, invokes `parse()` to produce an ANTLR CST, and uses `HirBuilder` to convert the CST into HIR.

This stage is primarily structural lowering rather than full semantic analysis. For example:

- Functions, classes, variables, and type aliases become HIR declarations.
- Imports become `HirImport` nodes.
- `HirBuilder.visitModule()` enforces module top-level declaration ordering: `main()`, if present, may be defined only once and must appear as the last declaration in the file.
- Type names, variable names, and function calls are not yet finally bound.

Failures during parsing or HIR building are wrapped as:

```text
ModuleLoadError("Parse error in ...")
```

### 2. `_tag_module_origin`

This helper annotates top-level declarations in the current module with provenance metadata:

- `_origin_module_name`
- `_module_order`
- `_class_member_order` for class members

These tags are later used for import dependencies, global initialization, and codegen symbol naming. Their core role is preserving which module originally owned each declaration and its declaration order within that module.

### 3. Builtin Injection

Regular user modules call `inject_builtins(hir_module)`.

In the current implementation, `compile_builtins()` loads the compiled declarations of the implicit builtin modules (`IMPLICIT_BUILTIN_MODULES`, currently `print`) into `BUILTINS_HIR`: from the front-end artifact cache when a previous process stored them, otherwise by compiling the files and storing the result for the next process (`caching.md` §2). `inject_builtins()` then deep-copies them to the front of the current module. The other files under `builtins/` are ordinary imports and are compiled like any user module.

Using `copy.deepcopy()` is critical here: builtin declarations are injected into multiple user modules, so each module must own distinct HIR nodes to prevent subsequent semantic passes from mutating shared nodes across modules.

If the file being loaded itself resides under `builtins/`, builtins are not injected into it; instead, `compile_builtins()` is triggered.

### 4. `_inject_entry_declarations`

This stage additionally injects:

- The global variable `__name__`
- Lambda helper functions collected by the builder

The value of `__name__` is determined by `include_entry_declarations`:

```python
runtime_name = "__main__" if include_entry_declarations else module_name
```

Therefore:

- In an entry file, `__name__` is `"__main__"`.
- In an imported module, `__name__` is its own module name.

This allows Cy programs to check whether the current module is the entry module while preventing imported modules from acting as the main program.

### 5. `_predeclare_signature_scope`

This is one of the easiest steps to overlook in `load_semantic_hir`, yet it is essential.

Before full `NameResolver` runs, it creates an initial scope for the module:

```python
scope = HirScope(parent=None)
hir_module.scope = scope
```

It then predeclares the current module's top-level declarations:

- Functions enter `scope.symbols` and the overload sets.
- Classes enter `scope.symbols`, and class methods are preregistered in their class scopes.
- Type aliases enter `scope.symbols`.
- Global variables enter `scope.symbols`.

It also invokes:

```python
resolver._prepare_overload_metadata(hir_module)
```

This handles duplicate function names and internal mangling for `@overload` functions—for example, renaming multiple candidates sharing a source name to `name__ov1`, `name__ov2`, etc., while preserving `source_name` as the source-level name.

Why predeclare before resolving imports?

Because imports may form cycles. Suppose `a.cy` imports `b.cy` and `b.cy` imports `a.cy`. When `b` needs to reference `a`'s exported symbols, `a` has not yet finished full analysis, but it must at least expose a signature-level scope for import selection and overload binding.

### 6. Pre-Caching and Marking `_loading`

These two lines are the core of the recursive import mechanism:

```python
compiled[cache_key] = hir_module
hir_module._loading = True
```

They execute before `_resolve_imports()`, serving two purposes:

1. If the import graph requests the same module again, it receives the in-progress `HirModule` instead of recursing infinitely.
2. Downstream checks can inspect `_loading` to detect whether a global initializer depends on a module that is still loading, catching initialization cycles.

Note that at this point the cached module is still partial: it has its initial HIR and predeclared scope, but has not yet completed import expansion, name resolution, type inference, or constant evaluation.

### 7. `_resolve_imports`

`_resolve_imports()` iterates over `hir_module.imports`.

For each `HirImport`:

1. Locate the target file via `find_module()`.
2. Recursively call `load_semantic_hir()` to load the imported module.
3. Call `select_imports()` to select imported bindings according to the import form and decorators.
4. Attach resolved results back onto the import node:
   - `_resolved_modules`
   - `_resolved_imports`
5. Remove the processed import from `hir_module.imports`.
6. For namespace imports, insert the module object into the current module's declarations/body.

Two key arguments are passed during recursive loading:

```python
include_entry_declarations=False
module_name_override=imp.module
```

Thus, an imported module:

- Is not treated as an entry module.
- Takes its module name from the import path rather than a bare filename.

### 8. `find_module`

`find_module(name, search_paths)` supports several lookup forms.

For `import foo`:

```text
foo.cy
foo/__init__.cy
```

For `import pkg.foo`:

```text
pkg.foo.cy
pkg/foo.cy
pkg/foo/__init__.cy
```

Search paths include the caller-supplied `search_paths` plus the project's `builtins/` directory, which is why builtin modules can also be resolved via import paths.

### 9. `select_imports`

`select_imports()` lives in `cyc/hir/module_imports.py`. Rather than locating files, it translates an already-loaded `HirModule` into bindings visible to the importing module according to import semantics.

It handles three import forms:

`import module`

Produces a namespace import. The current module receives a namespace symbol bound to the `HirModule`.

`from module import name`

Looks up the exported declaration in the imported module and produces an `HirResolvedImport`:

```python
HirResolvedImport(local_name, imported_module, source_name, mode)
```

`from module import *`

Iterates over all public exports of the imported module.

It also handles import decorators, such as:

```cy
@overload
from other import choose
```

`@overload` sets the import's binding mode to `"append"`, whereas a regular import uses `"replace"`. Currently, `@overload import` requires the imported target to be a function and disallows namespace imports.

### 10. `NameResolver`

Only after import resolution finishes does `load_semantic_hir` run the full `NameResolver().resolve(hir_module)`.

This pass performs complete binding, including:

- Building module, class, function, and block scopes.
- Registering resolved imports into the current module scope.
- Binding `HirNameRef` nodes to their target definitions.
- Computing final visible overload/override sets for functions.
- Resolving semantic references to type names, class names, globals, and function calls.

The core logic for entering import bindings into scope lives in `name_resolution_bindings.py`:

- Namespace imports insert the `HirModule` into the current scope.
- `from module import name` applies `"replace"` or `"append"` according to `HirResolvedImport.mode`.
- Function imports create lazily materialized import bindings that clone/export the overload set when overloads are actually looked up.

This unified design lets both regular imports (replacing the visible function set) and `@overload` imports (appending candidates) share the same binding mechanism.

### 11. `TypeInferrer`

After name resolution, `TypeInferrer().infer(hir_module)` performs type inference.

This pass depends on name resolution results—for instance, a function call must first know which function or overload set its callee refers to before selecting a candidate and inferring the return type from argument types.

Failures are wrapped as:

```text
ModuleLoadError("Type error in ...")
```

### 12. `ConstEvaluator`

After type inference, `ConstEvaluator().evaluate(hir_module)` evaluates compile-time constants.

`load_semantic_hir` runs an initial constant-evaluation pass here. Later, `compile_file()` invokes `_run_post_inference_hir_passes()`, which runs additional semantic passes after monomorphization and related transformations.

### 13. `_check_global_initialization_cycles`

This step checks whether any global variable initializer expression in the current module references a module that still has `_loading=True`.

It skips:

- Builtin declarations.
- Imported declarations.
- Imported dependency declarations.
- Globals without initializers.

If a global initializer depends on a module still being loaded, it raises:

```text
Initialization cycle: global variable x depends on module m while it is still loading
```

This check is more targeted than a blanket import-cycle ban. An import cycle by itself is not necessarily an error, whereas a global initialization cycle that must be evaluated during module loading has undefined evaluation order and must be rejected.

### 14. `append_resolved_import_dependencies`

When importing a single function, the current module nominally imports only that symbol, yet its body may transitively depend on:

- Other functions in its defining module.
- Classes it uses.
- Global variable initializers it references.
- Classes appearing in its type annotations.

`append_resolved_import_dependencies()` walks resolved call and type references and appends these transitive dependencies to the current module's declarations.

This step is critical for downstream MIR lowering and LLVM codegen, because the backend generally expects every function and class referenced during code generation to appear in the current module's declaration list.

Appended declarations are tagged with `_imported_dependency=True` so later stages can distinguish them from declarations written directly in the current module.

## Import Loading Model

Import loading can be visualized as follows:

```mermaid
flowchart TD
    A["load_semantic_hir(a.cy, entry=True)"] --> B["build a initial HIR"]
    B --> C["predeclare a.scope"]
    C --> D["cache a; a._loading=True"]
    D --> E["resolve imports of a"]
    E --> F["load_semantic_hir(b.cy, entry=False)"]
    F --> G["build/predeclare/cache b"]
    G --> H["resolve imports of b"]
    H --> I{"b imports a again?"}
    I -->|yes| J["return cached a partial HIR"]
    I -->|no| K["finish b semantic passes"]
    J --> K
    K --> L["select imports from b into a"]
    L --> M["finish a semantic passes"]
    M --> N["a._loading=False"]
```

In this model, caching a partially analyzed HIR module is intentional rather than a bug.

The key invariant is that the partial HIR has already completed signature-level predeclaration, so other modules can inspect its exported functions, classes, type aliases, and global names.

## Entry Modules vs. Imported Modules

The primary difference when loading the same file as an entry module versus an imported module is `include_entry_declarations`.

Entry module:

```python
load_semantic_hir(path, include_entry_declarations=True)
```

Receives:

```cy
__name__ = "__main__"
```

Imported module:

```python
load_semantic_hir(path, include_entry_declarations=False, module_name_override=imp.module)
```

Receives:

```cy
__name__ = "module_name"
```

In addition, `module_imports.is_exportable_decl()` excludes the imported entry point, so an imported module's `main` is not exported as an ordinary public symbol. This ensures importing a module does not inadvertently import or execute its entry function.

## Relationship to Function Overloading and Overriding

`load_semantic_hir` does not perform overload resolution itself, but it establishes several key prerequisites for the overload mechanism.

First, `_predeclare_signature_scope()` invokes `_prepare_overload_metadata()` early, mangling internal names of same-named functions while preserving `source_name`.

Second, both function declarations and import declarations are unified as binding operations:

```text
def name                       -> replace
@overload def name             -> append
from mod import name           -> replace
@overload from mod import name -> append
```

Third, during `_resolve_imports()`, imports become `HirResolvedImport` nodes whose `mode` is already `"replace"` or `"append"`. When `NameResolver` subsequently registers import bindings, local functions and imported functions follow the exact same rules.

Thus, `load_semantic_hir` acts as the assembly point for overloading, bringing module-level import order, decorator semantics, declaration order, and scope binding together into a single semantic HIR.

## Error Handling

`load_semantic_hir` primarily raises `ModuleLoadError` to callers.

Wrapped error categories include:

- Parse/HIR build errors: `Parse error in ...`
- Missing imports: `Import module not found: ...`
- Import selection errors: e.g., importing a non-existent public symbol or applying `@overload import` to a non-function.
- Name resolution errors: `Name resolution error in ...`
- Type inference errors: `Type error in ...`
- Constant evaluation errors: `Const eval error in ...`
- Global initialization cycles: `Initialization cycle: ...`

When name resolution, type inference, or constant evaluation fails, the function removes the current cache key from `compiled`:

```python
compiled.pop(cache_key, None)
```

This prevents a failed partial module from remaining in the cache and being reused by subsequent compilations.

## Suggested Code Reading Order

If you are studying the compiler implementation through `load_semantic_hir`, follow this order:

1. `cyc/hir/modules.py`
   - `load_semantic_hir`
   - `_build_hir`
   - `_predeclare_signature_scope`
   - `_resolve_imports`
2. `cyc/hir/builder.py`
   - `HirBuilder.visitModule`
   - `visitImport_stmt`
   - `_visit_import_like`
3. `cyc/hir/module_imports.py`
   - `select_imports`
   - `iter_exported_decls`
   - `insert_imported_modules`
4. `cyc/hir/semantic_analysis/name_resolution_bindings.py`
   - `_declare_top_level`
   - `_register_import_binding`
   - `_register_function_binding`
5. `cyc/hir/overloader.py`
   - `ScopeBinding`
   - `apply_binding_to_scope`
   - `lookup_overloads`
6. `cyc/hir/module_dependencies.py`
   - `append_resolved_import_dependencies`
   - `loading_module_refs`

This path covers the core questions: how a file becomes semantic HIR, how imports expand recursively, how function overloads enter scope, and how transitive dependencies are materialized.

## Simplified Walkthrough

Consider:

```cy
# math_utils.cy
def twice(x: int64) -> int64:
    return x * 2
```

```cy
# main.cy
from math_utils import twice

def main() -> int64:
    return twice(21)
```

Loading `main.cy` proceeds roughly as follows:

1. `main.cy` is parsed into HIR; `from math_utils import twice` becomes an `HirImport`.
2. The `print` builtin and `__name__ = "__main__"` are injected.
3. `main.cy`'s own functions and variables are predeclared.
4. `main.cy` is placed in `compiled` with `_loading=True`.
5. `_resolve_imports()` locates `math_utils.cy`.
6. `math_utils.cy` is recursively loaded with `include_entry_declarations=False`, so its `__name__` is `"math_utils"`.
7. `select_imports()` finds `twice` among `math_utils`'s exported declarations and creates `HirResolvedImport(local_name="twice", source_name="twice", mode="replace")`.
8. `NameResolver` registers `twice` in `main`'s module scope.
9. `TypeInferrer` resolves `twice(21)` and verifies argument and return types.
10. `append_resolved_import_dependencies()` ensures `twice` and any transitive dependencies are visible to downstream codegen.
11. `main.cy` is marked `_loading=False` and returned as a complete semantic HIR module.

## Core Takeaways

The key design principle of `load_semantic_hir` is that Cy modules are neither naive textual concatenation nor Python-style modules that execute top-level code on import. Instead, Cy recursively loads module declarations, constructs semantic scopes, and assembles the complete HIR required by the current compilation unit.

Accordingly, its three foundational mechanisms are:

- **Predeclared scope**: makes import cycles and overloads tractable during semantic analysis.
- **Partial-module caching**: prevents infinite recursive import expansion and enables cycle detection.
- **Post-import dependency completion**: ensures that explicitly importing a single symbol still brings its underlying function and class dependencies into the backend.
