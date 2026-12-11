"""Explain remaining blockers in the Cy LLJIT migration."""

from __future__ import annotations

from typing import cast

from tools.cy_lljit_audit_models import ProducerIRShimImport, ProducerIRSurfaceUse
from tools.cy_lljit_surface_contract import (
    producer_ir_factory_migration_groups_allowed,
    producer_ir_factory_migration_targets_allowed,
    producer_ir_provider_migration_groups_allowed,
    producer_ir_provider_migration_targets_allowed,
    producer_ir_shim_exports_allowed,
    producer_ir_shim_import_boundary_allowed,
    producer_ir_shim_migration_groups_allowed,
    producer_ir_shim_migration_targets_allowed,
    producer_ir_surface_allowed,
)
from tools.json_contracts import object_items, object_map

__all__: list[str] = [
    "capability_missing_lld",
    "migration_blocker_details",
    "producer_backend_capability_dict",
    "producer_ir_surface_current_or_complete",
    "selected_attrs_dict",
]


def producer_backend_capability_dict() -> dict[str, object]:
    """Read the producer backend capability summary."""
    try:
        from cyc.codegen.ir_backend_registry import ir_backend_provider_capabilities

        return dict(ir_backend_provider_capabilities())
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        return {
            "available": False,
            "backend": None,
            "cache_key": None,
            "native_replacement": False,
            "missing": ["producer_backend_capability_api"],
            "message": f"{type(exc).__name__}: {exc}",
            "env_var": "CY_LLJIT_PRODUCER_BACKEND",
        }


def selected_attrs_dict(obj: object, attrs: tuple[str, ...]) -> dict[str, object]:
    """Extract whitelisted object attributes and convert them to JSON values."""
    data: dict[str, object] = {}
    for attr in attrs:
        value = cast(object, getattr(obj, attr))
        if isinstance(value, tuple):
            data[attr] = list(cast(tuple[object, ...], value))
        elif isinstance(value, frozenset):
            data[attr] = sorted(value, key=str)
        elif isinstance(value, dict):
            data[attr] = dict(cast(dict[object, object], value))
        else:
            data[attr] = value
    return data


def capability_missing_lld(report: dict[str, object]) -> bool:
    """Determine whether a capability report lacks LLD capability."""
    missing = {str(item) for item in object_items(report.get("missing"))}
    details = object_map(report.get("details"))
    return (
        "in_process_lld" in missing
        or details.get("lld_config_found") is False
        or details.get("lld_headers_found") is False
        or details.get("lld_link_libraries_found") is False
    )


def producer_ir_surface_current_or_complete(
    uses: tuple[ProducerIRSurfaceUse, ...],
    exports: tuple[str, ...],
    targets: dict[str, str],
    groups: dict[str, str],
    factory_methods: tuple[str, ...],
    factory_targets: dict[str, str],
    factory_groups: dict[str, str],
    provider_methods: tuple[str, ...],
    provider_targets: dict[str, str],
    provider_groups: dict[str, str],
    shim_imports: tuple[ProducerIRShimImport, ...],
) -> bool:
    """Return whether producer IR is either controlled transitionally or gone."""

    if (
        not uses
        and not exports
        and not targets
        and not groups
        and not factory_methods
        and not factory_targets
        and not factory_groups
        and not provider_methods
        and not provider_targets
        and not provider_groups
        and not shim_imports
    ):
        return True
    return (
        producer_ir_surface_allowed(uses)
        and producer_ir_shim_import_boundary_allowed(shim_imports)
        and producer_ir_shim_exports_allowed(exports)
        and producer_ir_shim_migration_targets_allowed(exports, targets)
        and producer_ir_shim_migration_groups_allowed(exports, groups)
        and producer_ir_factory_migration_targets_allowed(factory_methods, factory_targets)
        and producer_ir_factory_migration_groups_allowed(factory_methods, factory_groups)
        and producer_ir_provider_migration_targets_allowed(provider_methods, provider_targets)
        and producer_ir_provider_migration_groups_allowed(provider_methods, provider_groups)
    )


def migration_blocker_details(
    gaps: list[str],
    *,
    producer_backend: dict[str, object],
    runtime_backend: dict[str, object],
    executable_linker: dict[str, object],
    shared_library_linker: dict[str, object],
    producer_ir_remaining: bool,
    producer_ir_exports: tuple[str, ...],
    producer_ir_factory_surface_only: bool,
    producer_ir_targets: dict[str, str],
    producer_ir_groups: dict[str, str],
    producer_ir_factory_methods: tuple[str, ...],
    producer_ir_factory_targets: dict[str, str],
    producer_ir_factory_groups: dict[str, str],
    producer_ir_provider_methods: tuple[str, ...],
    producer_ir_provider_targets: dict[str, str],
    producer_ir_provider_groups: dict[str, str],
    producer_ir_plan: dict[str, object],
    producer_ir_import_time_isolation: dict[str, object],
) -> list[dict[str, object]]:
    """Return machine-readable details for the remaining migration gaps."""

    blockers: list[dict[str, object]] = []
    for gap in gaps:
        if gap == "producer_codegen_llvmlite_ir_shim" and producer_ir_remaining:
            producer_summary = _producer_ir_blocker_summary(producer_ir_plan)
            blockers.append(
                {
                    "gap": gap,
                    "kind": "producer_codegen",
                    "message": "cyc.codegen.llvmlite_ir_provider is still backed by llvmlite.ir",
                    "shim_exports": list(producer_ir_exports),
                    "shim_factory_surface_only": producer_ir_factory_surface_only,
                    "migration_targets": dict(producer_ir_targets),
                    "migration_groups": dict(producer_ir_groups),
                    "factory_methods": list(producer_ir_factory_methods),
                    "factory_method_migration_targets": dict(producer_ir_factory_targets),
                    "factory_method_migration_groups": dict(producer_ir_factory_groups),
                    "provider_contract_methods": list(producer_ir_provider_methods),
                    "provider_contract_migration_targets": dict(producer_ir_provider_targets),
                    "provider_contract_migration_groups": dict(producer_ir_provider_groups),
                    "migration_plan": producer_summary,
                    "producer_backend": dict(producer_backend),
                }
            )
        elif gap == "lljit_runtime_backend":
            blockers.append(
                {
                    "gap": gap,
                    "kind": "runtime_backend",
                    "message": runtime_backend.get(
                        "message", "LLJIT runtime backend is unavailable"
                    ),
                    "missing": list(object_items(runtime_backend.get("missing"))),
                }
            )
        elif gap == "cy_runtime_eh":
            blockers.append(
                {
                    "gap": gap,
                    "kind": "runtime_backend",
                    "message": runtime_backend.get("message", "Cy EH support is not validated"),
                    "missing": list(object_items(runtime_backend.get("missing"))),
                    "eh_runtime_symbols": runtime_backend.get("eh_runtime_symbols"),
                    "cy_runtime_eh": runtime_backend.get("cy_runtime_eh"),
                }
            )
        elif gap == "producer_ir_import_time_leak":
            blockers.append(
                {
                    "gap": gap,
                    "kind": "producer_codegen",
                    "message": (
                        "compiler/codegen imports load the transitional llvmlite.ir shim at import "
                        "time"
                    ),
                    "leaked_modules": list(
                        object_items(producer_ir_import_time_isolation.get("leaked_modules"))
                    ),
                    "failed_imports": list(
                        object_items(producer_ir_import_time_isolation.get("failed_imports"))
                    ),
                    "targets": list(object_items(producer_ir_import_time_isolation.get("targets"))),
                }
            )
        elif gap == "in_process_executable_linker":
            blockers.append(_linker_blocker_detail(gap, "executable", executable_linker))
        elif gap == "in_process_shared_library_linker":
            blockers.append(_linker_blocker_detail(gap, "shared-library", shared_library_linker))
        else:
            blockers.append(
                {
                    "gap": gap,
                    "kind": "audit",
                    "message": "see migration status summary for this gate",
                }
            )
    return blockers


def _producer_ir_blocker_summary(plan: dict[str, object]) -> dict[str, object]:
    """Return compact producer migration details suitable for status blockers."""

    plan_map = object_map(plan)
    scopes = {
        object_map(scope_plan).get("scope"): object_map(scope_plan)
        for scope_plan in object_items(plan_map.get("scopes"))
        if object_map(scope_plan).get("scope") is not None
    }
    production = object_map(scopes.get("producer_codegen"))
    return {
        "total_uses": plan_map.get("total", 0),
        "file_count": plan_map.get("file_count", 0),
        "by_scope": object_map(plan_map.get("by_scope")),
        "by_migration_group": object_map(plan_map.get("by_migration_group")),
        "producer_codegen": {
            "uses": production.get("uses", 0),
            "file_count": production.get("file_count", 0),
            "by_migration_group": object_map(production.get("by_migration_group")),
            "top_files": list(object_items(production.get("file_batches")))[:5],
        },
    }


def _linker_blocker_detail(
    gap: str, artifact_kind: str, report: dict[str, object]
) -> dict[str, object]:
    return {
        "gap": gap,
        "kind": "build_linker",
        "artifact_kind": artifact_kind,
        "message": report.get("message", f"in-process {artifact_kind} linking is unavailable"),
        "missing": list(object_items(report.get("missing"))),
        "diagnostic_hint": report.get("diagnostic_hint", ""),
        "strict_no_external_linker": bool(report.get("strict_no_external_linker", True)),
        "details": object_map(report.get("details")),
    }
