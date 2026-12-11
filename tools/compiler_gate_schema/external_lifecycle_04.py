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
        "dependency_module_global_dict_list_rollback_ir",
        "external_lifecycle dependency module-global dict-list rollback IR check did not pass",
        (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_uses_list_dtor",
            "init_cleanup_frees_global_dict",
            "init_resumes_on_unwind",
            "module_ir_calls_element_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_variant_list_lifecycle_ir",
        "external_lifecycle dependency module-global variant-list lifecycle IR check did not pass",
        (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_checks_active_member",
            "fini_calls_element_destructor",
            "fini_frees_active_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_variant_list_rollback_ir",
        "external_lifecycle dependency module-global variant-list rollback IR check did not pass",
        (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_checks_active_member",
            "init_cleanup_calls_element_destructor",
            "init_cleanup_frees_active_list",
            "init_resumes_on_unwind",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_array_list_lifecycle_ir",
        "external_lifecycle dependency module-global array-list lifecycle IR check did not pass",
        (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_calls_element_destructor",
            "fini_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_array_list_rollback_ir",
        "external_lifecycle dependency module-global array-list rollback IR check did not pass",
        (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_calls_element_destructor",
            "init_cleanup_frees_inner_list",
            "init_resumes_on_unwind",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_tuple_set_lifecycle_ir",
        "external_lifecycle dependency module-global tuple-set lifecycle IR check did not pass",
        (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_frees_inner_set",
            "module_ir_calls_element_destructor",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_tuple_set_rollback_ir",
        "external_lifecycle dependency module-global tuple-set rollback IR check did not pass",
        (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_frees_inner_set",
            "init_resumes_on_unwind",
            "module_ir_calls_element_destructor",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_tuple_dict_list_lifecycle_ir",
        (
            "external_lifecycle dependency module-global tuple-dict-list lifecycle "
            "IR check did not pass"
        ),
        (
            "has_module_init",
            "has_module_fini",
            "init_has_clean_signature",
            "fini_has_clean_signature",
            "fini_frees_outer_dict",
            "module_ir_calls_element_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    error = require_object_true_fields(
        "dependency_module_global_tuple_dict_list_rollback_ir",
        (
            "external_lifecycle dependency module-global tuple-dict-list rollback IR "
            "check did not pass"
        ),
        (
            "has_module_init",
            "init_has_clean_signature",
            "init_has_personality",
            "init_invokes_throwing_constructor",
            "init_has_cleanup_landing",
            "init_cleanup_frees_outer_dict",
            "init_resumes_on_unwind",
            "module_ir_calls_element_destructor",
            "module_ir_frees_inner_list",
        ),
    )
    if error:
        return error
    return None
