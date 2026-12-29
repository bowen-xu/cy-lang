"""HIR module loading, builtin injection, and import resolution.

This module is the frontend orchestration layer beneath ``compile_file()``: it
builds source files into initial HIR, injects builtin and entry declarations,
recursively resolves imports, and performs the initial pass of name binding,
type inference, and constant evaluation.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass
from hashlib import sha256
from typing import Final, Protocol, cast

from cyc.compilation_inputs import CompilationInputs, file_sha256
from cyc.cylib.cyi_exporter import cyi_path_for
from cyc.cylib.errors import CylibError
from cyc.cylib.loader import (
    find_cylib,
    materialize_cylib_import,
    remap_hir_provenance_to_cyi,
    template_origin_archive,
)
from cyc.grammar.lexer import LexerError, ParseError, parse, parse_collecting_errors
from cyc.hir.builder import HirBuilder
from cyc.hir.builder_errors import DuplicateKeywordArgumentError
from cyc.hir.const_eval import ConstEvalError, ConstEvaluator
from cyc.hir.diagnostics import DiagnosticSink
from cyc.hir.hir_artifact_cache import (
    UNUSABLE_ARTIFACT_ERRORS,
    load_hir_artifact,
    store_hir_artifact,
)
from cyc.hir.location_pickle import dumps as pickle_builtin_declarations
from cyc.hir.location_pickle import loads as unpickle_builtin_declarations
from cyc.hir.module_dependencies import (
    append_resolved_import_dependencies,
)
from cyc.hir.module_imports import (
    ImportSelectionError,
    insert_imported_modules,
    select_imports,
)
from cyc.hir.module_load_errors import ModuleLoadError
from cyc.hir.module_load_post_analysis import (
    apply_typeflow_return_bootstrap,
    check_global_initialization_cycles,
)
from cyc.hir.module_load_setup import (
    inject_builtin_declarations,
    inject_entry_declarations,
    predeclare_signature_scope,
    tag_module_origin,
)
from cyc.hir.nodes import (
    HirModule,
    HirNode,
)
from cyc.hir.semantic_analysis import (
    NameResolutionError,
    TypeInferError,
    TypeInferrer,
    new_name_resolver,
    new_type_inferrer,
)
from cyc.hir.std_prelude import STDLIB_DIR, inject_std_prelude
from cyc.profiler import NULL_COMPILER_PROFILER
from cyc.recursion_limit import ensure_recursion_headroom

__all__: list[str] = [
    "BUILTINS_DIR",
    "ModuleLoadError",
    "TypeInferrer",
    "build_hir",
    "compile_builtins",
    "find_module",
    "inject_builtins",
    "load_semantic_hir",
]

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
BUILTINS_DIR = os.path.join(PROJECT_ROOT, "builtins")
BUILTINS_HIR: dict[str, list[HirNode]] = {}
# Builtin modules whose declarations every module receives without importing them. Only
# they are compiled up front; the other files under ``builtins/`` are ordinary imports.
IMPLICIT_BUILTIN_MODULES: Final[tuple[str, ...]] = ("print",)
_BUILTIN_ARTIFACT: Final[str] = "builtin-declarations"


class _CompilerProfiler(Protocol):
    """Declare the profiler capabilities required by module loading orchestration."""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """Create a stage timing context with metadata."""

        ...

    def event(self, name: str, **meta: object) -> None:
        """Record a compilation event."""

        ...

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Record a stage artifact snapshot."""

        ...


@dataclass(slots=True)
class _ModuleLoadContext:
    """Hold the shared boundary for an HIR module load and its recursive imports."""

    filepath: str
    search_paths: list[str]
    compiled: dict[str, object]
    include_entry_declarations: bool
    module_name_override: str | None
    typeflow_return_bootstrap: bool
    typeflow_return_bootstrap_strict: bool
    profiler: _CompilerProfiler
    source_overrides: dict[str, str]
    diagnostic_sink: DiagnosticSink | None
    load_std_prelude: bool = True
    input_sink: CompilationInputs | None = None

    @property
    def absolute_path(self) -> str:
        """Return the absolute source file path used for caching and provenance."""

        return os.path.abspath(self.filepath)

    @property
    def module_name(self) -> str:
        """Return the stable module name used for this load."""

        return self.module_name_override or os.path.splitext(
            os.path.basename(self.filepath)
        )[0]

    @property
    def cache_key(self) -> str:
        """Return the HIR cache key including semantic bootstrap options and an optional in-memory override digest."""

        override_text = self.source_overrides.get(self.absolute_path)
        override_suffix = (
            f":override={sha256(override_text.encode('utf-8')).hexdigest()}"
            if override_text is not None
            else ""
        )
        sink_suffix = ":ide_sink=1" if self.diagnostic_sink is not None else ""
        std_suffix = ":no_std=1" if not self.load_std_prelude else ""
        return (
            f"hir:{self.absolute_path}:{self.include_entry_declarations}:"
            f"{self.module_name}:typeflow_return_bootstrap="
            f"{self.typeflow_return_bootstrap}:"
            f"{self.typeflow_return_bootstrap_strict}"
            f"{override_suffix}{sink_suffix}{std_suffix}"
        )

def compile_builtins() -> None:
    """Load the declarations of the implicit builtin modules once per process.

    The declarations depend only on files that ship with the compiler, so a process
    reuses the result the previous one stored instead of compiling the builtins again
    for every build.
    """
    if BUILTINS_HIR:
        return
    cached = _load_cached_builtin_declarations()
    if cached is not None:
        BUILTINS_HIR.update(cached)
        return

    for name in IMPLICIT_BUILTIN_MODULES:
        filepath = os.path.join(BUILTINS_DIR, f"{name}.cy")
        if not os.path.isfile(filepath):
            continue

        with open(filepath, encoding="utf-8") as f:
            source = f.read()
        try:
            cst = parse(source)
        except (LexerError, ParseError):
            continue

        builder = HirBuilder(name)
        hir_module = builder.visit(cst)
        if not isinstance(hir_module, HirModule):
            continue
        inject_std_prelude(hir_module)
        try:
            hir_module = new_name_resolver().resolve(hir_module)
        except NameResolutionError:
            continue

        try:
            hir_module = new_type_inferrer().infer(hir_module)
        except TypeInferError:
            continue

        builtin_decls = [
            decl for decl in hir_module.declarations if not decl.provenance.is_std_prelude
        ]
        for decl in builtin_decls:
            decl.provenance.builtin_module = name
        BUILTINS_HIR[name] = builtin_decls
    if BUILTINS_HIR:
        # Source locations are stored by value and loaded as shared objects, which takes about
        # half the time that building them again for every declaration would.
        store_hir_artifact(
            _BUILTIN_ARTIFACT,
            _builtin_input_key(),
            pickle_builtin_declarations(BUILTINS_HIR),
        )


def _builtin_input_key() -> tuple[str, str]:
    """Return what the builtin declarations are derived from.

    The builtin sources ship with the compiler. The declarations are analyzed against the
    standard prelude and carry the path of its `.cyi`, so that path is an input as well.
    """

    std_cyi = cyi_path_for(os.path.join(STDLIB_DIR, "std.cylib"))
    return BUILTINS_DIR, std_cyi


def _load_cached_builtin_declarations() -> dict[str, list[HirNode]] | None:
    """Return the stored builtin declarations, or ``None`` when no usable entry exists."""

    payload = load_hir_artifact(_BUILTIN_ARTIFACT, _builtin_input_key())
    if not isinstance(payload, bytes):
        return None
    try:
        stored = unpickle_builtin_declarations(payload)
    except UNUSABLE_ARTIFACT_ERRORS:
        # A stored entry that cannot be loaded makes it unusable.
        return None
    if not isinstance(stored, dict) or not stored:
        return None
    declarations: dict[str, list[HirNode]] = {}
    for name, decls in cast(dict[object, object], stored).items():
        if not isinstance(name, str) or not isinstance(decls, list):
            return None
        items = cast(list[object], decls)
        if not all(isinstance(decl, HirNode) for decl in items):
            return None
        declarations[name] = cast(list[HirNode], items)
    return declarations


def inject_builtins(hir_module: HirModule) -> None:
    """Copy precompiled builtin declarations into the target module."""

    if not BUILTINS_HIR:
        compile_builtins()
    inject_builtin_declarations(hir_module, BUILTINS_HIR)


def load_semantic_hir(
    filepath: str,
    *,
    search_paths: list[str] | None = None,
    compiled: dict[str, object] | None = None,
    include_entry_declarations: bool = True,
    module_name_override: str | None = None,
    typeflow_return_bootstrap: bool = False,
    typeflow_return_bootstrap_strict: bool = False,
    profiler: _CompilerProfiler | None = None,
    source_overrides: Mapping[str, str] | None = None,
    diagnostic_sink: DiagnosticSink | None = None,
    load_std_prelude: bool = True,
    input_sink: CompilationInputs | None = None,
) -> HirModule:
    """Load a Cy source file and its import dependencies into a semantically analyzed HIR module.

    The frontend pipeline is:

    ``source → ANTLR CST → initial HIR → builtin/import/entry declarations → name binding
    → type inference → constant evaluation → semantic HirModule``

    The returned module contains the baseline semantic information required by
    subsequent post-inference passes and MIR lowering; this function does not
    perform general monomorphization, MIR lowering, or LLVM codegen.

    Loading also raises the recursion limit of the whole process when it is below what the
    recursive passes need, and nothing lowers it again (see ``cyc.recursion_limit``).

    Args:
        filepath: Path to the Cy source file to load; its absolute path participates
            in the HIR cache key.
        search_paths: Import search paths; defaults to the source directory and
            current directory, supplemented with ``builtins/``.
        compiled: Shared compilation cache; currently stores artifacts from
            different stages such as HIR and LLVM IR.
        include_entry_declarations: Whether to treat as the entry module. Entry
            modules inject ``__name__ = "__main__"``; imported modules use their
            module name.
        module_name_override: Override the default filename-derived module name;
            used during recursive imports to preserve qualified names like ``pkg.math``.
        typeflow_return_bootstrap: Whether to use TypeFlow to fill provable missing
            return types before formal type inference.
        typeflow_return_bootstrap_strict: Whether to abort loading immediately if
            TypeFlow bootstrap fails.
        profiler: Compilation profiler receiving module loading stages, events,
            and HIR snapshots.
        input_sink: Collects every source file, `.cylib` archive, and import resolution
            this load consumes. In-memory source overrides make the report incomplete.

    Returns:
        A ``HirModule`` with import resolution, name binding, type inference,
        and constant evaluation completed.

    Raises:
        ModuleLoadError: If import resolution, name binding, type inference,
            constant evaluation, or initialization cycle detection fails.
    """
    # Name binding and type inference recurse with the shape of the program, so a deep
    # one needs more interpreter frames than CPython allows by default.
    ensure_recursion_headroom()
    normalized_overrides = (
        {os.path.abspath(path): content for path, content in source_overrides.items()}
        if source_overrides
        else {}
    )
    if diagnostic_sink is not None and diagnostic_sink.default_source_path is None:
        diagnostic_sink.default_source_path = os.path.abspath(filepath)
    if input_sink is not None and normalized_overrides:
        # An override replaces a file on disk, so the recorded file set no longer
        # describes what was compiled.
        input_sink.mark_incomplete("in-memory source overrides are active")
    context = _ModuleLoadContext(
        filepath=filepath,
        search_paths=(
            search_paths
            if search_paths is not None
            else [os.path.dirname(os.path.abspath(filepath)), "."]
        ),
        compiled=compiled if compiled is not None else {},
        include_entry_declarations=include_entry_declarations,
        module_name_override=module_name_override,
        typeflow_return_bootstrap=typeflow_return_bootstrap,
        typeflow_return_bootstrap_strict=typeflow_return_bootstrap_strict,
        profiler=profiler or NULL_COMPILER_PROFILER,
        source_overrides=normalized_overrides,
        diagnostic_sink=diagnostic_sink,
        load_std_prelude=load_std_prelude,
        input_sink=input_sink,
    )
    profiler = context.profiler
    compiled = context.compiled
    search_paths = context.search_paths
    abs_path = context.absolute_path
    module_name = context.module_name
    cache_key = context.cache_key
    cached_module = compiled.get(cache_key)
    if isinstance(cached_module, HirModule):
        profiler.event("hir.cache_hit", module=module_name, cache_key=cache_key)
        return cached_module
    profiler.event("hir.cache_miss", module=module_name, cache_key=cache_key)

    # Reading checkpoint: from here to _build_hir() is raw CST -> HIR. Everything
    # after this point progressively adds semantic context used by later phases.
    # Build initial HirModule
    hir_module, builder = _build_hir(
        filepath,
        module_name,
        profiler=profiler,
        source_override=context.source_overrides.get(abs_path),
        diagnostic_sink=diagnostic_sink,
        input_sink=context.input_sink,
    )
    hir_module.source_path = abs_path
    hir_module.include_entry_declarations = include_entry_declarations
    profiler.snapshot(
        "hir.after_build", hir_module, kind="hir", meta={"module": module_name}
    )
    # Before builtin and import declarations enter, record original module
    # ownership and order so provenance remains identifiable if copied later.
    with profiler.stage("hir.tag_origin", module=module_name):
        tag_module_origin(hir_module)
        origin_cylib = template_origin_archive(abs_path)
        if origin_cylib is not None:
            remap_hir_provenance_to_cyi(hir_module, origin_cylib)
    if context.input_sink is not None and origin_cylib is not None:
        # A materialized template is a pure function of its archive, so the archive is
        # the input that matters; template caches may be cleared without invalidating.
        _record_consumed_archive(context.input_sink, origin_cylib)
    if context.load_std_prelude:
        if os.path.abspath(filepath).startswith(os.path.abspath(BUILTINS_DIR) + os.sep):
            # Inject builtin modules directly into each other to avoid circular lookup failures.
            with profiler.stage("builtins.compile", module=module_name):
                compile_builtins()
        else:
            # Inject builtin declarations into non-builtin modules only; skip among builtins.
            with profiler.stage("builtins.inject", module=module_name):
                inject_builtins(hir_module)
        with profiler.stage("std_prelude.inject", module=module_name):
            inject_std_prelude(hir_module)

    # Inject __name__ and lambda helpers; all originate from the current module.
    runtime_name = "__main__" if include_entry_declarations else module_name
    with profiler.stage("entry.inject", module=module_name, runtime_name=runtime_name):
        inject_entry_declarations(
            hir_module,
            module_name,
            runtime_name,
            builder,
            include_module_name_global=context.load_std_prelude or include_entry_declarations,
        )

    # Pre-declare signature-level scopes for import resolution (local declarations only).
    with profiler.stage("signature.predeclare", module=module_name):
        predeclare_signature_scope(hir_module)

    # Cache and mark loading state early so import cycles reuse this module and detect init cycles.
    compiled[cache_key] = hir_module
    hir_module.is_loading = True
    # Resolve import dependencies here, completing provenance, scopes, and dependencies.
    with profiler.stage(
        "imports.resolve", module=module_name, import_count=len(hir_module.imports)
    ):
        _resolve_imports(
            hir_module,
            context,
        )
    profiler.snapshot(
        "hir.after_imports", hir_module, kind="hir", meta={"module": module_name}
    )
    try:
        # Perform name binding, scope linking, and overload resolution.
        with profiler.stage("name_resolution", module=module_name):
            hir_module = new_name_resolver(diagnostic_sink=diagnostic_sink).resolve(
                hir_module
            )
        profiler.snapshot(
            "hir.after_name_resolution",
            hir_module,
            kind="hir",
            meta={"module": module_name},
        )
    except NameResolutionError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e, stage="name_resolution", source_path=abs_path
            )
        else:
            _ = compiled.pop(cache_key, None)
            raise ModuleLoadError(
                f"Name resolution error in {filepath}: {e}",
                span=e.span,
                source_path=abs_path,
            ) from e

    try:
        # TypeInferrer infers types, resolves calls and overloads, and checks types
        # from bound names; generic monomorphization runs later in compile_file's
        # post-inference stage consuming these inference results.
        if typeflow_return_bootstrap:
            with profiler.stage("typeflow.return_bootstrap", module=module_name):
                apply_typeflow_return_bootstrap(
                    hir_module,
                    strict=typeflow_return_bootstrap_strict,
                )
        with profiler.stage("type_inference", module=module_name):
            hir_module = new_type_inferrer(diagnostic_sink=diagnostic_sink).infer(
                hir_module
            )
        profiler.snapshot(
            "hir.after_type_inference",
            hir_module,
            kind="hir",
            meta={"module": module_name},
        )
    except TypeInferError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e, stage="type_inference", source_path=abs_path
            )
        else:
            _ = compiled.pop(cache_key, None)
            raise ModuleLoadError(
                f"Type error in {filepath}: {e}",
                span=e.span,
                source_path=abs_path,
            ) from e

    try:
        # Perform compile-time constant evaluation and propagation.
        with profiler.stage("const_eval", module=module_name):
            hir_module = ConstEvaluator().evaluate(hir_module)
        profiler.snapshot(
            "hir.after_const_eval", hir_module, kind="hir", meta={"module": module_name}
        )
    except ConstEvalError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(e, stage="const_eval", source_path=abs_path)
        else:
            _ = compiled.pop(cache_key, None)
            raise ModuleLoadError(
                f"Const eval error in {filepath}: {e}",
                source_path=abs_path,
            ) from e
    # Check for global initialization cycles once imports, bindings, types, and constants are ready.
    try:
        with profiler.stage("global_init_cycle_check", module=module_name):
            check_global_initialization_cycles(hir_module)
    except ModuleLoadError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e, stage="name_resolution", source_path=abs_path
            )
        else:
            raise
    # Attach final import dependencies back to the module for downstream codegen.
    with profiler.stage("import_dependencies.attach", module=module_name):
        append_resolved_import_dependencies(hir_module)

    hir_module.is_loading = False
    compiled[cache_key] = hir_module
    return hir_module


def find_module(
    name: str,
    search_paths: list[str],
    *,
    source_overrides: Mapping[str, str] | None = None,
) -> str | None:
    """Locate a Cy module across import search paths, in-memory overrides, and the builtin directory.

    Within each search directory a ``.cy`` source wins over a ``.cylib``
    provider; a ``.cylib`` resolves to its verified, materialized template.
    """

    parts = name.split(".")
    overrides = source_overrides or {}
    for path in [*search_paths, STDLIB_DIR, BUILTINS_DIR]:
        candidate = os.path.join(path, f"{name}.cy")
        if os.path.abspath(candidate) in overrides or os.path.exists(candidate):
            return candidate
        if len(parts) > 1:
            candidate = os.path.join(path, *parts) + ".cy"
            if os.path.abspath(candidate) in overrides or os.path.exists(candidate):
                return candidate
        candidate = os.path.join(path, *parts, "__init__.cy")
        if os.path.abspath(candidate) in overrides or os.path.exists(candidate):
            return candidate
        cylib_path = find_cylib(name, [path])
        if cylib_path is not None:
            # A `.cylib` provider is imported through the trusted template
            # extracted from its fingerprinted container, never via `.cyi`.
            try:
                return materialize_cylib_import(cylib_path, name)
            except CylibError as error:
                raise ModuleLoadError(f"invalid .cylib {cylib_path}: {error}") from error
    return None


def _record_consumed_archive(input_sink: CompilationInputs, archive_path: str) -> None:
    """Record a `.cylib` archive by its raw bytes, or flag the report if it vanished."""

    digest = file_sha256(archive_path)
    if digest is None:
        input_sink.mark_incomplete(f"archive disappeared while compiling: {archive_path}")
        return
    input_sink.record_file(archive_path, digest)


def _build_hir(
    filepath: str,
    module_name: str | None = None,
    *,
    profiler: _CompilerProfiler | None = None,
    source_override: str | None = None,
    diagnostic_sink: DiagnosticSink | None = None,
    input_sink: CompilationInputs | None = None,
) -> tuple[HirModule, HirBuilder]:
    """Call parse() to obtain the ANTLR CST, then lower the CST to HIR with HirBuilder.

    This stage performs structural conversion rather than full semantic analysis.
    For example:
    - Functions, classes, variables, and type aliases become HIR declarations.
    - Imports become HirImport nodes.
    - Many type names, variable names, and function calls are not yet finally bound.
    Failures during parsing or building are wrapped as:
    ```
    ModuleLoadError("Parse error in ...")
    ```
    """
    # The parser and the builder recurse with the nesting depth of the source, close to
    # a hundred frames per level of parentheses, brackets, or call arguments.
    ensure_recursion_headroom()
    profiler = profiler or NULL_COMPILER_PROFILER
    abs_path = os.path.abspath(filepath)
    if source_override is not None:
        source = source_override
    else:
        with (
            profiler.stage("source.read", path=abs_path),
            open(filepath, encoding="utf-8") as source_file,
        ):
            source = source_file.read()
        if input_sink is not None and template_origin_archive(abs_path) is None:
            # The digest covers the decoded text, matching how the driver re-reads the
            # file; materialized templates are recorded as their archive by the caller.
            input_sink.record_file(
                abs_path, sha256(source.encode("utf-8")).hexdigest(), is_source_text=True
            )
    module_name = module_name or os.path.splitext(os.path.basename(filepath))[0]
    try:
        with profiler.stage(
            "parse.cst", module=module_name, source_bytes=len(source.encode("utf-8"))
        ):
            if diagnostic_sink is not None:
                cst = parse_collecting_errors(
                    source,
                    diagnostic_sink=diagnostic_sink,
                    source_path=abs_path,
                )
            else:
                cst = parse(source)
        builder = HirBuilder(module_name)
        with profiler.stage("hir.build", module=module_name):
            module = builder.visit(cst)
            if not isinstance(module, HirModule):
                if diagnostic_sink is not None:
                    empty_module = HirModule(name=module_name)
                    empty_module.source_digest = sha256(
                        source.encode("utf-8")
                    ).hexdigest()
                    return empty_module, builder
                raise ModuleLoadError(
                    f"Builder did not produce HirModule for {filepath}",
                    source_path=abs_path,
                )
            module.source_digest = sha256(source.encode("utf-8")).hexdigest()
            return module, builder
    except DuplicateKeywordArgumentError as e:
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e, stage="type_inference", source_path=abs_path
            )
            fallback_module = HirModule(name=module_name)
            fallback_module.source_digest = sha256(source.encode("utf-8")).hexdigest()
            return fallback_module, HirBuilder(module_name)
        raise ModuleLoadError(
            f"Type error in {filepath}: {e}", source_path=abs_path
        ) from e
    except (
        LexerError,
        ParseError,
        TypeError,
        ValueError,
        AttributeError,
        IndexError,
    ) as e:
        err_span = e.span if isinstance(e, (LexerError, ParseError)) else None
        if diagnostic_sink is not None:
            diagnostic_sink.record_exception(
                e,
                stage="parser",
                source_path=abs_path,
                fallback_span=err_span,
            )
            fallback_module = HirModule(name=module_name)
            fallback_module.source_digest = sha256(source.encode("utf-8")).hexdigest()
            return fallback_module, HirBuilder(module_name)
        raise ModuleLoadError(
            f"Parse error in {filepath}: {e}",
            span=err_span,
            source_path=abs_path,
        ) from e


def _resolve_imports(
    hir_module: HirModule,
    context: _ModuleLoadContext,
) -> None:
    """Resolve imports.

    Iterate over `hir_module.imports` of the current module.
    For each `HirImport`:
    1. Locate the actual file with `find_module()`.
    2. Recursively call `load_semantic_hir()` to load the imported module.
    3. Select imported items via `select_imports()` based on import form and decorators.
    4. Attach resolved results back to the import node:
    - `import_metadata.resolved_modules`
    - `import_metadata.resolved_imports`
    5. Remove this import from `hir_module.imports`.
    6. For namespace imports, insert the module object into the current module's declarations/body.

    Two key arguments are passed during recursive loading:
    ```
    include_entry_declarations=False
    module_name_override=imp.module
    ```

    This ensures the imported module:
    - Is not treated as an entry module.
    - Uses the import path as its module name rather than the bare filename.
    """
    profiler = context.profiler
    imported_modules: list[HirModule] = []
    resolved_import_modules: list[HirModule] = []
    for imp in list(hir_module.imports):
        module_file = find_module(
            imp.module,
            context.search_paths,
            source_overrides=context.source_overrides,
        )
        if not module_file:
            if context.diagnostic_sink is not None:
                context.diagnostic_sink.add(
                    f"Import module not found: {imp.module}",
                    stage="import",
                    source_path=context.absolute_path,
                    span=imp.span,
                )
                hir_module.imports.remove(imp)
                continue
            raise ModuleLoadError(
                f"Import module not found: {imp.module}",
                span=imp.span,
                source_path=context.absolute_path,
            )

        if context.input_sink is not None:
            # Recording the resolution lets the build driver detect a newly added
            # module that now shadows this one on the search path.
            context.input_sink.record_import(
                imp.module, context.search_paths, module_file
            )

        try:
            with profiler.stage(
                "imports.load_module", module=imp.module, path=module_file
            ):
                imported = load_semantic_hir(
                    module_file,
                    search_paths=context.search_paths,
                    compiled=context.compiled,
                    include_entry_declarations=False,
                    module_name_override=imp.module,
                    typeflow_return_bootstrap=context.typeflow_return_bootstrap,
                    typeflow_return_bootstrap_strict=context.typeflow_return_bootstrap_strict,
                    profiler=profiler,
                    source_overrides=context.source_overrides,
                    load_std_prelude=context.load_std_prelude,
                    input_sink=context.input_sink,
                )
        except ModuleLoadError as err:
            if context.diagnostic_sink is not None:
                context.diagnostic_sink.record_exception(
                    err,
                    stage="import",
                    source_path=context.absolute_path,
                    fallback_span=imp.span,
                )
                hir_module.imports.remove(imp)
                continue
            raise
        resolved_import_modules.append(imported)
        try:
            with profiler.stage("imports.select", module=imp.module):
                modules, names = select_imports(imported, imp)
        except ImportSelectionError as e:
            if context.diagnostic_sink is not None:
                context.diagnostic_sink.add(
                    str(e),
                    stage="import",
                    source_path=context.absolute_path,
                    span=imp.span,
                )
                hir_module.imports.remove(imp)
                continue
            raise ModuleLoadError(
                str(e), span=imp.span, source_path=context.absolute_path
            ) from e
        imp.import_metadata.resolved_modules = tuple(modules)
        imp.import_metadata.resolved_imports = tuple(names)
        imported_modules.extend(modules)
        hir_module.imports.remove(imp)
    hir_module.module_metadata.resolved_import_modules = tuple(resolved_import_modules)
    with profiler.stage(
        "imports.insert_modules",
        module=hir_module.name,
        module_count=len(imported_modules),
    ):
        insert_imported_modules(hir_module, imported_modules)


# Expose public raw source-to-HIR builder contract; keep private implementation name for legacy internal paths.
build_hir = _build_hir
