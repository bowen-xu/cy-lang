"""Build completion evidence for individual compiler/runtime tracks."""

from __future__ import annotations

from typing import Any

from tools._compiler_gate_policy import *
from tools._compiler_gate_schema_runtime import _failing_strict_true_checks


def _guard_check_evidence(summary: dict[str, Any] | None) -> dict[str, Any]:
    checks = (summary or {}).get("checks")
    failing_checks = (
        sorted(name for name, value in checks.items() if value is not True)
        if isinstance(checks, dict)
        else []
    )
    return {
        "guard_present": bool(summary),
        "guard_passed": (summary or {}).get("passed") is True,
        "check_count": len(checks) if isinstance(checks, dict) else 0,
        "failing_checks": failing_checks,
        "checks_all_true": isinstance(checks, dict)
        and bool(checks)
        and not failing_checks,
    }


def _payload_guard_stage_evidence(
    exception_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    guard = (exception_summary or {}).get("user_exception_payload_escape_guard") or {}
    evidence = _guard_check_evidence(guard)
    checks = guard.get("checks") if isinstance(guard, dict) else None
    if isinstance(checks, dict):
        categorized_checks = {
            check_name
            for check_names in PAYLOAD_OWNERSHIP_COMPLETION_MATRIX.values()
            for check_name in check_names
        }
        matrix: dict[str, Any] = {}
        for category, check_names in PAYLOAD_OWNERSHIP_COMPLETION_MATRIX.items():
            missing = sorted(
                check_name for check_name in check_names if check_name not in checks
            )
            failing = sorted(
                check_name
                for check_name in check_names
                if checks.get(check_name) is not True
            )
            matrix[category] = {
                "check_count": len(check_names),
                "passed_count": len(check_names) - len(set(missing) | set(failing)),
                "missing_checks": missing,
                "failing_checks": failing,
                "passed": not missing and not failing,
            }
        evidence["completion_matrix"] = matrix
        evidence["matrix_missing_checks"] = sorted(categorized_checks - set(checks))
        evidence["matrix_uncategorized_checks"] = sorted(
            set(checks) - categorized_checks
        )
        evidence["matrix_complete"] = (
            not evidence["matrix_missing_checks"]
            and not evidence["matrix_uncategorized_checks"]
            and all(category["passed"] for category in matrix.values())
        )
    else:
        evidence["completion_matrix"] = {}
        evidence["matrix_missing_checks"] = []
        evidence["matrix_uncategorized_checks"] = []
        evidence["matrix_complete"] = False
    evidence["missing_patterns_empty"] = guard.get("missing_patterns") == {}
    return evidence


def _destructor_policy_stage_evidence(summary: dict[str, Any] | None) -> dict[str, Any]:
    evidence = _guard_check_evidence(summary)
    checks = (summary or {}).get("checks")
    if isinstance(checks, dict):
        categorized_checks = {
            check_name
            for check_names in DESTRUCTOR_POLICY_COMPLETION_MATRIX.values()
            for check_name in check_names
        }
        matrix: dict[str, Any] = {}
        for category, check_names in DESTRUCTOR_POLICY_COMPLETION_MATRIX.items():
            missing = sorted(
                check_name for check_name in check_names if check_name not in checks
            )
            failing = sorted(
                check_name
                for check_name in check_names
                if checks.get(check_name) is not True
            )
            matrix[category] = {
                "check_count": len(check_names),
                "passed_count": len(check_names) - len(set(missing) | set(failing)),
                "missing_checks": missing,
                "failing_checks": failing,
                "passed": not missing and not failing,
            }
        evidence["completion_matrix"] = matrix
        evidence["matrix_missing_checks"] = sorted(categorized_checks - set(checks))
        evidence["matrix_uncategorized_checks"] = sorted(
            set(checks) - categorized_checks
        )
        evidence["matrix_complete"] = (
            not evidence["matrix_missing_checks"]
            and not evidence["matrix_uncategorized_checks"]
            and all(category["passed"] for category in matrix.values())
        )
    else:
        evidence["completion_matrix"] = {}
        evidence["matrix_missing_checks"] = []
        evidence["matrix_uncategorized_checks"] = []
        evidence["matrix_complete"] = False
    return evidence


def _callable_storage_matrix_category(check_name: str) -> str | None:
    if check_name in {
        "recursive_model_present",
        "deep_shape_exceeds_fixed_depth_adapter",
        "nested_dict_shape_stays_recursive_without_fixed_projection",
        "representative_projection_fields",
        "recursive_child_accessor_is_centralized",
        "recursive_child_accessor_external_indexing_removed",
    }:
        return "recursive_model_core"
    if (
        check_name.startswith("array_")
        or check_name.startswith("ref_")
        or check_name.startswith("cref_")
        or check_name.startswith("new_array_")
        or check_name.startswith("function_array_")
        or check_name.startswith("function_ref_")
        or check_name.startswith("ptr_add_")
        or check_name.startswith("raw_alloc_")
        or "_array_" in check_name
        or "_ref_" in check_name
        or "_cref_" in check_name
    ):
        return "array_ref_storage"
    if (
        check_name.startswith("variant_")
        or check_name.startswith("union_")
        or check_name.startswith("function_variant_")
        or check_name.startswith("function_union_")
        or "_variant_" in check_name
        or "_union_" in check_name
    ):
        return "variant_union_storage"
    if (
        check_name.startswith("type_object_")
        or check_name.startswith("vref_dynamic_")
        or check_name.startswith("variant_method_")
        or check_name.startswith("dynamic_dispatch_")
        or check_name.startswith("vref_clean_wrapper_")
        or check_name.startswith("vref_extract_")
        or check_name.startswith("vref_callable_")
        or check_name.startswith("vref_dispatch_")
        or check_name.startswith("runtime_vref_")
        or check_name.startswith("method_dispatch_")
        or check_name.startswith("vref_method_")
        or check_name.startswith("vref_wrapper_")
    ):
        return "dynamic_dispatch"
    if (
        "value_boundary" in check_name
        or "value_retain" in check_name
        or check_name.endswith("_argument_consumes_recursive_abi")
        or check_name.startswith("call_argument_")
        or check_name.startswith("invoke_argument_")
        or check_name.startswith("return_copy_")
        or check_name.startswith("store_source_")
        or check_name.startswith("store_target_")
        or check_name.startswith("object_lifecycle_constructor_argument_")
    ):
        return "value_boundaries"
    if (
        check_name.startswith("codegen_")
        or check_name.startswith("mir_")
        or check_name.startswith("container_")
        or check_name.startswith("tuple_")
        or check_name.startswith("iterator_")
        or check_name.startswith("exception_")
        or check_name.startswith("legacy_")
        or check_name.startswith("callable_")
        or check_name.startswith("runtime_callable_")
        or check_name.startswith("call_param_")
        or check_name.startswith("call_site_")
        or check_name.startswith("function_param_")
        or check_name.startswith("generic_llvm_type_")
        or check_name.startswith("local_var_")
        or check_name.startswith("plain_dict_view_")
        or check_name.startswith("projected_")
        or check_name.startswith("dict_items_")
    ):
        return "lowering_codegen_helpers"
    if (
        check_name.startswith("global_")
        or check_name.startswith("class_field_")
        or check_name.startswith("inherited_")
        or check_name.startswith("closure_")
    ):
        return "globals_fields_closures"
    return None


def _callable_storage_stage_evidence(summary: dict[str, Any] | None) -> dict[str, Any]:
    evidence = _guard_check_evidence(summary)
    checks = (summary or {}).get("checks")
    categories = {
        "recursive_model_core": [],
        "array_ref_storage": [],
        "variant_union_storage": [],
        "dynamic_dispatch": [],
        "value_boundaries": [],
        "lowering_codegen_helpers": [],
        "globals_fields_closures": [],
    }
    uncategorized: list[str] = []
    if isinstance(checks, dict):
        for check_name in checks:
            category = _callable_storage_matrix_category(check_name)
            if category is None:
                uncategorized.append(check_name)
            else:
                categories[category].append(check_name)
        matrix: dict[str, Any] = {}
        for category, check_names in categories.items():
            failing = sorted(
                check_name
                for check_name in check_names
                if checks.get(check_name) is not True
            )
            matrix[category] = {
                "check_count": len(check_names),
                "passed_count": len(check_names) - len(failing),
                "failing_checks": failing,
                "passed": bool(check_names) and not failing,
            }
        evidence["completion_matrix"] = matrix
        evidence["matrix_uncategorized_checks"] = sorted(uncategorized)
        evidence["matrix_complete"] = not evidence[
            "matrix_uncategorized_checks"
        ] and all(category["passed"] for category in matrix.values())
    else:
        evidence["completion_matrix"] = {}
        evidence["matrix_uncategorized_checks"] = []
        evidence["matrix_complete"] = False
    return evidence


def _external_lifecycle_stage_evidence(
    summary: dict[str, Any] | None,
) -> dict[str, Any]:
    evidence = _guard_check_evidence(summary)
    categories = {
        "normal_scope_exit": [],
        "unwind_scope_exit": [],
        "normal_by_value_parameter": [],
        "unwind_by_value_parameter": [],
        "module_global_lifecycle": [],
        "module_global_rollback": [],
    }
    uncategorized_fields: list[str] = []
    for field, value in (summary or {}).items():
        if field in {"passed", "checks", "errors"} or not isinstance(value, dict):
            continue
        if field.startswith("normal_") and field.endswith("_scope_exit_ir"):
            categories["normal_scope_exit"].append(field)
        elif field.startswith("unwind_") and field.endswith("_scope_exit_ir"):
            categories["unwind_scope_exit"].append(field)
        elif field.startswith("normal_") and field.endswith("_by_value_parameter_ir"):
            categories["normal_by_value_parameter"].append(field)
        elif field.startswith("unwind_") and field.endswith("_by_value_parameter_ir"):
            categories["unwind_by_value_parameter"].append(field)
        elif field.startswith("dependency_module_global") and field.endswith(
            "_lifecycle_ir"
        ):
            categories["module_global_lifecycle"].append(field)
        elif field.startswith("dependency_module_global") and field.endswith(
            "_rollback_ir"
        ):
            categories["module_global_rollback"].append(field)
        else:
            uncategorized_fields.append(field)
    matrix: dict[str, Any] = {}
    for category, fields in categories.items():
        failing_fields = []
        nested_check_count = 0
        for field in sorted(fields):
            nested = (summary or {}).get(field)
            if not isinstance(nested, dict):
                failing_fields.append(field)
                continue
            nested_check_count += len(nested)
            if _failing_strict_true_checks(nested):
                failing_fields.append(field)
        matrix[category] = {
            "field_count": len(fields),
            "nested_check_count": nested_check_count,
            "failing_fields": sorted(failing_fields),
            "passed": bool(fields) and not failing_fields,
        }
    evidence["completion_matrix"] = matrix
    evidence["matrix_uncategorized_fields"] = sorted(uncategorized_fields)
    evidence["matrix_complete"] = not evidence["matrix_uncategorized_fields"] and all(
        category["passed"] for category in matrix.values()
    )
    return evidence
