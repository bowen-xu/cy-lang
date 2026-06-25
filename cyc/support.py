"""Native support symbol linking, JIT execution, and artifact emission.

Reading guide: this module sits after ``cyc.compiler.compile_file``. Read it to
understand how generated LLVM IR is linked with dependency/interface ABI IR,
validated against the native Cy support runtime, and then executed by LLJIT or
emitted as native artifacts.
"""

from __future__ import annotations

import os
import re
import tempfile

from cyc.build_backend import (
    create_static_archive_in_process,
    link_executable_in_process,
    link_shared_library_in_process,
    require_in_process_linker,
    require_in_process_shared_library_linker,
)
from cyc.compiler import compile_file
from cyc import legacy_llvm_backend
from cyc.interface_abi import (
    collect_interface_abi_manifests,
    materialize_linked_vref_witness_lookup_index,
    materialize_linked_type_object_constructor_tables,
    materialize_linked_type_object_result_layout_index,
    materialize_linked_type_object_static_tables,
    skipped_linked_type_object_constructor_entries,
)
from cyc.lljit_loader import load_lljit
from cyc.optimization import assert_no_inline_primitive_calls, parse_optimization_level
from cyc.profiler import NULL_COMPILER_PROFILER
from cyc.support_runtime_policy import (
    ZERO_COST_EH_PERSONALITY_SYMBOL,
    support_runtime_policy_report,
    validate_native_runtime_symbols,
    validate_native_runtime_symbol_table,
)


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZERO_COST_EH_PERSONALITY_RE = re.compile(
    rf"\bpersonality\b[^\n@]*@\"?{re.escape(ZERO_COST_EH_PERSONALITY_SYMBOL)}\"?"
)


def link_support_into_module(
    main_ir: str,
    *,
    dependency_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_materialization_ir_modules: list[str] | tuple[str, ...] | None = None,
    linkable_interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    interface_abi_ir_modules: list[str] | tuple[str, ...] | None = None,
    opt_level: str | int | None = 0,
    profiler=None,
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
    abi_only_irs = list(interface_abi_ir_modules or ())
    with profiler.stage("support.interface_abi.validate"):
        interface_abi_inputs = [main_ir, *dependency_irs, *materialization_abi_irs, *abi_only_irs]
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
            linkable_interface_abi = collect_interface_abi_manifests([main_ir, *dependency_irs, *materialization_abi_irs])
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
            )
            materialized_main_ir = materialize_linked_type_object_constructor_tables(
                materialized_main_ir,
                main_collection=main_interface_abi,
                linkable_collection=linkable_interface_abi,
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
        raise RuntimeError(f"LLJIT backend unavailable during support linking: {capabilities.message}")
    lljit = load_lljit()
    runtime_symbols = (
        lljit.cy_support_runtime_symbols()
        if hasattr(lljit, "cy_support_runtime_symbols")
        else {}
    )
    if not runtime_symbols:
        profiler.event(
            "support.native_runtime_symbols_missing",
            link_support_ir=False,
        )
        raise RuntimeError(
            "Cy LLJIT backend requires built-in Cy support runtime symbols; "
            "refusing support/support.ll fallback"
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
    except Exception as exc:
        profiler.event(
            "support.native_link_ir_failed",
            error=f"{type(exc).__name__}: {exc}",
            fallback=False,
        )
        raise RuntimeError(f"native LLJIT IR linking failed: {exc}") from exc
    with profiler.stage("support.native_runtime_symbol_check"):
        policy_report = support_runtime_policy_report(linked_ir, runtime_symbols)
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
        validate_native_runtime_symbols(linked_ir, runtime_symbols, profiler=profiler)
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

    if interface_abi_materialization_ir_modules is not None and linkable_interface_abi_ir_modules is not None:
        raise ValueError(
            "pass only interface_abi_materialization_ir_modules; "
            "linkable_interface_abi_ir_modules is a deprecated compatibility alias"
        )
    return list(
        interface_abi_materialization_ir_modules
        if interface_abi_materialization_ir_modules is not None
        else (linkable_interface_abi_ir_modules or ())
    )


def init_llvm() -> None:
    raise RuntimeError("legacy llvmlite/MCJIT initialization has been removed; use the native LLJIT backend")


def reset_jit_state(*, shutdown_llvm: bool = False) -> None:
    if shutdown_llvm:
        raise RuntimeError("legacy llvmlite shutdown has been removed; use LLJIT resource teardown")
    legacy_llvm_backend.reset_jit_state(shutdown_llvm=shutdown_llvm)


def jit_execute(ir_str: str, module_name: str, *, opt_level: str | int | None = 0, profiler=None) -> int:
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
    return os.environ.get("CY_CACHE_DIR", os.path.join(PROJECT_ROOT, ".cache", "cy"))


def _execute_with_lljit_backend(
    ir_str: str,
    module_name: str,
    *,
    opt_level: int,
    require_eh: bool,
    profiler,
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
    except Exception as exc:
        profiler.event(
            "support.execution.lljit_failed",
            module=module_name,
            error=f"{type(exc).__name__}: {exc}",
            fallback=False,
        )
        raise RuntimeError(f"LLJIT backend failed for {module_name}") from exc


def execute_linked_ir(ir_str: str, module_name: str, *, opt_level: str | int | None = 0, profiler=None) -> int:
    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    with profiler.stage("support.execution.select", module=module_name, opt_level=normalized_opt_level):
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
    linker_capability=None,
    profiler=None,
) -> str:
    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    if linker_capability is None:
        linker_capability = require_in_process_linker(profiler=profiler, context="cy build executable generation")
    elif not getattr(linker_capability, "available", False):
        raise RuntimeError(f"cy build executable generation requires in-process executable linking: {linker_capability.message}")
    dependency_objects = tuple(os.path.abspath(path) for path in (dependency_object_paths or ()))
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")
    ir_str = main_ir
    if ir_str is None:
        ir_str = compile_file(
            filepath,
            opt_level=normalized_opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
    linked_ir = link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_interface_abi_materialization_inputs(
            interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )

    exe_file = os.path.abspath(output or filepath.replace(".cy", ""))
    exe_parent = os.path.dirname(exe_file) or "."
    os.makedirs(exe_parent, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".build-exe-", dir=exe_parent) as tmpdir:
        obj_file = os.path.join(tmpdir, os.path.basename(exe_file) + ".o")
        with profiler.stage("build.emit_object", output=obj_file, opt_level=normalized_opt_level):
            emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_exe", output=exe_file):
            link_exe(obj_file, exe_file, extra_objects=list(dependency_objects), profiler=profiler)
    return exe_file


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
    linker_capability=None,
    profiler=None,
) -> str:
    """Compile a Cy module to a shared library without invoking external tools."""

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    if linker_capability is None:
        linker_capability = require_in_process_shared_library_linker(
            profiler=profiler,
            context="cy build shared-library generation",
        )
    elif not getattr(linker_capability, "available", False):
        raise RuntimeError(
            "cy build shared-library generation requires in-process shared-library linking: "
            f"{linker_capability.message}"
        )
    dependency_objects = tuple(os.path.abspath(path) for path in (dependency_object_paths or ()))
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")
    ir_str = main_ir
    if ir_str is None:
        ir_str = compile_file(
            filepath,
            opt_level=normalized_opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
    linked_ir = link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_interface_abi_materialization_inputs(
            interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )

    shared_file = os.path.abspath(output or os.path.splitext(filepath)[0] + ".so")
    shared_parent = os.path.dirname(shared_file) or "."
    os.makedirs(shared_parent, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".build-shared-", dir=shared_parent) as tmpdir:
        obj_file = os.path.join(tmpdir, os.path.basename(shared_file) + ".o")
        with profiler.stage("build.emit_object", output=obj_file, opt_level=normalized_opt_level):
            emit_object(linked_ir, obj_file, opt_level=normalized_opt_level)
        with profiler.stage("build.link_shared_library", output=shared_file):
            link_shared_library(
                obj_file,
                shared_file,
                extra_objects=list(dependency_objects),
                profiler=profiler,
            )
    return shared_file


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
    profiler=None,
) -> str:
    """Compile a Cy module to a native object without invoking external tools."""

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    ir_str = main_ir
    if ir_str is None:
        ir_str = compile_file(
            filepath,
            opt_level=normalized_opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
    linked_ir = link_support_into_module(
        ir_str,
        dependency_ir_modules=dependency_ir_modules,
        interface_abi_materialization_ir_modules=_interface_abi_materialization_inputs(
            interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
            linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
        ),
        interface_abi_ir_modules=interface_abi_ir_modules,
        opt_level=normalized_opt_level,
        profiler=profiler,
    )
    object_file = os.path.abspath(output or os.path.splitext(filepath)[0] + ".o")
    with profiler.stage("build.emit_object", output=object_file, opt_level=normalized_opt_level):
        emit_object(linked_ir, object_file, opt_level=normalized_opt_level)
    return object_file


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
    profiler=None,
) -> str:
    """Compile a Cy module and dependency objects into a static archive."""

    profiler = profiler or NULL_COMPILER_PROFILER
    normalized_opt_level = parse_optimization_level(opt_level)
    dependency_objects = tuple(os.path.abspath(path) for path in (dependency_object_paths or ()))
    for path in dependency_objects:
        if not os.path.exists(path):
            raise RuntimeError(f"dependency object file not found: {path}")

    archive_file = os.path.abspath(output or os.path.splitext(filepath)[0] + ".a")
    archive_parent = os.path.dirname(archive_file) or "."
    os.makedirs(archive_parent, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".build-archive-", dir=archive_parent) as tmpdir:
        object_file = os.path.join(tmpdir, os.path.splitext(os.path.basename(filepath))[0] + ".o")
        compile_to_object(
            filepath,
            object_file,
            main_ir=main_ir,
            dependency_ir_modules=dependency_ir_modules,
            interface_abi_materialization_ir_modules=_interface_abi_materialization_inputs(
                interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                linkable_interface_abi_ir_modules=linkable_interface_abi_ir_modules,
            ),
            interface_abi_ir_modules=interface_abi_ir_modules,
            opt_level=normalized_opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
        with profiler.stage("build.create_static_archive", output=archive_file):
            create_static_archive_in_process(
                archive_file,
                (object_file, *dependency_objects),
                profiler=profiler,
            )
    return archive_file


def emit_object(ir_str: str, output_path: str, *, opt_level: str | int | None = 0) -> None:
    normalized_opt_level = parse_optimization_level(opt_level)
    lljit = load_lljit()
    try:
        lljit.emit_object_file(
            ir_str,
            output_path,
            opt_level=normalized_opt_level,
            module_name=os.path.basename(output_path) or "<cy-object>",
        )
        return
    except Exception as exc:
        raise RuntimeError("native LLJIT object emission failed") from exc


def link_exe(
    obj_path: str,
    exe_path: str,
    *,
    extra_sources: list[str] | None = None,
    extra_objects: list[str] | None = None,
    profiler=None,
) -> None:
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
    profiler=None,
) -> None:
    link_shared_library_in_process(
        obj_path,
        shared_library_path,
        extra_sources=extra_sources,
        extra_objects=extra_objects,
        profiler=profiler,
    )
