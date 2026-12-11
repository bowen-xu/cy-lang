"""Compiler gate output schema validation."""

from __future__ import annotations

from typing import cast

from tools.compiler_gate_schema_runtime import failing_strict_true_checks
from tools.json_contracts import object_map

__all__: list[str] = []


def validate(summary: dict[str, object]) -> str | None:
    """Validate the gate summary.

    Args:
        summary: Gate summary to validate.

    Returns:
        Error message, or None if validation passes.
    """
    checks = object_map(cast(object, summary.get("checks")))
    dynamic_check_failures = failing_strict_true_checks(checks)
    if dynamic_check_failures:
        return "external_lifecycle dynamic check did not pass: " + ", ".join(dynamic_check_failures)
    for summary_field, container in summary.items():
        if summary_field in {"passed", "checks", "errors"} or not isinstance(container, dict):
            continue
        dynamic_ir_failures = failing_strict_true_checks(cast(dict[str, object], container))
        if dynamic_ir_failures:
            return (
                f"external_lifecycle {summary_field} dynamic IR check did not pass: "
                + ", ".join(dynamic_ir_failures)
            )
    errors_value = summary.get("errors")
    if not isinstance(errors_value, list):
        return "external_lifecycle summary JSON is missing string array field: errors"
    errors = cast(list[object], errors_value)
    if not all(isinstance(error, str) for error in errors):
        return "external_lifecycle summary JSON is missing string array field: errors"
    if errors:
        return "external_lifecycle summary JSON reports errors"
    return None
