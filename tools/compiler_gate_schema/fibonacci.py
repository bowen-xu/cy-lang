"""Compiler gate output schema validation."""

from __future__ import annotations

import math
from typing import cast

from tools.compiler_gate_policy import DEFAULT_EXTRA_IR_GUARD_OPTS
from tools.compiler_gate_schema_runtime import (
    is_positive_finite_number,
    validate_fibonacci_ir_guard,
    validate_fibonacci_o0_inline_body_guard,
    validate_fibonacci_timing_section,
)
from tools.json_contracts import object_map

__all__: list[str] = []


def validate(summary: dict[str, object]) -> str | None:
    """Validate the gate summary.

    Args:
        summary: Gate summary to validate.

    Returns:
        Error message, or None if validation passes.
    """
    cpp = summary.get("cpp")
    cy = summary.get("cy")
    cpp_error = validate_fibonacci_timing_section(cpp, "cpp")
    if cpp_error is not None:
        return cpp_error
    cy_error = validate_fibonacci_timing_section(cy, "cy")
    if cy_error is not None:
        return cy_error
    if not isinstance(cpp, dict) or not isinstance(cy, dict):
        return "fibonacci summary JSON is missing timing sections"
    cpp = cast(dict[str, object], cpp)
    cy = cast(dict[str, object], cy)
    cpp_samples = cpp.get("samples")
    cy_samples = cy.get("samples")
    if not isinstance(cpp_samples, list) or not isinstance(cy_samples, list):
        return "fibonacci summary JSON timing sections must contain sample arrays"
    cpp_samples = cast(list[object], cpp_samples)
    cy_samples = cast(list[object], cy_samples)
    if len(cpp_samples) != len(cy_samples):
        return "fibonacci summary JSON C++ and Cy sample counts must match"
    ratio = summary.get("ratio")
    if not isinstance(ratio, dict):
        return "fibonacci summary JSON is missing boolean field: ratio.passed"
    ratio = cast(dict[str, object], ratio)
    if not isinstance(ratio.get("passed"), bool):
        return "fibonacci summary JSON is missing boolean field: ratio.passed"
    ratio_value = ratio.get("cy_best_over_cpp_best")
    if not is_positive_finite_number(ratio_value):
        return (
            "fibonacci summary JSON must report a positive "
            "finite ratio: ratio.cy_best_over_cpp_best"
        )
    max_allowed = ratio.get("max_allowed")
    if max_allowed is not None and (not is_positive_finite_number(max_allowed)):
        return "fibonacci summary JSON must report a positive finite max ratio when present"
    violation = ratio.get("violation")
    if violation is not None and (not isinstance(violation, str)):
        return "fibonacci summary JSON ratio.violation must be null or a string"
    cpp_best = cpp.get("best_seconds")
    cy_best = cy.get("best_seconds")
    if not is_positive_finite_number(cpp_best) or not is_positive_finite_number(cy_best):
        return "fibonacci summary JSON timing sections must contain positive best_seconds"
    expected_ratio = cy_best / cpp_best
    if not math.isclose(float(ratio_value), expected_ratio, rel_tol=1e-09, abs_tol=1e-12):
        return "fibonacci summary JSON ratio does not match Cy/C++ best_seconds"
    if ratio.get("passed") is True and violation is not None:
        return "fibonacci summary JSON reports passed ratio with a violation"
    if ratio.get("passed") is False and violation is None:
        return "fibonacci summary JSON reports failed ratio without a violation"
    guards = summary.get("guards")
    if not isinstance(guards, dict):
        return "fibonacci summary JSON is missing object field: guards"
    guards = cast(dict[str, object], guards)
    ir_error = validate_fibonacci_ir_guard(guards.get("ir"), "guards.ir")
    if ir_error is not None:
        return ir_error
    o0_error = validate_fibonacci_o0_inline_body_guard(guards.get("ir_o0"), "guards.ir_o0")
    if o0_error is not None:
        return o0_error
    extra_guards = guards.get("ir_extra")
    if not isinstance(extra_guards, list):
        return "fibonacci summary JSON is missing array field: guards.ir_extra"
    extra_by_opt: dict[str, dict[str, object]] = {}
    for index, guard in enumerate(cast(list[object], extra_guards)):
        ir_error = validate_fibonacci_ir_guard(guard, f"guards.ir_extra[{index}]")
        if ir_error is not None:
            return ir_error
        guard_map = object_map(guard)
        opt = guard_map.get("opt")
        if isinstance(opt, str):
            if opt in extra_by_opt:
                return "fibonacci IR extra guard optimization levels must be unique"
            extra_by_opt[opt] = guard_map
    missing_extra = [opt for opt in DEFAULT_EXTRA_IR_GUARD_OPTS if opt not in extra_by_opt]
    if missing_extra:
        return "fibonacci IR guard is missing required extra optimization levels: " + ", ".join(
            missing_extra
        )
    unexpected_extra = sorted(set(extra_by_opt) - set(DEFAULT_EXTRA_IR_GUARD_OPTS))
    if unexpected_extra:
        return "fibonacci IR guard reports unexpected extra optimization levels: " + ", ".join(
            unexpected_extra
        )
    native_guard = guards.get("native")
    if not isinstance(native_guard, dict):
        return "fibonacci summary JSON is missing object field: guards.native"
    native_guard = cast(dict[str, object], native_guard)
    if native_guard.get("skipped") is False:
        if native_guard.get("passed") is not True:
            return "fibonacci native guard did not pass"
    elif native_guard.get("skip_reason") != "non-darwin":
        return "fibonacci native guard may only be skipped on non-Darwin platforms"
    return None
