"""Audit Cy backend dependencies that must move to native LLVM / ORC LLJIT.

The stable facade keeps historical imports and monkeypatch seams while focused
modules own scanning, producer planning, contracts, status, and CLI concerns.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import _cy_lljit_audit_cli as _cli
from tools import _cy_lljit_status as _status
from tools._cy_lljit_audit_models import (
    CURRENT_ALLOWED_HITS,
    CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS,
    CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS,
    CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS,
    BackendMigrationHit,
)
from tools._cy_lljit_audit_scanning import scan_cy_lljit_backend_migration
from tools._cy_lljit_migration_inventory import (
    current_allowed_inventory,
    external_build_tool_hits,
    external_build_tool_summary_dict,
    external_build_tools_allowed,
    format_migration_summary,
    migration_summary_dict,
    producer_ir_import_time_isolation_dict,
)
from tools._cy_lljit_producer_plan import (
    format_producer_ir_migration_plan,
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
from tools._cy_lljit_surface_contract import (
    producer_ir_factory_methods,
    producer_ir_factory_migration_groups,
    producer_ir_factory_migration_groups_allowed,
    producer_ir_factory_migration_targets,
    producer_ir_factory_migration_targets_allowed,
    producer_ir_provider_contract_methods,
    producer_ir_provider_migration_groups,
    producer_ir_provider_migration_groups_allowed,
    producer_ir_provider_migration_targets,
    producer_ir_provider_migration_targets_allowed,
    producer_ir_shim_exports,
    producer_ir_shim_exports_allowed,
    producer_ir_shim_factory_surface_only,
    producer_ir_shim_import_boundary_allowed,
    producer_ir_shim_migration_groups,
    producer_ir_shim_migration_groups_allowed,
    producer_ir_shim_migration_targets,
    producer_ir_shim_migration_targets_allowed,
    producer_ir_surface_allowed,
    support_ir_cache_api_summary_dict,
    support_ir_file_reference_summary_dict,
    support_ir_hot_path_summary_dict,
)

__all__: list[str] = [
    "CURRENT_ALLOWED_HITS",
    "CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_IMPORTS",
    "CURRENT_ALLOWED_PRODUCER_CODEGEN_IR_SYMBOLS",
    "CURRENT_ALLOWED_PRODUCER_IR_SYMBOLS",
    "BackendMigrationHit",
    "current_allowed_inventory",
    "cy_lljit_migration_status_dict",
    "external_build_tool_hits",
    "external_build_tool_summary_dict",
    "external_build_tools_allowed",
    "format_migration_summary",
    "format_producer_ir_migration_plan",
    "main",
    "migration_summary_dict",
    "producer_ir_factory_methods",
    "producer_ir_factory_migration_groups",
    "producer_ir_factory_migration_groups_allowed",
    "producer_ir_factory_migration_targets",
    "producer_ir_factory_migration_targets_allowed",
    "producer_ir_import_time_isolation_dict",
    "producer_ir_migration_plan_dict",
    "producer_ir_provider_contract_methods",
    "producer_ir_provider_migration_groups",
    "producer_ir_provider_migration_groups_allowed",
    "producer_ir_provider_migration_targets",
    "producer_ir_provider_migration_targets_allowed",
    "producer_ir_shim_exports",
    "producer_ir_shim_exports_allowed",
    "producer_ir_shim_factory_surface_only",
    "producer_ir_shim_import_boundary_allowed",
    "producer_ir_shim_import_summary_dict",
    "producer_ir_shim_migration_groups",
    "producer_ir_shim_migration_groups_allowed",
    "producer_ir_shim_migration_targets",
    "producer_ir_shim_migration_targets_allowed",
    "producer_ir_surface_allowed",
    "producer_ir_surface_summary_dict",
    "scan_cy_lljit_backend_migration",
    "scan_producer_ir_shim_imports",
    "scan_producer_ir_surface",
    "scan_support_ir_cache_api_definitions",
    "scan_support_ir_file_references",
    "scan_support_ir_hot_path",
    "support_ir_cache_api_definitions_allowed",
    "support_ir_cache_api_summary_dict",
    "support_ir_file_reference_summary_dict",
    "support_ir_file_references_allowed",
    "support_ir_hot_path_allowed",
    "support_ir_hot_path_summary_dict",
]


def cy_lljit_migration_status_dict(root: Path) -> dict[str, object]:
    """Return migration status while honoring facade-level patched helpers."""

    return _status.cy_lljit_migration_status_dict(
        root,
        import_time_isolation=producer_ir_import_time_isolation_dict,
    )


def main(argv: list[str] | None = None) -> int:
    """Run the audit CLI while honoring facade-level patched helpers."""

    return _cli.main(argv, migration_status_builder=cy_lljit_migration_status_dict)


if __name__ == "__main__":
    raise SystemExit(main())
