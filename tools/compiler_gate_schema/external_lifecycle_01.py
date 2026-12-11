"""Compiler gate output schema validation."""

from __future__ import annotations

from typing import cast

__all__: list[str] = []


def validate(summary: dict[str, object]) -> str | None:
    """Validate the gate summary.

    Args:
        summary: Gate summary to validate.

    Returns:
        Error message, or None if validation passes.
    """
    if not isinstance(summary.get("passed"), bool):
        return "external_lifecycle summary JSON is missing boolean field: passed"
    checks_value = summary.get("checks")
    if not isinstance(checks_value, dict):
        return "external_lifecycle summary JSON is missing object field: checks"
    checks = cast(dict[str, object], checks_value)

    def require_true_fields(
        container: dict[str, object], failure_prefix: str, fields: tuple[str, ...]
    ) -> str | None:
        """Provide the tool-layer require_true_fields operation."""
        for field in fields:
            if container.get(field) is not True:
                return f"{failure_prefix}: {field}"
        return None

    def require_object_true_fields(
        summary_field: str, failure_prefix: str, fields: tuple[str, ...]
    ) -> str | None:
        """Provide the tool-layer require_object_true_fields operation."""
        container_value = summary.get(summary_field)
        if not isinstance(container_value, dict):
            return f"external_lifecycle summary JSON is missing object field: {summary_field}"
        container = cast(dict[str, object], container_value)
        return require_true_fields(container, failure_prefix, fields)

    error = require_true_fields(
        checks,
        "external_lifecycle check did not pass",
        (
            "normal_scope_exit_runs_external_nested_cleanup",
            "unwind_scope_exit_runs_external_nested_cleanup",
            "normal_dict_list_scope_exit_runs_external_cleanup",
            "unwind_dict_list_scope_exit_runs_external_cleanup",
            "normal_dict_list_by_value_parameter_runs_external_cleanup",
            "unwind_dict_list_by_value_parameter_runs_external_cleanup",
            "normal_list_tuple_by_value_parameter_runs_external_cleanup",
            "unwind_list_tuple_by_value_parameter_runs_external_cleanup",
            "normal_list_tuple_scope_exit_runs_external_cleanup",
            "unwind_list_tuple_scope_exit_runs_external_cleanup",
            "normal_dict_variant_list_scope_exit_runs_external_cleanup",
            "unwind_dict_variant_list_scope_exit_runs_external_cleanup",
            "normal_dict_variant_list_by_value_parameter_runs_external_cleanup",
            "unwind_dict_variant_list_by_value_parameter_runs_external_cleanup",
            "normal_tuple_set_scope_exit_runs_external_cleanup",
            "unwind_tuple_set_scope_exit_runs_external_cleanup",
            "normal_tuple_set_by_value_parameter_runs_external_cleanup",
            "unwind_tuple_set_by_value_parameter_runs_external_cleanup",
            "normal_tuple_dict_list_scope_exit_runs_external_cleanup",
            "unwind_tuple_dict_list_scope_exit_runs_external_cleanup",
            "normal_tuple_dict_list_by_value_parameter_runs_external_cleanup",
            "unwind_tuple_dict_list_by_value_parameter_runs_external_cleanup",
            "normal_array_scope_exit_runs_external_cleanup",
            "unwind_array_scope_exit_runs_external_cleanup",
            "normal_array_by_value_parameter_runs_external_cleanup",
            "unwind_array_by_value_parameter_runs_external_cleanup",
            "normal_variant_by_value_parameter_runs_external_cleanup",
            "unwind_variant_by_value_parameter_runs_external_cleanup",
            "normal_variant_list_scope_exit_runs_external_cleanup",
            "unwind_variant_list_scope_exit_runs_external_cleanup",
            "normal_variant_list_by_value_parameter_runs_external_cleanup",
            "unwind_variant_list_by_value_parameter_runs_external_cleanup",
            "normal_by_value_parameter_runs_external_nested_cleanup",
            "unwind_by_value_parameter_runs_external_nested_cleanup",
            "normal_ir_uses_external_declarations",
            "unwind_ir_uses_external_declarations",
            "normal_dict_list_ir_uses_external_declarations",
            "unwind_dict_list_ir_uses_external_declarations",
            "normal_dict_list_parameter_ir_uses_external_declarations",
            "unwind_dict_list_parameter_ir_uses_external_declarations",
            "normal_list_tuple_parameter_ir_uses_external_declarations",
            "unwind_list_tuple_parameter_ir_uses_external_declarations",
            "normal_list_tuple_ir_uses_external_declarations",
            "unwind_list_tuple_ir_uses_external_declarations",
            "normal_dict_variant_list_ir_uses_external_declarations",
            "unwind_dict_variant_list_ir_uses_external_declarations",
            "normal_dict_variant_list_parameter_ir_uses_external_declarations",
            "unwind_dict_variant_list_parameter_ir_uses_external_declarations",
            "normal_tuple_set_ir_uses_external_declarations",
            "unwind_tuple_set_ir_uses_external_declarations",
            "normal_tuple_set_parameter_ir_uses_external_declarations",
            "unwind_tuple_set_parameter_ir_uses_external_declarations",
            "normal_tuple_dict_list_ir_uses_external_declarations",
            "unwind_tuple_dict_list_ir_uses_external_declarations",
            "normal_tuple_dict_list_parameter_ir_uses_external_declarations",
            "unwind_tuple_dict_list_parameter_ir_uses_external_declarations",
            "normal_array_ir_uses_external_declarations",
            "unwind_array_ir_uses_external_declarations",
            "normal_array_parameter_ir_uses_external_declarations",
            "unwind_array_parameter_ir_uses_external_declarations",
            "normal_variant_parameter_ir_uses_external_declarations",
            "unwind_variant_parameter_ir_uses_external_declarations",
            "normal_variant_list_ir_uses_external_declarations",
            "unwind_variant_list_ir_uses_external_declarations",
            "normal_variant_list_parameter_ir_uses_external_declarations",
            "unwind_variant_list_parameter_ir_uses_external_declarations",
            "normal_parameter_ir_uses_external_declarations",
            "unwind_parameter_ir_uses_external_declarations",
            "normal_ir_has_no_legacy_state",
            "unwind_ir_has_no_legacy_state",
            "normal_dict_list_ir_has_no_legacy_state",
            "unwind_dict_list_ir_has_no_legacy_state",
            "normal_dict_list_parameter_ir_has_no_legacy_state",
            "unwind_dict_list_parameter_ir_has_no_legacy_state",
            "normal_list_tuple_parameter_ir_has_no_legacy_state",
            "unwind_list_tuple_parameter_ir_has_no_legacy_state",
            "normal_list_tuple_ir_has_no_legacy_state",
            "unwind_list_tuple_ir_has_no_legacy_state",
            "normal_dict_variant_list_ir_has_no_legacy_state",
            "unwind_dict_variant_list_ir_has_no_legacy_state",
            "normal_dict_variant_list_parameter_ir_has_no_legacy_state",
            "unwind_dict_variant_list_parameter_ir_has_no_legacy_state",
            "normal_tuple_set_ir_has_no_legacy_state",
            "unwind_tuple_set_ir_has_no_legacy_state",
            "normal_tuple_set_parameter_ir_has_no_legacy_state",
            "unwind_tuple_set_parameter_ir_has_no_legacy_state",
            "normal_tuple_dict_list_ir_has_no_legacy_state",
            "unwind_tuple_dict_list_ir_has_no_legacy_state",
            "normal_tuple_dict_list_parameter_ir_has_no_legacy_state",
            "unwind_tuple_dict_list_parameter_ir_has_no_legacy_state",
            "normal_array_ir_has_no_legacy_state",
            "unwind_array_ir_has_no_legacy_state",
            "normal_array_parameter_ir_has_no_legacy_state",
            "unwind_array_parameter_ir_has_no_legacy_state",
            "normal_variant_parameter_ir_has_no_legacy_state",
            "unwind_variant_parameter_ir_has_no_legacy_state",
            "normal_variant_list_ir_has_no_legacy_state",
            "unwind_variant_list_ir_has_no_legacy_state",
            "normal_variant_list_parameter_ir_has_no_legacy_state",
            "unwind_variant_list_parameter_ir_has_no_legacy_state",
            "normal_parameter_ir_has_no_legacy_state",
            "unwind_parameter_ir_has_no_legacy_state",
            "normal_ir_has_no_call_exc_flag",
            "unwind_ir_has_no_call_exc_flag",
            "normal_dict_list_ir_has_no_call_exc_flag",
            "unwind_dict_list_ir_has_no_call_exc_flag",
            "normal_dict_list_parameter_ir_has_no_call_exc_flag",
            "unwind_dict_list_parameter_ir_has_no_call_exc_flag",
            "normal_list_tuple_parameter_ir_has_no_call_exc_flag",
            "unwind_list_tuple_parameter_ir_has_no_call_exc_flag",
            "normal_list_tuple_ir_has_no_call_exc_flag",
            "unwind_list_tuple_ir_has_no_call_exc_flag",
            "normal_dict_variant_list_ir_has_no_call_exc_flag",
            "unwind_dict_variant_list_ir_has_no_call_exc_flag",
            "normal_dict_variant_list_parameter_ir_has_no_call_exc_flag",
            "unwind_dict_variant_list_parameter_ir_has_no_call_exc_flag",
            "normal_tuple_set_ir_has_no_call_exc_flag",
            "unwind_tuple_set_ir_has_no_call_exc_flag",
            "normal_tuple_set_parameter_ir_has_no_call_exc_flag",
            "unwind_tuple_set_parameter_ir_has_no_call_exc_flag",
            "normal_tuple_dict_list_ir_has_no_call_exc_flag",
            "unwind_tuple_dict_list_ir_has_no_call_exc_flag",
            "normal_tuple_dict_list_parameter_ir_has_no_call_exc_flag",
            "unwind_tuple_dict_list_parameter_ir_has_no_call_exc_flag",
            "normal_array_ir_has_no_call_exc_flag",
            "unwind_array_ir_has_no_call_exc_flag",
            "normal_array_parameter_ir_has_no_call_exc_flag",
            "unwind_array_parameter_ir_has_no_call_exc_flag",
            "normal_variant_parameter_ir_has_no_call_exc_flag",
            "unwind_variant_parameter_ir_has_no_call_exc_flag",
            "normal_variant_list_ir_has_no_call_exc_flag",
            "unwind_variant_list_ir_has_no_call_exc_flag",
            "normal_variant_list_parameter_ir_has_no_call_exc_flag",
            "unwind_variant_list_parameter_ir_has_no_call_exc_flag",
            "normal_parameter_ir_has_no_call_exc_flag",
            "unwind_parameter_ir_has_no_call_exc_flag",
            "dependency_module_global_init_runs_under_source_imports",
            "dependency_module_global_fini_runs_under_source_imports",
            "dependency_module_global_rollback_runs_under_source_imports",
            "dependency_module_global_container_fini_runs_under_source_imports",
            "dependency_module_global_container_rollback_runs_under_source_imports",
            "dependency_module_global_dict_list_fini_runs_under_source_imports",
            "dependency_module_global_dict_list_rollback_runs_under_source_imports",
            "dependency_module_global_variant_list_fini_runs_under_source_imports",
            "dependency_module_global_variant_list_rollback_runs_under_source_imports",
            "dependency_module_global_array_list_fini_runs_under_source_imports",
            "dependency_module_global_array_list_rollback_runs_under_source_imports",
            "dependency_module_global_tuple_set_fini_runs_under_source_imports",
            "dependency_module_global_tuple_set_rollback_runs_under_source_imports",
            "dependency_module_global_tuple_dict_list_fini_runs_under_source_imports",
            "dependency_module_global_tuple_dict_list_rollback_runs_under_source_imports",
            "dependency_module_global_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_rollback_ir_has_no_legacy_state",
            "dependency_module_global_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_container_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_container_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_container_rollback_ir_has_no_legacy_state",
            "dependency_module_global_container_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_dict_list_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_dict_list_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_dict_list_rollback_ir_has_no_legacy_state",
            "dependency_module_global_dict_list_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_variant_list_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_variant_list_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_variant_list_rollback_ir_has_no_legacy_state",
            "dependency_module_global_variant_list_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_array_list_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_array_list_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_array_list_rollback_ir_has_no_legacy_state",
            "dependency_module_global_array_list_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_tuple_set_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_tuple_set_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_tuple_set_rollback_ir_has_no_legacy_state",
            "dependency_module_global_tuple_set_rollback_ir_has_no_call_exc_flag",
            "dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_legacy_state",
            "dependency_module_global_tuple_dict_list_lifecycle_ir_has_no_call_exc_flag",
            "dependency_module_global_tuple_dict_list_rollback_ir_has_no_legacy_state",
            "dependency_module_global_tuple_dict_list_rollback_ir_has_no_call_exc_flag",
            "external_dependency_value_type_origin_is_runtime_container_only",
            "external_dependency_value_type_fast_path_is_container_element_only",
            "external_dependency_value_type_origin_reaches_codegen_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_scope_exit_ir",
        "external_lifecycle normal scope-exit IR check did not pass",
        (
            "has_scope_function",
            "has_external_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_make",
            "does_not_define_external_destructor",
            "scope_uses_nested_dict_dtor",
            "scope_frees_outer_list",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_dict",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_scope_exit_ir",
        "external_lifecycle unwind scope-exit IR check did not pass",
        (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_make",
            "does_not_define_external_destructor",
            "scope_uses_nested_dict_dtor",
            "scope_frees_outer_list",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_dict",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_dict_list_scope_exit_ir",
        "external_lifecycle normal dict-list scope-exit IR check did not pass",
        (
            "has_scope_function",
            "has_external_dict_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_dict_list_make",
            "does_not_define_external_destructor",
            "scope_frees_outer_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_dict_list_scope_exit_ir",
        "external_lifecycle unwind dict-list scope-exit IR check did not pass",
        (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_dict_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_dict_list_make",
            "does_not_define_external_destructor",
            "scope_frees_outer_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_dict_list_by_value_parameter_ir",
        "external_lifecycle normal dict-list by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_dict_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_dict_list_make",
            "does_not_define_external_destructor",
            "consume_frees_outer_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_dict_list_by_value_parameter_ir",
        "external_lifecycle unwind dict-list by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_dict_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_dict_list_make",
            "does_not_define_external_destructor",
            "consume_frees_outer_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    return None
