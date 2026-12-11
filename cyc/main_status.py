"""LLJIT migration status display for the Cy CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import cast

__all__: list[str] = ["show_lljit_status"]

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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
    completion = cast(dict[str, object], status["completion"])
    if enforce_complete and not bool(completion["complete"]):
        return 1
    return 0

def _print_lljit_status_summary(status: dict[str, object]) -> None:
    completion = cast(dict[str, object], status["completion"])
    gates = cast(dict[str, bool], status["gates"])
    print("Cy LLJIT migration status")
    print(f"complete: {str(bool(completion['complete'])).lower()}")
    progress = completion.get("progress")
    if isinstance(progress, dict):
        progress_map = cast(dict[str, object], progress)
        completed = progress_map.get("completed", 0)
        total = progress_map.get("total", 0)
        percent = progress_map.get("percent", 0.0)
        print(f"verified progress: {completed}/{total} gates ({percent}%)")
    print("gates:")
    for name in sorted(gates):
        print(f"  {name}: {str(bool(gates[name])).lower()}")
    gaps = cast(list[str], completion.get("remaining_major_gaps", []))
    print("remaining major gaps:")
    if gaps:
        for gap in gaps:
            print(f"  - {gap}")
    else:
        print("  none")
    blockers = cast(list[dict[str, str]], completion.get("blockers", []))
    if blockers:
        print("blockers:")
        for blocker in blockers:
            gap = blocker.get("gap", "unknown")
            message = blocker.get("message", "")
            hint = blocker.get("diagnostic_hint", "")
            print(f"  - {gap}: {message}")
            if hint:
                print(f"    hint: {hint}")

def _print_lljit_linker_details(status: dict[str, object]) -> None:
    """Print the native final-artifact linker probe details."""

    capabilities = cast(dict[str, object], status.get("capabilities", {}))
    linker_capabilities = (
        ("executable", capabilities.get("build_executable_linker")),
        ("shared-library", capabilities.get("build_shared_library_linker")),
    )
    print("in-process linker details:")
    for label, capability in linker_capabilities:
        if not isinstance(capability, dict):
            print(f"  {label}: unavailable (missing capability report)")
            continue
        capability = cast(dict[str, object], capability)
        print(f"  {label}:")
        print(f"    available: {str(bool(capability.get('available', False))).lower()}")
        print(
            "    strict_no_external_linker: "
            + f"{str(bool(capability.get('strict_no_external_linker', True))).lower()}"
        )
        missing = cast(list[object], capability.get("missing", []))
        if missing:
            print(f"    missing: {', '.join(str(item) for item in missing)}")
        message = capability.get("message", "")
        if message:
            print(f"    message: {message}")
        details = capability.get("details", {})
        if isinstance(details, dict) and details:
            details = cast(dict[str, object], details)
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
            print(
                f"    planned_args: {_format_status_argv(cast(list[object], planned_args))}"
            )
        planned_args_error = capability.get("planned_args_error", "")
        if planned_args_error:
            print(f"    planned_args_error: {planned_args_error}")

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
