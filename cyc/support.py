"""Native support symbol linking, JIT execution, and artifact emission.

Reading guide: this module sits after ``cyc.compiler.compile_file``. Read it to
understand how generated LLVM IR is linked with dependency/interface ABI IR,
validated against the native Cy support runtime, and then executed by LLJIT or
emitted as native artifacts.
"""

from __future__ import annotations

import os
import re
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Protocol, cast

if TYPE_CHECKING:
    from cyc.codegen.debug_manifest import CyDebugManifest

from cyc import legacy_llvm_backend
from cyc.build_backend import (
    create_static_archive_in_process,
    link_executable_in_process,
    link_shared_library_in_process,
    require_in_process_linker,
    require_in_process_shared_library_linker,
)
from cyc.cache_root import cy_cache_root as _shared_cache_root
from cyc.compiler import compile_file, compile_file_with_debug_manifest
from cyc.hir.std_prelude import (
    ir_declares_unresolved_std_symbols,
    std_provider_ir_for_linking,
)
from cyc.interface_abi import (
    TypeObjectResultLayoutDescriptor,
    collect_interface_abi_manifests,
    materialize_linked_type_object_constructor_tables,
    materialize_linked_type_object_result_layout_index,
    materialize_linked_type_object_static_tables,
    materialize_linked_vref_witness_lookup_index,
    skipped_linked_type_object_constructor_entries,
)
from cyc.lljit_loader import lljit_backend_error_types, load_lljit
from cyc.optimization import assert_no_inline_primitive_calls, parse_optimization_level
from cyc.profiler import NULL_COMPILER_PROFILER
from cyc.support_artifacts import (
    compile_to_exe as _artifact_compile_to_exe,
)
from cyc.support_artifacts import (
    compile_to_object as _artifact_compile_to_object,
)
from cyc.support_artifacts import (
    compile_to_shared_library as _artifact_compile_to_shared_library,
)
from cyc.support_artifacts import (
    compile_to_static_archive as _artifact_compile_to_static_archive,
)
from cyc.support_artifacts import (
    emit_object as _artifact_emit_object,
)
from cyc.support_runtime_policy import (
    ZERO_COST_EH_PERSONALITY_SYMBOL,
    check_native_runtime_symbols,
    support_runtime_policy_report,
    validate_native_runtime_symbol_table,
    validate_native_runtime_symbols,
)


def _native_backend_failures() -> tuple[type[Exception], ...]:
    """Return exception types allowed to be converted into runtime errors at the support link/execute boundary."""

    return (
        AttributeError,
        KeyError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        *lljit_backend_error_types(),
    )

__all__: list[str] = [
    # Preserve the narrow facade contract and legacy patch seam used by the build artifact orchestrator.
    "compile_file",
    "compile_file_with_debug_manifest",
    "compile_to_exe",
    "compile_to_object",
    "compile_to_shared_library",
    "compile_to_static_archive",
    "create_static_archive_in_process",
    "cy_cache_root",
    "emit_object",
    "execute_linked_ir",
    "init_llvm",
    "ir_needs_native_eh_execution",
    "ir_needs_zero_cost_eh_execution",
    "jit_execute",
    "link_exe",
    "link_shared_library",
    "link_support_into_module",
    "require_in_process_linker",
    "require_in_process_shared_library_linker",
    "reset_jit_state",
]


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZERO_COST_EH_PERSONALITY_RE = re.compile(
    rf"\bpersonality\b[^\n@]*@\"?{re.escape(ZERO_COST_EH_PERSONALITY_SYMBOL)}\"?"
)


class _SupportProfiler(Protocol):
    """Describe the minimal profiler protocol required by support linking/JIT."""

    def stage(self, name: str, **meta: object) -> AbstractContextManager[None]:
        """Return a support phase context."""

        ...

    def event(self, name: str, **meta: object) -> None:
        """Record a support event."""

        ...

    def snapshot(
        self,
        name: str,
        obj: object,
        *,
        kind: str,
        meta: dict[str, object] | None = None,
    ) -> None:
        """Record a support artifact snapshot."""

        ...


class _LinkerCapability(Protocol):
    """Describe the resolved linker capability accepted by the support facade."""

    @property
    def available(self) -> bool:
        """Report whether the linker is available."""

        ...

    @property
    def message(self) -> str:
        """Report capability diagnostic details."""

        ...


class _SupportLLJIT(Protocol):
    """Describe the minimal LLJIT capability required for support linking."""

    def cy_support_runtime_symbols(self) -> object:
        """Return the native Cy runtime symbol table."""

        ...

    def link_ir_modules(
        self,
        main_ir: str,
        modules: list[str],
        *,
        opt_level: int,
        module_name: str,
    ) -> str:
        """Link the main module with dependent LLVM IR."""

        ...


def _dependency_result_drop_exports(
    ir_modules: list[str],
) -> dict[tuple[int, str], tuple[str, ...]]:
    """Read provider symbols, keeping legacy external canonical symbols at higher priority."""
    import re

    result: dict[tuple[int, str], set[str]] = {}
    externally_available: set[tuple[int, str]] = set()
    pattern = re.compile(
        r'(?m)^define\s+(?P<linkage>[^@\n]*?)void\s+@"?(?P<alias>__cy_dependency_drop_'
        + r'[0-9a-f]{64}_(?P<type_id>[0-9a-f]{16}))"?\s*\('
    )
    for ir in ir_modules:
        layouts = collect_interface_abi_manifests([ir]).result_layout_headers
        by_id: dict[int, TypeObjectResultLayoutDescriptor] = {}
        normalized_collisions: set[int] = set()
        for layout in layouts:
            if layout.drop_helper_symbol is None:
                continue
            actual = layout.actual_type_id
            normalized = actual & ((1 << 64) - 1)
            previous = by_id.get(normalized)
            if previous is not None and previous.actual_type_id != actual:
                normalized_collisions.add(normalized)
            by_id[normalized] = layout
        for layout in layouts:
            drop = layout.drop_helper_symbol
            if drop is None:
                continue
            symbol = re.escape(drop)
            definition = re.search(
                rf'(?m)^(?:declare|define)\s+(?P<linkage>[^@\n]*)@(?:"{symbol}"|{symbol})\s*\(',
                ir,
            )
            if definition and not re.search(
                r"\b(?:internal|private|available_externally)\b",
                definition.group("linkage"),
            ):
                externally_available.add((layout.actual_type_id, drop))
        for match in pattern.finditer(ir):
            if re.search(
                r"\b(?:internal|private|available_externally)\b", match.group("linkage")
            ):
                continue
            normalized = int(match.group("type_id"), 16)
            if normalized in normalized_collisions:
                raise ValueError("conflicting signed representations of actual type id")
            layout = by_id.get(normalized)
            if layout is None or layout.drop_helper_symbol is None:
                raise ValueError("invalid dependency result-drop export")
            key = (layout.actual_type_id, layout.drop_helper_symbol)
            result.setdefault(key, set()).add(match.group("alias"))
    # Keep existing dispatch for available legacy symbols so hybrid sidecars do not alter prior behavior.
    for key in externally_available:
        _ = result.pop(key, None)
    return {key: tuple(sorted(aliases)) for key, aliases in result.items()}


def link_support_into_module(
    main_ir: str,
    *,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    profiler: _SupportProfiler | None = None,
    include_std_provider_ir: bool = True,
) -> str:
    """Link compiler-emitted IR with dependency IR and interface ABI metadata.

    Read this after ``compile_file()``: it materializes cross-object interface
    ABI tables, links dependency LLVM modules, validates runtime symbols, then
    runs the same residual checks used for optimized compiler output. Interface
    ABI materialization inputs are metadata sidecars; they are not linked as
    executable LLVM modules.
    """
    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    dependency_irs = list(dependency_ir_modules or ())
    materialization_abi_irs = _interface_abi_materialization_inputs(
        interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
        linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
    )
    if include_std_provider_ir and ir_declares_unresolved_std_symbols(
        main_ir,
        defined_in=(*dependency_irs, *materialization_abi_irs),
    ):
        std_ir = std_provider_ir_for_linking()
        if std_ir is not None:
            dependency_irs.append(std_ir)
    abi_only_irs = list(interface_abi_ir_modules or ())
    with profiler.stage("support.interface_abi.validate"):
        interface_abi_inputs = [
            main_ir,
            *dependency_irs,
            *materialization_abi_irs,
            *abi_only_irs,
        ]
        interface_abi = collect_interface_abi_manifests(interface_abi_inputs)
        profiler.event(
            "support.interface_abi.manifests",
            manifest_count=len(interface_abi.manifests),
            vref_count=interface_abi.vref_count,
            static_count=interface_abi.static_count,
            constructor_count=interface_abi.constructor_count,
            result_layout_count=len(interface_abi.result_layouts),
            merged_vref_count=len(interface_abi.merged_vref_descriptors),
            merged_result_layout_count=len(interface_abi.merged_result_layouts),
            merged_static_count=len(interface_abi.merged_static_tables),
            merged_constructor_count=len(interface_abi.merged_constructor_tables),
            dependency_ir_count=len(dependency_irs),
            materialization_abi_ir_count=len(materialization_abi_irs),
            abi_only_ir_count=len(abi_only_irs),
        )
        main_interface_abi = None
        if dependency_irs or materialization_abi_irs or abi_only_irs:
            main_interface_abi = collect_interface_abi_manifests([main_ir])
            skipped_constructor_entries = skipped_linked_type_object_constructor_entries(
                main_collection=main_interface_abi,
                linkable_collection=interface_abi,
            )
            if skipped_constructor_entries:
                profiler.event(
                    "support.interface_abi.skipped_constructor_entries",
                    skipped_count=len(skipped_constructor_entries),
                    entries=skipped_constructor_entries,
                )
        if dependency_irs or materialization_abi_irs:
            if main_interface_abi is None:
                main_interface_abi = collect_interface_abi_manifests([main_ir])
            linkable_interface_abi = collect_interface_abi_manifests(
                [main_ir, *dependency_irs, *materialization_abi_irs]
            )
            materialized_main_ir = materialize_linked_type_object_static_tables(
                main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
            )
            materialized_main_ir = materialize_linked_vref_witness_lookup_index(
                materialized_main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
            )
            materialized_main_ir = materialize_linked_type_object_result_layout_index(
                materialized_main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
                dependency_drop_exports=_dependency_result_drop_exports(
                    [*dependency_irs, *materialization_abi_irs]
                ),
            )
            materialized_main_ir = materialize_linked_type_object_constructor_tables(
                materialized_main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
            )
            from cyc.interface_abi_fresh_constructors import (
                materialize_fresh_constructor_index,
            )

            materialized_main_ir = materialize_fresh_constructor_index(
                materialized_main_ir, [*dependency_irs, *materialization_abi_irs]
            )
            if materialized_main_ir != main_ir:
                profiler.event(
                    "support.interface_abi.materialized_type_object_tables",
                    merged_result_layout_count=len(linkable_interface_abi.merged_result_layouts),
                    merged_static_count=len(linkable_interface_abi.merged_static_tables),
                    merged_constructor_count=len(linkable_interface_abi.merged_constructor_tables),
                )
                main_ir = materialized_main_ir
    from cyc.jit_backend import check_lljit_backend_capabilities

    capabilities = check_lljit_backend_capabilities(profiler=profiler)
    if not capabilities.available:
        error_prefix = "LLJIT backend unavailable during support linking"
        raise RuntimeError(f"{error_prefix}: {capabilities.message}")
    lljit = cast(_SupportLLJIT, cast(object, load_lljit()))
    try:
        runtime_symbols = cast(dict[str, int], lljit.cy_support_runtime_symbols())
    except AttributeError:
        runtime_symbols = {}
    if not runtime_symbols:
        profiler.event(
            "support.native_runtime_symbols_missing",
            link_support_ir=False,
        )
        raise RuntimeError(
            "Cy LLJIT backend requires built-in Cy support runtime symbols; "
            + "refusing support/support.ll fallback"
        )
    profiler.event(
        "support.native_runtime_symbols",
        symbol_count=len(runtime_symbols),
        link_support_ir=False,
    )
    validate_native_runtime_symbol_table(runtime_symbols, profiler=profiler)

    try:
        with profiler.stage(
            "support.native_link_ir",
            dependency_count=len(dependency_irs),
            support_ir=False,
            opt_level=normalized_opt_level,
        ):
            # Interface ABI sidecars contribute manifests and materialized
            # lookup tables above, but they are not executable modules. Linking
            # them as normal LLVM IR can duplicate module lifecycle symbols
            # such as ``__cy_module_init`` and pull dependency definitions into
            # an IR-only view of object artifacts.
            linked_modules = [*dependency_irs]
            linked_ir = lljit.link_ir_modules(
                main_ir,
                linked_modules,
                opt_level=normalized_opt_level,
                module_name="<cy-support>",
            )
    except _native_backend_failures() as exc:
        profiler.event(
            "support.native_link_ir_failed",
            error=f"{type(exc).__name__}: {exc}",
            fallback=False,
        )
        raise RuntimeError(f"native LLJIT IR linking failed: {exc}") from exc
    with profiler.stage("support.native_runtime_symbol_check"):
        # The linked IR is scanned for its declared symbols once; the report and the
        # validation share the result.
        native_check = check_native_runtime_symbols(linked_ir, runtime_symbols)
        policy_report = support_runtime_policy_report(
            linked_ir, runtime_symbols, check=native_check
        )
        profiler.event(
            "support.runtime_policy_report",
            ok=policy_report.ok,
            declared_count=len(policy_report.declared),
            native_runtime_declared_count=len(policy_report.declared_by_tier["native_runtime"]),
            bitcode_fragment_declared_count=len(policy_report.unsupported_bitcode_fragments),
            native_runtime_missing_count=len(policy_report.native_runtime_missing),
            forbidden_inline_primitive_count=len(policy_report.forbidden_inline_primitives),
            forbidden_bitcode_fragment_count=len(policy_report.forbidden_bitcode_fragments),
        )
        validate_native_runtime_symbols(
            linked_ir,
            runtime_symbols,
            profiler=profiler,
            check=native_check,
        )
    profiler.snapshot("support.linked_ir", linked_ir, kind="llvm-ir")
    with profiler.stage("support.inline_primitive_check", opt_level=normalized_opt_level):
        assert_no_inline_primitive_calls(linked_ir, normalized_opt_level)
    return linked_ir


def _interface_abi_materialization_inputs(
    *,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None,
) -> list[str]:
    """Normalize the new materialization-only ABI input name and old alias."""

    if (
        interface_abi_materialization_ir_modules is not None
        and linkable_interface_abi_ir_modules is not None
    ):
        raise ValueError(
            "pass only interface_abi_materialization_ir_modules; "
            + "linkable_interface_abi_ir_modules is a deprecated compatibility alias"
        )
    return list(
        interface_abi_materialization_ir_modules
        if interface_abi_materialization_ir_modules is not None
        else (linkable_interface_abi_ir_modules or ())
    )


def init_llvm() -> None:
    """Reject the removed legacy llvmlite initialization path."""

    raise RuntimeError(
        "legacy llvmlite/MCJIT initialization has been removed; "
        + "use the native LLJIT backend"
    )


def reset_jit_state(*, shutdown_llvm: bool = False) -> None:
    """Reset legacy facade state and reject old LLVM shutdown semantics."""

    if shutdown_llvm:
        raise RuntimeError(
            "legacy llvmlite shutdown has been removed; "
            + "use LLJIT resource teardown"
        )
    legacy_llvm_backend.reset_jit_state(shutdown_llvm=shutdown_llvm)


def jit_execute(
    ir_str: str,
    module_name: str,
    *,
    opt_level: str | int | None = 0,
    profiler: _SupportProfiler | None = None,
) -> int:
    """Execute linked LLVM IR via the current LLJIT backend."""

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    return _execute_with_lljit_backend(
        ir_str,
        module_name,
        opt_level=normalized_opt_level,
        require_eh=ir_needs_zero_cost_eh_execution(ir_str),
        profiler=profiler,
    )


def ir_needs_zero_cost_eh_execution(ir_str: str) -> bool:
    """Return whether IR contains active Cy zero-cost EH personality use."""

    return bool(ZERO_COST_EH_PERSONALITY_RE.search(ir_str))


def ir_needs_native_eh_execution(ir_str: str) -> bool:
    """Compatibility alias for the old native-executable EH path name."""

    return ir_needs_zero_cost_eh_execution(ir_str)


def _cy_cache_root() -> str:
    return _shared_cache_root()


# Public cache root query contract; keep the legacy private helper for compatible callers.
cy_cache_root = _cy_cache_root


def _execute_with_lljit_backend(
    ir_str: str,
    module_name: str,
    *,
    opt_level: int,
    require_eh: bool,
    profiler: _SupportProfiler,
) -> int:
    from cyc.jit_backend import CyJITOptions, execute_linked_ir_with_lljit

    profiler.event(
        "support.execution.lljit",
        module=module_name,
        opt_level=opt_level,
        require_eh=require_eh,
        use_jitlink=True,
        legacy_fallback=False,
        external_tool_subprocess=False,
    )
    try:
        result = execute_linked_ir_with_lljit(
            ir_str,
            options=CyJITOptions(
                opt_level=opt_level,
                require_eh=require_eh,
                module_name=module_name,
            ),
            profiler=profiler,
        )
        return result.exit_code
    except _native_backend_failures() as exc:
        profiler.event(
            "support.execution.lljit_failed",
            module=module_name,
            error=f"{type(exc).__name__}: {exc}",
            fallback=False,
        )
        raise RuntimeError(f"LLJIT backend failed for {module_name}") from exc


def execute_linked_ir(
    ir_str: str,
    module_name: str,
    *,
    opt_level: str | int | None = 0,
    profiler: _SupportProfiler | None = None,
) -> int:
    """Select zero-cost EH requirements and execute linked LLVM IR."""

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    with profiler.stage(
        "support.execution.select",
        module=module_name,
        opt_level=normalized_opt_level,
    ):
        needs_zero_cost_eh = ir_needs_zero_cost_eh_execution(ir_str)
        profiler.event(
            "support.execution.selected",
            module=module_name,
            backend="lljit",
            opt_level=normalized_opt_level,
            require_eh=needs_zero_cost_eh,
            legacy_fallback=False,
            external_tool_subprocess=False,
        )
    return _execute_with_lljit_backend(
        ir_str,
        module_name,
        opt_level=normalized_opt_level,
        require_eh=needs_zero_cost_eh,
        profiler=profiler,
    )


def compile_to_exe(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    linker_capability: _LinkerCapability | None = None,
    profiler: _SupportProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    """Compile a Cy module and produce an executable artifact."""

    return _artifact_compile_to_exe(
        filepath,
        output,
        main_ir=main_ir,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
        linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
        interface_abi_ir_modules=interface_abi_ir_modules,
        dependency_object_paths=dependency_object_paths,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        linker_capability=linker_capability,
        profiler=profiler,
        debug_info=debug_info,
        debug_manifest=debug_manifest,
    )


def compile_to_shared_library(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    linker_capability: _LinkerCapability | None = None,
    profiler: _SupportProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    """Compile a Cy module to a shared library without invoking external tools."""
    return _artifact_compile_to_shared_library(
        filepath,
        output,
        main_ir=main_ir,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
        linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
        interface_abi_ir_modules=interface_abi_ir_modules,
        dependency_object_paths=dependency_object_paths,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        linker_capability=linker_capability,
        profiler=profiler,
        debug_info=debug_info,
        debug_manifest=debug_manifest,
    )


def compile_to_object(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _SupportProfiler | None = None,
    debug_info: bool = False,
    debug_manifest: CyDebugManifest | None = None,
) -> str:
    """Compile a Cy module to a native object without invoking external tools."""
    return _artifact_compile_to_object(
        filepath,
        output,
        main_ir=main_ir,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
        linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        profiler=profiler,
        debug_info=debug_info,
        debug_manifest=debug_manifest,
    )


def compile_to_static_archive(
    filepath: str,
    output: str | None = None,
    *,
    main_ir: str | None = None,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    dependency_object_paths: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    typeflow_return_gate: str | None = None,
    profiler: _SupportProfiler | None = None,
) -> str:
    """Compile a Cy module and dependency objects into a static archive."""
    return _artifact_compile_to_static_archive(
        filepath,
        output,
        main_ir=main_ir,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
        linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
        interface_abi_ir_modules=interface_abi_ir_modules,
        dependency_object_paths=dependency_object_paths,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        profiler=profiler,
    )


def emit_object(
    ir_str: str,
    output_path: str,
    *,
    opt_level: str | int | None = 0,
) -> None:
    """Compile LLVM IR into a native object file."""

    return _artifact_emit_object(
        ir_str,
        output_path,
        opt_level=opt_level,
    )


def link_exe(
    obj_path: str,
    exe_path: str,
    *,
    extra_sources: list[str] | None = None,
    extra_objects: list[str] | None = None,
    profiler: _SupportProfiler | None = None,
) -> None:
    """Link object files into an executable using the in-process linker."""

    link_executable_in_process(
        obj_path,
        exe_path,
        extra_sources=extra_sources,
        extra_objects=extra_objects,
        profiler=profiler,
    )


def link_shared_library(
    obj_path: str,
    shared_library_path: str,
    *,
    extra_sources: list[str] | None = None,
    extra_objects: list[str] | None = None,
    profiler: _SupportProfiler | None = None,
) -> None:
    """Link object files into a shared library using the in-process linker."""

    link_shared_library_in_process(
        obj_path,
        shared_library_path,
        extra_sources=extra_sources,
        extra_objects=extra_objects,
        profiler=profiler,
    )
