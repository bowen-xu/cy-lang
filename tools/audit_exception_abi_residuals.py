"""Audit remaining explicit exception ABI references in compiler sources.

This compatibility entry point delegates policy, scanning, summarization,
compiled-Cy inspection, and CLI orchestration to focused modules.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import _exception_abi_audit_cli as _cli
from tools._exception_abi_audit_models import (
    CyFileExceptionAbiAudit,
    IrLegacyMarkerFunction,
    LegacyApiUsageHit,
    LegacyCallableAdapterInventoryHit,
    MirExceptionAbiFunction,
    ResidualHit,
)
from tools._exception_abi_audit_policy import (
    CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS,
    REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS,
)
from tools._exception_abi_audit_scanning import (
    category_counts,
    scan_exception_abi_residuals,
    scan_legacy_exception_abi_api_usage,
    scan_remaining_legacy_callable_adapter_inventory,
    source_residual_budget_violations,
    uncategorized_residuals,
)
from tools._exception_abi_audit_summary import (
    format_ir_legacy_exception_marker_summary,
    format_legacy_api_usage_violations,
    format_legacy_callable_adapter_inventory,
    format_mir_exception_abi_summary,
    format_residual_details,
    format_residual_summary,
    ir_legacy_exception_marker_counts,
    ir_legacy_exception_marker_functions,
    legacy_api_usage_summary_dict,
    legacy_callable_adapter_inventory_summary_dict,
    legacy_exception_abi_boundary_policy_summary_dict,
    mir_exception_abi_functions,
    parse_source_residual_budget,
    residual_summary_dict,
    user_exception_payload_escape_guard_summary,
)
from tools._exception_abi_cy_audit import (
    audit_cy_file_exception_abi,
    cy_file_exception_abi_batch_summary_dict,
    format_cy_file_exception_abi_batch_summary,
)

main = _cli.main

__all__: list[str] = [
    "CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS",
    "REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS",
    "CyFileExceptionAbiAudit",
    "IrLegacyMarkerFunction",
    "LegacyApiUsageHit",
    "LegacyCallableAdapterInventoryHit",
    "MirExceptionAbiFunction",
    "ResidualHit",
    "audit_cy_file_exception_abi",
    "category_counts",
    "cy_file_exception_abi_batch_summary_dict",
    "format_cy_file_exception_abi_batch_summary",
    "format_ir_legacy_exception_marker_summary",
    "format_legacy_api_usage_violations",
    "format_legacy_callable_adapter_inventory",
    "format_mir_exception_abi_summary",
    "format_residual_details",
    "format_residual_summary",
    "ir_legacy_exception_marker_counts",
    "ir_legacy_exception_marker_functions",
    "legacy_api_usage_summary_dict",
    "legacy_callable_adapter_inventory_summary_dict",
    "legacy_exception_abi_boundary_policy_summary_dict",
    "main",
    "mir_exception_abi_functions",
    "parse_source_residual_budget",
    "residual_summary_dict",
    "scan_exception_abi_residuals",
    "scan_legacy_exception_abi_api_usage",
    "scan_remaining_legacy_callable_adapter_inventory",
    "source_residual_budget_violations",
    "uncategorized_residuals",
    "user_exception_payload_escape_guard_summary",
]


if __name__ == "__main__":
    raise SystemExit(main())
