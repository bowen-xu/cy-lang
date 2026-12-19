"""Dependency source/object and interface ABI preparation for the Cy CLI."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from collections.abc import Sequence
from contextlib import AbstractContextManager
from functools import partial
from typing import TYPE_CHECKING, Protocol

from cyc.compilation_inputs import CompilationInputs
from cyc.main_models import DependencySourceArtifacts, LinkInputPaths

if TYPE_CHECKING:
    from cyc.cache import DependencyTarget

__all__: list[str] = [
    "dependency_object_abi_irs",
    "dependency_source_artifacts",
    "dependency_source_import_abi_irs",
    "dependency_source_import_artifacts",
    "discover_dependency_object_abi_sidecars",
    "discover_direct_import_source_paths",
    "discover_import_source_paths",
    "prepared_dependency_source_ir",
    "read_ir_inputs",
]

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _DependencyProfiler(Protocol):
    """Describe the minimal profiler protocol required for dependency compilation."""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """Return a dependency compilation phase context."""

        ...

    def event(self, name: str, **meta: object) -> None:
        """Record a dependency compilation event."""

        ...

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Record an intermediate artifact from dependency compilation."""

        ...


def _read_ir_inputs(paths: tuple[str, ...], *, label: str) -> list[str]:
    modules: list[str] = []
    for path in paths:
        try:
            with open(path) as f:
                modules.append(f.read())
        except OSError as e:
            raise RuntimeError(f"failed to read {label} IR file {path}: {e}") from e
    return modules


def _discover_dependency_object_abi_sidecars(paths: tuple[str, ...]) -> tuple[str, ...]:
    sidecars: list[str] = []
    for path in paths:
        abs_path = os.path.abspath(path)
        if not os.path.exists(abs_path):
            raise RuntimeError(f"dependency object file not found: {abs_path}")
        candidates = (
            abs_path + ".interface.ll",
            abs_path + ".cyabi.ll",
            os.path.splitext(abs_path)[0] + ".interface.ll",
            os.path.splitext(abs_path)[0] + ".cyabi.ll",
        )
        for candidate in candidates:
            if os.path.exists(candidate):
                sidecars.append(candidate)
                break
        else:
            expected = ", ".join(candidates)
            message = (
                f"dependency object {abs_path} requires an interface ABI sidecar; "
                + f"looked for {expected}"
            )
            raise RuntimeError(message)
    return tuple(sidecars)


def _dependency_object_abi_irs(link_inputs: LinkInputPaths) -> list[str]:
    sidecars = _discover_dependency_object_abi_sidecars(link_inputs.dependency_object_paths)
    return _read_ir_inputs(sidecars, label="dependency object interface ABI")


def _dependency_source_artifacts(
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None = None,
    typeflow_return_gate: str = "off",
    externalize_imports: bool = False,
    qualify_public_functions: bool = False,
    input_sink: CompilationInputs | None = None,
) -> DependencySourceArtifacts:
    if not link_inputs.dependency_source_paths:
        return DependencySourceArtifacts()

    object_paths: list[str] = []
    sidecar_irs: list[str] = []
    for path in link_inputs.dependency_source_paths:
        abs_path = os.path.abspath(path)
        if not os.path.exists(abs_path):
            raise RuntimeError(f"dependency source file not found: {abs_path}")
        module_name = os.path.splitext(os.path.basename(abs_path))[0]
        object_path, interface_abi_ir = _emit_dependency_source(
            abs_path,
            module_name,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
            externalize_imports=externalize_imports,
            qualify_public_functions=qualify_public_functions,
            input_sink=input_sink,
        )
        object_paths.append(object_path)
        sidecar_irs.append(interface_abi_ir)
    return DependencySourceArtifacts(
        object_paths=tuple(object_paths),
        interface_abi_irs=tuple(sidecar_irs),
    )


def _emit_dependency_source(
    abs_path: str,
    module_name: str,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None,
    typeflow_return_gate: str,
    externalize_imports: bool,
    qualify_public_functions: bool,
    input_sink: CompilationInputs | None,
) -> tuple[str, str]:
    """Compile one dependency source and return its object path and interface ABI IR.

    With the build cache on, the object belongs to a dependency target and is linked as it
    is while the source, what it imports, the options, the compiler, and the toolchain are
    unchanged. What the dependency compile reads is recorded for the target being built
    either way, so that its stamp goes stale when a dependency source changes.
    """

    target = _dependency_object_target(
        abs_path,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        externalize_imports=externalize_imports,
        qualify_public_functions=qualify_public_functions,
    )
    if target is None:
        return _emit_dependency_source_uncached(
            abs_path,
            module_name,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
            externalize_imports=externalize_imports,
            qualify_public_functions=qualify_public_functions,
            input_sink=input_sink,
        )
    reused = target.reuse()
    if reused is not None:
        _record_dependency_inputs(input_sink, reused.inputs)
        if profiler is not None:
            profiler.event("dependency.object_reused", path=abs_path)
        return reused.object_path, reused.interface_abi_ir
    # The `.cylib` package is loaded here rather than with this module: it is large, and
    # every command imports this module, including a build that finds its target up to date.
    from cyc.cylib.archive import write_bytes_atomically
    from cyc.support import emit_object

    dependency_ir = _prepared_dependency_source_ir(
        abs_path,
        opt_level=opt_level,
        profiler=profiler,
        typeflow_return_gate=typeflow_return_gate,
        externalize_imports=externalize_imports,
        qualify_public_functions=qualify_public_functions,
        input_sink=target.inputs,
    )
    object_path, sidecar_path = target.artifact_paths
    os.makedirs(os.path.dirname(object_path), exist_ok=True)
    # Another process may be linking the object this replaces, so the new one is written
    # beside it and moved into place once it is complete.
    partial_path = _new_partial_path(object_path)
    try:
        emit_object(dependency_ir, partial_path, opt_level=opt_level)
    except BaseException:
        _ = _remove_file(partial_path)
        raise
    os.replace(partial_path, object_path)
    write_bytes_atomically(sidecar_path, dependency_ir.encode("utf-8"))

    from cyc.main_cache import record_dependency_object

    record_dependency_object(target)
    _record_dependency_inputs(input_sink, target.inputs)
    return object_path, dependency_ir


def _emit_dependency_source_uncached(
    abs_path: str,
    module_name: str,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None,
    typeflow_return_gate: str,
    externalize_imports: bool,
    qualify_public_functions: bool,
    input_sink: CompilationInputs | None,
) -> tuple[str, str]:
    """Compile one dependency source and emit its object below ``dependency-objects``."""

    from cyc.cache_root import mark_cache_entry_used
    from cyc.support import cy_cache_root, emit_object

    dependency_ir = _prepared_dependency_source_ir(
        abs_path,
        opt_level=opt_level,
        profiler=profiler,
        typeflow_return_gate=typeflow_return_gate,
        externalize_imports=externalize_imports,
        qualify_public_functions=qualify_public_functions,
        input_sink=input_sink,
    )
    digest = hashlib.sha256()
    digest.update(abs_path.encode("utf-8"))
    digest.update(b"\0")
    digest.update(dependency_ir.encode("utf-8"))
    digest.update(b"\0")
    digest.update(f"O{opt_level}".encode())
    artifact_dir = os.path.join(cy_cache_root(), "dependency-objects", digest.hexdigest())
    os.makedirs(artifact_dir, exist_ok=True)
    # Every build emits the object again. Recording the use keeps the entry while builds
    # keep writing into it.
    _ = mark_cache_entry_used(artifact_dir)
    object_path = os.path.join(artifact_dir, f"{module_name}.o")
    emit_object(dependency_ir, object_path, opt_level=opt_level)
    with open(object_path + ".interface.ll", "w") as f:
        _ = f.write(dependency_ir)
    return object_path, dependency_ir


def _new_partial_path(object_path: str) -> str:
    """Return a fresh path beside ``object_path`` for the object while it is being written."""

    handle, path = tempfile.mkstemp(
        prefix=os.path.basename(object_path) + ".",
        suffix=".partial",
        dir=os.path.dirname(object_path),
    )
    os.close(handle)
    return path


def _dependency_object_target(
    abs_path: str,
    *,
    opt_level: int,
    typeflow_return_gate: str,
    externalize_imports: bool,
    qualify_public_functions: bool,
) -> DependencyTarget | None:
    """Return the dependency target of a source, or ``None`` when it cannot be keyed.

    Keying a target needs the native toolchain. Without it no build can run, and the
    normal build path reports that with its own diagnostic.
    """

    # Local imports: the build driver is needed only when a dependency source is emitted.
    from cyc.cache_root import build_cache_enabled
    from cyc.main_cache import dependency_target_for

    if not build_cache_enabled():
        return None
    try:
        return dependency_target_for(
            abs_path,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            externalize_imports=externalize_imports,
            qualify_public_functions=qualify_public_functions,
        )
    except (ImportError, OSError):
        return None


def _record_dependency_inputs(
    input_sink: CompilationInputs | None, inputs: CompilationInputs
) -> None:
    if input_sink is not None:
        input_sink.merge(inputs)


def _remove_file(path: str) -> bool:
    """Remove a file that may not exist and return whether it is gone."""

    try:
        os.unlink(path)
    except OSError:
        return not os.path.exists(path)
    return True


def _prepared_dependency_source_ir(
    abs_path: str,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None,
    typeflow_return_gate: str,
    externalize_imports: bool,
    qualify_public_functions: bool,
    export_symbol_prefix: str | None = None,
    load_std_prelude: bool = True,
    search_paths: Sequence[str] = (),
    input_sink: CompilationInputs | None = None,
) -> str:
    """Compile one dependency source into prepared, separately linkable provider IR."""

    from cyc.compiler import compile_prepared_dependency_ir

    module_name = os.path.splitext(os.path.basename(abs_path))[0]
    preparation = partial(
        _prepare_dependency_source_for_optimization,
        source_path=abs_path,
        module_name=module_name,
        qualify_public_functions=qualify_public_functions,
        export_symbol_prefix=export_symbol_prefix,
    )
    resolved_search_paths = [os.path.dirname(abs_path), *search_paths, PROJECT_ROOT]
    return compile_prepared_dependency_ir(
        abs_path,
        search_paths=resolved_search_paths,
        externalize_imported_dependencies=externalize_imports,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        profiler=profiler,
        prepare_ir_for_optimization=preparation,
        load_std_prelude=load_std_prelude,
        input_sink=input_sink,
    )


def _prepare_dependency_source_for_optimization(
    ir: str,
    *,
    source_path: str,
    module_name: str,
    qualify_public_functions: bool,
    export_symbol_prefix: str | None = None,
) -> str:
    """Preserve dependency ABI, module lifecycle, and destructor providers before LLVM optimization."""
    extra_exports: set[str] = set()
    if qualify_public_functions:
        ir, qualified = _qualify_dependency_source_public_functions(
            ir,
            module_name=module_name,
            public_symbols=_dependency_source_public_function_symbols(source_path),
        )
        extra_exports.update(qualified)
        ir = _export_dependency_source_public_globals(
            ir,
            module_name=module_name,
            public_symbols=_dependency_source_public_global_symbols(source_path),
        )
    if export_symbol_prefix is not None:
        extra_exports.update(_defined_symbols_with_prefix(ir, export_symbol_prefix))
    ir = _prepare_dependency_source_ir(ir, module_name=module_name)
    ir = _internalize_dependency_source_non_abi_definitions(
        ir, extra_exported_symbols=extra_exports
    )
    return _add_dependency_result_drop_exports(ir, provider_key=source_path)


def _defined_symbols_with_prefix(ir: str, prefix: str) -> set[str]:
    """Return defined function symbols in ``ir`` matching ``<prefix>__*``."""

    pattern = re.compile(
        rf'\bdefine\s+(?!internal\b)[^@\n]*@(?:"(?P<quoted>{re.escape(prefix)}__[^"]+)"'
        + rf"|(?P<bare>{re.escape(prefix)}__[\w.$]*))\s*\("
    )
    return {
        match.group("quoted") or match.group("bare")
        for match in pattern.finditer(ir)
    }


def _dependency_source_import_artifacts(
    filepath: str,
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None = None,
    typeflow_return_gate: str = "off",
    input_sink: CompilationInputs | None = None,
) -> DependencySourceArtifacts:
    if not link_inputs.discover_dependency_source_imports:
        return DependencySourceArtifacts()
    import_paths = _discover_import_source_paths(
        filepath, exclude=link_inputs.dependency_source_paths
    )
    if not import_paths:
        return DependencySourceArtifacts()
    return _dependency_source_artifacts(
        LinkInputPaths(dependency_source_paths=import_paths),
        opt_level=opt_level,
        profiler=profiler,
        typeflow_return_gate=typeflow_return_gate,
        externalize_imports=True,
        qualify_public_functions=True,
        input_sink=input_sink,
    )


def _dependency_source_import_abi_irs(
    filepath: str,
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None = None,
    typeflow_return_gate: str = "off",
    input_sink: CompilationInputs | None = None,
) -> list[str]:
    if not link_inputs.discover_dependency_source_imports:
        return []
    import_paths = _discover_import_source_paths(
        filepath, exclude=link_inputs.dependency_source_paths
    )
    if not import_paths:
        return []

    from cyc.compiler import compile_file

    abi_irs: list[str] = []
    for path in import_paths:
        abs_path = os.path.abspath(path)
        dependency_ir = compile_file(
            abs_path,
            search_paths=[
                os.path.dirname(abs_path),
                os.path.dirname(os.path.abspath(filepath)),
                os.getcwd(),
                PROJECT_ROOT,
            ],
            compiled={},
            include_entry_declarations=False,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
            input_sink=input_sink,
        )
        abi_irs.append(dependency_ir)
    return abi_irs


def _discover_import_source_paths(
    filepath: str, *, exclude: tuple[str, ...] = ()
) -> tuple[str, ...]:
    # The `.cylib` package is loaded here for the reason given in ``_emit_dependency_source``.
    from cyc.cylib.loader import template_origin_archive
    from cyc.hir.modules import BUILTINS_DIR, ModuleLoadError, build_hir, find_module

    abs_path = os.path.abspath(filepath)
    builtin_root = os.path.abspath(BUILTINS_DIR)
    excluded = {os.path.abspath(path) for path in exclude}
    discovered: list[str] = []
    seen: set[str] = {abs_path, *excluded}

    def visit(path: str) -> None:
        search_paths = [os.path.dirname(path), os.path.dirname(abs_path), os.getcwd(), PROJECT_ROOT]
        try:
            hir_module, _builder = build_hir(path)
        except ModuleLoadError as e:
            raise RuntimeError(str(e)) from e
        for imp in hir_module.imports:
            module_file = find_module(imp.module, search_paths)
            if not module_file:
                raise RuntimeError(f"Import module not found: {imp.module}")
            module_file = os.path.abspath(module_file)
            if module_file.startswith(builtin_root + os.sep):
                continue
            if template_origin_archive(module_file) is not None:
                # `.cylib` providers ship their own binary payload; never recompile templates.
                continue
            if module_file in seen:
                continue
            seen.add(module_file)
            discovered.append(module_file)
            visit(module_file)

    visit(abs_path)
    return tuple(discovered)


def _discover_direct_import_source_paths(
    filepath: str, *, exclude: tuple[str, ...] = ()
) -> tuple[str, ...]:
    # The `.cylib` package is loaded here for the reason given in ``_emit_dependency_source``.
    from cyc.cylib.loader import template_origin_archive
    from cyc.hir.modules import BUILTINS_DIR, ModuleLoadError, build_hir, find_module

    abs_path = os.path.abspath(filepath)
    search_paths = [os.path.dirname(abs_path), os.getcwd(), PROJECT_ROOT]
    try:
        hir_module, _builder = build_hir(abs_path)
    except ModuleLoadError as e:
        raise RuntimeError(str(e)) from e

    builtin_root = os.path.abspath(BUILTINS_DIR)
    excluded = {os.path.abspath(path) for path in exclude}
    discovered: list[str] = []
    seen: set[str] = {abs_path, *excluded}
    for imp in hir_module.imports:
        module_file = find_module(imp.module, search_paths)
        if not module_file:
            raise RuntimeError(f"Import module not found: {imp.module}")
        module_file = os.path.abspath(module_file)
        if module_file.startswith(builtin_root + os.sep):
            continue
        if template_origin_archive(module_file) is not None:
            continue
        if module_file in seen:
            continue
        seen.add(module_file)
        discovered.append(module_file)
    return tuple(discovered)


def _prepare_dependency_source_ir(ir: str, *, module_name: str) -> str:
    from cyc.vref_abi import module_abi_symbol_component

    component = module_abi_symbol_component(module_name)
    init_symbol = f"__cy_module_{component}_init"
    fini_symbol = f"__cy_module_{component}_fini"
    has_init = _has_global_function_definition(ir, "__cy_module_init")
    has_fini = _has_global_function_definition(ir, "__cy_module_fini")
    ir = _rename_global_symbol(ir, "__cy_module_init", init_symbol)
    ir = _rename_global_symbol(ir, "__cy_module_fini", fini_symbol)
    lifecycle_globals: list[str] = []
    if has_init:
        lifecycle_globals.append(_llvm_global_lifecycle_array("ctors", init_symbol))
    if has_fini:
        lifecycle_globals.append(_llvm_global_lifecycle_array("dtors", fini_symbol))
    if lifecycle_globals:
        ir = ir.rstrip() + "\n\n" + "\n".join(lifecycle_globals) + "\n"
    return ir


def _has_global_function_definition(ir: str, symbol: str) -> bool:
    quoted = rf'@"{re.escape(symbol)}"'
    bare = rf"@{re.escape(symbol)}\b"
    return re.search(rf"\bdefine\b[^\n@]*(?:{quoted}|{bare})\s*\(", ir) is not None


def _rename_global_symbol(ir: str, old: str, new: str) -> str:
    ir = re.sub(rf'@"{re.escape(old)}"', f'@"{new}"', ir)
    return re.sub(rf"@{re.escape(old)}\b", f"@{new}", ir)


def _llvm_global_lifecycle_array(kind: str, symbol: str) -> str:
    return (
        f"@llvm.global_{kind} = appending global [1 x {{ i32, ptr, ptr }}] "
        f'[{{ i32, ptr, ptr }} {{ i32 65535, ptr @"{symbol}", ptr null }}]'
    )


def _dependency_source_public_function_symbols(path: str) -> set[str]:
    from cyc.hir.modules import ModuleLoadError, build_hir
    from cyc.hir.nodes import HirClass, HirFunction
    from cyc.hir.semantic_analysis import new_name_resolver

    try:
        hir_module, _builder = build_hir(path)
    except ModuleLoadError as e:
        raise RuntimeError(str(e)) from e
    new_name_resolver().prepare_overload_metadata(hir_module)
    symbols = {
        decl.name
        for decl in hir_module.declarations
        if isinstance(decl, HirFunction)
        and (decl.source_name or decl.name) != "main"
        and not (decl.source_name or decl.name).startswith("_")
    }
    for decl in hir_module.declarations:
        if not isinstance(decl, HirClass):
            continue
        # Class member resolution allows cross-module access to underscore methods; implicit protocols also rely on these symbols.
        for member in decl.members:
            if isinstance(member, HirFunction):
                symbols.add(f"{decl.name}__{member.name}")
    return symbols


def _dependency_source_public_global_symbols(path: str) -> set[str]:
    from cyc.hir.modules import ModuleLoadError, build_hir
    from cyc.hir.nodes import HirVarDecl

    try:
        hir_module, _builder = build_hir(path)
    except ModuleLoadError as e:
        raise RuntimeError(str(e)) from e
    return {
        decl.name
        for decl in hir_module.declarations
        if isinstance(decl, HirVarDecl) and not decl.name.startswith("_")
    }


def _qualify_dependency_source_public_functions(
    ir: str,
    *,
    module_name: str,
    public_symbols: set[str],
) -> tuple[str, set[str]]:
    qualified: set[str] = set()
    for symbol in sorted(public_symbols, key=len, reverse=True):
        new_symbol = f"{module_name}__{symbol}"
        if symbol == new_symbol:
            continue
        if not _has_global_function_definition(ir, symbol):
            continue
        ir = _rename_global_symbol(ir, symbol, new_symbol)
        qualified.add(new_symbol)
    return ir, qualified


def _export_dependency_source_public_globals(
    ir: str,
    *,
    module_name: str,
    public_symbols: set[str],
) -> str:
    for symbol in sorted(public_symbols, key=len, reverse=True):
        qualified = f"{module_name}__{symbol}"
        ir = re.sub(
            rf'@"{re.escape(qualified)}"\s*=\s*internal\s+global',
            f'@"{qualified}" = global',
            ir,
        )
        ir = re.sub(
            rf"@{re.escape(qualified)}\s*=\s*internal\s+global",
            f"@{qualified} = global",
            ir,
        )
    return ir


def _internalize_dependency_source_non_abi_definitions(
    ir: str,
    *,
    extra_exported_symbols: set[str] | None = None,
) -> str:
    from cyc.interface_abi import collect_interface_abi_manifests

    collection = collect_interface_abi_manifests([ir])
    exported = {
        entry.function_symbol
        for entry in collection.static_entries
        if entry.function_symbol is not None
    }
    exported.update(
        entry.boxed_constructor_helper_symbol
        for entry in collection.constructor_entries
        if entry.boxed_constructor_helper_symbol is not None
    )
    exported.update(_dependency_lifecycle_symbols(ir))
    exported.update(extra_exported_symbols or set())

    def replace(match: re.Match[str]) -> str:
        symbol = match.group("quoted") or match.group("bare")
        if symbol in exported:
            return match.group(0)
        return f"define internal {match.group('body')}"

    return re.sub(
        (
            r'\bdefine\s+(?!internal\b)(?P<body>[^@\n]*@(?:'
            r'"(?P<quoted>[^"]+)"|(?P<bare>[A-Za-z_.$][\w.$]*))\s*\()'
        ),
        replace,
        ir,
    )


def _add_dependency_result_drop_exports(ir: str, *, provider_key: str) -> str:
    """Export a dedicated forwarding symbol while keeping the object's original internal destructor implementation."""
    from cyc.interface_abi import collect_interface_abi_manifests

    layouts = collect_interface_abi_manifests([ir]).result_layout_headers
    provider = hashlib.sha256(provider_key.encode("utf-8")).hexdigest()
    definitions: list[str] = []
    seen: set[tuple[int, str]] = set()
    for layout in layouts:
        drop = layout.drop_helper_symbol
        if drop is None or not _has_global_function_definition(ir, drop):
            continue
        key = (layout.actual_type_id, drop)
        if key in seen:
            continue
        seen.add(key)
        type_id = layout.actual_type_id & ((1 << 64) - 1)
        alias = f"__cy_dependency_drop_{provider}_{type_id:016x}"
        definitions.append(
            f'define void @"{alias}"(ptr %p) {{\n'
            + f'  call void @"{drop}"(ptr %p)\n  ret void\n}}'
        )
    if not definitions:
        return ir
    return ir.rstrip() + "\n\n" + "\n\n".join(definitions) + "\n"


def _dependency_lifecycle_symbols(ir: str) -> set[str]:
    return {
        match.group("symbol")
        for match in re.finditer(r'@llvm\.global_(?:ctors|dtors).*?ptr @"(?P<symbol>[^"]+)"', ir)
    }


def read_ir_inputs(paths: tuple[str, ...], *, label: str) -> list[str]:
    """Read a list of LLVM IR files for consumption by the CLI link phase."""

    return _read_ir_inputs(paths, label=label)


def prepared_dependency_source_ir(
    source_path: str,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None = None,
    typeflow_return_gate: str = "off",
    externalize_imports: bool = True,
    qualify_public_functions: bool = True,
    export_symbol_prefix: str | None = None,
    load_std_prelude: bool = True,
    search_paths: Sequence[str] = (),
) -> str:
    """Compile a dependency source into prepared provider IR.

    The result keeps the module's public ABI exported under module-qualified
    symbols, renames lifecycle hooks, and internalizes everything else, so it
    can be linked next to an importer compiled with externalized imports.

    Args:
        source_path: Cy source file of the provider module.
        opt_level: LLVM optimization level.
        profiler: Optional compilation profiler.
        typeflow_return_gate: TypeFlow return gate mode.
        externalize_imports: Whether the provider's own imports are external.
        qualify_public_functions: Whether public functions get module-qualified symbols.
        export_symbol_prefix: Optional provider module prefix whose lowered
            specialization definitions remain externally visible (used by `.cyd`).
        search_paths: Optional additional import search directories.

    Returns:
        Prepared LLVM IR text.
    """

    abs_path = os.path.abspath(source_path)
    if not os.path.exists(abs_path):
        raise RuntimeError(f"dependency source file not found: {abs_path}")
    return _prepared_dependency_source_ir(
        abs_path,
        opt_level=opt_level,
        profiler=profiler,
        typeflow_return_gate=typeflow_return_gate,
        externalize_imports=externalize_imports,
        qualify_public_functions=qualify_public_functions,
        export_symbol_prefix=export_symbol_prefix,
        load_std_prelude=load_std_prelude,
        search_paths=search_paths,
    )


def dependency_object_abi_irs(link_inputs: LinkInputPaths) -> list[str]:
    """Read the interface ABI sidecar corresponding to an object file."""

    return _dependency_object_abi_irs(link_inputs)


def discover_dependency_object_abi_sidecars(paths: tuple[str, ...]) -> tuple[str, ...]:
    """Discover the interface ABI sidecar path for an object file."""

    return _discover_dependency_object_abi_sidecars(paths)


def dependency_source_artifacts(
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None = None,
    typeflow_return_gate: str = "off",
    externalize_imports: bool = False,
    qualify_public_functions: bool = False,
    input_sink: CompilationInputs | None = None,
) -> DependencySourceArtifacts:
    """Compile explicit dependency sources and return object and interface ABI artifacts."""

    return _dependency_source_artifacts(
        link_inputs,
        opt_level=opt_level,
        profiler=profiler,
        typeflow_return_gate=typeflow_return_gate,
        externalize_imports=externalize_imports,
        qualify_public_functions=qualify_public_functions,
        input_sink=input_sink,
    )


def dependency_source_import_artifacts(
    filepath: str,
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None = None,
    typeflow_return_gate: str = "off",
    input_sink: CompilationInputs | None = None,
) -> DependencySourceArtifacts:
    """Compile the import closure of dependency sources and return link artifacts."""

    return _dependency_source_import_artifacts(
        filepath,
        link_inputs,
        opt_level=opt_level,
        profiler=profiler,
        typeflow_return_gate=typeflow_return_gate,
        input_sink=input_sink,
    )


def dependency_source_import_abi_irs(
    filepath: str,
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler: _DependencyProfiler | None = None,
    typeflow_return_gate: str = "off",
    input_sink: CompilationInputs | None = None,
) -> list[str]:
    """Generate interface ABI IR for the import closure of dependency sources."""

    return _dependency_source_import_abi_irs(
        filepath,
        link_inputs,
        opt_level=opt_level,
        profiler=profiler,
        typeflow_return_gate=typeflow_return_gate,
        input_sink=input_sink,
    )


def discover_import_source_paths(
    filepath: str,
    *,
    exclude: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """Discover the recursive import closure of a source file."""

    return _discover_import_source_paths(filepath, exclude=exclude)


def discover_direct_import_source_paths(
    filepath: str,
    *,
    exclude: tuple[str, ...] = (),
) -> tuple[str, ...]:
    """Discover direct import dependencies of a source file."""

    return _discover_direct_import_source_paths(filepath, exclude=exclude)
