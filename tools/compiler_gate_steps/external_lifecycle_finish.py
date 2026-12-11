"""Stage implementation for a compiler gate."""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = []


class _ExternalLifecycleFinishState(Protocol):
    """Declare check-result capabilities for the external lifecycle finish stage."""

    checks: dict[str, bool]
    errors: list[str]
    normal_ir_checks: dict[str, bool]
    unwind_ir_checks: dict[str, bool]
    normal_dict_list_ir_checks: dict[str, bool]
    unwind_dict_list_ir_checks: dict[str, bool]
    normal_dict_list_parameter_ir_checks: dict[str, bool]
    unwind_dict_list_parameter_ir_checks: dict[str, bool]
    normal_list_tuple_ir_checks: dict[str, bool]
    unwind_list_tuple_ir_checks: dict[str, bool]
    normal_list_tuple_parameter_ir_checks: dict[str, bool]
    unwind_list_tuple_parameter_ir_checks: dict[str, bool]
    normal_dict_variant_list_ir_checks: dict[str, bool]
    unwind_dict_variant_list_ir_checks: dict[str, bool]
    normal_dict_variant_list_parameter_ir_checks: dict[str, bool]
    unwind_dict_variant_list_parameter_ir_checks: dict[str, bool]
    normal_tuple_set_ir_checks: dict[str, bool]
    unwind_tuple_set_ir_checks: dict[str, bool]
    normal_tuple_set_parameter_ir_checks: dict[str, bool]
    unwind_tuple_set_parameter_ir_checks: dict[str, bool]
    normal_tuple_dict_list_ir_checks: dict[str, bool]
    unwind_tuple_dict_list_ir_checks: dict[str, bool]
    normal_tuple_dict_list_parameter_ir_checks: dict[str, bool]
    unwind_tuple_dict_list_parameter_ir_checks: dict[str, bool]
    normal_array_ir_checks: dict[str, bool]
    unwind_array_ir_checks: dict[str, bool]
    normal_array_parameter_ir_checks: dict[str, bool]
    unwind_array_parameter_ir_checks: dict[str, bool]
    normal_variant_parameter_ir_checks: dict[str, bool]
    unwind_variant_parameter_ir_checks: dict[str, bool]
    normal_variant_list_ir_checks: dict[str, bool]
    unwind_variant_list_ir_checks: dict[str, bool]
    normal_variant_list_parameter_ir_checks: dict[str, bool]
    unwind_variant_list_parameter_ir_checks: dict[str, bool]
    normal_parameter_ir_checks: dict[str, bool]
    unwind_parameter_ir_checks: dict[str, bool]
    dependency_module_global_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_rollback_ir_checks: dict[str, bool]
    dependency_module_global_container_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_container_rollback_ir_checks: dict[str, bool]
    dependency_module_global_dict_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_dict_list_rollback_ir_checks: dict[str, bool]
    dependency_module_global_variant_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_variant_list_rollback_ir_checks: dict[str, bool]
    dependency_module_global_array_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_array_list_rollback_ir_checks: dict[str, bool]
    dependency_module_global_tuple_set_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_tuple_set_rollback_ir_checks: dict[str, bool]
    dependency_module_global_tuple_dict_list_lifecycle_ir_checks: dict[str, bool]
    dependency_module_global_tuple_dict_list_rollback_ir_checks: dict[str, bool]


def run(state: _ExternalLifecycleFinishState) -> object:
    """Execute the current gate stage.

    Args:
        state: Shared state across gate stages.

    Returns:
        Updated gate state.
    """
    return {
        "passed": all(state.checks.values())
        and all(state.normal_ir_checks.values())
        and all(state.unwind_ir_checks.values())
        and all(state.normal_dict_list_ir_checks.values())
        and all(state.unwind_dict_list_ir_checks.values())
        and all(state.normal_dict_list_parameter_ir_checks.values())
        and all(state.unwind_dict_list_parameter_ir_checks.values())
        and all(state.normal_list_tuple_parameter_ir_checks.values())
        and all(state.unwind_list_tuple_parameter_ir_checks.values())
        and all(state.normal_list_tuple_ir_checks.values())
        and all(state.unwind_list_tuple_ir_checks.values())
        and all(state.normal_dict_variant_list_ir_checks.values())
        and all(state.unwind_dict_variant_list_ir_checks.values())
        and all(state.normal_dict_variant_list_parameter_ir_checks.values())
        and all(state.unwind_dict_variant_list_parameter_ir_checks.values())
        and all(state.normal_tuple_set_ir_checks.values())
        and all(state.unwind_tuple_set_ir_checks.values())
        and all(state.normal_tuple_set_parameter_ir_checks.values())
        and all(state.unwind_tuple_set_parameter_ir_checks.values())
        and all(state.normal_tuple_dict_list_ir_checks.values())
        and all(state.unwind_tuple_dict_list_ir_checks.values())
        and all(state.normal_tuple_dict_list_parameter_ir_checks.values())
        and all(state.unwind_tuple_dict_list_parameter_ir_checks.values())
        and all(state.normal_array_ir_checks.values())
        and all(state.unwind_array_ir_checks.values())
        and all(state.normal_array_parameter_ir_checks.values())
        and all(state.unwind_array_parameter_ir_checks.values())
        and all(state.normal_variant_parameter_ir_checks.values())
        and all(state.unwind_variant_parameter_ir_checks.values())
        and all(state.normal_variant_list_ir_checks.values())
        and all(state.unwind_variant_list_ir_checks.values())
        and all(state.normal_variant_list_parameter_ir_checks.values())
        and all(state.unwind_variant_list_parameter_ir_checks.values())
        and all(state.normal_parameter_ir_checks.values())
        and all(state.unwind_parameter_ir_checks.values())
        and all(state.dependency_module_global_lifecycle_ir_checks.values())
        and all(state.dependency_module_global_rollback_ir_checks.values())
        and all(state.dependency_module_global_container_lifecycle_ir_checks.values())
        and all(state.dependency_module_global_container_rollback_ir_checks.values())
        and all(state.dependency_module_global_dict_list_lifecycle_ir_checks.values())
        and all(state.dependency_module_global_dict_list_rollback_ir_checks.values())
        and all(state.dependency_module_global_variant_list_lifecycle_ir_checks.values())
        and all(state.dependency_module_global_variant_list_rollback_ir_checks.values())
        and all(state.dependency_module_global_array_list_lifecycle_ir_checks.values())
        and all(state.dependency_module_global_array_list_rollback_ir_checks.values())
        and all(state.dependency_module_global_tuple_set_lifecycle_ir_checks.values())
        and all(state.dependency_module_global_tuple_set_rollback_ir_checks.values())
        and all(state.dependency_module_global_tuple_dict_list_lifecycle_ir_checks.values())
        and all(state.dependency_module_global_tuple_dict_list_rollback_ir_checks.values())
        and (not state.errors),
        "checks": state.checks,
        "normal_scope_exit_ir": state.normal_ir_checks,
        "unwind_scope_exit_ir": state.unwind_ir_checks,
        "normal_dict_list_scope_exit_ir": state.normal_dict_list_ir_checks,
        "unwind_dict_list_scope_exit_ir": state.unwind_dict_list_ir_checks,
        "normal_dict_list_by_value_parameter_ir": state.normal_dict_list_parameter_ir_checks,
        "unwind_dict_list_by_value_parameter_ir": state.unwind_dict_list_parameter_ir_checks,
        "normal_list_tuple_by_value_parameter_ir": state.normal_list_tuple_parameter_ir_checks,
        "unwind_list_tuple_by_value_parameter_ir": state.unwind_list_tuple_parameter_ir_checks,
        "normal_list_tuple_scope_exit_ir": state.normal_list_tuple_ir_checks,
        "unwind_list_tuple_scope_exit_ir": state.unwind_list_tuple_ir_checks,
        "normal_dict_variant_list_scope_exit_ir": state.normal_dict_variant_list_ir_checks,
        "unwind_dict_variant_list_scope_exit_ir": state.unwind_dict_variant_list_ir_checks,
        "normal_dict_variant_list_by_value_parameter_ir": (
            state.normal_dict_variant_list_parameter_ir_checks
        ),
        "unwind_dict_variant_list_by_value_parameter_ir": (
            state.unwind_dict_variant_list_parameter_ir_checks
        ),
        "normal_tuple_set_scope_exit_ir": state.normal_tuple_set_ir_checks,
        "unwind_tuple_set_scope_exit_ir": state.unwind_tuple_set_ir_checks,
        "normal_tuple_set_by_value_parameter_ir": state.normal_tuple_set_parameter_ir_checks,
        "unwind_tuple_set_by_value_parameter_ir": state.unwind_tuple_set_parameter_ir_checks,
        "normal_tuple_dict_list_scope_exit_ir": state.normal_tuple_dict_list_ir_checks,
        "unwind_tuple_dict_list_scope_exit_ir": state.unwind_tuple_dict_list_ir_checks,
        "normal_tuple_dict_list_by_value_parameter_ir": (
            state.normal_tuple_dict_list_parameter_ir_checks
        ),
        "unwind_tuple_dict_list_by_value_parameter_ir": (
            state.unwind_tuple_dict_list_parameter_ir_checks
        ),
        "normal_array_scope_exit_ir": state.normal_array_ir_checks,
        "unwind_array_scope_exit_ir": state.unwind_array_ir_checks,
        "normal_array_by_value_parameter_ir": state.normal_array_parameter_ir_checks,
        "unwind_array_by_value_parameter_ir": state.unwind_array_parameter_ir_checks,
        "normal_variant_by_value_parameter_ir": state.normal_variant_parameter_ir_checks,
        "unwind_variant_by_value_parameter_ir": state.unwind_variant_parameter_ir_checks,
        "normal_variant_list_scope_exit_ir": state.normal_variant_list_ir_checks,
        "unwind_variant_list_scope_exit_ir": state.unwind_variant_list_ir_checks,
        "normal_variant_list_by_value_parameter_ir": state.normal_variant_list_parameter_ir_checks,
        "unwind_variant_list_by_value_parameter_ir": state.unwind_variant_list_parameter_ir_checks,
        "normal_by_value_parameter_ir": state.normal_parameter_ir_checks,
        "unwind_by_value_parameter_ir": state.unwind_parameter_ir_checks,
        "dependency_module_global_lifecycle_ir": state.dependency_module_global_lifecycle_ir_checks,
        "dependency_module_global_rollback_ir": state.dependency_module_global_rollback_ir_checks,
        "dependency_module_global_container_lifecycle_ir": (
            state.dependency_module_global_container_lifecycle_ir_checks
        ),
        "dependency_module_global_container_rollback_ir": (
            state.dependency_module_global_container_rollback_ir_checks
        ),
        "dependency_module_global_dict_list_lifecycle_ir": (
            state.dependency_module_global_dict_list_lifecycle_ir_checks
        ),
        "dependency_module_global_dict_list_rollback_ir": (
            state.dependency_module_global_dict_list_rollback_ir_checks
        ),
        "dependency_module_global_variant_list_lifecycle_ir": (
            state.dependency_module_global_variant_list_lifecycle_ir_checks
        ),
        "dependency_module_global_variant_list_rollback_ir": (
            state.dependency_module_global_variant_list_rollback_ir_checks
        ),
        "dependency_module_global_array_list_lifecycle_ir": (
            state.dependency_module_global_array_list_lifecycle_ir_checks
        ),
        "dependency_module_global_array_list_rollback_ir": (
            state.dependency_module_global_array_list_rollback_ir_checks
        ),
        "dependency_module_global_tuple_set_lifecycle_ir": (
            state.dependency_module_global_tuple_set_lifecycle_ir_checks
        ),
        "dependency_module_global_tuple_set_rollback_ir": (
            state.dependency_module_global_tuple_set_rollback_ir_checks
        ),
        "dependency_module_global_tuple_dict_list_lifecycle_ir": (
            state.dependency_module_global_tuple_dict_list_lifecycle_ir_checks
        ),
        "dependency_module_global_tuple_dict_list_rollback_ir": (
            state.dependency_module_global_tuple_dict_list_rollback_ir_checks
        ),
        "errors": state.errors,
    }
