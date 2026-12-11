"""Load semantic HIR and serialize per-file TypeFlow reports."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir import nodes as hir
from cyc.hir.modules import load_semantic_hir
from tools.json_contracts import object_items, object_map
from tools.typeflow_report_summary import (
    annotation_suggestion_counts,
    enforcement_counts,
)
from typeflow import (
    ClassDef,
    DifferentialCategory,
    FieldAssign,
    FieldDef,
    FunctionDef,
    FunctionParam,
    Literal,
    Name,
    SemanticHIRBatchReport,
    semantic_hir_return_annotation_suggestions,
    semantic_hir_return_enforcement_plan,
)

__all__: list[str] = [
    "ANNOTATION_APPLY_VALIDATION_MAX_ITERATIONS",
    "annotation_suggestion_counts",
    "builtin_exception_classes",
    "enforcement_counts",
    "load_semantic_hir_for_report",
    "report_to_jsonable",
]


ANNOTATION_APPLY_VALIDATION_MAX_ITERATIONS = 8


def builtin_exception_classes() -> tuple[ClassDef, ...]:
    """Build built-in exception class models used in report mode."""
    result: list[ClassDef] = []
    record_fields = (
        FieldDef("message", "str"),
        FieldDef("type_id", "type[BaseException]"),
        FieldDef("payload", "uref"),
    )
    for name in sorted(BUILTIN_EXCEPTIONS):
        if name == "BaseException":
            bases = ()
        elif name in {"Exception", "StopIteration"}:
            bases = ("BaseException",)
        elif exception_matches(name, "Exception"):
            bases = ("Exception",)
        else:
            bases = ("BaseException",)
        init = FunctionDef(
            "__init__",
            params=(
                FunctionParam("self", name),
                FunctionParam("message", "str", default=Literal("")),
            ),
            body=(FieldAssign(Name("self"), "message", Name("message")),),
            return_annotation="NoneType",
        )
        result.append(ClassDef(name, fields=record_fields, methods=(init,), bases=bases))
    result.append(ClassDef("ExceptionRecord", fields=record_fields, bases=("BaseException",)))
    return tuple(result)


def runtime_intrinsic_functions() -> tuple[FunctionDef, ...]:
    """Build runtime intrinsic models used in report mode."""
    return (
        FunctionDef(
            "_print",
            params=(FunctionParam("value", "str"),),
            body=(),
            return_annotation="NoneType",
            external=True,
        ),
        FunctionDef(
            "_time",
            params=(),
            body=(),
            return_annotation="float64",
            external=True,
        ),
    )


def load_semantic_hir_for_report(path: str, *, search_paths: Iterable[str]) -> object:
    """Convert the TypeFlow report `load_semantic_hir_for_report` result into a stable structure."""

    compiled: dict[str, object] = {}
    module = load_semantic_hir(
        path,
        search_paths=list(search_paths),
        compiled=compiled,
        include_entry_declarations=True,
    )
    modules: list[hir.HirModule] = []
    seen: set[str] = set()
    for item in (module, *compiled.values()):
        if not isinstance(item, hir.HirModule):
            continue
        if item.name in seen:
            continue
        seen.add(item.name)
        modules.append(item)
    report_modules = tuple(modules)
    for item in report_modules:
        item.module_metadata.typeflow_report_modules = report_modules
    return module


def report_to_jsonable(
    path: str,
    report: SemanticHIRBatchReport,
    *,
    include_annotation_suggestions: bool = False,
    include_enforcement: bool = False,
    include_diagnostics: bool = False,
    include_lowering_issues: bool = False,
) -> dict[str, object]:
    """Convert the TypeFlow report `report_to_jsonable` result into a stable structure."""

    counts = report.counts()
    entries: list[dict[str, object]] = []
    diagnostic_count = 0
    lowering_issue_count = 0
    for function_report in report.reports:
        entry = function_report.entry
        item: dict[str, object] = {
            "label": entry.label,
            "category": entry.result.category.value,
            "current_type": str(entry.result.current_type),
            "typeflow_type": str(entry.result.typeflow_type),
            "reason": entry.result.reason,
        }
        diagnostics = tuple(function_report.typeflow_result.diagnostics)
        diagnostic_count += len(diagnostics)
        if include_diagnostics:
            item["diagnostics"] = list(diagnostics)
        lowering_issues = function_report.typeflow_result.lowering_issues()
        lowering_issue_count += len(lowering_issues)
        if include_lowering_issues:
            item["lowering_issues"] = [
                {
                    "subject": issue.subject,
                    "message": issue.message,
                    "origin": issue.origin,
                }
                for issue in lowering_issues
            ]
        entries.append(item)
    payload: dict[str, object] = {
        "path": path,
        "ok_count": report.ok_count,
        "failure_count": report.failure_count,
        "counts": {category.value: counts[category] for category in DifferentialCategory},
        "diagnostic_count": diagnostic_count,
        "lowering_issue_count": lowering_issue_count,
        "entries": entries,
        "failures": [
            {
                "label": failure.label,
                "error_type": failure.error_type,
                "message": failure.message,
            }
            for failure in report.failures
        ],
    }
    if include_annotation_suggestions:
        suggestions = [
            {
                "label": suggestion.label,
                "target_attribute": suggestion.target_attribute,
                "current_type": suggestion.current_type,
                "typeflow_type": suggestion.typeflow_type,
                "category": suggestion.category.value,
                "action": suggestion.action,
                "should_apply": suggestion.should_apply,
                "reason": suggestion.reason,
            }
            for suggestion in semantic_hir_return_annotation_suggestions(report)
        ]
        payload["annotation_suggestions"] = suggestions
        payload["annotation_suggestion_counts"] = annotation_suggestion_counts(suggestions)
    if include_enforcement:
        plan = semantic_hir_return_enforcement_plan(report)
        decisions = [
            {
                "label": decision.label,
                "target_attribute": decision.target_attribute,
                "current_type": decision.current_type,
                "typeflow_type": decision.typeflow_type,
                "category": decision.category.value,
                "suggestion_action": decision.suggestion_action,
                "enforcement_status": decision.enforcement_status,
                "is_violation": decision.is_violation,
                "can_apply": decision.can_apply,
                "reason": decision.reason,
            }
            for decision in plan.decisions
        ]
        payload["enforcement"] = {
            "violation_count": plan.violation_count,
            "pending_write_count": plan.pending_write_count,
            "accepted_count": plan.accepted_count,
            "counts": enforcement_counts(decisions),
            "decisions": decisions,
        }
    return payload


def annotation_apply_validation_to_jsonable(
    report: SemanticHIRBatchReport,
    applied_report: SemanticHIRBatchReport,
    *,
    applied_write_count: int,
    iteration_count: int,
    reached_iteration_limit: bool = False,
) -> dict[str, object]:
    """Convert the TypeFlow report annotation apply validation result into a stable structure."""

    applied_counts = applied_report.counts()
    applied_plan = semantic_hir_return_enforcement_plan(applied_report)
    return {
        "valid": (
            applied_report.failure_count == 0
            and applied_plan.violation_count == 0
            and not reached_iteration_limit
        ),
        "applied_write_count": applied_write_count,
        "iteration_count": iteration_count,
        "reached_iteration_limit": reached_iteration_limit,
        "before_pending_write_count": semantic_hir_return_enforcement_plan(
            report
        ).pending_write_count,
        "ok_count": applied_report.ok_count,
        "failure_count": applied_report.failure_count,
        "counts": {category.value: applied_counts[category] for category in DifferentialCategory},
        "enforcement": {
            "violation_count": applied_plan.violation_count,
            "pending_write_count": applied_plan.pending_write_count,
            "accepted_count": applied_plan.accepted_count,
            "counts": enforcement_counts(
                {
                    "enforcement_status": decision.enforcement_status,
                }
                for decision in applied_plan.decisions
            ),
        },
    }


def failure_record_to_jsonable(
    path: str, *, label: str, error_type: str, message: str
) -> dict[str, object]:
    """Convert the TypeFlow report `failure_record_to_jsonable` result into a stable structure."""

    return {
        "path": path,
        "ok_count": 0,
        "failure_count": 1,
        "counts": {category.value: 0 for category in DifferentialCategory},
        "diagnostic_count": 0,
        "lowering_issue_count": 0,
        "entries": [],
        "failures": [
            {
                "label": label,
                "error_type": error_type,
                "message": message,
            }
        ],
    }


def failure_to_jsonable(path: str, exc: Exception) -> dict[str, object]:
    """Convert the TypeFlow report `failure_to_jsonable` result into a stable structure."""

    return failure_record_to_jsonable(
        path, label="<load>", error_type=type(exc).__name__, message=str(exc)
    )


def timeout_to_jsonable(path: str, timeout: float) -> dict[str, object]:
    """Convert the TypeFlow report `timeout_to_jsonable` result into a stable structure."""

    return failure_record_to_jsonable(
        path,
        label="<load>",
        error_type="TimeoutError",
        message=f"semantic HIR report timed out after {timeout:g}s",
    )


def failure_is_allowed_load_failure(report: dict[str, object], allowed_paths: set[str]) -> bool:
    """Convert the TypeFlow report `failure_is_allowed_load_failure` result into a stable structure."""

    if report.get("failure_count", 0) == 0:
        return False
    path = os.path.abspath(str(report["path"]))
    if path not in allowed_paths:
        return False
    failures = object_items(report.get("failures"))
    return bool(failures) and all(
        object_map(failure).get("label") == "<load>" for failure in failures
    )


def expand_cy_paths(paths: Iterable[str]) -> tuple[str, ...]:
    """Convert the TypeFlow report `expand_cy_paths` result into a stable structure."""

    result: list[str] = []
    for path in paths:
        if os.path.isdir(path):
            for dirpath, dirnames, filenames in os.walk(path):
                dirnames[:] = sorted(name for name in dirnames if not name.startswith("."))
                for filename in sorted(filenames):
                    if filename.endswith(".cy"):
                        result.append(os.path.join(dirpath, filename))
            continue
        result.append(path)
    return tuple(result)


def read_path_list(path: str) -> tuple[str, ...]:
    """Convert the TypeFlow report `read_path_list` result into a stable structure."""

    if path == "-":
        lines = sys.stdin.read().splitlines()
    else:
        with open(path) as f:
            lines = f.read().splitlines()
    return tuple(
        line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")
    )


def flatten_path_groups(path_groups: Iterable[Iterable[str]]) -> tuple[str, ...]:
    """Convert the TypeFlow report `flatten_path_groups` result into a stable structure."""

    return tuple(path for group in path_groups for path in group)
