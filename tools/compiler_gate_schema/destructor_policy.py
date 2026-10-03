"""编译器 gate 输出 schema 校验。"""

from __future__ import annotations

from typing import cast

from tools.compiler_gate_schema_runtime import failing_strict_true_checks

__all__: list[str] = []


def _missing_field(field_kind: str, field_name: str) -> str:
    """构造 destructor-policy schema 的统一缺失字段错误。"""

    return f"destructor_policy summary JSON is missing {field_kind} field: {field_name}"


def _validate_true_fields(
    summary: dict[str, object],
    field_name: str,
    fields: tuple[str, ...],
    error_prefix: str,
) -> str | None:
    """校验一个 IR object 中的必需布尔证据。"""

    section = summary.get(field_name)
    if not isinstance(section, dict):
        return _missing_field("object", field_name)
    section = cast(dict[str, object], section)
    for field in fields:
        if section.get(field) is not True:
            return f"destructor_policy {error_prefix}: {field}"
    return None


def validate(summary: dict[str, object]) -> str | None:
    """校验 gate 摘要。

    Args:
        summary: 待校验的 gate 摘要。

    Returns:
        错误信息；校验通过时返回 None。"""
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
        "allows_user_exception_constructor_helper_call",
        "allows_staticmethod_exception_propagating_call",
        "allows_nested_staticmethod_exception_propagating_call",
        "allows_self_method_exception_propagating_call",
        "allows_branch_local_self_ref_alias_exception_propagating_call",
        "allows_nested_self_method_exception_propagating_call",
        "allows_nested_self_cref_method_exception_propagating_call",
        "allows_self_field_method_exception_propagating_call",
        "allows_nested_self_field_method_exception_propagating_call",
        "allows_local_constructor_method_exception_propagating_call",
        "allows_local_constructor_field_method_exception_propagating_call",
        "allows_local_constructor_field_alias_exception_propagating_call",
        "allows_nested_helper_local_constructor_method_exception_propagating_call",
        "allows_nested_helper_local_constructor_field_method_exception_propagating_call",
        "allows_nested_helper_local_constructor_field_alias_exception_propagating_call",
        "allows_local_constructor_alias_exception_propagating_call",
        "allows_nested_helper_local_constructor_alias_exception_propagating_call",
        "allows_static_no_unwind_constructor",
        "rejects_self_alias_exception_propagating_call",
        "rejects_control_flow_invalidated_self_ref_alias",
        "for_target_shadowing_invalidates_body_receiver_proofs",
        "allows_outer_receiver_after_scoped_for_target",
        "match_pattern_bindings_invalidate_receiver_proofs",
        "match_pattern_bindings_clear_flow_receiver_proofs",
        "rejects_for_target_shadowed_receiver",
        "rejects_match_pattern_binding_shadowed_receiver",
        "rejects_nested_helper_match_pattern_binding_shadowed_receiver",
        "rejects_hidden_helper_restricted_boundary",
        "rejects_hidden_try_finally_restricted_boundary",
        "rejects_hidden_manual_del_restricted_boundary",
        "rejects_hidden_staticmethod_restricted_boundary",
        "rejects_hidden_nested_staticmethod_restricted_boundary",
        "rejects_hidden_nested_self_method_restricted_boundary",
        "rejects_hidden_self_field_method_restricted_boundary",
        "rejects_cleanup_owning_nested_helper_local_constructor_field_alias",
        "rejects_cleanup_owning_constructor",
        "clean_no_unwind_helper",
    ):
        if checks.get(field) is not True:
            return f"destructor_policy check did not pass: {field}"
    for field_name, fields, error_prefix in (
        (
            "direct_raise_ir",
            (
                "has_invoke_destructor",
                "has_clean_destructor_cleanup_signature",
                "has_no_legacy_state",
                "has_no_call_exc_flag",
            ),
            "direct raise IR check did not pass",
        ),
        (
            "direct_exception_propagating_call_ir",
            (
                "has_invoke_destructor",
                "has_clean_destructor_cleanup_signature",
                "has_no_legacy_state",
                "has_no_call_exc_flag",
            ),
            "throwing destructor IR check did not pass",
        ),
        (
            "staticmethod_exception_propagating_call_ir",
            (
                "has_invoke_destructor",
                "has_staticmethod_call",
                "has_clean_destructor_cleanup_signature",
                "has_no_legacy_state",
                "has_no_call_exc_flag",
            ),
            "throwing staticmethod destructor IR check did not pass",
        ),
    ):
        error = _validate_true_fields(summary, field_name, fields, error_prefix)
        if error is not None:
            return error
    nested_staticmethod_ir = summary.get("nested_staticmethod_exception_propagating_call_ir")
    if not isinstance(nested_staticmethod_ir, dict):
        return _missing_field("object", "nested_staticmethod_exception_propagating_call_ir")
    nested_staticmethod_ir = cast(dict[str, object], nested_staticmethod_ir)
    for field in (
        "has_invoke_destructor",
        "has_helper_call",
        "has_nested_staticmethod_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_staticmethod_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested staticmethod destructor IR check did "
                f"not pass: {field}"
            )
    self_method_ir = summary.get("self_method_exception_propagating_call_ir")
    if not isinstance(self_method_ir, dict):
        return _missing_field("object", "self_method_exception_propagating_call_ir")
    self_method_ir = cast(dict[str, object], self_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_self_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if self_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing self-method destructor IR check did not pass: {field}"
            )
    self_ref_method_ir = summary.get("self_ref_method_exception_propagating_call_ir")
    if not isinstance(self_ref_method_ir, dict):
        return _missing_field("object", "self_ref_method_exception_propagating_call_ir")
    self_ref_method_ir = cast(dict[str, object], self_ref_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_self_ref_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if self_ref_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing self-ref-method destructor IR check did not "
                f"pass: {field}"
            )
    branch_local_self_ref_alias_ir = summary.get(
        "branch_local_self_ref_alias_exception_propagating_call_ir"
    )
    if not isinstance(branch_local_self_ref_alias_ir, dict):
        return _missing_field("object", "branch_local_self_ref_alias_exception_propagating_call_ir")
    branch_local_self_ref_alias_ir = cast(dict[str, object], branch_local_self_ref_alias_ir)
    for field in (
        "has_invoke_destructor",
        "has_branch_local_self_ref_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if branch_local_self_ref_alias_ir.get(field) is not True:
            return (
                f"destructor_policy throwing branch-local self-ref alias destructor IR "
                f"check did not pass: {field}"
            )
    self_cref_method_ir = summary.get("self_cref_method_exception_propagating_call_ir")
    if not isinstance(self_cref_method_ir, dict):
        return _missing_field("object", "self_cref_method_exception_propagating_call_ir")
    self_cref_method_ir = cast(dict[str, object], self_cref_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_self_cref_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if self_cref_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing self-cref-method destructor IR check did "
                f"not pass: {field}"
            )
    nested_self_method_ir = summary.get("nested_self_method_exception_propagating_call_ir")
    if not isinstance(nested_self_method_ir, dict):
        return _missing_field("object", "nested_self_method_exception_propagating_call_ir")
    nested_self_method_ir = cast(dict[str, object], nested_self_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_self_method_call",
        "has_nested_self_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_self_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested self-method destructor IR check did "
                f"not pass: {field}"
            )
    nested_self_ref_method_ir = summary.get("nested_self_ref_method_exception_propagating_call_ir")
    if not isinstance(nested_self_ref_method_ir, dict):
        return _missing_field("object", "nested_self_ref_method_exception_propagating_call_ir")
    nested_self_ref_method_ir = cast(dict[str, object], nested_self_ref_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_self_method_call",
        "has_nested_self_ref_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_self_ref_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested self-ref-method destructor IR check "
                f"did not pass: {field}"
            )
    nested_self_cref_method_ir = summary.get(
        "nested_self_cref_method_exception_propagating_call_ir"
    )
    if not isinstance(nested_self_cref_method_ir, dict):
        return _missing_field("object", "nested_self_cref_method_exception_propagating_call_ir")
    nested_self_cref_method_ir = cast(dict[str, object], nested_self_cref_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_self_method_call",
        "has_nested_self_cref_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_self_cref_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested self-cref-method destructor IR check "
                f"did not pass: {field}"
            )
    self_field_method_ir = summary.get("self_field_method_exception_propagating_call_ir")
    if not isinstance(self_field_method_ir, dict):
        return _missing_field("object", "self_field_method_exception_propagating_call_ir")
    self_field_method_ir = cast(dict[str, object], self_field_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_self_field_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if self_field_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing self-field-method destructor IR check did "
                f"not pass: {field}"
            )
    nested_self_field_method_ir = summary.get(
        "nested_self_field_method_exception_propagating_call_ir"
    )
    if not isinstance(nested_self_field_method_ir, dict):
        return _missing_field("object", "nested_self_field_method_exception_propagating_call_ir")
    nested_self_field_method_ir = cast(dict[str, object], nested_self_field_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_self_method_call",
        "has_nested_self_field_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_self_field_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested self-field-method destructor IR check "
                f"did not pass: {field}"
            )
    local_constructor_method_ir = summary.get(
        "local_constructor_method_exception_propagating_call_ir"
    )
    if not isinstance(local_constructor_method_ir, dict):
        return _missing_field("object", "local_constructor_method_exception_propagating_call_ir")
    local_constructor_method_ir = cast(dict[str, object], local_constructor_method_ir)
    for field in (
        "has_invoke_destructor",
        "has_local_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if local_constructor_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing local-constructor-method destructor IR check "
                f"did not pass: {field}"
            )
    nested_helper_local_constructor_method_ir = summary.get(
        "nested_helper_local_constructor_method_exception_propagating_call_ir"
    )
    if not isinstance(nested_helper_local_constructor_method_ir, dict):
        return _missing_field(
            "object",
            "nested_helper_local_constructor_method_exception_propagating_call_ir",
        )
    nested_helper_local_constructor_method_ir = cast(
        dict[str, object], nested_helper_local_constructor_method_ir
    )
    for field in (
        "has_invoke_destructor",
        "has_helper_call",
        "has_local_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_helper_local_constructor_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested-helper-local-constructor-method IR "
                f"check did not pass: {field}"
            )
    nested_helper_local_constructor_field_method_ir = summary.get(
        "nested_helper_local_constructor_field_method_exception_propagating_call_ir"
    )
    if not isinstance(nested_helper_local_constructor_field_method_ir, dict):
        return _missing_field(
            "object",
            "nested_helper_local_constructor_field_method_exception_propagating_call_ir",
        )
    nested_helper_local_constructor_field_method_ir = cast(
        dict[str, object], nested_helper_local_constructor_field_method_ir
    )
    for field in (
        "has_invoke_destructor",
        "has_helper_call",
        "has_local_field_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_helper_local_constructor_field_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested-helper-local-constructor-field-method "
                f"IR check did not pass: {field}"
            )
    nested_helper_local_constructor_field_alias_ir = summary.get(
        "nested_helper_local_constructor_field_alias_exception_propagating_call_ir"
    )
    if not isinstance(nested_helper_local_constructor_field_alias_ir, dict):
        return _missing_field(
            "object",
            "nested_helper_local_constructor_field_alias_exception_propagating_call_ir",
        )
    nested_helper_local_constructor_field_alias_ir = cast(
        dict[str, object], nested_helper_local_constructor_field_alias_ir
    )
    for field in (
        "has_invoke_destructor",
        "has_helper_call",
        "has_local_field_alias_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_helper_local_constructor_field_alias_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested-helper-local-constructor-field-alias "
                f"IR check did not pass: {field}"
            )
    local_constructor_field_method_ir = summary.get(
        "local_constructor_field_method_exception_propagating_call_ir"
    )
    if not isinstance(local_constructor_field_method_ir, dict):
        return _missing_field(
            "object", "local_constructor_field_method_exception_propagating_call_ir"
        )
    local_constructor_field_method_ir = cast(
        dict[str, object], local_constructor_field_method_ir
    )
    for field in (
        "has_invoke_destructor",
        "has_local_field_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if local_constructor_field_method_ir.get(field) is not True:
            return (
                f"destructor_policy throwing local-constructor-field-method destructor "
                f"IR check did not pass: {field}"
            )
    local_constructor_field_alias_ir = summary.get(
        "local_constructor_field_alias_exception_propagating_call_ir"
    )
    if not isinstance(local_constructor_field_alias_ir, dict):
        return _missing_field(
            "object", "local_constructor_field_alias_exception_propagating_call_ir"
        )
    local_constructor_field_alias_ir = cast(
        dict[str, object], local_constructor_field_alias_ir
    )
    for field in (
        "has_invoke_destructor",
        "has_local_field_alias_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if local_constructor_field_alias_ir.get(field) is not True:
            return (
                f"destructor_policy throwing local-constructor-field-alias destructor "
                f"IR check did not pass: {field}"
            )
    local_constructor_alias_ir = summary.get(
        "local_constructor_alias_exception_propagating_call_ir"
    )
    if not isinstance(local_constructor_alias_ir, dict):
        return _missing_field("object", "local_constructor_alias_exception_propagating_call_ir")
    local_constructor_alias_ir = cast(dict[str, object], local_constructor_alias_ir)
    for field in (
        "has_invoke_destructor",
        "has_local_alias_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if local_constructor_alias_ir.get(field) is not True:
            return (
                f"destructor_policy throwing local-constructor-alias destructor IR check "
                f"did not pass: {field}"
            )
    nested_helper_local_constructor_alias_ir = summary.get(
        "nested_helper_local_constructor_alias_exception_propagating_call_ir"
    )
    if not isinstance(nested_helper_local_constructor_alias_ir, dict):
        return _missing_field(
            "object",
            "nested_helper_local_constructor_alias_exception_propagating_call_ir",
        )
    nested_helper_local_constructor_alias_ir = cast(
        dict[str, object], nested_helper_local_constructor_alias_ir
    )
    for field in (
        "has_invoke_destructor",
        "has_helper_call",
        "has_local_alias_method_call",
        "has_clean_destructor_cleanup_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if nested_helper_local_constructor_alias_ir.get(field) is not True:
            return (
                f"destructor_policy throwing nested-helper local-constructor-alias IR "
                f"check did not pass: {field}"
            )
    no_unwind_constructor_ir = summary.get("static_no_unwind_constructor_ir")
    if not isinstance(no_unwind_constructor_ir, dict):
        return _missing_field("object", "static_no_unwind_constructor_ir")
    no_unwind_constructor_ir = cast(dict[str, object], no_unwind_constructor_ir)
    for field in (
        "has_constructor_call",
        "has_clean_destructor_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if no_unwind_constructor_ir.get(field) is not True:
            return f"destructor_policy static no-unwind constructor IR check did not pass: {field}"
    active_unwind_ir = summary.get("active_unwind_double_exception_ir")
    if not isinstance(active_unwind_ir, dict):
        return _missing_field("object", "active_unwind_double_exception_ir")
    active_unwind_ir = cast(dict[str, object], active_unwind_ir)
    for field in (
        "has_cleanup_landing",
        "calls_destructor_without_invoke",
        "does_not_invoke_destructor_to_local_handler",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if active_unwind_ir.get(field) is not True:
            return (
                f"destructor_policy active unwind double-exception IR check did not pass: {field}"
            )
    clean_ir = summary.get("clean_no_unwind_helper_ir")
    if not isinstance(clean_ir, dict):
        return _missing_field("object", "clean_no_unwind_helper_ir")
    clean_ir = cast(dict[str, object], clean_ir)
    for field in (
        "has_helper_call",
        "has_clean_destructor_signature",
        "has_no_legacy_state",
        "has_no_call_exc_flag",
    ):
        if clean_ir.get(field) is not True:
            return f"destructor_policy clean destructor IR check did not pass: {field}"
    dynamic_check_failures = failing_strict_true_checks(checks)
    if dynamic_check_failures:
        return "destructor_policy dynamic check did not pass: " + ", ".join(dynamic_check_failures)
    for summary_field, container in summary.items():
        if summary_field in {"passed", "checks", "errors"} or not isinstance(container, dict):
            continue
        dynamic_ir_failures = failing_strict_true_checks(cast(dict[str, object], container))
        if dynamic_ir_failures:
            return f"destructor_policy {summary_field} dynamic IR check did not pass: " + ", ".join(
                dynamic_ir_failures
            )
    errors = summary.get("errors")
    if not isinstance(errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], errors)
    ):
        return "destructor_policy summary JSON is missing array field: errors"
    if errors:
        return "destructor_policy summary JSON reports errors"
    return None
