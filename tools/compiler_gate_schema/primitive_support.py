"""Compiler gate output schema validation."""

from __future__ import annotations

from typing import cast

from tools.compiler_gate_policy import (
    REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS,
)
from tools.compiler_gate_primitives import primitive_operator_gate_expected_targets
from tools.compiler_gate_schema_runtime import failing_strict_true_checks

__all__: list[str] = []


def _missing_field(field_kind: str, field_name: str) -> str:
    """Build a unified missing-field error for the primitive-support schema."""

    return f"primitive_support summary JSON is missing {field_kind} field: {field_name}"


def validate(summary: dict[str, object]) -> str | None:
    """Validate the gate summary.

    Args:
        summary: Gate summary to validate.

    Returns:
        Error message, or None if validation passes.
    """
    if not isinstance(summary.get("passed"), bool):
        return _missing_field("boolean", "passed")
    symbol_count = summary.get("inline_primitive_symbol_count")
    if not isinstance(symbol_count, int) or symbol_count <= 0:
        return "primitive_support summary JSON must report a positive inline primitive symbol count"
    support_sources = summary.get("runtime_support_sources")
    if not isinstance(support_sources, list) or not all(
        isinstance(source, str) for source in cast(list[object], support_sources)
    ):
        return "primitive_support summary JSON is missing runtime support source names"
    support_sources = cast(list[str], support_sources)
    if not support_sources:
        return "primitive_support summary JSON must report runtime support source names"
    if support_sources != sorted(set(support_sources)):
        return "primitive_support runtime support source names must be sorted and unique"
    leaks = summary.get("inline_primitive_support_source_leaks")
    if not isinstance(leaks, list):
        return _missing_field("array", "inline_primitive_support_source_leaks")
    if leaks:
        return (
            "primitive_support summary JSON reports inline primitives with runtime support sources"
        )
    native_exports = summary.get("native_runtime_inline_primitive_exports")
    if not isinstance(native_exports, list) or not all(
        isinstance(symbol, str) for symbol in cast(list[object], native_exports)
    ):
        return "primitive_support summary JSON is missing native runtime inline primitive exports"
    native_exports = cast(list[str], native_exports)
    if native_exports != sorted(set(native_exports)):
        return "primitive_support native runtime inline primitive exports must be sorted and unique"
    if native_exports:
        return "primitive_support summary JSON reports inline primitives exported by native runtime"
    registry_sync = summary.get("generated_primitive_registry")
    if not isinstance(registry_sync, dict):
        return _missing_field("object", "generated_primitive_registry")
    registry_sync = cast(dict[str, object], registry_sync)
    if registry_sync.get("in_sync") is not True:
        return "primitive_support generated primitive registry is not in sync with generator"
    for field in ("generator_path", "checked_in_path"):
        if not isinstance(registry_sync.get(field), str) or not registry_sync[field]:
            return (
                f"primitive_support generated primitive registry summary is missing path "
                f"field: {field}"
            )
    for field in ("generated_bytes", "checked_in_bytes"):
        value = registry_sync.get(field)
        if not isinstance(value, int) or value <= 0:
            return (
                f"primitive_support generated primitive registry summary is missing positive "
                f"integer field: {field}"
            )
    lookup_index = summary.get("primitive_grounding_lookup_index")
    if not isinstance(lookup_index, dict):
        return _missing_field("object", "primitive_grounding_lookup_index")
    lookup_index = cast(dict[str, object], lookup_index)
    if lookup_index.get("passed") is not True:
        return "primitive_support primitive grounding lookup index check did not pass"
    lookup_checks = lookup_index.get("checks")
    if not isinstance(lookup_checks, dict):
        return "primitive_support primitive grounding lookup index summary is missing checks object"
    lookup_checks = cast(dict[str, object], lookup_checks)
    for field in (
        "primitive_functions_are_cached",
        "primitive_symbol_index_is_cached",
        "primitive_method_signature_index_is_cached",
        "primitive_single_method_fallback_is_cached",
        "grounding_space_function_uses_index",
        "primitive_method_function_uses_signature_index",
        "all_grounded_functions_are_cached",
        "all_primitive_functions_returns_cached_tuple",
        "support_sources_are_cached",
        "primitive_methods_are_cached",
        "primitive_methods_are_read_only",
        "grounding_space_function_has_no_linear_primitive_scan",
        "primitive_method_function_has_no_linear_overload_scan",
    ):
        if lookup_checks.get(field) is not True:
            return f"primitive_support primitive grounding lookup index check did not pass: {field}"
    dynamic_lookup_failures = failing_strict_true_checks(lookup_checks)
    if dynamic_lookup_failures:
        return (
            "primitive_support primitive grounding lookup index dynamic check did not pass: "
            + ", ".join(dynamic_lookup_failures)
        )
    lookup_errors = lookup_index.get("errors")
    if not isinstance(lookup_errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], lookup_errors)
    ):
        return (
            "primitive_support primitive grounding lookup index summary is missing "
            "string array field: errors"
        )
    if lookup_errors:
        return "primitive_support primitive grounding lookup index summary reports errors"
    mir_grounding = summary.get("primitive_operator_mir_grounding")
    if not isinstance(mir_grounding, dict):
        return _missing_field("object", "primitive_operator_mir_grounding")
    mir_grounding = cast(dict[str, object], mir_grounding)
    if mir_grounding.get("passed") is not True:
        return "primitive_support user primitive operator MIR grounding check did not pass"
    checked_functions = mir_grounding.get("checked_functions")
    if not isinstance(checked_functions, dict) or not checked_functions:
        return "primitive_support MIR grounding summary must report checked functions"
    checked_functions = cast(dict[str, object], checked_functions)
    required_operator_targets = primitive_operator_gate_expected_targets()
    missing_checked_functions = sorted(set(required_operator_targets) - set(checked_functions))
    if missing_checked_functions:
        return (
            "primitive_support MIR grounding summary is missing required checked function(s): "
            + ", ".join(missing_checked_functions)
        )
    for function_name, required_targets in sorted(required_operator_targets.items()):
        function_summary = checked_functions.get(function_name)
        if not isinstance(function_summary, dict):
            return (
                "primitive_support MIR grounding summary checked function entry must be an object: "
                + function_name
            )
        function_summary = cast(dict[str, object], function_summary)
        for field in ("expected_targets", "actual_targets"):
            targets = function_summary.get(field)
            if not isinstance(targets, list) or not all(
                isinstance(target, str) for target in cast(list[object], targets)
            ):
                return (
                    f"primitive_support MIR grounding summary checked function entry is missing "
                    f"string array field: {function_name}.{field}"
                )
            targets = cast(list[str], targets)
            if targets != sorted(set(targets)):
                return (
                    f"primitive_support MIR grounding summary checked function field must "
                    f"be sorted and unique: {function_name}.{field}"
                )
        expected_targets = cast(list[str], function_summary["expected_targets"])
        actual_targets = cast(list[str], function_summary["actual_targets"])
        missing_expected_targets = sorted(required_targets - set(expected_targets))
        if missing_expected_targets:
            return (
                f"primitive_support MIR grounding summary missing required expected target(s) "
                f"for {function_name}: "
            ) + ", ".join(missing_expected_targets)
        missing_actual_targets = sorted(required_targets - set(actual_targets))
        if missing_actual_targets:
            return (
                f"primitive_support MIR grounding summary missing required actual target(s) "
                f"for {function_name}: "
            ) + ", ".join(missing_actual_targets)
    leaks_by_function = mir_grounding.get("numeric_opcode_leaks")
    if not isinstance(leaks_by_function, dict):
        return "primitive_support MIR grounding summary is missing numeric_opcode_leaks object"
    if leaks_by_function:
        return "primitive_support MIR grounding summary reports user numeric opcode leaks"
    mir_grounding_errors = mir_grounding.get("errors")
    if not isinstance(mir_grounding_errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], mir_grounding_errors)
    ):
        return "primitive_support MIR grounding summary is missing string array field: errors"
    if mir_grounding_errors:
        return "primitive_support MIR grounding summary reports errors"
    o0_inline_body = summary.get("primitive_operator_o0_inline_body")
    if not isinstance(o0_inline_body, dict):
        return _missing_field("object", "primitive_operator_o0_inline_body")
    o0_inline_body = cast(dict[str, object], o0_inline_body)
    if o0_inline_body.get("passed") is not True:
        return (
            "primitive_support representative primitive operator O0 inline body check did not pass"
        )
    for field in (
        "expected_symbols",
        "used_inline_primitive_symbols",
        "missing_expected_symbols",
    ):
        values = o0_inline_body.get(field)
        if not isinstance(values, list) or not all(
            isinstance(value, str) for value in cast(list[object], values)
        ):
            return (
                f"primitive_support O0 inline body summary is missing string array field: {field}"
            )
        values = cast(list[str], values)
        if values != sorted(set(values)):
            return (
                f"primitive_support O0 inline body summary field must be sorted and unique: {field}"
            )
    if not o0_inline_body["expected_symbols"]:
        return "primitive_support O0 inline body summary must report expected symbols"
    expected_symbols = cast(list[str], o0_inline_body["expected_symbols"])
    used_inline_symbols = cast(list[str], o0_inline_body["used_inline_primitive_symbols"])
    missing_expected_symbols = cast(list[str], o0_inline_body["missing_expected_symbols"])
    required_operator_symbols = sorted(
        {symbol for targets in required_operator_targets.values() for symbol in targets}
    )
    missing_o0_expected_symbols = sorted(set(required_operator_symbols) - set(expected_symbols))
    if missing_o0_expected_symbols:
        return (
            "primitive_support O0 inline body summary missing required expected symbol(s): "
            + ", ".join(missing_o0_expected_symbols)
        )
    missing_o0_used_symbols = sorted(set(required_operator_symbols) - set(used_inline_symbols))
    if missing_o0_used_symbols:
        return (
            "primitive_support O0 inline body summary missing required used symbol(s): "
            + ", ".join(missing_o0_used_symbols)
        )
    if missing_expected_symbols:
        return (
            "primitive_support O0 inline body summary reports missing expected inline "
            "primitive symbols"
        )
    body_checks = o0_inline_body.get("o0_body_checks")
    if not isinstance(body_checks, dict):
        return "primitive_support O0 inline body summary is missing object field: o0_body_checks"
    body_checks = cast(dict[str, object], body_checks)
    if body_checks.get("inline_body_module") is not True:
        return "primitive_support O0 inline body module check did not pass"
    used_count = body_checks.get("used_inline_primitive_symbol_count")
    if not isinstance(used_count, int) or used_count <= 0:
        return "primitive_support O0 inline body summary must report used inline primitive symbols"
    o0_registry_count = body_checks.get("inline_primitive_symbol_count")
    if o0_registry_count != symbol_count:
        return (
            "primitive_support O0 inline body registry symbol count must match top-level "
            "symbol count"
        )
    o0_errors = o0_inline_body.get("errors")
    if not isinstance(o0_errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], o0_errors)
    ):
        return "primitive_support O0 inline body summary is missing string array field: errors"
    if o0_errors:
        return "primitive_support O0 inline body summary reports errors"
    optimized_residual = summary.get("primitive_operator_optimized_residual")
    if not isinstance(optimized_residual, dict):
        return _missing_field("object", "primitive_operator_optimized_residual")
    optimized_residual = cast(dict[str, object], optimized_residual)
    if optimized_residual.get("passed") is not True:
        return (
            "primitive_support representative primitive operator optimized residual "
            "check did not pass"
        )
    residual_symbol_count = optimized_residual.get("inline_primitive_symbol_count")
    if not isinstance(residual_symbol_count, int) or residual_symbol_count <= 0:
        return (
            "primitive_support optimized residual summary must report a positive inline "
            "primitive symbol count"
        )
    if residual_symbol_count != symbol_count:
        return "primitive_support optimized residual symbol count must match top-level symbol count"
    residual_checks = optimized_residual.get("checks")
    if not isinstance(residual_checks, list) or not residual_checks:
        return (
            "primitive_support optimized residual summary must report checked optimization levels"
        )
    seen_opts: set[str] = set()
    for item in cast(list[object], residual_checks):
        if not isinstance(item, dict):
            return "primitive_support optimized residual check entries must be objects"
        item = cast(dict[str, object], item)
        opt = item.get("opt")
        if not isinstance(opt, str) or not opt:
            return "primitive_support optimized residual check entry is missing opt"
        if opt in seen_opts:
            return "primitive_support optimized residual check opt entries must be unique"
        seen_opts.add(opt)
        if item.get("passed") is not True:
            return f"primitive_support optimized residual check did not pass: {opt}"
        error = item.get("error")
        if error is not None and (not isinstance(error, str)):
            return "primitive_support optimized residual check error must be null or string"
    missing_residual_opts = sorted(
        set(REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS) - seen_opts
    )
    unexpected_residual_opts = sorted(
        seen_opts - set(REQUIRED_PRIMITIVE_OPERATOR_OPTIMIZED_RESIDUAL_OPTS)
    )
    if missing_residual_opts:
        return (
            "primitive_support optimized residual summary missing required optimization level(s): "
            + ", ".join(missing_residual_opts)
        )
    if unexpected_residual_opts:
        return (
            "primitive_support optimized residual summary reports unexpected optimization "
            "level(s): "
        ) + ", ".join(unexpected_residual_opts)
    residual_errors = optimized_residual.get("errors")
    if not isinstance(residual_errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], residual_errors)
    ):
        return "primitive_support optimized residual summary is missing string array field: errors"
    if residual_errors:
        return "primitive_support optimized residual summary reports errors"
    conversion_ir = summary.get("primitive_conversion_ir")
    if not isinstance(conversion_ir, dict):
        return _missing_field("object", "primitive_conversion_ir")
    conversion_ir = cast(dict[str, object], conversion_ir)
    if conversion_ir.get("passed") is not True:
        return "primitive_support primitive conversion IR check did not pass"
    conversion_checks = conversion_ir.get("checks")
    if not isinstance(conversion_checks, dict):
        return "primitive_support primitive conversion IR summary is missing object field: checks"
    conversion_checks = cast(dict[str, object], conversion_checks)
    for field in (
        "widen_signed_uses_sext",
        "widen_unsigned_uses_zext",
        "narrow_integer_uses_trunc",
        "signed_to_float_uses_sitofp",
        "unsigned_to_float_uses_uitofp",
        "float_to_signed_uses_saturating_intrinsic",
        "float_to_unsigned_uses_saturating_intrinsic",
        "widen_float_uses_fpext",
        "narrow_float_uses_fptrunc",
        "optimized_residual_clean",
    ):
        if conversion_checks.get(field) is not True:
            return f"primitive_support primitive conversion IR check did not pass: {field}"
    dynamic_conversion_failures = failing_strict_true_checks(conversion_checks)
    if dynamic_conversion_failures:
        return "primitive_support primitive conversion IR dynamic check did not pass: " + ", ".join(
            dynamic_conversion_failures
        )
    conversion_errors = conversion_ir.get("errors")
    if not isinstance(conversion_errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], conversion_errors)
    ):
        return (
            "primitive_support primitive conversion IR summary is missing string array "
            "field: errors"
        )
    if conversion_errors:
        return "primitive_support primitive conversion IR summary reports errors"
    fallback_guard = summary.get("primitive_numeric_opcode_fallback_guard")
    if not isinstance(fallback_guard, dict):
        return _missing_field("object", "primitive_numeric_opcode_fallback_guard")
    fallback_guard = cast(dict[str, object], fallback_guard)
    if fallback_guard.get("passed") is not True:
        return "primitive_support numeric opcode fallback guard check did not pass"
    fallback_checks = fallback_guard.get("checks")
    if not isinstance(fallback_checks, dict):
        return (
            "primitive_support numeric opcode fallback guard summary is missing object "
            "field: checks"
        )
    fallback_checks = cast(dict[str, object], fallback_checks)
    for field in (
        "numeric_guard_helper_present",
        "numeric_guard_called_before_map_binop",
        "numeric_guard_reports_direct_fallback",
        "numeric_guard_primitive_kind_set_is_module_constant",
        "numeric_guard_shared_type_helper_present",
        "numeric_guard_shared_type_helper_excludes_str",
        "numeric_guard_shared_type_helper_has_no_inline_kind_set",
        "numeric_guard_binop_uses_shared_type_helper",
        "numeric_guard_covers_arithmetic_bitwise_shift_comparison",
        "numeric_guard_comparison_uses_operand_types",
        "numeric_guard_binop_has_no_inline_primitive_kind_set",
        "unary_numeric_guard_helper_present",
        "unary_numeric_guard_called_before_neg_opcode",
        "unary_numeric_guard_covers_positive_negative_invert",
        "unary_numeric_guard_excludes_logical_not",
        "unary_numeric_guard_uses_shared_type_helper",
        "unary_numeric_guard_has_no_inline_primitive_kind_set",
        "map_binop_unknown_operator_is_fail_fast",
    ):
        if fallback_checks.get(field) is not True:
            return f"primitive_support numeric opcode fallback guard check did not pass: {field}"
    dynamic_fallback_failures = failing_strict_true_checks(fallback_checks)
    if dynamic_fallback_failures:
        return (
            "primitive_support numeric opcode fallback guard dynamic check did not pass: "
            + ", ".join(dynamic_fallback_failures)
        )
    fallback_errors = fallback_guard.get("errors")
    if not isinstance(fallback_errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], fallback_errors)
    ):
        return (
            "primitive_support numeric opcode fallback guard summary is missing string "
            "array field: errors"
        )
    if fallback_errors:
        return "primitive_support numeric opcode fallback guard summary reports errors"
    generation_errors = summary.get("primitive_registry_generation_errors")
    if not isinstance(generation_errors, list) or not all(
        isinstance(error, str) for error in cast(list[object], generation_errors)
    ):
        return _missing_field("array", "primitive_registry_generation_errors")
    if generation_errors:
        return "primitive_support summary JSON reports primitive registry generation errors"
    return None
