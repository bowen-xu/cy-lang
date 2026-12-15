"""Cy compiler command-line entry point.

Reading guide: start here only to understand CLI modes and option plumbing.
The compiler proper begins at ``cyc.compiler.compile_file``; support linking,
JIT, and object emission live in ``cyc.support``. See
``docs/compiler/code-reading-order.md`` for the full route.

Usage:
    python -m cyc.main run [-O0|-O1|-O2|-O3] [--profile]
        [--profile-dir DIR] [--profile-snapshots off|summary|full]
        [--typeflow-return-gate off|audit|enforce|apply]
        [--dependency-ir FILE] [--dependency-source-imports]
        [--interface-abi-ir FILE] [--cylib-dynamic MODULE] <file.cy>
    python -m cyc.main build [-O0|-O1|-O2|-O3]
        [--emit executable|object|static-archive|shared-library|cylib]
        [--cylib-linkage static|dynamic] [--cylib-dynamic MODULE] [--profile]
        [--profile-dir DIR] [--profile-snapshots off|summary|full]
        [--typeflow-return-gate off|audit|enforce|apply]
        [--dependency-ir FILE] [--dependency-object FILE]
        [--dependency-source FILE] [--dependency-source-imports]
        [--interface-abi-ir FILE] <file.cy> [-o output]
    python -m cyc.main ir [-O0|-O1|-O2|-O3] [--profile]
        [--profile-dir DIR] [--profile-snapshots off|summary|full]
        [--typeflow-return-gate off|audit|enforce|apply]
        [--dependency-ir FILE] [--dependency-object FILE]
        [--dependency-source FILE] [--dependency-source-imports]
        [--interface-abi-ir FILE] <file.cy>
    python -m cyc.main inspect <lib.cylib> [--json]
    python -m cyc.main inspect --emit-cyi <lib.cylib> [-o out.cyi]
    python -m cyc.main inspect --check-cyi <stub.cyi> <lib.cylib>
    python -m cyc.main lljit-status [--json] [--enforce-complete]
        [--producer-plan] [--producer-plan-top-files N] [--linker-details]
"""

from __future__ import annotations

import os
import sys
from typing import TYPE_CHECKING, cast

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from cyc import main_dependencies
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
    from cyc.profiler import CompilerProfileConfig

__all__: list[str] = [
    "CommonCompilerOptions", "DependencySourceArtifacts", "LinkInputPaths",
    "build_file", "emit_ir", "main", "run_file", "show_lljit_status",
]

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
) -> str:
    """Compile an entry source file while keeping legacy kwarg call shapes when inactive."""

    from cyc.compiler import compile_file
    from cyc.profiler import CompilerProfiler

    active_profiler = cast(CompilerProfiler, profiler)
    if not load_std_prelude:
        return compile_file(
            filepath,
            externalize_imported_dependencies=externalize_imports,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=active_profiler,
            debug_info=debug_info,
            load_std_prelude=False,
        )
    if externalize_imports and debug_info:
        return compile_file(
            filepath,
            externalize_imported_dependencies=True,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=active_profiler,
            debug_info=True,
        )
    if externalize_imports:
        return compile_file(
            filepath,
            externalize_imported_dependencies=True,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=active_profiler,
        )
    if debug_info:
        return compile_file(
            filepath,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=active_profiler,
            debug_info=True,
        )
    return compile_file(
        filepath,
        opt_level=opt_level,
        typeflow_return_gate=typeflow_return_gate,
        profiler=active_profiler,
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
) -> None:
    """Compile and execute a Cy source file."""

    from cyc.compiler import CompileError
    from cyc.cylib.link_plan import discover_cylib_link_plan
    from cyc.profiler import create_compiler_profiler
    from cyc.support import execute_linked_ir, link_support_into_module

    profiler = create_compiler_profiler(
        command="run",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
    print(f"Compiling {filepath}...", file=sys.stderr)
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
        with cylib_plan.truncation_session():
            ir_str = _compile_entry_ir(
                filepath,
                opt_level=opt_level,
                typeflow_return_gate=typeflow_return_gate,
                profiler=profiler,
                debug_info=debug_info,
                externalize_imports=cylib_plan.active,
                load_std_prelude=not no_std,
            )
        dependency_source_import_abi_irs = _dependency_source_import_abi_irs(
            filepath,
            link_inputs,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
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
        result = execute_linked_ir(
            linked_ir,
            os.path.basename(filepath),
            opt_level=opt_level,
            profiler=profiler,
        )
    except (CompileError, RuntimeError, ValueError) as e:
        profiler.finish(status="error", error=str(e))
        print(str(e), file=sys.stderr)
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
        print(str(e), file=sys.stderr)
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
) -> None:
    """Compile a Cy source file into an executable, object, archive, shared library, or `.cylib`."""

    from cyc.compiler import CompileError
    from cyc.cylib.link_plan import discover_cylib_link_plan
    from cyc.profiler import create_compiler_profiler
    from cyc.support import (
        compile_to_exe,
        compile_to_object,
        compile_to_shared_library,
        compile_to_static_archive,
    )

    profiler = create_compiler_profiler(
        command="build",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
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
                        load_std_prelude=False,
                    )
                else:
                    ir_str, debug_manifest = compile_file_with_debug_manifest(
                        filepath,
                        externalize_imported_dependencies=externalize_imports,
                        opt_level=opt_level,
                        typeflow_return_gate=typeflow_return_gate,
                        profiler=profiler,
                    )
            else:
                if no_std:
                    ir_str = compile_file(
                        filepath,
                        externalize_imported_dependencies=externalize_imports,
                        opt_level=opt_level,
                        typeflow_return_gate=typeflow_return_gate,
                        profiler=profiler,
                        load_std_prelude=False,
                    )
                else:
                    ir_str = compile_file(
                        filepath,
                        externalize_imported_dependencies=externalize_imports,
                        opt_level=opt_level,
                        typeflow_return_gate=typeflow_return_gate,
                        profiler=profiler,
                    )
        dependency_source_artifacts = _dependency_source_artifacts(
            link_inputs,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
        )
        cylib_source_artifacts = (
            _dependency_source_artifacts(
                LinkInputPaths(dependency_source_paths=cylib_plan.source_import_paths),
                opt_level=opt_level,
                profiler=profiler,
                typeflow_return_gate=typeflow_return_gate,
                externalize_imports=True,
                qualify_public_functions=True,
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
        print(str(e), file=sys.stderr)
        sys.exit(1)
    profiler.finish()
    print(f"Built: {artifact}")

_BUILD_EMIT_KINDS = frozenset(
    {"executable", "object", "static-archive", "shared-library", "cylib"}
)
_BUILD_EMIT_USAGE = (
    "build --emit expects executable, object, static-archive, shared-library, or cylib"
)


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


def main() -> None:
    """Parse CLI subcommands and dispatch run, ir, build, inspect, and lljit-status."""

    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]
    if command == "run" and len(sys.argv) >= 3:
        args, options = parse_common_args(sys.argv[2:])
        if len(args) != 1:
            usage_error("run expects exactly one input file")
        if options.no_std:
            run_file(
                args[0],
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
                no_std=True,
            )
        else:
            run_file(
                args[0],
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
            )
        return
    if command == "ir" and len(sys.argv) >= 3:
        args, options = parse_common_args(sys.argv[2:])
        if len(args) != 1:
            usage_error("ir expects exactly one input file")
        if options.no_std:
            emit_ir(
                args[0],
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
                no_std=True,
            )
        else:
            emit_ir(
                args[0],
                opt_level=options.opt_level,
                debug_info=options.debug_info,
                profile_config=options.profile_config,
                link_inputs=options.link_inputs,
                typeflow_return_gate=options.typeflow_return_gate,
            )
        return
    if command == "build" and len(sys.argv) >= 3:
        args, options = parse_common_args(sys.argv[2:])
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
            )
        return
    if command == "inspect":
        from cyc.cylib.cli import run_inspect

        sys.exit(run_inspect(sys.argv[2:]))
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
    print(__doc__)
    sys.exit(1)

if __name__ == "__main__":
    main()
