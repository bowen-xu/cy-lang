#!/usr/bin/env python3
"""Cy compiler command-line entry point.

Reading guide: start here only to understand CLI modes and option plumbing.
The compiler proper begins at ``cyc.compiler.compile_file``; support linking,
JIT, and object emission live in ``cyc.support``. See
``docs/code-reading-order.md`` for the full route.

Usage:
    python -m cyc.main run [-O0|-O1|-O2|-O3] [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] [--typeflow-return-gate off|audit|enforce|apply] [--dependency-ir FILE] [--dependency-source-imports] [--interface-abi-ir FILE] <file.cy>
    python -m cyc.main build [-O0|-O1|-O2|-O3] [--emit executable|object|static-archive|shared-library] [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] [--typeflow-return-gate off|audit|enforce|apply] [--dependency-ir FILE] [--dependency-object FILE] [--dependency-source FILE] [--dependency-source-imports] [--interface-abi-ir FILE] <file.cy> [-o output]
    python -m cyc.main ir [-O0|-O1|-O2|-O3] [--profile] [--profile-dir DIR] [--profile-snapshots off|summary|full] [--typeflow-return-gate off|audit|enforce|apply] [--dependency-ir FILE] [--dependency-object FILE] [--dependency-source FILE] [--dependency-source-imports] [--interface-abi-ir FILE] <file.cy>
    python -m cyc.main lljit-status [--json] [--enforce-complete] [--producer-plan] [--producer-plan-top-files N] [--linker-details]
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


@dataclass(frozen=True)
class LinkInputPaths:
    dependency_ir_paths: tuple[str, ...] = ()
    dependency_object_paths: tuple[str, ...] = ()
    dependency_source_paths: tuple[str, ...] = ()
    discover_dependency_source_imports: bool = False
    interface_abi_ir_paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class DependencySourceArtifacts:
    object_paths: tuple[str, ...] = ()
    interface_abi_irs: tuple[str, ...] = ()


@dataclass(frozen=True)
class CommonCompilerOptions:
    opt_level: int = 0
    profile_config: object | None = None
    link_inputs: LinkInputPaths = LinkInputPaths()
    typeflow_return_gate: str = "off"


def _parse_common_args(args: list[str]):
    from cyc.optimization import parse_optimization_level
    from cyc.profiler import CompilerProfileConfig
    from typeflow.cy_bridge import CyTypeFlowBridgeError, normalize_cy_typeflow_return_gate_mode

    remaining = []
    opt_level = 0
    profile_enabled = os.environ.get("CY_PROFILE") == "1"
    profile_dir = os.environ.get("CY_PROFILE_DIR", ".cy-profile")
    profile_snapshots = os.environ.get("CY_PROFILE_SNAPSHOTS", "summary")
    dependency_ir_paths: list[str] = []
    dependency_object_paths: list[str] = []
    dependency_source_paths: list[str] = []
    discover_dependency_source_imports = False
    interface_abi_ir_paths: list[str] = []
    typeflow_return_gate: str | None = None
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-O0", "-O1", "-O2", "-O3"):
            opt_level = parse_optimization_level(arg)
        elif arg.startswith("-O"):
            _usage_error(f"invalid optimization level: {arg}")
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
    )
    return remaining, CommonCompilerOptions(
        opt_level=opt_level,
        profile_config=profile_config,
        link_inputs=LinkInputPaths(
            dependency_ir_paths=tuple(dependency_ir_paths),
            dependency_object_paths=tuple(dependency_object_paths),
            dependency_source_paths=tuple(dependency_source_paths),
            discover_dependency_source_imports=discover_dependency_source_imports,
            interface_abi_ir_paths=tuple(interface_abi_ir_paths),
        ),
        typeflow_return_gate=typeflow_return_gate,
    )


def _read_ir_inputs(paths: tuple[str, ...], *, label: str) -> list[str]:
    modules = []
    for path in paths:
        try:
            with open(path) as f:
                modules.append(f.read())
        except OSError as e:
            raise RuntimeError(f"failed to read {label} IR file {path}: {e}") from e
    return modules


def _discover_dependency_object_abi_sidecars(paths: tuple[str, ...]) -> tuple[str, ...]:
    sidecars = []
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
            raise RuntimeError(
                f"dependency object {abs_path} requires an interface ABI sidecar; "
                f"looked for {expected}"
            )
    return tuple(sidecars)


def _dependency_object_abi_irs(link_inputs: LinkInputPaths) -> list[str]:
    sidecars = _discover_dependency_object_abi_sidecars(link_inputs.dependency_object_paths)
    return _read_ir_inputs(sidecars, label="dependency object interface ABI")


def _dependency_source_artifacts(
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler=None,
    typeflow_return_gate: str = "off",
    externalize_imports: bool = False,
    qualify_public_functions: bool = False,
) -> DependencySourceArtifacts:
    if not link_inputs.dependency_source_paths:
        return DependencySourceArtifacts()

    from cyc.compiler import compile_file
    from cyc.support import _cy_cache_root, emit_object

    object_paths = []
    sidecar_irs = []
    for path in link_inputs.dependency_source_paths:
        abs_path = os.path.abspath(path)
        if not os.path.exists(abs_path):
            raise RuntimeError(f"dependency source file not found: {abs_path}")
        dependency_ir = compile_file(
            abs_path,
            search_paths=[os.path.dirname(abs_path), PROJECT_ROOT],
            compiled={},
            include_entry_declarations=False,
            externalize_imported_dependencies=externalize_imports,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
        module_name = os.path.splitext(os.path.basename(abs_path))[0]
        extra_exports: set[str] = set()
        if qualify_public_functions:
            public_symbols = _dependency_source_public_function_symbols(abs_path)
            dependency_ir, qualified = _qualify_dependency_source_public_functions(
                dependency_ir,
                module_name=module_name,
                public_symbols=public_symbols,
            )
            extra_exports.update(qualified)
            dependency_ir = _export_dependency_source_public_globals(
                dependency_ir,
                module_name=module_name,
                public_symbols=_dependency_source_public_global_symbols(abs_path),
            )
        dependency_ir = _prepare_dependency_source_ir(dependency_ir, module_name=module_name)
        dependency_ir = _internalize_dependency_source_non_abi_definitions(
            dependency_ir,
            extra_exported_symbols=extra_exports,
        )
        digest = hashlib.sha256()
        digest.update(abs_path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(dependency_ir.encode("utf-8"))
        digest.update(b"\0")
        digest.update(f"O{opt_level}".encode("utf-8"))
        artifact_dir = os.path.join(_cy_cache_root(), "dependency-objects", digest.hexdigest())
        os.makedirs(artifact_dir, exist_ok=True)
        object_path = os.path.join(artifact_dir, f"{module_name}.o")
        sidecar_path = object_path + ".interface.ll"
        emit_object(dependency_ir, object_path, opt_level=opt_level)
        with open(sidecar_path, "w") as f:
            f.write(dependency_ir)
        object_paths.append(object_path)
        sidecar_irs.append(dependency_ir)
    return DependencySourceArtifacts(
        object_paths=tuple(object_paths),
        interface_abi_irs=tuple(sidecar_irs),
    )


def _dependency_source_import_artifacts(
    filepath: str,
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler=None,
    typeflow_return_gate: str = "off",
) -> DependencySourceArtifacts:
    if not link_inputs.discover_dependency_source_imports:
        return DependencySourceArtifacts()
    import_paths = _discover_import_source_paths(filepath, exclude=link_inputs.dependency_source_paths)
    if not import_paths:
        return DependencySourceArtifacts()
    return _dependency_source_artifacts(
        LinkInputPaths(dependency_source_paths=import_paths),
        opt_level=opt_level,
        profiler=profiler,
        typeflow_return_gate=typeflow_return_gate,
        externalize_imports=True,
        qualify_public_functions=True,
    )


def _dependency_source_import_abi_irs(
    filepath: str,
    link_inputs: LinkInputPaths,
    *,
    opt_level: int,
    profiler=None,
    typeflow_return_gate: str = "off",
) -> list[str]:
    if not link_inputs.discover_dependency_source_imports:
        return []
    import_paths = _discover_import_source_paths(filepath, exclude=link_inputs.dependency_source_paths)
    if not import_paths:
        return []

    from cyc.compiler import compile_file

    abi_irs = []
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
        )
        abi_irs.append(dependency_ir)
    return abi_irs


def _discover_import_source_paths(filepath: str, *, exclude: tuple[str, ...] = ()) -> tuple[str, ...]:
    from cyc.hir.modules import BUILTINS_DIR, ModuleLoadError, _build_hir, find_module

    abs_path = os.path.abspath(filepath)
    builtin_root = os.path.abspath(BUILTINS_DIR)
    excluded = {os.path.abspath(path) for path in exclude}
    discovered: list[str] = []
    seen: set[str] = {abs_path, *excluded}

    def visit(path: str) -> None:
        search_paths = [os.path.dirname(path), os.path.dirname(abs_path), os.getcwd(), PROJECT_ROOT]
        try:
            hir_module, _builder = _build_hir(path)
        except ModuleLoadError as e:
            raise RuntimeError(str(e)) from e
        for imp in hir_module.imports:
            module_file = find_module(imp.module, search_paths)
            if not module_file:
                raise RuntimeError(f"Import module not found: {imp.module}")
            module_file = os.path.abspath(module_file)
            if module_file.startswith(builtin_root + os.sep):
                continue
            if module_file in seen:
                continue
            seen.add(module_file)
            discovered.append(module_file)
            visit(module_file)

    visit(abs_path)
    return tuple(discovered)


def _discover_direct_import_source_paths(filepath: str, *, exclude: tuple[str, ...] = ()) -> tuple[str, ...]:
    from cyc.hir.modules import BUILTINS_DIR, ModuleLoadError, _build_hir, find_module

    abs_path = os.path.abspath(filepath)
    search_paths = [os.path.dirname(abs_path), os.getcwd(), PROJECT_ROOT]
    try:
        hir_module, _builder = _build_hir(abs_path)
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
    lifecycle_globals = []
    if has_init:
        lifecycle_globals.append(_llvm_global_lifecycle_array("ctors", init_symbol))
    if has_fini:
        lifecycle_globals.append(_llvm_global_lifecycle_array("dtors", fini_symbol))
    if lifecycle_globals:
        ir = ir.rstrip() + "\n\n" + "\n".join(lifecycle_globals) + "\n"
    return ir


def _has_global_function_definition(ir: str, symbol: str) -> bool:
    quoted = rf'@"{re.escape(symbol)}"'
    bare = rf'@{re.escape(symbol)}\b'
    return re.search(rf'\bdefine\b[^\n@]*(?:{quoted}|{bare})\s*\(', ir) is not None


def _rename_global_symbol(ir: str, old: str, new: str) -> str:
    ir = re.sub(rf'@"{re.escape(old)}"', f'@"{new}"', ir)
    return re.sub(rf'@{re.escape(old)}\b', f'@{new}', ir)


def _llvm_global_lifecycle_array(kind: str, symbol: str) -> str:
    return (
        f'@llvm.global_{kind} = appending global [1 x {{ i32, ptr, ptr }}] '
        f'[{{ i32, ptr, ptr }} {{ i32 65535, ptr @"{symbol}", ptr null }}]'
    )


def _dependency_source_public_function_symbols(path: str) -> set[str]:
    from cyc.hir.modules import ModuleLoadError, _build_hir
    from cyc.hir.nodes import HirClass, HirFunction
    from cyc.hir.semantic_analysis import NameResolver

    try:
        hir_module, _builder = _build_hir(path)
    except ModuleLoadError as e:
        raise RuntimeError(str(e)) from e
    NameResolver()._prepare_overload_metadata(hir_module)
    symbols = {
        decl.name
        for decl in hir_module.declarations
        if isinstance(decl, HirFunction)
        and (decl.source_name or decl.name) != "main"
        and not (decl.source_name or decl.name).startswith("_")
    }
    exported_magic_methods = {"__init__", "__del__", "__hash__", "__eq__"}
    for decl in hir_module.declarations:
        if not isinstance(decl, HirClass):
            continue
        for member in decl.members:
            if not isinstance(member, HirFunction):
                continue
            source_name = member.source_name or member.name
            if source_name in exported_magic_methods or not source_name.startswith("_"):
                symbols.add(f"{decl.name}__{member.name}")
    return symbols


def _dependency_source_public_global_symbols(path: str) -> set[str]:
    from cyc.hir.modules import ModuleLoadError, _build_hir
    from cyc.hir.nodes import HirVarDecl

    try:
        hir_module, _builder = _build_hir(path)
    except ModuleLoadError as e:
        raise RuntimeError(str(e)) from e
    return {
        decl.name
        for decl in hir_module.declarations
        if isinstance(decl, HirVarDecl)
        and not decl.name.startswith("_")
    }


def _qualify_dependency_source_public_functions(
    ir: str,
    *,
    module_name: str,
    public_symbols: set[str],
) -> tuple[str, set[str]]:
    qualified = set()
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
            rf'@{re.escape(qualified)}\s*=\s*internal\s+global',
            f'@{qualified} = global',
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

    def replace(match: re.Match) -> str:
        symbol = match.group("quoted") or match.group("bare")
        if symbol in exported:
            return match.group(0)
        return f'define internal {match.group("body")}'

    return re.sub(
        r'\bdefine\s+(?!internal\b)(?P<body>[^@\n]*@(?:"(?P<quoted>[^"]+)"|(?P<bare>[A-Za-z_.$][\w.$]*))\s*\()',
        replace,
        ir,
    )


def _dependency_lifecycle_symbols(ir: str) -> set[str]:
    return {
        match.group("symbol")
        for match in re.finditer(r'@llvm\.global_(?:ctors|dtors).*?ptr @"(?P<symbol>[^"]+)"', ir)
    }


def _usage_error(message: str) -> None:
    print(message, file=sys.stderr)
    print(__doc__, file=sys.stderr)
    sys.exit(1)


def show_lljit_status(
    *,
    json_output: bool = False,
    enforce_complete: bool = False,
    producer_plan: bool = False,
    producer_plan_top_files: int = 10,
    linker_details: bool = False,
) -> int:
    """Print the current Cy LLJIT migration status and return a process code."""

    from tools.audit_cy_lljit_backend import (
        cy_lljit_migration_status_dict,
        format_producer_ir_migration_plan,
        producer_ir_migration_plan_dict,
        scan_producer_ir_surface,
    )

    root = Path(PROJECT_ROOT)
    status = cy_lljit_migration_status_dict(root)
    if json_output:
        print(json.dumps(status, indent=2, sort_keys=True))
    else:
        _print_lljit_status_summary(status)
        if linker_details:
            print()
            _print_lljit_linker_details(status)
        if producer_plan:
            print()
            print(
                format_producer_ir_migration_plan(
                    producer_ir_migration_plan_dict(scan_producer_ir_surface(root), root=root),
                    top_files=producer_plan_top_files,
                )
            )
    if enforce_complete and not bool(status["completion"]["complete"]):
        return 1
    return 0


def _print_lljit_status_summary(status: dict) -> None:
    completion = status["completion"]
    gates = status["gates"]
    print("Cy LLJIT migration status")
    print(f"complete: {str(bool(completion['complete'])).lower()}")
    progress = completion.get("progress")
    if isinstance(progress, dict):
        completed = progress.get("completed", 0)
        total = progress.get("total", 0)
        percent = progress.get("percent", 0.0)
        print(f"verified progress: {completed}/{total} gates ({percent}%)")
    print("gates:")
    for name in sorted(gates):
        print(f"  {name}: {str(bool(gates[name])).lower()}")
    gaps = completion.get("remaining_major_gaps", ())
    print("remaining major gaps:")
    if gaps:
        for gap in gaps:
            print(f"  - {gap}")
    else:
        print("  none")
    blockers = completion.get("blockers", ())
    if blockers:
        print("blockers:")
        for blocker in blockers:
            gap = blocker.get("gap", "unknown")
            message = blocker.get("message", "")
            hint = blocker.get("diagnostic_hint", "")
            print(f"  - {gap}: {message}")
            if hint:
                print(f"    hint: {hint}")


def _print_lljit_linker_details(status: dict) -> None:
    """Print the native final-artifact linker probe details."""

    capabilities = status.get("capabilities", {})
    linker_capabilities = (
        ("executable", capabilities.get("build_executable_linker")),
        ("shared-library", capabilities.get("build_shared_library_linker")),
    )
    print("in-process linker details:")
    for label, capability in linker_capabilities:
        if not isinstance(capability, dict):
            print(f"  {label}: unavailable (missing capability report)")
            continue
        print(f"  {label}:")
        print(f"    available: {str(bool(capability.get('available', False))).lower()}")
        print(
            "    strict_no_external_linker: "
            f"{str(bool(capability.get('strict_no_external_linker', True))).lower()}"
        )
        missing = capability.get("missing", ())
        if missing:
            print(f"    missing: {', '.join(str(item) for item in missing)}")
        message = capability.get("message", "")
        if message:
            print(f"    message: {message}")
        details = capability.get("details", {})
        if isinstance(details, dict) and details:
            print("    probe:")
            for key in _LLJIT_LINKER_DETAIL_KEYS:
                if key not in details:
                    continue
                value = details[key]
                if value in (None, ""):
                    continue
                print(f"      {key}: {_format_status_detail(value)}")
        hint = capability.get("diagnostic_hint", "")
        if hint:
            print(f"    hint: {hint}")
        planned_args = capability.get("planned_args")
        if isinstance(planned_args, list) and planned_args:
            print(f"    planned_args: {_format_status_argv(planned_args)}")
        planned_args_error = capability.get("planned_args_error", "")
        if planned_args_error:
            print(f"    planned_args_error: {planned_args_error}")


_LLJIT_LINKER_DETAIL_KEYS = (
    "lld_config_found",
    "lld_headers_found",
    "lld_link_libraries_found",
    "macho_lld_linker_found",
    "lld_root",
    "lld_include_dir",
    "lld_library_dir",
    "lld_common_library",
    "lld_macho_library",
    "darwin_arch",
    "macos_sysroot",
    "macos_min_version",
    "cxx_standard_library",
    "clang_rt_osx_library",
    "support_runtime_archive_found",
    "support_runtime_archive_path",
    "support_runtime_archive_count",
)


def _format_status_detail(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _format_status_argv(argv: list[object], *, limit: int = 14) -> str:
    parts = [str(item) for item in argv]
    if len(parts) <= limit:
        return " ".join(parts)
    omitted = len(parts) - limit
    return f"{' '.join(parts[:limit])} ... (+{omitted} more)"


def run_file(
    filepath: str,
    *,
    opt_level: int = 0,
    profile_config=None,
    link_inputs: LinkInputPaths | None = None,
    typeflow_return_gate: str = "off",
) -> None:
    from cyc.compiler import CompileError, compile_file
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
                "--dependency-object and --dependency-source are only supported by `build` and `ir`; "
                "`run` uses JIT execution"
            )
        ir_str = compile_file(
            filepath,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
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
            dependency_ir_modules=_read_ir_inputs(link_inputs.dependency_ir_paths, label="dependency"),
            interface_abi_materialization_ir_modules=dependency_source_import_abi_irs,
            interface_abi_ir_modules=_read_ir_inputs(link_inputs.interface_abi_ir_paths, label="interface ABI"),
            opt_level=opt_level,
            profiler=profiler,
        )
        result = execute_linked_ir(linked_ir, os.path.basename(filepath), opt_level=opt_level, profiler=profiler)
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
    profile_config=None,
    link_inputs: LinkInputPaths | None = None,
    typeflow_return_gate: str = "off",
) -> None:
    from cyc.compiler import CompileError, compile_file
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
        ir_str = compile_file(
            filepath,
            opt_level=opt_level,
            typeflow_return_gate=typeflow_return_gate,
            profiler=profiler,
        )
        dependency_irs = _read_ir_inputs(link_inputs.dependency_ir_paths, label="dependency")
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
        ]
        if opt_level or dependency_irs or interface_abi_materialization_irs or abi_only_irs:
            ir_str = link_support_into_module(
                ir_str,
                dependency_ir_modules=dependency_irs,
                interface_abi_materialization_ir_modules=interface_abi_materialization_irs,
                interface_abi_ir_modules=abi_only_irs,
                opt_level=opt_level,
                profiler=profiler,
            )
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
    profile_config=None,
    link_inputs: LinkInputPaths | None = None,
    typeflow_return_gate: str = "off",
) -> None:
    from cyc.compiler import CompileError
    from cyc.profiler import create_compiler_profiler
    from cyc.support import compile_to_exe, compile_to_object, compile_to_shared_library, compile_to_static_archive

    profiler = create_compiler_profiler(
        command="build",
        filepath=filepath,
        opt_level=opt_level,
        config=profile_config,
    )
    try:
        if emit not in {"executable", "object", "static-archive", "shared-library"}:
            raise ValueError(f"invalid build emit kind: {emit}")
        link_inputs = link_inputs or LinkInputPaths()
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
        from cyc.compiler import compile_file

        dependency_source_import_artifacts = _dependency_source_import_artifacts(
            filepath,
            link_inputs,
            opt_level=opt_level,
            profiler=profiler,
            typeflow_return_gate=typeflow_return_gate,
        )
        ir_str = compile_file(
            filepath,
            externalize_imported_dependencies=bool(dependency_source_import_artifacts.object_paths),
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
        dependency_object_paths = (
            *link_inputs.dependency_object_paths,
            *dependency_source_artifacts.object_paths,
            *dependency_source_import_artifacts.object_paths,
        )
        dependency_ir_modules = _read_ir_inputs(link_inputs.dependency_ir_paths, label="dependency")
        interface_abi_materialization_ir_modules = [
            *_dependency_object_abi_irs(link_inputs),
            *dependency_source_artifacts.interface_abi_irs,
            *dependency_source_import_artifacts.interface_abi_irs,
        ]
        interface_abi_ir_modules = _read_ir_inputs(link_inputs.interface_abi_ir_paths, label="interface ABI")
        if emit == "executable":
            artifact = compile_to_exe(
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
        elif emit == "object":
            artifact = compile_to_object(
                filepath,
                output,
                main_ir=ir_str,
                dependency_ir_modules=dependency_ir_modules,
                interface_abi_materialization_ir_modules=interface_abi_materialization_ir_modules,
                interface_abi_ir_modules=interface_abi_ir_modules,
                opt_level=opt_level,
                profiler=profiler,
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
            artifact = compile_to_shared_library(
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
    except (CompileError, RuntimeError, ValueError) as e:
        profiler.finish(status="error", error=str(e))
        print(str(e), file=sys.stderr)
        sys.exit(1)
    profiler.finish()
    print(f"Built: {artifact}")


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]
    if command == "run" and len(sys.argv) >= 3:
        args, options = _parse_common_args(sys.argv[2:])
        if len(args) != 1:
            _usage_error("run expects exactly one input file")
        run_file(
            args[0],
            opt_level=options.opt_level,
            profile_config=options.profile_config,
            link_inputs=options.link_inputs,
            typeflow_return_gate=options.typeflow_return_gate,
        )
        return
    if command == "ir" and len(sys.argv) >= 3:
        args, options = _parse_common_args(sys.argv[2:])
        if len(args) != 1:
            _usage_error("ir expects exactly one input file")
        emit_ir(
            args[0],
            opt_level=options.opt_level,
            profile_config=options.profile_config,
            link_inputs=options.link_inputs,
            typeflow_return_gate=options.typeflow_return_gate,
        )
        return
    if command == "build" and len(sys.argv) >= 3:
        args, options = _parse_common_args(sys.argv[2:])
        output = None
        emit = "executable"
        if "--emit" in args:
            idx = args.index("--emit")
            if idx + 1 >= len(args):
                _usage_error("build --emit expects executable, object, static-archive, or shared-library")
            emit = args[idx + 1]
            args = args[:idx] + args[idx + 2:]
        else:
            for idx, arg in enumerate(args):
                if arg.startswith("--emit="):
                    emit = arg.split("=", 1)[1]
                    args = args[:idx] + args[idx + 1:]
                    break
        if emit not in {"executable", "object", "static-archive", "shared-library"}:
            _usage_error("build --emit expects executable, object, static-archive, or shared-library")
        if "-o" in args:
            idx = args.index("-o")
            if idx + 1 >= len(args):
                _usage_error("build -o expects an output path")
            output = args[idx + 1]
            args = args[:idx] + args[idx + 2:]
        if len(args) != 1:
            _usage_error("build expects exactly one input file")
        build_file(
            args[0],
            output,
            emit=emit,
            opt_level=options.opt_level,
            profile_config=options.profile_config,
            link_inputs=options.link_inputs,
            typeflow_return_gate=options.typeflow_return_gate,
        )
        return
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
                    _usage_error("--producer-plan-top-files expects an integer")
                try:
                    producer_plan_top_files = int(args[i])
                except ValueError:
                    _usage_error("--producer-plan-top-files expects an integer")
            elif arg.startswith("--producer-plan-top-files="):
                try:
                    producer_plan_top_files = int(arg.split("=", 1)[1])
                except ValueError:
                    _usage_error("--producer-plan-top-files expects an integer")
            else:
                _usage_error(
                    "lljit-status expects only --json, --enforce-complete, "
                    "--producer-plan, --producer-plan-top-files, and --linker-details"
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
