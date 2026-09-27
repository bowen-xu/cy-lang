"""编译器 gate 输出 schema 校验。"""

from __future__ import annotations

from typing import Any

from tools._compiler_gate_schema_runtime import _failing_strict_true_checks

__all__: list[str] = []


def validate(summary: dict[str, Any]) -> str | None:
    """校验 gate 摘要。

    Args:
        summary: 待校验的 gate 摘要。

    Returns:
        错误信息；校验通过时返回 None。"""
    checks = summary["checks"]
    dynamic_check_failures = _failing_strict_true_checks(checks)
    if dynamic_check_failures:
        return "external_lifecycle dynamic check did not pass: " + ", ".join(
            dynamic_check_failures
        )
    for summary_field, container in summary.items():
        if summary_field in {"passed", "checks", "errors"} or not isinstance(
            container, dict
        ):
            continue
        dynamic_ir_failures = _failing_strict_true_checks(container)
        if dynamic_ir_failures:
            return (
                f"external_lifecycle {summary_field} dynamic IR check did not pass: "
                + ", ".join(dynamic_ir_failures)
            )
    errors = summary.get("errors")
    if not isinstance(errors, list) or not all(
        isinstance(error, str) for error in errors
    ):
        return "external_lifecycle summary JSON is missing string array field: errors"
    if errors:
        return "external_lifecycle summary JSON reports errors"
    return None
    return None
