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

    error = require_object_true_fields(
        "normal_array_scope_exit_ir",
        "external_lifecycle normal array scope-exit IR check did not pass",
        (
            "has_scope_function",
            "has_external_array_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_array_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_list",
            "module_ir_calls_external_destructor",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_array_scope_exit_ir",
        "external_lifecycle unwind array scope-exit IR check did not pass",
        (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_array_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_array_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_list",
            "module_ir_calls_external_destructor",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_array_by_value_parameter_ir",
        "external_lifecycle normal array by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_array_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_array_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_list",
            "module_ir_calls_external_destructor",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_array_by_value_parameter_ir",
        "external_lifecycle unwind array by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_array_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_array_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_list",
            "module_ir_calls_external_destructor",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_variant_by_value_parameter_ir",
        "external_lifecycle normal variant by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_variant_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_variant_make",
            "does_not_define_external_destructor",
            "consume_calls_external_destructor",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_variant_by_value_parameter_ir",
        "external_lifecycle unwind variant by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_variant_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_variant_make",
            "does_not_define_external_destructor",
            "consume_calls_external_destructor",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_variant_list_scope_exit_ir",
        "external_lifecycle normal variant-list scope-exit IR check did not pass",
        (
            "has_scope_function",
            "has_external_variant_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_variant_list_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_variant_list_scope_exit_ir",
        "external_lifecycle unwind variant-list scope-exit IR check did not pass",
        (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_variant_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_variant_list_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_variant_list_by_value_parameter_ir",
        "external_lifecycle normal variant-list by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_variant_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_variant_list_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_list",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_variant_list_by_value_parameter_ir",
        "external_lifecycle unwind variant-list by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_variant_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_variant_list_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_list",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_by_value_parameter_ir",
        "external_lifecycle normal by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_make",
            "does_not_define_external_destructor",
            "consume_uses_nested_dict_dtor",
            "consume_frees_outer_list",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_dict",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_by_value_parameter_ir",
        "external_lifecycle unwind by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_make",
            "does_not_define_external_destructor",
            "consume_uses_nested_dict_dtor",
            "consume_frees_outer_list",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_dict",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_lifecycle_ir",
        "external_lifecycle dependency module-global lifecycle IR check did not pass",
        (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_global_constructor",
            "init_has_cleanup_landing",
            "init_resumes_on_unwind",
            "fini_calls_global_destructor",
            "fini_has_clean_signature",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_rollback_ir",
        "external_lifecycle dependency module-global rollback IR check did not pass",
        (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_first_constructor",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_calls_first_destructor",
            "init_resumes_on_unwind",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_container_lifecycle_ir",
        "external_lifecycle dependency module-global container lifecycle IR check did not pass",
        (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_calls_element_destructor",
            "fini_frees_global_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_container_rollback_ir",
        "external_lifecycle dependency module-global container rollback IR check did not pass",
        (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_calls_element_destructor",
            "init_cleanup_frees_global_list",
            "init_resumes_on_unwind",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_dict_list_lifecycle_ir",
        "external_lifecycle dependency module-global dict-list lifecycle IR check did not pass",
        (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_uses_list_dtor",
            "fini_frees_global_dict",
            "module_ir_calls_element_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    return None
