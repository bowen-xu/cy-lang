"""Cy compiler command-line entry point.

Reading guide: start here only to understand CLI modes and option plumbing.
The compiler proper begins at ``cyc.compiler.compile_file``; support linking,
JIT, and object emission live in ``cyc.support``. See
``docs/compiler/code-reading-order.md`` for the full route.

Run ``python -m cyc.main --help`` for the usage.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING, Final, TypedDict, cast

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from cyc import main_dependencies
from cyc._main_diagnostics import report_compile_failure
from cyc.compilation_inputs import CompilationInputs
from cyc.hir.diagnostics import DiagnosticSink
from cyc.main_dependencies import (
    dependency_object_abi_irs as load_dependency_object_abi_irs,
)
from cyc.main_dependencies import (
    dependency_source_artifacts as build_dependency_source_artifacts,
)
from cyc.main_dependencies import (
    dependency_source_import_abi_irs as load_dependency_source_import_abi_irs,
)
from cyc.main_dependencies import (
    dependency_source_import_artifacts as build_dependency_source_import_artifacts,
)
from cyc.main_dependencies import (
    read_ir_inputs,
)
from cyc.main_models import (
    CommonCompilerOptions,
    DependencySourceArtifacts,
    LinkInputPaths,
)
from cyc.main_options import (
    parse_common_args,
    usage_error,
    usage_text,
)
from cyc.main_status import (
    show_lljit_status,
)

# Preserve compatibility seam for legacy tests/plugins patching helpers on the facade; actual implementation lives in public modules.
_dependency_object_abi_irs = load_dependency_object_abi_irs
_dependency_source_artifacts = build_dependency_source_artifacts
_dependency_source_import_abi_irs = load_dependency_source_import_abi_irs
_dependency_source_import_artifacts = build_dependency_source_import_artifacts
_read_ir_inputs = read_ir_inputs
_discover_import_source_paths = main_dependencies.discover_import_source_paths
_discover_direct_import_source_paths = main_dependencies.discover_direct_import_source_paths


def _parse_common_args(  # pyright: ignore[reportUnusedFunction]  # Legacy CLI facade patch seam
    args: list[str],
) -> tuple[list[str], CommonCompilerOptions]:
    """Preserve the argument parsing entry point for the legacy CLI facade."""

    return parse_common_args(args)

if TYPE_CHECKING:
    from cyc.cache import BuildTarget
    from cyc.cache.target_stamp import BuildStamp
    from cyc.profiler import CompilerProfileConfig

__all__: list[str] = [
    "CommonCompilerOptions", "DependencySourceArtifacts", "LinkInputPaths",
    "build_file", "emit_ir", "main", "run_file", "show_lljit_status",
]


class _EntrySinkKwargs(TypedDict, total=False):
    """Keyword arguments ``_compile_entry_ir`` adds only when input reporting is active."""

    input_sink: CompilationInputs


# Preserve historical dataclass reflection path; definitions have moved to a side-effect-free model module.
for _model in (CommonCompilerOptions, DependencySourceArtifacts, LinkInputPaths):
    _model.__module__ = __name__
del _model


def __getattr__(name: str) -> object:
    """Provide on-demand CLI facade compatibility aliases for legacy dependency-source helpers."""

    if name in {
        "_dependency_object_abi_irs",
        "_dependency_source_artifacts",
        "_dependency_source_import_abi_irs",
        "_dependency_source_import_artifacts",
        "_discover_direct_import_source_paths",
        "_discover_import_source_paths",
        "_read_ir_inputs",
        "_parse_common_args",
    }:
        return cast(object, globals()[name])
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _compile_entry_ir(
    filepath: str,
    *,
    opt_level: int,
    typeflow_return_gate: str,
    profiler: CompilerProfileConfig | object,
    debug_info: bool,
    externalize_imports: bool,
    load_std_prelude: bool = True,
    diagnostic_sink: DiagnosticSink | None = None,
    input_sink: CompilationInputs | None = None,
) -> str:
    """Compile an entry source file while keeping legacy kwarg call shapes when inactive."""

    from cyc.compiler import compile_file
    from cyc.profiler import CompilerProfiler

    active_profiler = cast(CompilerProfiler, profiler)
    sink_kwargs: _EntrySinkKwargs = (
        {} if input_sink is None else {"input_sink": input_sink}
    )
    if not load_std_prelude:
        return compile_file(
            filepath,
            externalize_imported_dependencies=externalize_imports,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=active_profiler,
            diagnostic_sink=diagnostic_sink,
            debug_info=debug_info,
            load_std_prelude=False,
            **sink_kwargs,
        )
    if externalize_imports and debug_info:
        return compile_file(
            filepath,
            externalize_imported_dependencies=True,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=active_profiler,
            diagnostic_sink=diagnostic_sink,
            debug_info=True,
            **sink_kwargs,
        )
    if externalize_imports:
        return compile_file(
            filepath,
            externalize_imported_dependencies=True,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=active_profiler,
            diagnostic_sink=diagnostic_sink,
            **sink_kwargs,
        )
    if debug_info:
        return compile_file(
            filepath,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=active_profiler,
            diagnostic_sink=diagnostic_sink,
            debug_info=True,
            **sink_kwargs,
        )
    return compile_file(
        filepath,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        profiler=active_profiler,
        diagnostic_sink=diagnostic_sink,
        **sink_kwargs,
    )


def run_file(
    filepath: str,
    *,
    opt_level: int = 0,
    debug_info: bool = False,
    profile_config: CompilerProfileConfig | None = None,
    link_inputs: LinkInputPaths | None = None,
    typeflow_return_gate: str = "off",
    no_std: bool = False,
    diagnostics_json_path: str | None = None,
    target_cache: bool = True,
    force_build: bool = False,
    explain: bool = False,
    verify_cache: bool = False,
) -> None:
    """Compile and execute a Cy source file.

    An unchanged target executes its previously linked image instead of recompiling;
    programs with an active `.cylib` plan always take the full path because their JIT
    images depend on dynamic provider loading. With ``force_build`` the image is linked
    again even when it is current, and what comes out is recorded like that of any
    other run. With ``target_cache`` off the target cache is neither read nor written
    for this call. With ``explain`` the reason a cached image was used or rebuilt is
    printed to stderr. With ``verify_cache`` a target whose image would be used is
    rebuilt instead, the new image is compared with the kept one, and a difference
    ends the command with status 1; the stamp is left as it is.
    """

    from cyc.compiler import CompileError
    from cyc.cylib.link_plan import discover_cylib_link_plan
    from cyc.main_cache import (
        build_cache_enabled,
        record_run_result,
        run_target_for,
        target_or_none,
    )
    from cyc.profiler import create_compiler_profiler
    from cyc.support import execute_linked_ir, link_support_into_module

    profiler = create_compiler_profiler(
        command="run",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
    sink = DiagnosticSink()
    try:
        link_inputs = link_inputs or LinkInputPaths()
        if link_inputs.dependency_object_paths or link_inputs.dependency_source_paths:
            raise RuntimeError(
                "--dependency-object and --dependency-source are only supported "
                + "by `build` and `ir`; "
                + "`run` uses JIT execution"
            )
        cylib_plan = discover_cylib_link_plan(
            filepath, forced_dynamic=link_inputs.forced_dynamic_modules
        )
        uncached = _uncached_run_reason(
            cache_enabled=build_cache_enabled(),
            target_cache=target_cache,
            cylib_active=cylib_plan.active,
        )
        target = (
            target_or_none(
                lambda: run_target_for(
                    filepath,
                    opt_level=opt_level,
                    debug_info=debug_info,
                    no_std=no_std,
                    typeflow_return_gate=typeflow_return_gate,
                    link_inputs=link_inputs,
                )
            )
            if not uncached
            else None
        )
        if target is None and not uncached:
            uncached = _TOOLCHAIN_UNAVAILABLE
        # A forced run has a target to record into, but its stamp is not consulted.
        stamp = None if force_build or target is None else target.current_stamp()
        kept_ir = (
            None if target is None or stamp is None else target.stored_run_image(stamp)
        )
        # Verifying stands in for the cache hit: the target is rebuilt as the cache
        # were off, and what comes out is compared with the image that was kept.
        verifying = verify_cache and kept_ir is not None
        input_sink = target.inputs if target is not None and not verifying else None
        if kept_ir is not None and not verifying:
            with profiler.stage("build.up_to_date", output=os.path.abspath(filepath)):
                print(f"Up to date: {os.path.abspath(filepath)}", file=sys.stderr)
            _say(explain, _MATCHES_STAMP)
            result = execute_linked_ir(
                kept_ir,
                os.path.basename(filepath),
                opt_level=opt_level,
                profiler=profiler,
            )
        else:
            print(f"Compiling {filepath}...", file=sys.stderr)
            if explain:
                print(
                    f"Rebuilding {os.path.abspath(filepath)}: "
                    + (
                        uncached
                        if target is None
                        else _reason(
                            target, stamp, verifying=verifying, forced=force_build
                        )
                    ),
                    file=sys.stderr,
                )
            with cylib_plan.truncation_session():
                ir_str = _compile_entry_ir(
                    filepath,
                    opt_level=opt_level,
                    typeflow_return_gate=typeflow_return_gate,
                    profiler=profiler,
                    debug_info=debug_info,
                    externalize_imports=cylib_plan.active,
                    load_std_prelude=not no_std,
                    diagnostic_sink=sink,
                    input_sink=input_sink,
                )
            dependency_source_import_abi_irs = _dependency_source_import_abi_irs(
                filepath,
                link_inputs,
                opt_level=opt_level,
                profiler=profiler,
                typeflow_return_gate=typeflow_return_gate,
                input_sink=input_sink,
            )
            linked_ir = link_support_into_module(
                ir_str,
                dependency_ir_modules=[
                    *_read_ir_inputs(link_inputs.dependency_ir_paths, label="dependency"),
                    *cylib_plan.jit_dependency_irs(opt_level=opt_level),
                ],
                interface_abi_materialization_ir_modules=[
                    *dependency_source_import_abi_irs,
                    *cylib_plan.interface_abi_irs(),
                ],
                interface_abi_ir_modules=_read_ir_inputs(
                    link_inputs.interface_abi_ir_paths, label="interface ABI"
                ),
                opt_level=opt_level,
                profiler=profiler,
                include_std_provider_ir="std" not in cylib_plan.forced_module_names(),
            )
            if cylib_plan.active:
                linked_ir = cylib_plan.bind_jit_lifecycle(linked_ir)
                _ = cylib_plan.load_dynamic_images(ir_str)
            if verifying:
                _report_verification(linked_ir == kept_ir, os.path.abspath(filepath))
            elif target is not None:
                record_run_result(target, linked_ir)
            result = execute_linked_ir(
                linked_ir,
                os.path.basename(filepath),
                opt_level=opt_level,
                profiler=profiler,
            )
    except (CompileError, RuntimeError, ValueError) as e:
        profiler.finish(status="error", error=str(e))
        report_compile_failure(
            e,
            diagnostics=sink.diagnostics,
            entry_path=filepath,
            diagnostics_json_path=diagnostics_json_path,
        )
        sys.exit(1)
    profiler.finish()

    print(f"exit code: {result}", file=sys.stderr)

def emit_ir(
    filepath: str,
    *,
    opt_level: int = 0,
    debug_info: bool = False,
    profile_config: CompilerProfileConfig | None = None,
    link_inputs: LinkInputPaths | None = None,
    typeflow_return_gate: str = "off",
    no_std: bool = False,
    diagnostics_json_path: str | None = None,
) -> None:
    """Compile a Cy source file and emit the linked LLVM IR to stdout."""

    from cyc.compiler import CompileError
    from cyc.cylib.link_plan import discover_cylib_link_plan
    from cyc.profiler import create_compiler_profiler
    from cyc.support import link_support_into_module

    profiler = create_compiler_profiler(
        command="ir",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
    sink = DiagnosticSink()
    try:
        link_inputs = link_inputs or LinkInputPaths()
        cylib_plan = discover_cylib_link_plan(
            filepath, forced_dynamic=link_inputs.forced_dynamic_modules
        )
        with cylib_plan.truncation_session():
            ir_str = _compile_entry_ir(
                filepath,
                opt_level=opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
                debug_info=debug_info,
                externalize_imports=cylib_plan.active,
                load_std_prelude=not no_std,
                diagnostic_sink=sink,
            )
        dependency_irs = [
            *_read_ir_inputs(link_inputs.dependency_ir_paths, label="dependency"),
            *cylib_plan.jit_dependency_irs(opt_level=opt_level),
        ]
        dependency_source_artifacts = _dependency_source_artifacts(
            link_inputs,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
        )
        dependency_object_abi_irs = _dependency_object_abi_irs(link_inputs)
        dependency_source_import_abi_irs = _dependency_source_import_abi_irs(
            filepath,
            link_inputs,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
        )
        abi_only_irs = _read_ir_inputs(link_inputs.interface_abi_ir_paths, label="interface ABI")
        interface_abi_materialization_irs = [
            *dependency_object_abi_irs,
            *dependency_source_artifacts.interface_abi_irs,
            *dependency_source_import_abi_irs,
            *cylib_plan.interface_abi_irs(),
        ]
        if opt_level or dependency_irs or interface_abi_materialization_irs or abi_only_irs:
            ir_str = link_support_into_module(
                ir_str,
                dependency_ir_modules=dependency_irs,
                interface_abi_materialization_ir_modules=interface_abi_materialization_irs,
                interface_abi_ir_modules=abi_only_irs,
                opt_level=opt_level,
                profiler=profiler,
                include_std_provider_ir="std" not in cylib_plan.forced_module_names(),
            )
        if cylib_plan.forced_module_names():
            _ = cylib_plan.ensure_dynamic_caches(ir_str)
        profiler.finish()
        print(ir_str)
    except (CompileError, RuntimeError, ValueError) as e:
        profiler.finish(status="error", error=str(e))
        report_compile_failure(
            e,
            diagnostics=sink.diagnostics,
            entry_path=filepath,
            diagnostics_json_path=diagnostics_json_path,
        )
        sys.exit(1)

def build_file(
    filepath: str,
    output: str | None = None,
    *,
    emit: str = "executable",
    opt_level: int = 0,
    debug_info: bool = False,
    profile_config: CompilerProfileConfig | None = None,
    link_inputs: LinkInputPaths | None = None,
    typeflow_return_gate: str = "off",
    cylib_linkage: str = "static",
    no_std: bool = False,
    diagnostics_json_path: str | None = None,
    target_cache: bool = True,
    force_build: bool = False,
    explain: bool = False,
    verify_cache: bool = False,
) -> None:
    """Compile a Cy source file into an executable, object, archive, shared library, or `.cylib`.

    An unchanged target keeps its previous artifacts instead of being rebuilt; the
    ``Built:`` line is printed either way. With ``force_build`` the target is built
    again even when it is current, and what comes out is recorded like that of any
    other build, so that the next build finds it up to date. With ``target_cache`` off
    the target cache is neither read nor written for this call. With ``explain`` the
    reason the artifacts were kept or rebuilt is printed to stderr. With
    ``verify_cache`` a target whose artifacts would be kept is rebuilt in place
    instead, each rebuilt artifact is compared with the content the stamp recorded,
    and a difference ends the command with status 1; the stamp is left as it is.
    """

    from cyc.main_cache import (
        build_artifact_paths,
        build_cache_enabled,
        build_target_for,
        record_build_result,
        target_or_none,
    )
    from cyc.profiler import create_compiler_profiler
    from cyc.support_artifacts import default_artifact_path

    profiler = create_compiler_profiler(
        command="build",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
    # Step 1: Ask the build driver whether the previous artifacts are still current.
    # This runs before the compiler and linker are imported, so an up-to-date build
    # pays only for hashing what its stamp recorded.
    target = None
    uncached = _uncached_build_reason(
        cache_enabled=build_cache_enabled(), target_cache=target_cache, emit=emit
    )
    if not uncached:
        target = target_or_none(
            lambda: build_target_for(
                filepath,
                output,
                emit=emit,
                opt_level=opt_level,
                debug_info=debug_info,
                no_std=no_std,
                typeflow_return_gate=typeflow_return_gate,
                cylib_linkage=cylib_linkage,
                link_inputs=link_inputs or LinkInputPaths(),
            )
        )
        if target is None:
            uncached = _TOOLCHAIN_UNAVAILABLE
    # A forced build has a target to record into, but its stamp is not consulted.
    stamp = None if force_build or target is None else target.current_stamp()
    # Verifying stands in for the cache hit: the target is rebuilt as the cache
    # were off, and what comes out is compared with what the stamp recorded.
    verifying = verify_cache and stamp is not None
    if stamp is not None and not verifying:
        artifact = default_artifact_path(filepath, output, emit=emit)
        with profiler.stage("build.up_to_date", output=artifact):
            print(f"Up to date: {artifact}", file=sys.stderr)
        _say(explain, _MATCHES_STAMP)
        profiler.finish()
        print(f"Built: {artifact}")
        return
    if explain:
        artifact = default_artifact_path(filepath, output, emit=emit)
        print(
            f"Rebuilding {artifact}: "
            + (
                uncached
                if target is None
                else _reason(target, stamp, verifying=verifying, forced=force_build)
            ),
            file=sys.stderr,
        )

    from cyc.compiler import CompileError
    from cyc.cylib.link_plan import discover_cylib_link_plan
    from cyc.support import (
        compile_to_exe,
        compile_to_object,
        compile_to_shared_library,
        compile_to_static_archive,
    )

    sink = DiagnosticSink()
    input_sink = target.inputs if target is not None and not verifying else None
    try:
        if emit not in _BUILD_EMIT_KINDS:
            raise ValueError(f"invalid build emit kind: {emit}")
        link_inputs = link_inputs or LinkInputPaths()
        if emit == "cylib":
            from cyc.support_artifacts import compile_to_cylib

            if no_std:
                artifact = compile_to_cylib(
                    filepath,
                    output,
                    linkage=cylib_linkage,
                    opt_level=opt_level,
                    typeflow_return_gate=typeflow_return_gate,
                    forced_dynamic_modules=link_inputs.forced_dynamic_modules,
                    load_std_prelude=False,
                )
            else:
                artifact = compile_to_cylib(
                    filepath,
                    output,
                    linkage=cylib_linkage,
                    opt_level=opt_level,
                    typeflow_return_gate=typeflow_return_gate,
                    forced_dynamic_modules=link_inputs.forced_dynamic_modules,
                )
            profiler.finish()
            print(f"Built: {artifact}")
            return
        final_linker_capability = None
        if emit == "executable":
            from cyc.build_backend import require_in_process_linker

            final_linker_capability = require_in_process_linker(
                profiler=profiler,
                context="cy build executable generation",
            )
        elif emit == "shared-library":
            from cyc.build_backend import require_in_process_shared_library_linker

            final_linker_capability = require_in_process_shared_library_linker(
                profiler=profiler,
                context="cy build shared-library generation",
            )
        cylib_plan = discover_cylib_link_plan(
            filepath, forced_dynamic=link_inputs.forced_dynamic_modules
        )
        from cyc.compiler import compile_file, compile_file_with_debug_manifest

        dependency_source_import_artifacts = _dependency_source_import_artifacts(
            filepath,
            link_inputs,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
            input_sink=input_sink,
        )
        externalize_imports = (
            bool(dependency_source_import_artifacts.object_paths) or cylib_plan.active
        )
        debug_manifest = None
        with cylib_plan.truncation_session():
            if debug_info:
                if no_std:
                    ir_str, debug_manifest = compile_file_with_debug_manifest(
                        filepath,
                        externalize_imported_dependencies=externalize_imports,
                        opt_level=opt_level,
                        typeflow_return_gate=typeflow_return_gate,
                        profiler=profiler,
                        diagnostic_sink=sink,
                        load_std_prelude=False,
                        input_sink=input_sink,
                    )
                else:
                    ir_str, debug_manifest = compile_file_with_debug_manifest(
                        filepath,
                        externalize_imported_dependencies=externalize_imports,
                        opt_level=opt_level,
                        typeflow_return_gate=typeflow_return_gate,
                        profiler=profiler,
                        diagnostic_sink=sink,
                        input_sink=input_sink,
                    )
            else:
                if no_std:
                    ir_str = compile_file(
                        filepath,
                        externalize_imported_dependencies=externalize_imports,
                        opt_level=opt_level,
                        typeflow_return_gate=typeflow_return_gate,
                        profiler=profiler,
                        diagnostic_sink=sink,
                        load_std_prelude=False,
                        input_sink=input_sink,
                    )
                else:
                    ir_str = compile_file(
                        filepath,
                        externalize_imported_dependencies=externalize_imports,
                        opt_level=opt_level,
                        typeflow_return_gate=typeflow_return_gate,
                        profiler=profiler,
                        diagnostic_sink=sink,
                        input_sink=input_sink,
                    )
        dependency_source_artifacts = _dependency_source_artifacts(
            link_inputs,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
            input_sink=input_sink,
        )
        cylib_source_artifacts = (
            _dependency_source_artifacts(
                LinkInputPaths(dependency_source_paths=cylib_plan.source_import_paths),
                opt_level=opt_level,
                profiler=profiler,
                typeflow_return_gate=typeflow_return_gate,
                externalize_imports=True,
                qualify_public_functions=True,
                input_sink=input_sink,
            )
            if cylib_plan.active and not link_inputs.discover_dependency_source_imports
            else DependencySourceArtifacts()
        )
        dependency_object_paths = (
            *link_inputs.dependency_object_paths,
            *dependency_source_artifacts.object_paths,
            *dependency_source_import_artifacts.object_paths,
            *cylib_source_artifacts.object_paths,
            *(cylib_plan.build_link_inputs(ir_str) if cylib_plan.active else ()),
        )
        dependency_ir_modules = _read_ir_inputs(link_inputs.dependency_ir_paths, label="dependency")
        interface_abi_materialization_ir_modules = [
            *_dependency_object_abi_irs(link_inputs),
            *dependency_source_artifacts.interface_abi_irs,
            *dependency_source_import_artifacts.interface_abi_irs,
            *cylib_source_artifacts.interface_abi_irs,
            *cylib_plan.interface_abi_irs(),
        ]
        interface_abi_ir_modules = _read_ir_inputs(
            link_inputs.interface_abi_ir_paths, label="interface ABI"
        )
        if emit == "executable":
            artifact = (
                compile_to_exe(
                    filepath,
                    output,
                    main_ir=ir_str,
                    dependency_ir_modules=dependency_ir_modules,
                    interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                    interface_abi_ir_modules=interface_abi_ir_modules,
                    dependency_object_paths=dependency_object_paths,
                    opt_level=opt_level,
                    profiler=profiler,
                    linker_capability=final_linker_capability,
                    debug_info=True,
                    debug_manifest=debug_manifest,
                )
                if debug_info
                else compile_to_exe(
                    filepath,
                    output,
                    main_ir=ir_str,
                    dependency_ir_modules=dependency_ir_modules,
                    interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                    interface_abi_ir_modules=interface_abi_ir_modules,
                    dependency_object_paths=dependency_object_paths,
                    opt_level=opt_level,
                    profiler=profiler,
                    linker_capability=final_linker_capability,
                )
            )
        elif emit == "object":
            artifact = (
                compile_to_object(
                    filepath,
                    output,
                    main_ir=ir_str,
                    dependency_ir_modules=dependency_ir_modules,
                    interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                    interface_abi_ir_modules=interface_abi_ir_modules,
                    opt_level=opt_level,
                    profiler=profiler,
                    debug_info=True,
                    debug_manifest=debug_manifest,
                )
                if debug_info
                else compile_to_object(
                    filepath,
                    output,
                    main_ir=ir_str,
                    dependency_ir_modules=dependency_ir_modules,
                    interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                    interface_abi_ir_modules=interface_abi_ir_modules,
                    opt_level=opt_level,
                    profiler=profiler,
                )
            )
        elif emit == "static-archive":
            artifact = compile_to_static_archive(
                filepath,
                output,
                main_ir=ir_str,
                dependency_ir_modules=dependency_ir_modules,
                interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                interface_abi_ir_modules=interface_abi_ir_modules,
                dependency_object_paths=dependency_object_paths,
                opt_level=opt_level,
                profiler=profiler,
            )
        else:
            artifact = (
                compile_to_shared_library(
                    filepath,
                    output,
                    main_ir=ir_str,
                    dependency_ir_modules=dependency_ir_modules,
                    interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                    interface_abi_ir_modules=interface_abi_ir_modules,
                    dependency_object_paths=dependency_object_paths,
                    opt_level=opt_level,
                    profiler=profiler,
                    linker_capability=final_linker_capability,
                    debug_info=True,
                    debug_manifest=debug_manifest,
                )
                if debug_info
                else compile_to_shared_library(
                    filepath,
                    output,
                    main_ir=ir_str,
                    dependency_ir_modules=dependency_ir_modules,
                    interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                    interface_abi_ir_modules=interface_abi_ir_modules,
                    dependency_object_paths=dependency_object_paths,
                    opt_level=opt_level,
                    profiler=profiler,
                    linker_capability=final_linker_capability,
                )
            )
    except (CompileError, RuntimeError, ValueError) as e:
        profiler.finish(status="error", error=str(e))
        report_compile_failure(
            e,
            diagnostics=sink.diagnostics,
            entry_path=filepath,
            diagnostics_json_path=diagnostics_json_path,
        )
        sys.exit(1)
    profiler.finish()
    artifacts = build_artifact_paths(artifact, emit=emit, debug_info=debug_info)
    if stamp is not None and verifying:
        _verify_build(stamp, artifacts)
    elif target is not None:
        # Step N: Let the driver record the artifacts together with everything this
        # build consumed, so the next build can skip it.
        record_build_result(target, artifacts)
    print(f"Built: {artifact}")

_BUILD_EMIT_KINDS = frozenset(
    {"executable", "object", "static-archive", "shared-library", "cylib"}
)
# `--emit cylib` packages through its own builder rather than ``compile_file``, so the
# driver has no compiler input report for it.
_CACHED_BUILD_EMIT_KINDS = frozenset(_BUILD_EMIT_KINDS - {"cylib"})
_HELP_FLAGS: Final[frozenset[str]] = frozenset({"-h", "--help"})
_BUILD_EMIT_USAGE = (
    "build --emit expects executable, object, static-archive, shared-library, or cylib"
)
_MATCHES_STAMP = (
    "Inputs, options, toolchain, and artifacts are what the build stamp recorded."
)
_FORCED_REBUILD = "a rebuild was forced"
_TOOLCHAIN_UNAVAILABLE = "the native toolchain is unavailable"
_UNREADABLE_IMAGE = "the cached image cannot be read"


def _take_cylib_linkage(args: list[str]) -> tuple[list[str], str]:
    """Extract ``--cylib-linkage static|dynamic`` from build arguments."""

    linkage = "static"
    remaining: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--cylib-linkage":
            if index + 1 >= len(args):
                usage_error("--cylib-linkage expects static or dynamic")
            linkage = args[index + 1]
            index += 2
            continue
        if arg.startswith("--cylib-linkage="):
            linkage = arg.split("=", 1)[1]
        else:
            remaining.append(arg)
        index += 1
    if linkage not in {"static", "dynamic"}:
        usage_error("--cylib-linkage expects static or dynamic")
    return remaining, linkage


def _require_readable_input(path: str, *, diagnostics_json_path: str | None) -> None:
    """Stop with a usage error or a diagnostic when the input file is not one.

    An option that neither the command nor the common parser knows is left in place of
    the input file. The compiler would open it as a source, and a missing file fails deep
    inside a stage; both would end in a traceback instead of a message.

    Args:
        path: Input file named on the command line.
        diagnostics_json_path: File that receives the diagnostic as JSON, when asked for.

    Raises:
        SystemExit: With status 1 after the usage or the diagnostic was reported.
    """

    if path.startswith("-") and path != "-":
        usage_error(f"unknown option: {path}")
    try:
        with open(path, "rb"):
            pass
    except OSError as error:
        reason = error.strerror or str(error)
        report_compile_failure(
            FileNotFoundError(f"cannot read input file {path}: {reason}"),
            diagnostics_json_path=diagnostics_json_path,
        )
        sys.exit(1)


def _uncached_build_reason(
    *, cache_enabled: bool, target_cache: bool, emit: str
) -> str:
    """Return why ``build`` cannot reuse a recorded build, or ``""`` when it can."""

    if not cache_enabled:
        return "the build cache is off (CY_BUILD_CACHE=0)"
    if emit not in _CACHED_BUILD_EMIT_KINDS:
        return f"--emit {emit} is not cached"
    if not target_cache:
        return _FORCED_REBUILD
    return ""


def _uncached_run_reason(
    *, cache_enabled: bool, target_cache: bool, cylib_active: bool
) -> str:
    """Return why ``run`` cannot reuse a recorded image, or ``""`` when it can."""

    if not cache_enabled:
        return "the build cache is off (CY_BUILD_CACHE=0)"
    if cylib_active:
        return "a program that links a `.cylib` is not cached"
    if not target_cache:
        return _FORCED_REBUILD
    return ""


def _reason(
    target: BuildTarget,
    stamp: BuildStamp | None,
    *,
    verifying: bool,
    forced: bool = False,
) -> str:
    """Return why ``target`` is rebuilt although the cache holds something for it."""

    if forced:
        return _FORCED_REBUILD
    if verifying:
        return "the cached build is being verified"
    if stamp is not None:
        # Only ``run`` gets here: its stamp is current, but the image it names is not.
        return _UNREADABLE_IMAGE
    return target.check().reason


def _say(explain: bool, message: str) -> None:
    """Print ``message`` to stderr when ``explain`` is set."""

    if explain:
        print(message, file=sys.stderr)


def _verify_build(stamp: BuildStamp, produced: Sequence[str]) -> None:
    """Report whether a rebuild reproduced the artifacts the cache kept.

    Raises:
        SystemExit: With status 1 when an artifact differs or was not produced again.
    """

    from cyc.main_cache import changed_cached_artifact

    changed = changed_cached_artifact(stamp.artifacts, produced)
    if changed is not None:
        print(
            f"Cache mismatch: {changed} differs from the artifact the cache recorded",
            file=sys.stderr,
        )
        sys.exit(1)
    print("Verified: the rebuilt artifacts match the build cache", file=sys.stderr)


def _report_verification(matches: bool, filepath: str) -> None:
    """Report whether a rebuilt image is the image the cache kept for ``filepath``."""

    if not matches:
        print(
            f"Cache mismatch: the image rebuilt for {filepath} differs from the "
            + "image the cache recorded",
            file=sys.stderr,
        )
        sys.exit(1)
    print("Verified: the rebuilt image matches the build cache", file=sys.stderr)


def _asks_for_help(arguments: list[str]) -> bool:
    """Return whether the command line asks for the usage and nothing else.

    ``--help`` or ``-h`` is accepted on its own and behind any command, so that asking
    never depends on knowing which options the command takes. ``help`` says the same
    thing when it is the whole command line.
    """

    if len(arguments) == 1:
        return arguments[0] in _HELP_FLAGS or arguments[0] == "help"
    return len(arguments) == 2 and arguments[1] in _HELP_FLAGS


def main() -> None:
    """Parse CLI subcommands and dispatch run, ir, build, inspect, and lljit-status."""

    arguments = sys.argv[1:]
    if not arguments:
        print(usage_text())
        sys.exit(1)
    if _asks_for_help(arguments):
        print(usage_text())
        return
    command = arguments[0]
    if command == "run":
        from cyc.main_cache import check_cache_options

        args, options = parse_common_args(arguments[1:])
        if len(args) != 1:
            usage_error("run expects exactly one input file")
        _require_readable_input(
            args[0], diagnostics_json_path=options.diagnostics_json_path
        )
        check_cache_options(options)
        if options.no_std:
            run_file(
                args[0],
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
                no_std=True,
                diagnostics_json_path=options.diagnostics_json_path,
                force_build=options.force_build,
                explain=options.explain,
                verify_cache=options.verify_cache,
            )
        else:
            run_file(
                args[0],
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
                diagnostics_json_path=options.diagnostics_json_path,
                force_build=options.force_build,
                explain=options.explain,
                verify_cache=options.verify_cache,
            )
        return
    if command == "ir":
        args, options = parse_common_args(arguments[1:])
        if options.explain or options.verify_cache:
            usage_error("--explain and --verify-cache belong to build and run")
        if len(args) != 1:
            usage_error("ir expects exactly one input file")
        _require_readable_input(
            args[0], diagnostics_json_path=options.diagnostics_json_path
        )
        if options.no_std:
            emit_ir(
                args[0],
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
                no_std=True,
                diagnostics_json_path=options.diagnostics_json_path,
            )
        else:
            emit_ir(
                args[0],
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
                diagnostics_json_path=options.diagnostics_json_path,
            )
        return
    if command == "build":
        from cyc.main_cache import check_cache_options

        args, options = parse_common_args(arguments[1:])
        output = None
        emit = "executable"
        if "--emit" in args:
            idx = args.index("--emit")
            if idx + 1 >= len(args):
                usage_error(_BUILD_EMIT_USAGE)
            emit = args[idx + 1]
            args = args[:idx] + args[idx + 2:]
        else:
            for idx, arg in enumerate(args):
                if arg.startswith("--emit="):
                    emit = arg.split("=", 1)[1]
                    args = args[:idx] + args[idx + 1:]
                    break
        if emit not in _BUILD_EMIT_KINDS:
            usage_error(_BUILD_EMIT_USAGE)
        args, cylib_linkage = _take_cylib_linkage(args)
        if "-o" in args:
            idx = args.index("-o")
            if idx + 1 >= len(args):
                usage_error("build -o expects an output path")
            output = args[idx + 1]
            args = args[:idx] + args[idx + 2:]
        if len(args) != 1:
            usage_error("build expects exactly one input file")
        _require_readable_input(
            args[0], diagnostics_json_path=options.diagnostics_json_path
        )
        check_cache_options(options, emit=emit)
        if options.no_std:
            build_file(
                args[0],
                output,
                emit=emit,
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
                cylib_linkage=cylib_linkage,
                no_std=True,
                diagnostics_json_path=options.diagnostics_json_path,
                force_build=options.force_build,
                explain=options.explain,
                verify_cache=options.verify_cache,
            )
        else:
            build_file(
                args[0],
                output,
                emit=emit,
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
                cylib_linkage=cylib_linkage,
                diagnostics_json_path=options.diagnostics_json_path,
                force_build=options.force_build,
                explain=options.explain,
                verify_cache=options.verify_cache,
            )
        return
    if command == "inspect":
        from cyc.cylib.cli import run_inspect

        sys.exit(run_inspect(sys.argv[2:]))
    if command == "cache":
        from cyc.main_cache import run_cache_command

        sys.exit(run_cache_command(sys.argv[2:]))
    if command == "lljit-status":
        args = sys.argv[2:]
        json_output = False
        enforce_complete = False
        producer_plan = False
        producer_plan_top_files = 10
        linker_details = False
        i = 0
        while i < len(args):
            arg = args[i]
            if arg == "--json":
                json_output = True
            elif arg == "--enforce-complete":
                enforce_complete = True
            elif arg == "--producer-plan":
                producer_plan = True
            elif arg == "--linker-details":
                linker_details = True
            elif arg == "--producer-plan-top-files":
                i += 1
                if i >= len(args):
                    usage_error("--producer-plan-top-files expects an integer")
                try:
                    producer_plan_top_files = int(args[i])
                except ValueError:
                    usage_error("--producer-plan-top-files expects an integer")
            elif arg.startswith("--producer-plan-top-files="):
                try:
                    producer_plan_top_files = int(arg.split("=", 1)[1])
                except ValueError:
                    usage_error("--producer-plan-top-files expects an integer")
            else:
                usage_error(
                    "lljit-status expects only --json, --enforce-complete, "
                    + "--producer-plan, --producer-plan-top-files, and --linker-details"
                )
            i += 1
        sys.exit(
            show_lljit_status(
                json_output=json_output,
                enforce_complete=enforce_complete,
                producer_plan=producer_plan,
                producer_plan_top_files=producer_plan_top_files,
                linker_details=linker_details,
            )
        )

    print(f"Unknown command: {command}")
    print(usage_text())
    sys.exit(1)

if __name__ == "__main__":
    main()
