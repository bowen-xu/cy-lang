"""Compiler gate output schema validation."""

from __future__ import annotations

from typing import cast

from tools.compiler_gate_schema_runtime import failing_strict_true_checks

__all__: list[str] = []


def _missing_field(field_kind: str, field_name: str) -> str:
    """Build a uniform missing-field error for the destructor-policy schema."""

    return f"destructor_policy summary JSON is missing {field_kind} field: {field_name}"


def _validate_true_fields(
    summary: dict[str, object],
    field_name: str,
    fields: tuple[str, ...],
    error_prefix: str,
) -> str | None:
    """Validate required boolean evidence in an IR object."""

    section = summary.get(field_name)
    if not isinstance(section, dict):
        return _missing_field("object", field_name)
    section = cast(dict[str, object], section)
    for field in fields:
        if section.get(field) is not True:
            return f"destructor_policy {error_prefix}: {field}"
    return None


def validate(summary: dict[str, object]) -> str | None:
    """Validate a gate summary.

    Args:
        summary: Gate summary to validate.

    Returns:
        Error message, or None if validation succeeds.
    """
    if not isinstance(summary.get("passed"), bool):
        return _missing_field("boolean", "passed")
    checks = summary.get("checks")
    if not isinstance(checks, dict):
        return _missing_field("object", "checks")
    checks = cast(dict[str, object], checks)
    for field in (
        "allows_direct_raise",
        "allows_direct_user_exception_constructor_raise",
        "allows_direct_exception_propagating_call",
        "allows_self_and_field_method_calls",
        "allows_print_in_destructor",
        "allows_cleanup_owning_constructor",
        "allows_runtime_callable_in_destructor",
        "allows_try_finally_and_manual_del",
        "caller_calls_destructor_without_invoke",
        "active_unwind_calls_destructor_without_terminate",
        "no_active_unwind_duplicate_thunks",
        "allows_static_no_unwind_constructor",
        "clean_no_unwind_helper",
    ):
        if checks.get(field) is not True:
            return f"destructor_policy check did not pass: {field}"

    for field_name, fields, error_prefix in (
        (
            "unraisable_wrapper_ir",
            (
                "has_body_invoke_wrapper",
                "has_report_unraisable_call",
                "caller_calls_destructor_without_invoke",
                "has_no_legacy_state",
                "has_no_call_exc_flag",
            ),
            "unraisable wrapper IR check did not pass",
        ),
        (
            "unrestricted_body_ir",
            (
                "compiles_rich_destructor",
                "has_body_invoke_wrapper",
                "has_no_legacy_state",
                "has_no_call_exc_flag",
            ),
            "unrestricted body IR check did not pass",
        ),
        (
            "active_unwind_ir",
            (
                "has_cleanup_landing",
                "calls_destructor_without_invoke",
                "does_not_call_cy_terminate",
                "no_active_unwind_duplicate_thunks",
                "has_no_legacy_state",
                "has_no_call_exc_flag",
            ),
            "active unwind IR check did not pass",
        ),
        (
            "clean_no_unwind_helper_ir",
            (
                "has_helper_call",
                "has_clean_destructor_signature",
                "has_no_wrapper_or_personality",
                "has_no_legacy_state",
                "has_no_call_exc_flag",
            ),
            "clean destructor IR check did not pass",
        ),
    ):
        error = _validate_true_fields(summary, field_name, fields, error_prefix)
        if error is not None:
            return error

    dynamic_check_failures = failing_strict_true_checks(checks)
    if dynamic_check_failures:
        return "destructor_policy dynamic check did not pass: " + ", ".join(
            dynamic_check_failures
        )
    for summary_field, container in summary.items():
        if summary_field in {"passed", "checks", "errors"} or not isinstance(
            container, dict
        ):
            continue
        dynamic_ir_failures = failing_strict_true_checks(
            cast(dict[str, object], container)
        )
        if dynamic_ir_failures:
            return (
                f"destructor_policy {summary_field} dynamic IR check did not pass: "
                + ", ".join(dynamic_ir_failures)
            )
    errors = summary.get("errors")
    if not isinstance(errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], errors)
    ):
        return "destructor_policy summary JSON is missing array field: errors"
    if errors:
        return "destructor_policy summary JSON reports errors"
    return None
