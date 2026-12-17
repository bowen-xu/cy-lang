"""Cy compiler command-line entry point.

Reading guide: start here only to understand CLI modes and option plumbing.
The compiler proper begins at ``cyc.compiler.compile_file``; support linking,
JIT, and object emission live in ``cyc.support``. See
``docs/compiler/code-reading-order.md`` for the full route.

Usage:
    python -m cyc.main run [-O0|-O1|-O2|-O3] [--profile] [--profile-dir DIR]
        [--profile-snapshots off|summary|full] [--typeflow-return-gate off|audit|enforce|apply]
        [--dependency-ir FILE] [--dependency-source-imports] [--interface-abi-ir FILE]
        [--cylib-dynamic MODULE] <file.cy>
    python -m cyc.main build [-O0|-O1|-O2|-O3]
        [--emit executable|object|static-archive|shared-library|cylib]
        [--cylib-linkage static|dynamic]
        [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full]
        [--typeflow-return-gate off|audit|enforce|apply] [--dependency-ir FILE]
        [--dependency-object FILE] [--dependency-source FILE] [--dependency-source-imports]
        [--interface-abi-ir FILE] [--cylib-dynamic MODULE] <file.cy> [-o output]
    python -m cyc.main ir [-O0|-O1|-O2|-O3] [--profile] [--profile-dir DIR]
        [--profile-snapshots off|summary|full] [--typeflow-return-gate off|audit|enforce|apply]
        [--dependency-ir FILE] [--dependency-object FILE] [--dependency-source FILE]
        [--dependency-source-imports] [--interface-abi-ir FILE] [--cylib-dynamic MODULE]
        <file.cy>
    python -m cyc.main inspect <lib.cylib> [--json]
    python -m cyc.main inspect --emit-cyi <lib.cylib> [-o out.cyi]
    python -m cyc.main inspect --check-cyi <stub.cyi> <lib.cylib>
    python -m cyc.main lljit-status [--json] [--enforce-complete] [--producer-plan]
        [--producer-plan-top-files N] [--linker-details]
    python -m cyc.main cache status
    python -m cyc.main cache prune [--days N]
    python -m cyc.main cache clear

    run, build, and ir additionally accept:
        --diagnostics-json FILE  on failure, also write the diagnostic as JSON to FILE
    run and build additionally accept:
        --force-build  rebuild even when the target is already up to date
    Environment honored by run, build, and ir:
        CY_PROGRESS=1  stream top-level compiler stage progress lines to stderr
    Environment honored by run and build:
        CY_BUILD_CACHE=0  rebuild every time instead of skipping unchanged targets
"""

from __future__ import annotations

import os
import sys
from typing import NoReturn

from cyc.main_models import CommonCompilerOptions, LinkInputPaths

__all__: list[str] = ["parse_common_args", "usage_error"]


def _parse_common_args(args: list[str]) -> tuple[list[str], CommonCompilerOptions]:
    from cyc.optimization import parse_optimization_level
    from cyc.profiler import CompilerProfileConfig
    from typeflow.cy_bridge import (
        CyTypeFlowBridgeError,
        normalize_cy_typeflow_return_gate_mode,
    )

    remaining: list[str] = []
    opt_level = 0
    explicit_opt_level = False
    debug_info = False
    profile_enabled = os.environ.get("CY_PROFILE") == "1"
    profile_dir = os.environ.get("CY_PROFILE_DIR", ".cy-profile")
    profile_snapshots = os.environ.get("CY_PROFILE_SNAPSHOTS", "summary")
    # Stage progress streaming is an opt-in integration hook for front ends that need live
    # feedback while the compiler runs; it never changes compilation results.
    profile_progress = os.environ.get("CY_PROGRESS") == "1"
    dependency_ir_paths: list[str] = []
    dependency_object_paths: list[str] = []
    dependency_source_paths: list[str] = []
    discover_dependency_source_imports = False
    interface_abi_ir_paths: list[str] = []
    forced_dynamic_modules: list[str] = []
    typeflow_return_gate: str | None = None
    no_std = False
    force_build = False
    diagnostics_json_path: str | None = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-O0", "-O1", "-O2", "-O3"):
            opt_level = parse_optimization_level(arg)
            explicit_opt_level = True
        elif arg.startswith("-O"):
            _usage_error(f"invalid optimization level: {arg}")
        elif arg in ("-g", "--debug"):
            debug_info = True
        elif arg == "--profile":
            profile_enabled = True
        elif arg == "--profile-dir":
            i += 1
            if i >= len(args):
                _usage_error("--profile-dir expects a directory")
            profile_dir = args[i]
        elif arg.startswith("--profile-dir="):
            profile_dir = arg.split("=", 1)[1]
        elif arg == "--profile-snapshots":
            i += 1
            if i >= len(args):
                _usage_error("--profile-snapshots expects off, summary, or full")
            profile_snapshots = args[i]
        elif arg.startswith("--profile-snapshots="):
            profile_snapshots = arg.split("=", 1)[1]
        elif arg == "--typeflow-return-gate":
            i += 1
            if i >= len(args):
                _usage_error("--typeflow-return-gate expects off, audit, enforce, or apply")
            typeflow_return_gate = args[i]
        elif arg.startswith("--typeflow-return-gate="):
            typeflow_return_gate = arg.split("=", 1)[1]
        elif arg == "--dependency-ir":
            i += 1
            if i >= len(args):
                _usage_error("--dependency-ir expects an LLVM IR file")
            dependency_ir_paths.append(args[i])
        elif arg.startswith("--dependency-ir="):
            dependency_ir_paths.append(arg.split("=", 1)[1])
        elif arg == "--dependency-object":
            i += 1
            if i >= len(args):
                _usage_error("--dependency-object expects a native object file")
            dependency_object_paths.append(args[i])
        elif arg.startswith("--dependency-object="):
            dependency_object_paths.append(arg.split("=", 1)[1])
        elif arg == "--dependency-source":
            i += 1
            if i >= len(args):
                _usage_error("--dependency-source expects a Cy source file")
            dependency_source_paths.append(args[i])
        elif arg.startswith("--dependency-source="):
            dependency_source_paths.append(arg.split("=", 1)[1])
        elif arg == "--dependency-source-imports":
            discover_dependency_source_imports = True
        elif arg == "--interface-abi-ir":
            i += 1
            if i >= len(args):
                _usage_error("--interface-abi-ir expects an LLVM IR file")
            interface_abi_ir_paths.append(args[i])
        elif arg.startswith("--interface-abi-ir="):
            interface_abi_ir_paths.append(arg.split("=", 1)[1])
        elif arg == "--cylib-dynamic":
            i += 1
            if i >= len(args):
                _usage_error("--cylib-dynamic expects a module name")
            forced_dynamic_modules.append(args[i])
        elif arg.startswith("--cylib-dynamic="):
            forced_dynamic_modules.append(arg.split("=", 1)[1])
        elif arg == "--no-std":
            no_std = True
        elif arg == "--force-build":
            force_build = True
        elif arg == "--diagnostics-json":
            i += 1
            if i >= len(args):
                _usage_error("--diagnostics-json expects a file path")
            diagnostics_json_path = args[i]
        elif arg.startswith("--diagnostics-json="):
            diagnostics_json_path = arg.split("=", 1)[1]
        else:
            remaining.append(arg)
        i += 1
    if profile_snapshots not in {"off", "summary", "full"}:
        _usage_error("--profile-snapshots expects off, summary, or full")
    try:
        typeflow_return_gate = normalize_cy_typeflow_return_gate_mode(typeflow_return_gate)
    except CyTypeFlowBridgeError as e:
        _usage_error(str(e))
    profile_config = CompilerProfileConfig(
        enabled=profile_enabled,
        output_dir=profile_dir,
        snapshots=profile_snapshots,
        progress=profile_progress,
    )
    if debug_info and not explicit_opt_level:
        opt_level = 0
    return remaining, CommonCompilerOptions(
        opt_level=opt_level,
        debug_info=debug_info,
        profile_config=profile_config,
        link_inputs=LinkInputPaths(
            dependency_ir_paths=tuple(dependency_ir_paths),
            dependency_object_paths=tuple(dependency_object_paths),
            dependency_source_paths=tuple(dependency_source_paths),
            discover_dependency_source_imports=discover_dependency_source_imports,
            interface_abi_ir_paths=tuple(interface_abi_ir_paths),
            forced_dynamic_modules=tuple(forced_dynamic_modules),
        ),
        typeflow_return_gate=typeflow_return_gate,
        no_std=no_std,
        diagnostics_json_path=diagnostics_json_path,
        force_build=force_build,
    )


def _usage_error(message: str) -> NoReturn:
    print(message, file=sys.stderr)
    print(__doc__, file=sys.stderr)
    sys.exit(1)


def parse_common_args(args: list[str]) -> tuple[list[str], CommonCompilerOptions]:
    """Parse options common to all CLI subcommands."""

    return _parse_common_args(args)


def usage_error(message: str) -> NoReturn:
    """Print a CLI usage error and terminate the current command."""

    _usage_error(message)
