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
        "normal_list_tuple_by_value_parameter_ir",
        "external_lifecycle normal list-tuple by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_list_tuple_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_list_tuple_make",
            "does_not_define_external_destructor",
            "consume_uses_tuple_dtor",
            "consume_frees_outer_list",
            "module_ir_calls_external_destructor",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_list_tuple_by_value_parameter_ir",
        "external_lifecycle unwind list-tuple by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_list_tuple_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_list_tuple_make",
            "does_not_define_external_destructor",
            "consume_uses_tuple_dtor",
            "consume_frees_outer_list",
            "module_ir_calls_external_destructor",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_list_tuple_scope_exit_ir",
        "external_lifecycle normal list-tuple scope-exit IR check did not pass",
        (
            "has_scope_function",
            "has_external_list_tuple_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_list_tuple_make",
            "does_not_define_external_destructor",
            "scope_uses_tuple_dtor",
            "scope_frees_outer_list",
            "module_ir_calls_external_destructor",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_list_tuple_scope_exit_ir",
        "external_lifecycle unwind list-tuple scope-exit IR check did not pass",
        (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_list_tuple_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_list_tuple_make",
            "does_not_define_external_destructor",
            "scope_uses_tuple_dtor",
            "scope_frees_outer_list",
            "module_ir_calls_external_destructor",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_dict_variant_list_scope_exit_ir",
        "external_lifecycle normal dict-variant-list scope-exit IR check did not pass",
        (
            "has_scope_function",
            "has_external_dict_variant_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_dict_variant_list_make",
            "does_not_define_external_destructor",
            "scope_frees_outer_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_dict_variant_list_scope_exit_ir",
        "external_lifecycle unwind dict-variant-list scope-exit IR check did not pass",
        (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_dict_variant_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_dict_variant_list_make",
            "does_not_define_external_destructor",
            "scope_frees_outer_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_dict_variant_list_by_value_parameter_ir",
        "external_lifecycle normal dict-variant-list by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_dict_variant_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_dict_variant_list_make",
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
        "unwind_dict_variant_list_by_value_parameter_ir",
        "external_lifecycle unwind dict-variant-list by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_dict_variant_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_dict_variant_list_make",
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
        "normal_tuple_set_scope_exit_ir",
        "external_lifecycle normal tuple-set scope-exit IR check did not pass",
        (
            "has_scope_function",
            "has_external_tuple_set_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_set_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_set",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_tuple_set_scope_exit_ir",
        "external_lifecycle unwind tuple-set scope-exit IR check did not pass",
        (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_tuple_set_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_set_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_set",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_tuple_set_by_value_parameter_ir",
        "external_lifecycle normal tuple-set by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_tuple_set_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_set_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_set",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_tuple_set_by_value_parameter_ir",
        "external_lifecycle unwind tuple-set by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_tuple_set_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_set_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_set",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_tuple_dict_list_scope_exit_ir",
        "external_lifecycle normal tuple-dict-list scope-exit IR check did not pass",
        (
            "has_scope_function",
            "has_external_tuple_dict_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_dict_list_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_tuple_dict_list_scope_exit_ir",
        "external_lifecycle unwind tuple-dict-list scope-exit IR check did not pass",
        (
            "has_scope_function",
            "scope_invokes_throwing_helper",
            "scope_has_resume",
            "has_external_tuple_dict_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_dict_list_make",
            "does_not_define_external_destructor",
            "scope_frees_inner_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "normal_tuple_dict_list_by_value_parameter_ir",
        "external_lifecycle normal tuple-dict-list by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "has_external_tuple_dict_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_dict_list_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "unwind_tuple_dict_list_by_value_parameter_ir",
        "external_lifecycle unwind tuple-dict-list by-value parameter IR check did not pass",
        (
            "has_consume_function",
            "consume_invokes_throwing_helper",
            "consume_has_cleanup_landing",
            "consume_has_resume",
            "has_external_tuple_dict_list_make_declaration",
            "has_external_destructor_declaration",
            "has_external_global_declaration",
            "does_not_define_external_tuple_dict_list_make",
            "does_not_define_external_destructor",
            "consume_frees_inner_dict",
            "module_ir_calls_external_destructor",
            "module_ir_frees_inner_list",
            "caller_has_no_call_exception_cleanup",
        ),
    )
    if error:
        return error
    return None
