"""Aggregate and render semantic-HIR TypeFlow reports."""

from __future__ import annotations

from collections.abc import Iterable
from typing import cast

from tools.json_contracts import int_value, object_items, object_map
from typeflow import DifferentialCategory

__all__: list[str] = [
    "add_to_summary_report",
    "annotation_suggestion_counts",
    "enforcement_counts",
    "has_annotation_apply_validation_failure",
    "has_enforcement_violation",
    "has_non_unchanged_annotation_suggestion",
    "new_summary_report",
    "print_jsonable_text_report",
    "print_summary_report",
]


_ANNOTATION_SUGGESTION_ACTIONS = (
    "write_typeflow_type",
    "unchanged",
    "keep_current_type",
    "manual_review",
    "blocked",
)

_ENFORCEMENT_STATUSES = (
    "accepted",
    "pending_write",
    "current_more_precise",
    "manual_review",
    "blocked",
)


def _int_value(value: object) -> int:
    """Read an integer from a JSON value without widening the report contract."""

    return int_value(value)


def print_jsonable_text_report(report: dict[str, object]) -> None:
    """Print a text summary of a JSON-compatible report."""
    suffix = " allowed-load-failure" if report.get("failure_allowed") else ""
    print(f"{report['path']}: ok={report['ok_count']} failures={report['failure_count']}{suffix}")
    counts = object_map(report.get("counts"))
    print(
        "  "
        + " ".join(
            f"{category.value}={counts.get(category.value, 0)}" for category in DifferentialCategory
        )
    )
    for entry_value in object_items(report.get("entries")):
        entry = object_map(entry_value)
        if entry["category"] == DifferentialCategory.SAME.value:
            continue
        print(
            "  "
            + f"{entry['label']}: {entry['category']} "
            + f"current={entry['current_type']} typeflow={entry['typeflow_type']}"
        )
    for failure_value in object_items(report.get("failures")):
        failure = object_map(failure_value)
        print(f"  {failure['label']}: {failure['error_type']}: {failure['message']}")


def _empty_category_counts() -> dict[str, int]:
    return {category.value: 0 for category in DifferentialCategory}


def _empty_annotation_suggestion_counts() -> dict[str, int]:
    return {action: 0 for action in _ANNOTATION_SUGGESTION_ACTIONS}


def _empty_enforcement_counts() -> dict[str, int]:
    return {status: 0 for status in _ENFORCEMENT_STATUSES}


def annotation_suggestion_counts(suggestions: Iterable[object]) -> dict[str, int]:
    """Count actions across annotation suggestions."""
    counts = _empty_annotation_suggestion_counts()
    for suggestion in suggestions:
        if not isinstance(suggestion, dict):
            continue
        suggestion = cast(dict[str, object], suggestion)
        action = str(suggestion.get("action", ""))
        if action not in counts:
            counts[action] = 0
        counts[action] += 1
    return counts


def enforcement_counts(decisions: Iterable[object]) -> dict[str, int]:
    """Count statuses across enforcement decisions."""
    counts = _empty_enforcement_counts()
    for decision in decisions:
        if not isinstance(decision, dict):
            continue
        decision = cast(dict[str, object], decision)
        status = str(decision.get("enforcement_status", ""))
        if status not in counts:
            counts[status] = 0
        counts[status] += 1
    return counts


def has_non_unchanged_annotation_suggestion(report: dict[str, object]) -> bool:
    """Determine whether the report contains suggestions that require changing current annotations."""
    for suggestion in object_items(report.get("annotation_suggestions")):
        if object_map(suggestion).get("action") != "unchanged":
            return True
    return False


def has_enforcement_violation(report: dict[str, object]) -> bool:
    """Determine whether the report contains any enforcement violation."""
    enforcement = report.get("enforcement")
    if not isinstance(enforcement, dict):
        return False
    enforcement = cast(dict[str, object], enforcement)
    return _int_value(enforcement.get("violation_count", 0)) > 0


def has_annotation_apply_validation_failure(report: dict[str, object]) -> bool:
    """Determine whether the report contains any annotation apply verification failure."""
    validation = report.get("annotation_apply_validation")
    if not isinstance(validation, dict):
        return False
    validation = cast(dict[str, object], validation)
    return not bool(validation.get("valid", False))


def new_summary_report() -> dict[str, object]:
    """Create an empty TypeFlow report summary structure."""
    return {
        "path_count": 0,
        "ok_count": 0,
        "failure_count": 0,
        "allowed_load_failure_count": 0,
        "diagnostic_count": 0,
        "lowering_issue_count": 0,
        "counts": _empty_category_counts(),
        "entries": [],
        "diagnostics": [],
        "lowering_issues": [],
        "failures": [],
        "annotation_suggestions": [],
        "annotation_suggestion_counts": _empty_annotation_suggestion_counts(),
        "enforcement": {
            "violation_count": 0,
            "pending_write_count": 0,
            "accepted_count": 0,
            "counts": _empty_enforcement_counts(),
            "decisions": [],
        },
        "annotation_apply_validation": {
            "path_count": 0,
            "valid_path_count": 0,
            "invalid_path_count": 0,
            "applied_write_count": 0,
            "iteration_count": 0,
            "reached_iteration_limit_count": 0,
            "before_pending_write_count": 0,
            "failure_count": 0,
            "violation_count": 0,
            "pending_write_count": 0,
            "accepted_count": 0,
            "counts": _empty_enforcement_counts(),
            "invalid": [],
        },
    }


def add_to_summary_report(summary: dict[str, object], report: dict[str, object]) -> None:
    """Merge a single-path report into the summary structure."""
    summary["path_count"] = int_value(summary["path_count"]) + 1
    summary["ok_count"] = int_value(summary["ok_count"]) + int_value(report.get("ok_count"))
    summary["failure_count"] = int_value(summary["failure_count"]) + int_value(
        report.get("failure_count")
    )
    summary["diagnostic_count"] = int_value(summary["diagnostic_count"]) + int_value(
        report.get("diagnostic_count")
    )
    summary["lowering_issue_count"] = int_value(summary["lowering_issue_count"]) + int_value(
        report.get("lowering_issue_count")
    )
    if report.get("failure_allowed"):
        summary["allowed_load_failure_count"] = int_value(summary["allowed_load_failure_count"]) + 1
    summary_counts = summary["counts"]
    if not isinstance(summary_counts, dict):
        raise TypeError("summary counts must be a dict")
    summary_counts = cast(dict[str, object], summary_counts)
    report_counts = report.get("counts", {})
    if not isinstance(report_counts, dict):
        report_counts = {}
    report_counts = cast(dict[str, object], report_counts)
    for category in DifferentialCategory:
        key = category.value
        summary_counts[key] = _int_value(summary_counts.get(key, 0)) + _int_value(
            report_counts.get(key, 0)
        )
    suggestion_counts = summary["annotation_suggestion_counts"]
    if not isinstance(suggestion_counts, dict):
        raise TypeError("summary annotation suggestion counts must be a dict")
    suggestion_counts = cast(dict[str, object], suggestion_counts)
    report_suggestion_counts = report.get("annotation_suggestion_counts", {})
    if not isinstance(report_suggestion_counts, dict):
        report_suggestion_counts = {}
    report_suggestion_counts = cast(dict[str, object], report_suggestion_counts)
    for action in _ANNOTATION_SUGGESTION_ACTIONS:
        suggestion_counts[action] = _int_value(suggestion_counts.get(action, 0)) + _int_value(
            report_suggestion_counts.get(action, 0)
        )
    for action, count in report_suggestion_counts.items():
        if action in _ANNOTATION_SUGGESTION_ACTIONS:
            continue
        suggestion_counts[action] = _int_value(suggestion_counts.get(action, 0)) + _int_value(count)
    summary_enforcement = summary["enforcement"]
    if not isinstance(summary_enforcement, dict):
        raise TypeError("summary enforcement must be a dict")
    summary_enforcement = cast(dict[str, object], summary_enforcement)
    report_enforcement = report.get("enforcement", {})
    if isinstance(report_enforcement, dict):
        report_enforcement = cast(dict[str, object], report_enforcement)
        summary_enforcement["violation_count"] = _int_value(
            summary_enforcement.get("violation_count", 0)
        ) + _int_value(report_enforcement.get("violation_count", 0))
        summary_enforcement["pending_write_count"] = _int_value(
            summary_enforcement.get("pending_write_count", 0)
        ) + _int_value(report_enforcement.get("pending_write_count", 0))
        summary_enforcement["accepted_count"] = _int_value(
            summary_enforcement.get("accepted_count", 0)
        ) + _int_value(report_enforcement.get("accepted_count", 0))
        enforcement_counts = summary_enforcement.get("counts")
        if not isinstance(enforcement_counts, dict):
            raise TypeError("summary enforcement counts must be a dict")
        enforcement_counts = cast(dict[str, object], enforcement_counts)
        report_enforcement_counts = report_enforcement.get("counts", {})
        if isinstance(report_enforcement_counts, dict):
            report_enforcement_counts = cast(dict[str, object], report_enforcement_counts)
            for status in _ENFORCEMENT_STATUSES:
                enforcement_counts[status] = _int_value(
                    enforcement_counts.get(status, 0)
                ) + _int_value(report_enforcement_counts.get(status, 0))
            for status, count in report_enforcement_counts.items():
                if status in _ENFORCEMENT_STATUSES:
                    continue
                enforcement_counts[status] = _int_value(
                    enforcement_counts.get(status, 0)
                ) + _int_value(count)
    entries = summary["entries"]
    diagnostics = summary["diagnostics"]
    lowering_issues = summary["lowering_issues"]
    failures = summary["failures"]
    suggestions = summary["annotation_suggestions"]
    if (
        not isinstance(entries, list)
        or not isinstance(diagnostics, list)
        or not isinstance(lowering_issues, list)
        or not isinstance(failures, list)
        or not isinstance(suggestions, list)
    ):
        raise TypeError(
            "summary entries, diagnostics, lowering issues, failures, and annotation "
            + "suggestions must be lists"
        )
    entries = cast(list[object], entries)
    diagnostics = cast(list[object], diagnostics)
    lowering_issues = cast(list[object], lowering_issues)
    failures = cast(list[object], failures)
    suggestions = cast(list[object], suggestions)
    path = str(report.get("path", ""))
    for entry_value in object_items(report.get("entries")):
        entry = object_map(entry_value)
        if entry.get("category") != DifferentialCategory.SAME.value:
            entries.append({"path": path, **entry})
        label = str(entry.get("label", ""))
        for diagnostic in object_items(entry.get("diagnostics")):
            diagnostics.append({"path": path, "label": label, "message": diagnostic})
        for issue_value in object_items(entry.get("lowering_issues")):
            issue = object_map(issue_value)
            lowering_issues.append({"path": path, "label": label, **issue})
    for failure_value in object_items(report.get("failures")):
        failure = object_map(failure_value)
        if not failure:
            continue
        failures.append({"path": path, **failure})
    for suggestion_value in object_items(report.get("annotation_suggestions")):
        suggestion = object_map(suggestion_value)
        if not suggestion or suggestion.get("action") == "unchanged":
            continue
        suggestions.append({"path": path, **suggestion})
    if isinstance(report_enforcement, dict):
        report_enforcement = cast(dict[str, object], report_enforcement)
        decisions = summary_enforcement.get("decisions")
        if not isinstance(decisions, list):
            raise TypeError("summary enforcement decisions must be a list")
        decisions = cast(list[object], decisions)
        report_decisions = report_enforcement.get("decisions", ())
        if not isinstance(report_decisions, (list, tuple)):
            report_decisions = ()
        for decision in cast(list[object] | tuple[object, ...], report_decisions):
            decision_map = object_map(decision)
            if not decision_map or not decision_map.get("is_violation"):
                continue
            decisions.append({"path": path, **decision_map})
    summary_validation = summary.get("annotation_apply_validation")
    report_validation = report.get("annotation_apply_validation")
    if isinstance(summary_validation, dict) and isinstance(report_validation, dict):
        summary_validation = cast(dict[str, object], summary_validation)
        report_validation = cast(dict[str, object], report_validation)
        summary_validation["path_count"] = _int_value(summary_validation.get("path_count", 0)) + 1
        if report_validation.get("valid"):
            summary_validation["valid_path_count"] = (
                _int_value(summary_validation.get("valid_path_count", 0)) + 1
            )
        else:
            summary_validation["invalid_path_count"] = (
                _int_value(summary_validation.get("invalid_path_count", 0)) + 1
            )
            invalid = summary_validation.get("invalid")
            if isinstance(invalid, list):
                invalid = cast(list[object], invalid)
                invalid.append({"path": path, **report_validation})
        summary_validation["applied_write_count"] = _int_value(
            summary_validation.get("applied_write_count", 0)
        ) + _int_value(report_validation.get("applied_write_count", 0))
        summary_validation["iteration_count"] = _int_value(
            summary_validation.get("iteration_count", 0)
        ) + _int_value(report_validation.get("iteration_count", 0))
        if report_validation.get("reached_iteration_limit"):
            summary_validation["reached_iteration_limit_count"] = (
                _int_value(summary_validation.get("reached_iteration_limit_count", 0)) + 1
            )
        summary_validation["before_pending_write_count"] = _int_value(
            summary_validation.get("before_pending_write_count", 0)
        ) + _int_value(report_validation.get("before_pending_write_count", 0))
        summary_validation["failure_count"] = _int_value(
            summary_validation.get("failure_count", 0)
        ) + _int_value(report_validation.get("failure_count", 0))
        report_validation_enforcement = report_validation.get("enforcement", {})
        if isinstance(report_validation_enforcement, dict):
            report_validation_enforcement = cast(dict[str, object], report_validation_enforcement)
            summary_validation["violation_count"] = _int_value(
                summary_validation.get("violation_count", 0)
            ) + _int_value(report_validation_enforcement.get("violation_count", 0))
            summary_validation["pending_write_count"] = _int_value(
                summary_validation.get("pending_write_count", 0)
            ) + _int_value(report_validation_enforcement.get("pending_write_count", 0))
            summary_validation["accepted_count"] = _int_value(
                summary_validation.get("accepted_count", 0)
            ) + _int_value(report_validation_enforcement.get("accepted_count", 0))
            validation_counts = summary_validation.get("counts")
            report_validation_counts = report_validation_enforcement.get("counts", {})
            if isinstance(validation_counts, dict) and isinstance(report_validation_counts, dict):
                validation_counts = cast(dict[str, object], validation_counts)
                report_validation_counts = cast(dict[str, object], report_validation_counts)
                for status in _ENFORCEMENT_STATUSES:
                    validation_counts[status] = _int_value(
                        validation_counts.get(status, 0)
                    ) + _int_value(report_validation_counts.get(status, 0))


def print_summary_report(summary: dict[str, object]) -> None:
    """Print a summary of batch TypeFlow reports."""
    print(
        "summary: "
        + f"files={summary['path_count']} ok={summary['ok_count']} "
        + f"failures={summary['failure_count']} "
        + f"allowed_load_failures={summary['allowed_load_failure_count']} "
        + f"diagnostics={summary['diagnostic_count']} "
        + f"lowering_issues={summary['lowering_issue_count']}"
    )
    counts = summary.get("counts", {})
    if not isinstance(counts, dict):
        counts = {}
    counts = cast(dict[str, object], counts)
    print(
        "  "
        + " ".join(
            f"{category.value}={counts.get(category.value, 0)}" for category in DifferentialCategory
        )
    )
    suggestion_counts = summary.get("annotation_suggestion_counts", {})
    if isinstance(suggestion_counts, dict):
        suggestion_counts = cast(dict[str, object], suggestion_counts)
    else:
        suggestion_counts = {}
    if any(_int_value(value) for value in suggestion_counts.values()):
        print(
            "  annotation_suggestions "
            + " ".join(
                f"{action}={suggestion_counts.get(action, 0)}"
                for action in _ANNOTATION_SUGGESTION_ACTIONS
            )
        )
    enforcement = summary.get("enforcement", {})
    if isinstance(enforcement, dict):
        enforcement = cast(dict[str, object], enforcement)
    else:
        enforcement = {}
    if _int_value(enforcement.get("violation_count", 0)) or _int_value(
        enforcement.get("accepted_count", 0)
    ):
        counts = enforcement.get("counts", {})
        if not isinstance(counts, dict):
            counts = {}
        counts = cast(dict[str, object], counts)
        print(
            "  enforcement "
            + f"violations={enforcement.get('violation_count', 0)} "
            + " ".join(f"{status}={counts.get(status, 0)}" for status in _ENFORCEMENT_STATUSES)
        )
    validation = summary.get("annotation_apply_validation")
    if isinstance(validation, dict):
        validation = cast(dict[str, object], validation)
    else:
        validation = {}
    if _int_value(validation.get("path_count", 0)):
        counts = validation.get("counts", {})
        if not isinstance(counts, dict):
            counts = {}
        counts = cast(dict[str, object], counts)
        print(
            "  annotation_apply_validation "
            + f"paths={validation.get('path_count', 0)} "
            + f"valid={validation.get('valid_path_count', 0)} "
            + f"invalid={validation.get('invalid_path_count', 0)} "
            + f"applied_writes={validation.get('applied_write_count', 0)} "
            + f"iterations={validation.get('iteration_count', 0)} "
            + f"iteration_limit={validation.get('reached_iteration_limit_count', 0)} "
            + f"before_pending={validation.get('before_pending_write_count', 0)} "
            + f"after_violations={validation.get('violation_count', 0)} "
            + " ".join(
                f"after_{status}={counts.get(status, 0)}" for status in _ENFORCEMENT_STATUSES
            )
        )
    for entry_value in object_items(summary.get("entries")):
        entry = object_map(entry_value)
        if not entry:
            continue
        print(
            "  "
            + f"{entry['path']} {entry['label']}: {entry['category']} "
            + f"current={entry['current_type']} typeflow={entry['typeflow_type']}"
        )
    for failure_value in object_items(summary.get("failures")):
        failure = object_map(failure_value)
        if not failure:
            continue
        print(
            f"  {failure['path']} {failure['label']}: {failure['error_type']}: {failure['message']}"
        )
    for diagnostic_value in object_items(summary.get("diagnostics")):
        diagnostic = object_map(diagnostic_value)
        if not diagnostic:
            continue
        print(f"  diagnostic {diagnostic['path']} {diagnostic['label']}: {diagnostic['message']}")
    for issue_value in object_items(summary.get("lowering_issues")):
        issue = object_map(issue_value)
        if not issue:
            continue
        print(f"  lowering {issue['path']} {issue['label']} {issue['subject']}: {issue['message']}")
    for suggestion_value in object_items(summary.get("annotation_suggestions")):
        suggestion = object_map(suggestion_value)
        if not suggestion:
            continue
        print(
            "  annotation "
            + f"{suggestion['path']} {suggestion['label']}: {suggestion['action']} "
            + f"current={suggestion['current_type']} typeflow={suggestion['typeflow_type']}"
        )
    if enforcement:
        decisions = enforcement.get("decisions", ())
        if not isinstance(decisions, (list, tuple)):
            decisions = ()
        for decision in cast(list[object] | tuple[object, ...], decisions):
            decision_map = object_map(decision)
            if not decision_map:
                continue
            print(
                "  enforcement "
                + (
                    f"{decision_map['path']} {decision_map['label']}: "
                    f"{decision_map['enforcement_status']} "
                )
                + f"current={decision_map['current_type']} typeflow={decision_map['typeflow_type']}"
            )
