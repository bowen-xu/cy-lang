"""Build completion evidence for individual compiler/runtime tracks."""

from __future__ import annotations

from typing import TypedDict, cast

from tools.compiler_gate_policy import (
    DESTRUCTOR_POLICY_COMPLETION_MATRIX,
    PAYLOAD_OWNERSHIP_COMPLETION_MATRIX,
)
from tools.compiler_gate_schema_runtime import failing_strict_true_checks, object_map

__all__: list[str] = [
    "GateEvidence",
    "callable_storage_stage_evidence",
    "destructor_policy_stage_evidence",
    "external_lifecycle_stage_evidence",
    "payload_guard_stage_evidence",
]


class GateEvidence(TypedDict, total=False):
    """Stable evidence fields exposed by each gate stage to the combiner."""

    guard_present: bool
    guard_passed: bool
    check_count: int
    failing_checks: list[str]
    checks_all_true: bool
    completion_matrix: dict[str, object]
    matrix_missing_checks: list[str]
    matrix_uncategorized_checks: list[str]
    matrix_uncategorized_fields: list[str]
    matrix_complete: bool
    missing_patterns_empty: bool
    external_lifecycle_gate_present: bool
    external_lifecycle_gate_passed: bool


def _guard_check_evidence(summary: dict[str, object] | None) -> GateEvidence:
    summary_map = object_map(summary)
    checks_value = summary_map.get("checks")
    checks = object_map(cast(object, checks_value)) if isinstance(checks_value, dict) else None
    failing_checks = (
        sorted(name for name, value in checks.items() if value is not True)
        if isinstance(checks, dict)
        else []
    )
    return {
        "guard_present": bool(summary),
        "guard_passed": summary_map.get("passed") is True,
        "check_count": len(checks) if isinstance(checks, dict) else 0,
        "failing_checks": failing_checks,
        "checks_all_true": isinstance(checks, dict) and bool(checks) and not failing_checks,
    }


def payload_guard_stage_evidence(
    exception_summary: dict[str, object] | None,
) -> GateEvidence:
    """Collect staged evidence for the exception payload ownership guard."""
    guard = object_map(object_map(exception_summary).get("user_exception_payload_escape_guard"))
    evidence = _guard_check_evidence(guard)
    checks_value = guard.get("checks")
    checks = object_map(cast(object, checks_value)) if isinstance(checks_value, dict) else None
    if isinstance(checks, dict):
        categorized_checks = {
            check_name
            for check_names in PAYLOAD_OWNERSHIP_COMPLETION_MATRIX.values()
            for check_name in check_names
        }
        matrix: dict[str, object] = {}
        for category, check_names in PAYLOAD_OWNERSHIP_COMPLETION_MATRIX.items():
            missing = sorted(check_name for check_name in check_names if check_name not in checks)
            failing = sorted(
                check_name for check_name in check_names if checks.get(check_name) is not True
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
        evidence["matrix_uncategorized_checks"] = sorted(set(checks) - categorized_checks)
        evidence["matrix_complete"] = (
            not evidence["matrix_missing_checks"]
            and not evidence["matrix_uncategorized_checks"]
            and all(object_map(category).get("passed") is True for category in matrix.values())
        )
    else:
        evidence["completion_matrix"] = {}
        evidence["matrix_missing_checks"] = []
        evidence["matrix_uncategorized_checks"] = []
        evidence["matrix_complete"] = False
    evidence["missing_patterns_empty"] = guard.get("missing_patterns") == {}
    return evidence


def destructor_policy_stage_evidence(summary: dict[str, object] | None) -> GateEvidence:
    """Collect staged evidence for the destructor policy gate."""
    evidence = _guard_check_evidence(summary)
    summary_map = object_map(summary)
    checks_value = summary_map.get("checks")
    checks = object_map(cast(object, checks_value)) if isinstance(checks_value, dict) else None
    if isinstance(checks, dict):
        categorized_checks = {
            check_name
            for check_names in DESTRUCTOR_POLICY_COMPLETION_MATRIX.values()
            for check_name in check_names
        }
        matrix: dict[str, object] = {}
        for category, check_names in DESTRUCTOR_POLICY_COMPLETION_MATRIX.items():
            missing = sorted(check_name for check_name in check_names if check_name not in checks)
            failing = sorted(
                check_name for check_name in check_names if checks.get(check_name) is not True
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
        evidence["matrix_uncategorized_checks"] = sorted(set(checks) - categorized_checks)
        evidence["matrix_complete"] = (
            not evidence["matrix_missing_checks"]
            and not evidence["matrix_uncategorized_checks"]
            and all(object_map(category).get("passed") is True for category in matrix.values())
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
        check_name.startswith(
            (
                "array_",
                "ref_",
                "cref_",
                "new_array_",
                "function_array_",
                "function_ref_",
                "ptr_add_",
                "raw_alloc_",
            )
        )
        or "_array_" in check_name
        or "_ref_" in check_name
        or "_cref_" in check_name
    ):
        return "array_ref_storage"
    if (
        check_name.startswith(("variant_", "union_", "function_variant_", "function_union_"))
        or "_variant_" in check_name
        or "_union_" in check_name
    ):
        return "variant_union_storage"
    if check_name.startswith(
        (
            "type_object_",
            "vref_dynamic_",
            "variant_method_",
            "dynamic_dispatch_",
            "vref_clean_wrapper_",
            "vref_extract_",
            "vref_callable_",
            "vref_dispatch_",
            "runtime_vref_",
            "method_dispatch_",
            "vref_method_",
            "vref_wrapper_",
        )
    ):
        return "dynamic_dispatch"
    if (
        "value_boundary" in check_name
        or "value_retain" in check_name
        or check_name.endswith("_argument_consumes_recursive_abi")
        or check_name.startswith(
            (
                "call_argument_",
                "invoke_argument_",
                "return_copy_",
                "store_source_",
                "store_target_",
                "object_lifecycle_constructor_argument_",
            )
        )
    ):
        return "value_boundaries"
    if check_name.startswith(
        (
            "codegen_",
            "mir_",
            "container_",
            "tuple_",
            "iterator_",
            "exception_",
            "legacy_",
            "callable_",
            "runtime_callable_",
            "call_param_",
            "call_site_",
            "function_param_",
            "generic_llvm_type_",
            "local_var_",
            "plain_dict_view_",
            "projected_",
            "dict_items_",
        )
    ):
        return "lowering_codegen_helpers"
    if check_name.startswith(("global_", "class_field_", "inherited_", "closure_")):
        return "globals_fields_closures"
    return None


def callable_storage_stage_evidence(summary: dict[str, object] | None) -> GateEvidence:
    """Collect staged evidence for the callable storage gate."""
    evidence = _guard_check_evidence(summary)
    summary_map = object_map(summary)
    checks_value = summary_map.get("checks")
    checks = object_map(cast(object, checks_value)) if isinstance(checks_value, dict) else None
    categories: dict[str, list[str]] = {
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
        matrix: dict[str, object] = {}
        for category, check_names in categories.items():
            failing = sorted(
                check_name for check_name in check_names if checks.get(check_name) is not True
            )
            matrix[category] = {
                "check_count": len(check_names),
                "passed_count": len(check_names) - len(failing),
                "failing_checks": failing,
                "passed": bool(check_names) and not failing,
            }
        evidence["completion_matrix"] = matrix
        evidence["matrix_uncategorized_checks"] = sorted(uncategorized)
        evidence["matrix_complete"] = not evidence["matrix_uncategorized_checks"] and all(
            object_map(category).get("passed") is True for category in matrix.values()
        )
    else:
        evidence["completion_matrix"] = {}
        evidence["matrix_uncategorized_checks"] = []
        evidence["matrix_complete"] = False
    return evidence


def external_lifecycle_stage_evidence(
    summary: dict[str, object] | None,
) -> GateEvidence:
    """Collect staged evidence for the external lifecycle gate."""
    evidence = _guard_check_evidence(summary)
    categories: dict[str, list[str]] = {
        "normal_scope_exit": [],
        "unwind_scope_exit": [],
        "normal_by_value_parameter": [],
        "unwind_by_value_parameter": [],
        "module_global_lifecycle": [],
        "module_global_rollback": [],
    }
    uncategorized_fields: list[str] = []
    summary_map = object_map(summary)
    for field, value in summary_map.items():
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
        elif field.startswith("dependency_module_global") and field.endswith("_lifecycle_ir"):
            categories["module_global_lifecycle"].append(field)
        elif field.startswith("dependency_module_global") and field.endswith("_rollback_ir"):
            categories["module_global_rollback"].append(field)
        else:
            uncategorized_fields.append(field)
    matrix: dict[str, object] = {}
    for category, fields in categories.items():
        failing_fields: list[str] = []
        nested_check_count = 0
        for field in sorted(fields):
            nested_value = summary_map.get(field)
            if not isinstance(nested_value, dict):
                failing_fields.append(field)
                continue
            nested = object_map(cast(object, nested_value))
            nested_check_count += len(nested)
            if failing_strict_true_checks(nested):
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
        object_map(category).get("passed") is True for category in matrix.values()
    )
    return evidence
