"""编译器 gate 输出 schema 校验。"""

from __future__ import annotations

from typing import Any

from cyc.mir.exception_abi import ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS
from tools._compiler_gate_policy import (
    REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS,
    REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS,
    REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS,
)

__all__: list[str] = []


def validate(summary: dict[str, Any]) -> str | None:
    """校验 gate 摘要。

    Args:
        summary: 待校验的 gate 摘要。

    Returns:
        错误信息；校验通过时返回 None。"""
    if not isinstance(summary.get("passed"), bool):
        return "exception_abi summary JSON is missing boolean field: passed"
    compiler_source = summary.get("compiler_source")
    if not isinstance(compiler_source, dict):
        return "exception_abi summary JSON is missing object field: compiler_source"
    source_total = compiler_source.get("total")
    if not isinstance(source_total, int):
        return (
            "exception_abi summary JSON is missing integer field: compiler_source.total"
        )
    if source_total != 0:
        return f"exception_abi summary JSON reports compiler source residuals: total={source_total}"
    if not isinstance(compiler_source.get("by_category"), dict):
        return "exception_abi summary JSON is missing object field: compiler_source.by_category"
    uncategorized = compiler_source.get("uncategorized")
    if not isinstance(uncategorized, list):
        return "exception_abi summary JSON is missing array field: compiler_source.uncategorized"
    if uncategorized:
        return (
            "exception_abi summary JSON reports uncategorized compiler source residuals"
        )
    legacy_api_usage = summary.get("legacy_exception_abi_api_usage")
    if not isinstance(legacy_api_usage, dict):
        return "exception_abi summary JSON is missing object field: legacy_exception_abi_api_usage"
    legacy_api_total = legacy_api_usage.get("total")
    if not isinstance(legacy_api_total, int):
        return "exception_abi summary JSON is missing integer field: legacy_exception_abi_api_usage.total"
    if legacy_api_total != 0:
        return f"exception_abi summary JSON reports legacy API usage violations: total={legacy_api_total}"
    legacy_api_violations = legacy_api_usage.get("violations")
    if not isinstance(legacy_api_violations, list):
        return "exception_abi summary JSON is missing array field: legacy_exception_abi_api_usage.violations"
    if legacy_api_violations:
        return "exception_abi summary JSON reports legacy API usage violations"
    removed_imports = legacy_api_usage.get("removed_imports")
    if not isinstance(removed_imports, list) or not all(
        isinstance(item, str) for item in removed_imports
    ):
        return "exception_abi summary JSON is missing string array field: legacy_exception_abi_api_usage.removed_imports"
    missing_removed_imports = sorted(
        set(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_IMPORTS) - set(removed_imports)
    )
    if missing_removed_imports:
        return (
            "exception_abi summary JSON missing required removed legacy imports: "
            + ", ".join(missing_removed_imports)
        )
    removed_function_defs = legacy_api_usage.get("removed_function_defs")
    if not isinstance(removed_function_defs, list) or not all(
        isinstance(item, str) for item in removed_function_defs
    ):
        return "exception_abi summary JSON is missing string array field: legacy_exception_abi_api_usage.removed_function_defs"
    missing_removed_defs = sorted(
        set(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_FUNCTION_DEFS)
        - set(removed_function_defs)
    )
    if missing_removed_defs:
        return (
            "exception_abi summary JSON missing required removed legacy function defs: "
            + ", ".join(missing_removed_defs)
        )
    removed_internal_symbols = legacy_api_usage.get("removed_internal_symbols")
    if not isinstance(removed_internal_symbols, list) or not all(
        isinstance(item, str) for item in removed_internal_symbols
    ):
        return "exception_abi summary JSON is missing string array field: legacy_exception_abi_api_usage.removed_internal_symbols"
    missing_removed_internal = sorted(
        set(REQUIRED_REMOVED_LEGACY_EXCEPTION_ABI_INTERNAL_SYMBOLS)
        - set(removed_internal_symbols)
    )
    if missing_removed_internal:
        return (
            "exception_abi summary JSON missing required removed legacy internal symbols: "
            + ", ".join(missing_removed_internal)
        )
    centralized_eligibility_apis = legacy_api_usage.get("centralized_eligibility_apis")
    if not isinstance(centralized_eligibility_apis, list) or not all(
        isinstance(item, str) for item in centralized_eligibility_apis
    ):
        return "exception_abi summary JSON is missing string array field: legacy_exception_abi_api_usage.centralized_eligibility_apis"
    missing_eligibility_apis = sorted(
        set(REQUIRED_CENTRALIZED_LEGACY_EXCEPTION_ABI_ELIGIBILITY_APIS)
        - set(centralized_eligibility_apis)
    )
    if missing_eligibility_apis:
        return (
            "exception_abi summary JSON missing required centralized legacy eligibility APIs: "
            + ", ".join(missing_eligibility_apis)
        )
    legacy_callable_adapter_inventory = summary.get("legacy_callable_adapter_inventory")
    if not isinstance(legacy_callable_adapter_inventory, dict):
        return "exception_abi summary JSON is missing object field: legacy_callable_adapter_inventory"
    adapter_allowed_symbols = legacy_callable_adapter_inventory.get("allowed_symbols")
    if not isinstance(adapter_allowed_symbols, list) or not all(
        isinstance(item, str) for item in adapter_allowed_symbols
    ):
        return "exception_abi summary JSON is missing string array field: legacy_callable_adapter_inventory.allowed_symbols"
    missing_allowed_adapter_symbols = sorted(
        set(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS)
        - set(adapter_allowed_symbols)
    )
    if missing_allowed_adapter_symbols:
        return (
            "exception_abi summary JSON missing required remaining legacy callable adapter symbols: "
            + ", ".join(missing_allowed_adapter_symbols)
        )
    unexpected_allowed_adapter_symbols = sorted(
        set(adapter_allowed_symbols)
        - set(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS)
    )
    if unexpected_allowed_adapter_symbols:
        return (
            "exception_abi summary JSON reports retired remaining legacy callable adapter symbols: "
            + ", ".join(unexpected_allowed_adapter_symbols)
        )
    adapter_total = legacy_callable_adapter_inventory.get("total")
    if not isinstance(adapter_total, int):
        return "exception_abi summary JSON is missing integer field: legacy_callable_adapter_inventory.total"
    adapter_by_symbol = legacy_callable_adapter_inventory.get("by_symbol")
    if not isinstance(adapter_by_symbol, dict) or not all(
        (
            isinstance(key, str) and isinstance(value, int)
            for key, value in adapter_by_symbol.items()
        )
    ):
        return "exception_abi summary JSON is missing object field: legacy_callable_adapter_inventory.by_symbol"
    missing_actual_adapter_symbols = sorted(
        set(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS) - set(adapter_by_symbol)
    )
    if missing_actual_adapter_symbols:
        return (
            "exception_abi summary JSON missing active remaining legacy callable adapter inventory: "
            + ", ".join(missing_actual_adapter_symbols)
        )
    unexpected_actual_adapter_symbols = sorted(
        set(adapter_by_symbol) - set(REQUIRED_REMAINING_LEGACY_CALLABLE_ADAPTER_SYMBOLS)
    )
    if unexpected_actual_adapter_symbols:
        return (
            "exception_abi summary JSON reports active retired legacy callable adapter inventory: "
            + ", ".join(unexpected_actual_adapter_symbols)
        )
    if adapter_total != sum(adapter_by_symbol.values()):
        return "exception_abi summary JSON legacy callable adapter inventory total does not match by_symbol"
    if not isinstance(summary.get("source_residual_budget"), dict):
        return (
            "exception_abi summary JSON is missing object field: source_residual_budget"
        )
    budget_violations = summary.get("source_residual_budget_violations")
    if not isinstance(budget_violations, list):
        return "exception_abi summary JSON is missing array field: source_residual_budget_violations"
    if budget_violations:
        return "exception_abi summary JSON reports source residual budget violations"
    boundary_policy = summary.get("legacy_exception_abi_boundary_policy")
    if not isinstance(boundary_policy, dict):
        return "exception_abi summary JSON is missing object field: legacy_exception_abi_boundary_policy"
    allowed_reasons = boundary_policy.get("allowed_reasons")
    expected_reasons = sorted(ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS)
    if not isinstance(allowed_reasons, list) or not all(
        isinstance(reason, str) for reason in allowed_reasons
    ):
        return "exception_abi summary JSON is missing string array field: legacy_exception_abi_boundary_policy.allowed_reasons"
    if allowed_reasons != expected_reasons:
        return (
            "exception_abi summary JSON reports unexpected allowed legacy boundary reasons: "
            + ", ".join(allowed_reasons)
        )
    payload_escape_guard = summary.get("user_exception_payload_escape_guard")
    if not isinstance(payload_escape_guard, dict):
        return "exception_abi summary JSON is missing object field: user_exception_payload_escape_guard"
    if payload_escape_guard.get("passed") is not True:
        return "exception_abi summary JSON reports incomplete user exception payload escape guard"
    payload_checks = payload_escape_guard.get("checks")
    if not isinstance(payload_checks, dict) or not all(
        (
            isinstance(key, str) and isinstance(value, bool)
            for key, value in payload_checks.items()
        )
    ):
        return "exception_abi summary JSON is missing object field: user_exception_payload_escape_guard.checks"
    required_payload_checks = {
        "persistent_storage",
        "helper_call_arguments",
        "read_only_helper_arguments",
        "read_only_helper_borrowed_return",
        "read_only_helper_borrowed_return_alias",
        "read_only_helper_borrowed_return_alias_chain",
        "read_only_helper_borrowed_return_branch",
        "read_only_helper_borrowed_return_call_alias",
        "read_only_helper_borrowed_return_chain",
        "read_only_helper_borrowed_return_keyword_chain",
        "read_only_helper_borrowed_return_method_chain",
        "read_only_helper_borrowed_container_return",
        "read_only_helper_keyword_arguments",
        "read_only_helper_payload_ref_containers",
        "read_only_method_receivers",
        "read_only_method_borrowed_return",
        "read_only_method_borrowed_container_return",
        "exception_record_container_read_only_helper",
        "local_container_mutation",
        "local_object_field_alias",
        "local_alias_groups",
        "statement_scoped_alias_info",
        "recursive_return_types",
        "function_level_gate",
    }
    missing_payload_checks = sorted(required_payload_checks - set(payload_checks))
    if missing_payload_checks:
        return (
            "exception_abi summary JSON missing required user exception payload escape checks: "
            + ", ".join(missing_payload_checks)
        )
    failing_payload_checks = sorted(
        name for name in required_payload_checks if payload_checks.get(name) is not True
    )
    if failing_payload_checks:
        return (
            "exception_abi summary JSON reports failing user exception payload escape checks: "
            + ", ".join(failing_payload_checks)
        )
    dynamic_failing_payload_checks = sorted(
        (name for name, value in payload_checks.items() if value is not True)
    )
    if dynamic_failing_payload_checks:
        return (
            "exception_abi summary JSON reports failing dynamic user exception payload escape checks: "
            + ", ".join(dynamic_failing_payload_checks)
        )
    missing_payload_patterns = payload_escape_guard.get("missing_patterns")
    if not isinstance(missing_payload_patterns, dict):
        return "exception_abi summary JSON is missing object field: user_exception_payload_escape_guard.missing_patterns"
    if missing_payload_patterns:
        return "exception_abi summary JSON reports missing user exception payload escape guard patterns"
    cy_sources = summary.get("cy_sources")
    if not isinstance(cy_sources, dict):
        return "exception_abi summary JSON is missing object field: cy_sources"
    totals = cy_sources.get("totals")
    if not isinstance(totals, dict):
        return "exception_abi summary JSON is missing object field: cy_sources.totals"
    files = totals.get("files")
    if not isinstance(files, int) or files <= 0:
        return "exception_abi summary JSON must report a positive cy_sources.totals.files count"
    for field in (
        "explicit_files",
        "marker_files",
        "error_files",
        "explicit_functions",
        "legacy_shim_disabled_functions",
        "marker_hits",
        "legacy_callable_storage_targets",
    ):
        value = totals.get(field)
        if not isinstance(value, int):
            return f"exception_abi summary JSON is missing integer field: cy_sources.totals.{field}"
        if value != 0:
            return f"exception_abi summary JSON reports non-clean Cy source total: {field}={value}"
    fallback_reasons = cy_sources.get("explicit_fallback_reasons")
    if not isinstance(fallback_reasons, dict):
        return "exception_abi summary JSON is missing object field: cy_sources.explicit_fallback_reasons"
    if fallback_reasons:
        return "exception_abi summary JSON reports explicit fallback reasons despite clean totals"
    marker_counts = cy_sources.get("legacy_marker_counts")
    if not isinstance(marker_counts, dict):
        return "exception_abi summary JSON is missing object field: cy_sources.legacy_marker_counts"
    if marker_counts:
        return "exception_abi summary JSON reports legacy marker counts despite clean totals"
    legacy_target_counts = cy_sources.get("legacy_callable_storage_target_counts")
    if not isinstance(legacy_target_counts, dict):
        return "exception_abi summary JSON is missing object field: cy_sources.legacy_callable_storage_target_counts"
    if legacy_target_counts:
        return "exception_abi summary JSON reports legacy callable storage target counts despite clean totals"
    return None
    return None
