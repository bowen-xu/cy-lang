"""Assemble machine-readable Cy LLJIT migration status."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tools._cy_lljit_audit_scanning import scan_cy_lljit_backend_migration
from tools._cy_lljit_migration_inventory import (
    current_allowed_inventory,
    external_build_tool_summary_dict,
    external_build_tools_allowed,
    migration_summary_dict,
    producer_ir_import_time_isolation_dict,
)
from tools._cy_lljit_producer_plan import (
    producer_ir_migration_plan_dict,
    producer_ir_shim_import_summary_dict,
    producer_ir_surface_summary_dict,
)
from tools._cy_lljit_producer_scanning import (
    scan_producer_ir_shim_imports,
    scan_producer_ir_surface,
    scan_support_ir_cache_api_definitions,
    scan_support_ir_file_references,
    scan_support_ir_hot_path,
    support_ir_cache_api_definitions_allowed,
    support_ir_file_references_allowed,
    support_ir_hot_path_allowed,
)
from tools._cy_lljit_status_blockers import (
    _capability_missing_lld,
    _migration_blocker_details,
    _producer_backend_capability_dict,
    _producer_ir_surface_current_or_complete,
    _selected_attrs_dict,
)
from tools._cy_lljit_surface_contract import (
    producer_ir_factory_methods,
    producer_ir_factory_migration_groups,
    producer_ir_factory_migration_targets,
    producer_ir_provider_contract_methods,
    producer_ir_provider_migration_groups,
    producer_ir_provider_migration_targets,
    producer_ir_shim_exports,
    producer_ir_shim_factory_surface_only,
    producer_ir_shim_migration_groups,
    producer_ir_shim_migration_targets,
    support_ir_cache_api_summary_dict,
    support_ir_file_reference_summary_dict,
    support_ir_hot_path_summary_dict,
)

__all__: list[str] = []


def cy_lljit_migration_status_dict(
    root: Path,
    *,
    import_time_isolation: Callable[[Path], dict[str, Any]] = (
        producer_ir_import_time_isolation_dict
    ),
) -> dict[str, Any]:
    """Return a machine-readable completion status for the Cy LLJIT migration.

    The source audit answers "what legacy surface is still present"; the
    runtime/build probes answer "which native backend capabilities are actually
    available in this checkout". Keeping both views together avoids treating a
    clean grep-style inventory as proof that the full migration is complete.
    """

    root = root.resolve()
    root_str = str(root)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
    hits = scan_cy_lljit_backend_migration(root)
    producer_ir_uses = scan_producer_ir_surface(root)
    producer_ir_imports = scan_producer_ir_shim_imports(root)
    producer_ir_exports = producer_ir_shim_exports(root)
    producer_ir_factory_surface_only = producer_ir_shim_factory_surface_only(
        producer_ir_exports
    )
    producer_ir_targets = producer_ir_shim_migration_targets(root)
    producer_ir_groups = producer_ir_shim_migration_groups(root)
    factory_methods = producer_ir_factory_methods(root)
    factory_targets = producer_ir_factory_migration_targets(root)
    factory_groups = producer_ir_factory_migration_groups(root)
    provider_methods = producer_ir_provider_contract_methods(root)
    provider_targets = producer_ir_provider_migration_targets(root)
    provider_groups = producer_ir_provider_migration_groups(root)
    producer_ir_plan = producer_ir_migration_plan_dict(producer_ir_uses, root=root)
    producer_ir_import_time_isolation = import_time_isolation(root)
    support_ir_hot_path_hits = scan_support_ir_hot_path(root)
    support_ir_file_reference_hits = scan_support_ir_file_references(root)
    support_ir_cache_api_hits = scan_support_ir_cache_api_definitions(root)

    producer_backend = _producer_backend_capability_dict()
    runtime_backend = _runtime_backend_capability_dict()
    executable_linker = _build_linker_capability_dict("executable")
    shared_library_linker = _build_linker_capability_dict("shared-library")

    source_inventory_current = current_allowed_inventory(hits) or not hits
    external_build_tools_clean = external_build_tools_allowed(hits)
    producer_ir_surface_current = _producer_ir_surface_current_or_complete(
        producer_ir_uses,
        producer_ir_exports,
        producer_ir_targets,
        producer_ir_groups,
        factory_methods,
        factory_targets,
        factory_groups,
        provider_methods,
        provider_targets,
        provider_groups,
        producer_ir_imports,
    )
    producer_ir_import_time_isolated = bool(
        producer_ir_import_time_isolation.get("clean")
    )
    support_ir_hot_path_clean = support_ir_hot_path_allowed(support_ir_hot_path_hits)
    support_ir_file_references_clean = support_ir_file_references_allowed(
        support_ir_file_reference_hits
    )
    support_ir_cache_api_clean = support_ir_cache_api_definitions_allowed(
        support_ir_cache_api_hits
    )
    support_ir_clean = (
        support_ir_hot_path_clean
        and support_ir_file_references_clean
        and support_ir_cache_api_clean
    )

    producer_ir_remaining = any(
        hit.scope == "producer_codegen" and hit.kind == "llvmlite_ir_import"
        for hit in hits
    )
    runtime_backend_ready = bool(runtime_backend.get("available"))
    eh_available = runtime_backend.get("eh_supported") is True
    executable_linker_available = bool(executable_linker.get("available"))
    shared_library_linker_available = bool(shared_library_linker.get("available"))

    remaining_major_gaps: list[str] = []
    if not source_inventory_current:
        remaining_major_gaps.append("source_audit_unexpected_inventory")
    if not external_build_tools_clean:
        remaining_major_gaps.append("external_build_tool_subprocess")
    if producer_ir_remaining:
        remaining_major_gaps.append("producer_codegen_llvmlite_ir_shim")
    if not producer_ir_surface_current:
        remaining_major_gaps.append("producer_ir_surface_unbounded")
    if not producer_ir_import_time_isolated:
        remaining_major_gaps.append("producer_ir_import_time_leak")
    if not support_ir_clean:
        remaining_major_gaps.append("support_ir_hot_path_or_cache")
    if not runtime_backend_ready:
        remaining_major_gaps.append("lljit_runtime_backend")
    elif not eh_available:
        remaining_major_gaps.append("cy_runtime_eh")
    if not executable_linker_available:
        remaining_major_gaps.append("in_process_executable_linker")
    if not shared_library_linker_available:
        remaining_major_gaps.append("in_process_shared_library_linker")

    blocked_by_lld = _capability_missing_lld(
        executable_linker
    ) or _capability_missing_lld(shared_library_linker)
    blocker_details = _migration_blocker_details(
        remaining_major_gaps,
        producer_backend=producer_backend,
        runtime_backend=runtime_backend,
        executable_linker=executable_linker,
        shared_library_linker=shared_library_linker,
        producer_ir_remaining=producer_ir_remaining,
        producer_ir_exports=producer_ir_exports,
        producer_ir_factory_surface_only=producer_ir_factory_surface_only,
        producer_ir_targets=producer_ir_targets,
        producer_ir_groups=producer_ir_groups,
        producer_ir_factory_methods=factory_methods,
        producer_ir_factory_targets=factory_targets,
        producer_ir_factory_groups=factory_groups,
        producer_ir_provider_methods=provider_methods,
        producer_ir_provider_targets=provider_targets,
        producer_ir_provider_groups=provider_groups,
        producer_ir_plan=producer_ir_plan,
        producer_ir_import_time_isolation=producer_ir_import_time_isolation,
    )
    progress = _migration_progress_dict(
        source_inventory_current=source_inventory_current,
        external_build_tools_clean=external_build_tools_clean,
        runtime_backend_ready=runtime_backend_ready,
        eh_available=eh_available,
        support_ir_clean=support_ir_clean,
        producer_ir_surface_current=producer_ir_surface_current,
        producer_ir_import_time_isolated=producer_ir_import_time_isolated,
        producer_ir_remaining=producer_ir_remaining,
        executable_linker_available=executable_linker_available,
        shared_library_linker_available=shared_library_linker_available,
    )

    return {
        "source_audit": migration_summary_dict(hits),
        "external_build_tools": external_build_tool_summary_dict(hits),
        "producer_ir_surface": producer_ir_surface_summary_dict(
            producer_ir_uses, root=root
        ),
        "producer_ir_shim_imports": producer_ir_shim_import_summary_dict(
            producer_ir_imports
        ),
        "producer_ir_import_time_isolation": producer_ir_import_time_isolation,
        "support_ir_hot_path": support_ir_hot_path_summary_dict(
            support_ir_hot_path_hits
        ),
        "support_ir_file_references": support_ir_file_reference_summary_dict(
            support_ir_file_reference_hits
        ),
        "support_ir_cache_api": support_ir_cache_api_summary_dict(
            support_ir_cache_api_hits
        ),
        "capabilities": {
            "producer_backend": producer_backend,
            "runtime_backend": runtime_backend,
            "build_executable_linker": executable_linker,
            "build_shared_library_linker": shared_library_linker,
        },
        "gates": {
            "source_inventory_current": source_inventory_current,
            "external_build_tools_clean": external_build_tools_clean,
            "producer_ir_surface_current": producer_ir_surface_current,
            "producer_ir_factory_surface_only": producer_ir_factory_surface_only,
            "producer_ir_import_time_isolated": producer_ir_import_time_isolated,
            "support_ir_hot_path_clean": support_ir_hot_path_clean,
            "support_ir_file_references_clean": support_ir_file_references_clean,
            "support_ir_cache_api_clean": support_ir_cache_api_clean,
            "support_ir_clean": support_ir_clean,
            "runtime_backend_ready": runtime_backend_ready,
            "eh_available": eh_available,
            "executable_linker_available": executable_linker_available,
            "shared_library_linker_available": shared_library_linker_available,
            "blocked_by_lld": blocked_by_lld,
        },
        "completion": {
            "complete": not remaining_major_gaps,
            "progress": progress,
            "remaining_major_gaps": remaining_major_gaps,
            "blockers": blocker_details,
        },
    }


def _migration_progress_dict(
    *,
    source_inventory_current: bool,
    external_build_tools_clean: bool,
    runtime_backend_ready: bool,
    eh_available: bool,
    support_ir_clean: bool,
    producer_ir_surface_current: bool,
    producer_ir_import_time_isolated: bool,
    producer_ir_remaining: bool,
    executable_linker_available: bool,
    shared_library_linker_available: bool,
) -> dict[str, Any]:
    """Return a stable progress breakdown for user-facing status output.

    This is intentionally gate-based rather than an estimate. It answers how
    many current completion gates are proven by the status audit; it does not
    redefine the actual completion condition.
    """

    items: dict[str, dict[str, Any]] = {
        "source_inventory_current": {
            "complete": source_inventory_current,
            "description": "source audit matches the current transitional inventory",
        },
        "external_build_tools_clean": {
            "complete": external_build_tools_clean,
            "description": "no compiler/linker/archive subprocess remains in the audited backend path",
        },
        "runtime_backend_ready": {
            "complete": runtime_backend_ready,
            "description": "Cy LLJIT runtime backend can be loaded",
        },
        "eh_available": {
            "complete": eh_available,
            "description": "Cy zero-cost EH support is validated by the LLJIT backend probe",
        },
        "support_ir_clean": {
            "complete": support_ir_clean,
            "description": "support runtime no longer depends on support.ll hot-path/cache/file references",
        },
        "producer_ir_surface_current": {
            "complete": producer_ir_surface_current,
            "description": "remaining Python producer IR surface is isolated and mapped to C++ targets",
        },
        "producer_ir_import_time_isolated": {
            "complete": producer_ir_import_time_isolated,
            "description": "compiler/codegen imports do not load the transitional llvmlite.ir shim",
        },
        "producer_codegen_replaced": {
            "complete": not producer_ir_remaining,
            "description": "producer codegen no longer depends on the transitional llvmlite.ir shim",
        },
        "in_process_executable_linker": {
            "complete": executable_linker_available,
            "description": "cy build executable output has an in-process linker",
        },
        "in_process_shared_library_linker": {
            "complete": shared_library_linker_available,
            "description": "cy build shared-library output has an in-process linker",
        },
    }
    completed = sum(1 for item in items.values() if item["complete"])
    total = len(items)
    percent = round((completed / total) * 100.0, 1) if total else 100.0
    return {
        "completed": completed,
        "total": total,
        "percent": percent,
        "items": items,
    }


def _runtime_backend_capability_dict() -> dict[str, Any]:
    try:
        from cyc.jit_backend import check_lljit_backend_capabilities

        report = check_lljit_backend_capabilities(require_eh=True)
        return _selected_attrs_dict(
            report,
            (
                "available",
                "runtime_symbols",
                "runtime_metadata",
                "eh_supported",
                "eh_runtime_symbols",
                "cy_runtime_eh",
                "missing",
                "message",
            ),
        )
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        return {
            "available": False,
            "runtime_symbols": False,
            "runtime_metadata": False,
            "eh_supported": None,
            "eh_runtime_symbols": None,
            "cy_runtime_eh": None,
            "missing": ("cyc.jit_backend",),
            "message": f"{type(exc).__name__}: {exc}",
        }


def _build_linker_capability_dict(artifact_kind: str) -> dict[str, Any]:
    try:
        from cyc.build_backend import (
            check_in_process_linker_capabilities,
            check_in_process_shared_library_linker_capabilities,
            planned_executable_linker_args_in_process,
            planned_shared_library_linker_args_in_process,
        )

        if artifact_kind == "shared-library":
            report = check_in_process_shared_library_linker_capabilities()
            planned_fn = planned_shared_library_linker_args_in_process
            planned_args = planned_fn("main.o", "libmain.dylib")
        else:
            report = check_in_process_linker_capabilities()
            planned_fn = planned_executable_linker_args_in_process
            planned_args = planned_fn("main.o", "program")
        data = _selected_attrs_dict(
            report,
            (
                "available",
                "backend",
                "missing",
                "message",
                "artifact_kind",
                "strict_no_external_linker",
                "details",
                "diagnostic_hint",
            ),
        )
        data["planned_args"] = list(planned_args)
        return data
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        data = {
            "available": False,
            "backend": "lljit",
            "missing": ("cyc.build_backend",),
            "message": f"{type(exc).__name__}: {exc}",
            "artifact_kind": artifact_kind,
            "strict_no_external_linker": True,
            "details": {},
            "diagnostic_hint": "",
        }
        try:
            from cyc.build_backend import (
                check_in_process_linker_capabilities,
                check_in_process_shared_library_linker_capabilities,
            )

            report = (
                check_in_process_shared_library_linker_capabilities()
                if artifact_kind == "shared-library"
                else check_in_process_linker_capabilities()
            )
            data.update(
                _selected_attrs_dict(
                    report,
                    (
                        "available",
                        "backend",
                        "missing",
                        "message",
                        "artifact_kind",
                        "strict_no_external_linker",
                        "details",
                        "diagnostic_hint",
                    ),
                )
            )
        except (ImportError, OSError, RuntimeError, ValueError) as capability_exc:
            data["capability_probe_error"] = (
                f"{type(capability_exc).__name__}: {capability_exc}"
            )
        data["planned_args_error"] = f"{type(exc).__name__}: {exc}"
        return data
