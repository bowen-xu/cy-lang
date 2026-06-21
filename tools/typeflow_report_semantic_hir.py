"""Run TypeFlow report-mode comparisons over semantic Cy HIR files."""

from __future__ import annotations

import argparse
import ast
import json
import multiprocessing
import os
import queue
import sys
import tempfile
import textwrap
from dataclasses import dataclass
from typing import Iterable, Mapping

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir import nodes as hir
from cyc.hir.modules import load_semantic_hir
from typeflow import (
    apply_semantic_hir_enforcement_plan,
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
    semantic_hir_report_return_batch_report,
)
from typeflow.adapters import CyHIRAdapter
from typeflow.cy_bridge import cy_hir_type_from_typeflow_type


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

ANNOTATION_APPLY_VALIDATION_MAX_ITERATIONS = 8


def _builtin_exception_classes() -> tuple[ClassDef, ...]:
    result = []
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


def _runtime_intrinsic_functions() -> tuple[FunctionDef, ...]:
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
    compiled: dict[str, object] = {}
    module = load_semantic_hir(
        path,
        search_paths=list(search_paths),
        compiled=compiled,
        include_entry_declarations=True,
    )
    modules: list[object] = []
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
        item._typeflow_report_modules = report_modules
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
        payload["annotation_suggestion_counts"] = _annotation_suggestion_counts(suggestions)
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
            "counts": _enforcement_counts(decisions),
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
        "before_pending_write_count": semantic_hir_return_enforcement_plan(report).pending_write_count,
        "ok_count": applied_report.ok_count,
        "failure_count": applied_report.failure_count,
        "counts": {category.value: applied_counts[category] for category in DifferentialCategory},
        "enforcement": {
            "violation_count": applied_plan.violation_count,
            "pending_write_count": applied_plan.pending_write_count,
            "accepted_count": applied_plan.accepted_count,
            "counts": _enforcement_counts(
                {
                    "enforcement_status": decision.enforcement_status,
                }
                for decision in applied_plan.decisions
            ),
        },
    }


def failure_record_to_jsonable(path: str, *, label: str, error_type: str, message: str) -> dict[str, object]:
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
    return failure_record_to_jsonable(path, label="<load>", error_type=type(exc).__name__, message=str(exc))


def timeout_to_jsonable(path: str, timeout: float) -> dict[str, object]:
    return failure_record_to_jsonable(
        path,
        label="<load>",
        error_type="TimeoutError",
        message=f"semantic HIR report timed out after {timeout:g}s",
    )


def failure_is_allowed_load_failure(report: dict[str, object], allowed_paths: set[str]) -> bool:
    if report.get("failure_count", 0) == 0:
        return False
    path = os.path.abspath(str(report["path"]))
    if path not in allowed_paths:
        return False
    failures = report.get("failures", ())
    return bool(failures) and all(failure.get("label") == "<load>" for failure in failures)


def expand_cy_paths(paths: Iterable[str]) -> tuple[str, ...]:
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
    if path == "-":
        lines = sys.stdin.read().splitlines()
    else:
        with open(path) as f:
            lines = f.read().splitlines()
    return tuple(line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#"))


def flatten_path_groups(path_groups: Iterable[Iterable[str]]) -> tuple[str, ...]:
    return tuple(path for group in path_groups for path in group)


_EMBEDDED_CY_SOURCE_CALLS = {
    "_load_semantic_hir_source",
    "compile_source",
    "compile_source_to_executable_result",
}

_EMBEDDED_CY_PATH_LOAD_CALLS = {
    "compile_file",
    "load_semantic_hir",
}

_EMBEDDED_CY_STANDALONE_IMPORT_ALLOWLIST = {"time"}


@dataclass(frozen=True)
class EmbeddedCySourceCase:
    lineno: int
    source: str
    root_path: str | None = None
    companions: Mapping[str, str] | None = None


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_assert_raises_context(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    name = _call_name(node.func)
    return name in {"assertRaises", "assertRaisesRegex"}


def _string_expr_value(node: ast.AST, string_vars: Mapping[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return string_vars.get(node.id)
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute) and node.func.attr == "lstrip" and not node.args and not node.keywords:
            value = _string_expr_value(node.func.value, string_vars)
            return value.lstrip() if value is not None else None
        if _call_name(node.func) == "dedent" and len(node.args) == 1 and not node.keywords:
            value = _string_expr_value(node.args[0], string_vars)
            return textwrap.dedent(value) if value is not None else None
    return None


def _path_expr_key(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _path_expr_relpath(node: ast.AST, path_vars: Mapping[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return path_vars.get(node.id)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        value = node.value
        if "\n" in value:
            return None
        basename = os.path.basename(value)
        return value if value.endswith(".cy") or "." not in basename else None
    if isinstance(node, ast.Call) and _call_name(node.func) == "join":
        parts: list[str] = []
        for arg in node.args:
            if isinstance(arg, ast.Name):
                value = path_vars.get(arg.id)
                if value is not None:
                    parts.extend(part for part in value.split(os.sep) if part)
                continue
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                parts.append(arg.value)
        if parts:
            relpath = os.path.join(*parts)
            basename = os.path.basename(relpath)
            return relpath if relpath.endswith(".cy") or "." not in basename else None
    return None


def _has_unmaterialized_cy_import(source: str) -> bool:
    for raw_line in source.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        module_names: list[str] = []
        if line.startswith("from "):
            parts = line.split()
            if len(parts) >= 2:
                module_names.append(parts[1])
        elif line.startswith("import "):
            imported = line.removeprefix("import ").split("#", 1)[0]
            module_names.extend(part.strip().split()[0] for part in imported.split(",") if part.strip())
        for module_name in module_names:
            top_level = module_name.split(".", 1)[0]
            if top_level not in _EMBEDDED_CY_STANDALONE_IMPORT_ALLOWLIST:
                return True
    return False


class _EmbeddedCySourceExtractor(ast.NodeVisitor):
    def __init__(self, *, skip_unsafe_tests: bool = False) -> None:
        self.sources: list[EmbeddedCySourceCase] = []
        self._skip_unsafe_tests = skip_unsafe_tests
        self._unsafe_test_depth = 0
        self._assert_raises_depth = 0
        self._string_vars: dict[str, str] = {}
        self._path_vars: dict[str, str] = {}
        self._path_sources: dict[str, str] = {}
        self._file_alias_scopes: list[dict[str, str]] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        if self._skip_unsafe_tests and node.name.startswith("test_") and "unsafe" in node.name:
            self._unsafe_test_depth += 1
            try:
                for stmt in node.body:
                    self.visit(stmt)
            finally:
                self._unsafe_test_depth -= 1
            return
        self.generic_visit(node)

    def visit_With(self, node: ast.With) -> None:
        if any(_is_assert_raises_context(item.context_expr) for item in node.items):
            self._assert_raises_depth += 1
            try:
                for stmt in node.body:
                    self.visit(stmt)
            finally:
                self._assert_raises_depth -= 1
            return
        scoped_paths = any(
            isinstance(item.context_expr, ast.Call) and _call_name(item.context_expr.func) == "TemporaryDirectory"
            for item in node.items
        )
        previous_path_vars = dict(self._path_vars) if scoped_paths else None
        previous_path_sources = dict(self._path_sources) if scoped_paths else None
        file_aliases: dict[str, str] = {}
        for item in node.items:
            context = item.context_expr
            if not isinstance(context, ast.Call) or _call_name(context.func) != "open":
                continue
            if not context.args:
                continue
            path_key = _path_expr_key(context.args[0])
            if path_key is None:
                continue
            if isinstance(item.optional_vars, ast.Name):
                file_aliases[item.optional_vars.id] = path_key
        self._file_alias_scopes.append(file_aliases)
        try:
            for stmt in node.body:
                self.visit(stmt)
        finally:
            self._file_alias_scopes.pop()
            if previous_path_vars is not None:
                self._path_vars = previous_path_vars
            if previous_path_sources is not None:
                self._path_sources = previous_path_sources

    def visit_Assign(self, node: ast.Assign) -> None:
        value = _string_expr_value(node.value, self._string_vars)
        for target in node.targets:
            if isinstance(target, ast.Name):
                if value is not None:
                    self._string_vars[target.id] = value
                else:
                    self._string_vars.pop(target.id, None)
        relpath = _path_expr_relpath(node.value, self._path_vars)
        for target in node.targets:
            if isinstance(target, ast.Name):
                if relpath is not None:
                    self._path_vars[target.id] = relpath
                else:
                    self._path_vars.pop(target.id, None)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if (
            self._assert_raises_depth == 0
            and self._unsafe_test_depth == 0
            and _call_name(node.func) in _EMBEDDED_CY_SOURCE_CALLS
        ):
            if node.args:
                source_value = _string_expr_value(node.args[0], self._string_vars)
                source = textwrap.dedent(source_value).lstrip() if source_value is not None else ""
                if source:
                    self.sources.append(EmbeddedCySourceCase(node.lineno, source))
        if (
            self._assert_raises_depth == 0
            and self._unsafe_test_depth == 0
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "write"
        ):
            file_obj = node.func.value
            if isinstance(file_obj, ast.Name) and node.args:
                path_key = self._file_path_for_alias(file_obj.id)
                source_value = _string_expr_value(node.args[0], self._string_vars)
                relpath = self._path_vars.get(path_key or "")
                if path_key is not None and relpath is not None and relpath.endswith(".cy") and source_value is not None:
                    self._path_sources[path_key] = source_value
        if (
            self._assert_raises_depth == 0
            and self._unsafe_test_depth == 0
            and _call_name(node.func) in _EMBEDDED_CY_PATH_LOAD_CALLS
        ):
            if node.args:
                path_key = _path_expr_key(node.args[0])
                source_value = self._path_sources.get(path_key or "")
                source = textwrap.dedent(source_value).lstrip() if source_value is not None else ""
                companions = self._companion_sources_for(path_key)
                root_relpath = self._path_vars.get(path_key or "")
                if root_relpath is not None and root_relpath.endswith(".cy") and source and (companions or not _has_unmaterialized_cy_import(source)):
                    self.sources.append(
                        EmbeddedCySourceCase(
                            node.lineno,
                            source,
                            root_path=root_relpath,
                            companions=companions,
                        )
                    )
        self.generic_visit(node)

    def _file_path_for_alias(self, alias: str) -> str | None:
        for scope in reversed(self._file_alias_scopes):
            path = scope.get(alias)
            if path is not None:
                return path
        return None

    def _companion_sources_for(self, root_key: str | None) -> dict[str, str]:
        companions: dict[str, str] = {}
        for path_key, source in self._path_sources.items():
            if path_key == root_key:
                continue
            relpath = self._path_vars.get(path_key)
            if relpath is None:
                continue
            if not relpath.endswith(".cy"):
                continue
            companions[relpath] = textwrap.dedent(source).lstrip()
        return companions


def extract_embedded_cy_source_cases_from_python_test(
    path: str,
    *,
    skip_unsafe_tests: bool = False,
) -> tuple[EmbeddedCySourceCase, ...]:
    with open(path) as f:
        tree = ast.parse(f.read(), filename=path)
    extractor = _EmbeddedCySourceExtractor(skip_unsafe_tests=skip_unsafe_tests)
    extractor.visit(tree)
    return tuple(extractor.sources)


def extract_embedded_cy_sources_from_python_test(
    path: str,
    *,
    skip_unsafe_tests: bool = False,
) -> tuple[tuple[int, str], ...]:
    return tuple(
        (case.lineno, case.source)
        for case in extract_embedded_cy_source_cases_from_python_test(path, skip_unsafe_tests=skip_unsafe_tests)
    )


def expand_python_test_corpus_paths(paths: Iterable[str]) -> tuple[str, ...]:
    result: list[str] = []
    for path in paths:
        abs_path = os.path.abspath(path)
        if os.path.isdir(abs_path):
            for root, dirs, filenames in os.walk(abs_path):
                dirs[:] = sorted(dirname for dirname in dirs if dirname != "__pycache__")
                for filename in sorted(filenames):
                    if filename.endswith(".py"):
                        result.append(os.path.join(root, filename))
            continue
        result.append(abs_path)
    return tuple(result)


def materialize_embedded_cy_sources(
    paths: Iterable[str],
    root: str,
    *,
    skip_unsafe_tests: bool = False,
) -> tuple[str, ...]:
    result: list[str] = []
    for abs_path in expand_python_test_corpus_paths(paths):
        rel = os.path.relpath(abs_path, ROOT)
        if rel == os.pardir or rel.startswith(os.pardir + os.sep):
            rel = os.path.basename(abs_path)
        stem = os.path.splitext(rel.replace(os.sep, "__"))[0]
        for index, case in enumerate(
            extract_embedded_cy_source_cases_from_python_test(
                abs_path,
                skip_unsafe_tests=skip_unsafe_tests,
            ),
            1,
        ):
            if case.root_path is None and not case.companions:
                out_path = os.path.join(root, f"{stem}__L{case.lineno}__{index}.cy")
                with open(out_path, "w") as f:
                    f.write(case.source)
                result.append(out_path)
                continue
            case_root = os.path.join(root, f"{stem}__L{case.lineno}__{index}")
            root_relpath = case.root_path or "case.cy"
            out_path = os.path.join(case_root, root_relpath)
            os.makedirs(os.path.dirname(out_path), exist_ok=True)
            for relpath, source in sorted((case.companions or {}).items()):
                companion_path = os.path.join(case_root, relpath)
                os.makedirs(os.path.dirname(companion_path), exist_ok=True)
                with open(companion_path, "w") as f:
                    f.write(source)
            with open(out_path, "w") as f:
                f.write(case.source)
            result.append(out_path)
    return tuple(result)


def _print_text_report(path: str, report: SemanticHIRBatchReport) -> None:
    counts = report.counts()
    print(f"{path}: ok={report.ok_count} failures={report.failure_count}")
    print("  " + " ".join(f"{category.value}={counts[category]}" for category in DifferentialCategory))
    for entry in report.differential_report.entries:
        if entry.result.category == DifferentialCategory.SAME:
            continue
        print(
            "  "
            f"{entry.label}: {entry.result.category.value} "
            f"current={entry.result.current_type} typeflow={entry.result.typeflow_type}"
        )
    for failure in report.failures:
        print(f"  {failure.label}: {failure.error_type}: {failure.message}")


def _print_jsonable_text_report(report: dict[str, object]) -> None:
    suffix = " allowed-load-failure" if report.get("failure_allowed") else ""
    print(f"{report['path']}: ok={report['ok_count']} failures={report['failure_count']}{suffix}")
    counts = report.get("counts", {})
    print("  " + " ".join(f"{category.value}={counts.get(category.value, 0)}" for category in DifferentialCategory))
    for entry in report.get("entries", ()):
        if entry["category"] == DifferentialCategory.SAME.value:
            continue
        print(
            "  "
            f"{entry['label']}: {entry['category']} "
            f"current={entry['current_type']} typeflow={entry['typeflow_type']}"
        )
    for failure in report.get("failures", ()):
        print(f"  {failure['label']}: {failure['error_type']}: {failure['message']}")


def _empty_category_counts() -> dict[str, int]:
    return {category.value: 0 for category in DifferentialCategory}


def _empty_annotation_suggestion_counts() -> dict[str, int]:
    return {action: 0 for action in _ANNOTATION_SUGGESTION_ACTIONS}


def _empty_enforcement_counts() -> dict[str, int]:
    return {status: 0 for status in _ENFORCEMENT_STATUSES}


def _annotation_suggestion_counts(suggestions: Iterable[object]) -> dict[str, int]:
    counts = _empty_annotation_suggestion_counts()
    for suggestion in suggestions:
        if not isinstance(suggestion, dict):
            continue
        action = str(suggestion.get("action", ""))
        if action not in counts:
            counts[action] = 0
        counts[action] += 1
    return counts


def _enforcement_counts(decisions: Iterable[object]) -> dict[str, int]:
    counts = _empty_enforcement_counts()
    for decision in decisions:
        if not isinstance(decision, dict):
            continue
        status = str(decision.get("enforcement_status", ""))
        if status not in counts:
            counts[status] = 0
        counts[status] += 1
    return counts


def _has_non_unchanged_annotation_suggestion(report: dict[str, object]) -> bool:
    for suggestion in report.get("annotation_suggestions", ()):
        if isinstance(suggestion, dict) and suggestion.get("action") != "unchanged":
            return True
    return False


def _has_enforcement_violation(report: dict[str, object]) -> bool:
    enforcement = report.get("enforcement")
    if not isinstance(enforcement, dict):
        return False
    return int(enforcement.get("violation_count", 0)) > 0


def _has_annotation_apply_validation_failure(report: dict[str, object]) -> bool:
    validation = report.get("annotation_apply_validation")
    if not isinstance(validation, dict):
        return False
    return not bool(validation.get("valid", False))


def _new_summary_report() -> dict[str, object]:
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


def _add_to_summary_report(summary: dict[str, object], report: dict[str, object]) -> None:
    summary["path_count"] = int(summary["path_count"]) + 1
    summary["ok_count"] = int(summary["ok_count"]) + int(report.get("ok_count", 0))
    summary["failure_count"] = int(summary["failure_count"]) + int(report.get("failure_count", 0))
    summary["diagnostic_count"] = int(summary["diagnostic_count"]) + int(report.get("diagnostic_count", 0))
    summary["lowering_issue_count"] = int(summary["lowering_issue_count"]) + int(report.get("lowering_issue_count", 0))
    if report.get("failure_allowed"):
        summary["allowed_load_failure_count"] = int(summary["allowed_load_failure_count"]) + 1
    summary_counts = summary["counts"]
    if not isinstance(summary_counts, dict):
        raise TypeError("summary counts must be a dict")
    report_counts = report.get("counts", {})
    if not isinstance(report_counts, dict):
        report_counts = {}
    for category in DifferentialCategory:
        key = category.value
        summary_counts[key] = int(summary_counts.get(key, 0)) + int(report_counts.get(key, 0))
    suggestion_counts = summary["annotation_suggestion_counts"]
    if not isinstance(suggestion_counts, dict):
        raise TypeError("summary annotation suggestion counts must be a dict")
    report_suggestion_counts = report.get("annotation_suggestion_counts", {})
    if not isinstance(report_suggestion_counts, dict):
        report_suggestion_counts = {}
    for action in _ANNOTATION_SUGGESTION_ACTIONS:
        suggestion_counts[action] = int(suggestion_counts.get(action, 0)) + int(report_suggestion_counts.get(action, 0))
    for action, count in report_suggestion_counts.items():
        if action in _ANNOTATION_SUGGESTION_ACTIONS:
            continue
        suggestion_counts[action] = int(suggestion_counts.get(action, 0)) + int(count)
    summary_enforcement = summary["enforcement"]
    if not isinstance(summary_enforcement, dict):
        raise TypeError("summary enforcement must be a dict")
    report_enforcement = report.get("enforcement", {})
    if isinstance(report_enforcement, dict):
        summary_enforcement["violation_count"] = int(summary_enforcement.get("violation_count", 0)) + int(
            report_enforcement.get("violation_count", 0)
        )
        summary_enforcement["pending_write_count"] = int(summary_enforcement.get("pending_write_count", 0)) + int(
            report_enforcement.get("pending_write_count", 0)
        )
        summary_enforcement["accepted_count"] = int(summary_enforcement.get("accepted_count", 0)) + int(
            report_enforcement.get("accepted_count", 0)
        )
        enforcement_counts = summary_enforcement.get("counts")
        if not isinstance(enforcement_counts, dict):
            raise TypeError("summary enforcement counts must be a dict")
        report_enforcement_counts = report_enforcement.get("counts", {})
        if isinstance(report_enforcement_counts, dict):
            for status in _ENFORCEMENT_STATUSES:
                enforcement_counts[status] = int(enforcement_counts.get(status, 0)) + int(
                    report_enforcement_counts.get(status, 0)
                )
            for status, count in report_enforcement_counts.items():
                if status in _ENFORCEMENT_STATUSES:
                    continue
                enforcement_counts[status] = int(enforcement_counts.get(status, 0)) + int(count)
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
        raise TypeError("summary entries, diagnostics, lowering issues, failures, and annotation suggestions must be lists")
    path = str(report.get("path", ""))
    for entry in report.get("entries", ()):
        if not isinstance(entry, dict) or entry.get("category") == DifferentialCategory.SAME.value:
            pass
        else:
            entries.append({"path": path, **entry})
        label = str(entry.get("label", ""))
        for diagnostic in entry.get("diagnostics", ()):
            diagnostics.append({"path": path, "label": label, "message": diagnostic})
        for issue in entry.get("lowering_issues", ()):
            if not isinstance(issue, dict):
                continue
            lowering_issues.append({"path": path, "label": label, **issue})
    for failure in report.get("failures", ()):
        if not isinstance(failure, dict):
            continue
        failures.append({"path": path, **failure})
    for suggestion in report.get("annotation_suggestions", ()):
        if not isinstance(suggestion, dict) or suggestion.get("action") == "unchanged":
            continue
        suggestions.append({"path": path, **suggestion})
    if isinstance(report_enforcement, dict):
        decisions = summary_enforcement.get("decisions")
        if not isinstance(decisions, list):
            raise TypeError("summary enforcement decisions must be a list")
        for decision in report_enforcement.get("decisions", ()):
            if not isinstance(decision, dict) or not decision.get("is_violation"):
                continue
            decisions.append({"path": path, **decision})
    summary_validation = summary.get("annotation_apply_validation")
    report_validation = report.get("annotation_apply_validation")
    if isinstance(summary_validation, dict) and isinstance(report_validation, dict):
        summary_validation["path_count"] = int(summary_validation.get("path_count", 0)) + 1
        if report_validation.get("valid"):
            summary_validation["valid_path_count"] = int(summary_validation.get("valid_path_count", 0)) + 1
        else:
            summary_validation["invalid_path_count"] = int(summary_validation.get("invalid_path_count", 0)) + 1
            invalid = summary_validation.get("invalid")
            if isinstance(invalid, list):
                invalid.append({"path": path, **report_validation})
        summary_validation["applied_write_count"] = int(summary_validation.get("applied_write_count", 0)) + int(
            report_validation.get("applied_write_count", 0)
        )
        summary_validation["iteration_count"] = int(summary_validation.get("iteration_count", 0)) + int(
            report_validation.get("iteration_count", 0)
        )
        if report_validation.get("reached_iteration_limit"):
            summary_validation["reached_iteration_limit_count"] = int(
                summary_validation.get("reached_iteration_limit_count", 0)
            ) + 1
        summary_validation["before_pending_write_count"] = int(
            summary_validation.get("before_pending_write_count", 0)
        ) + int(report_validation.get("before_pending_write_count", 0))
        summary_validation["failure_count"] = int(summary_validation.get("failure_count", 0)) + int(
            report_validation.get("failure_count", 0)
        )
        report_validation_enforcement = report_validation.get("enforcement", {})
        if isinstance(report_validation_enforcement, dict):
            summary_validation["violation_count"] = int(summary_validation.get("violation_count", 0)) + int(
                report_validation_enforcement.get("violation_count", 0)
            )
            summary_validation["pending_write_count"] = int(summary_validation.get("pending_write_count", 0)) + int(
                report_validation_enforcement.get("pending_write_count", 0)
            )
            summary_validation["accepted_count"] = int(summary_validation.get("accepted_count", 0)) + int(
                report_validation_enforcement.get("accepted_count", 0)
            )
            validation_counts = summary_validation.get("counts")
            report_validation_counts = report_validation_enforcement.get("counts", {})
            if isinstance(validation_counts, dict) and isinstance(report_validation_counts, dict):
                for status in _ENFORCEMENT_STATUSES:
                    validation_counts[status] = int(validation_counts.get(status, 0)) + int(
                        report_validation_counts.get(status, 0)
                    )


def _print_summary_report(summary: dict[str, object]) -> None:
    print(
        "summary: "
        f"files={summary['path_count']} ok={summary['ok_count']} "
        f"failures={summary['failure_count']} "
        f"allowed_load_failures={summary['allowed_load_failure_count']} "
        f"diagnostics={summary['diagnostic_count']} "
        f"lowering_issues={summary['lowering_issue_count']}"
    )
    counts = summary.get("counts", {})
    if not isinstance(counts, dict):
        counts = {}
    print("  " + " ".join(f"{category.value}={counts.get(category.value, 0)}" for category in DifferentialCategory))
    suggestion_counts = summary.get("annotation_suggestion_counts", {})
    if isinstance(suggestion_counts, dict) and any(int(value) for value in suggestion_counts.values()):
        print(
            "  annotation_suggestions "
            + " ".join(f"{action}={suggestion_counts.get(action, 0)}" for action in _ANNOTATION_SUGGESTION_ACTIONS)
        )
    enforcement = summary.get("enforcement", {})
    if isinstance(enforcement, dict) and (
        int(enforcement.get("violation_count", 0)) or int(enforcement.get("accepted_count", 0))
    ):
        counts = enforcement.get("counts", {})
        if not isinstance(counts, dict):
            counts = {}
        print(
            "  enforcement "
            f"violations={enforcement.get('violation_count', 0)} "
            + " ".join(f"{status}={counts.get(status, 0)}" for status in _ENFORCEMENT_STATUSES)
        )
    validation = summary.get("annotation_apply_validation")
    if isinstance(validation, dict) and int(validation.get("path_count", 0)):
        counts = validation.get("counts", {})
        if not isinstance(counts, dict):
            counts = {}
        print(
            "  annotation_apply_validation "
            f"paths={validation.get('path_count', 0)} "
            f"valid={validation.get('valid_path_count', 0)} "
            f"invalid={validation.get('invalid_path_count', 0)} "
            f"applied_writes={validation.get('applied_write_count', 0)} "
            f"iterations={validation.get('iteration_count', 0)} "
            f"iteration_limit={validation.get('reached_iteration_limit_count', 0)} "
            f"before_pending={validation.get('before_pending_write_count', 0)} "
            f"after_violations={validation.get('violation_count', 0)} "
            + " ".join(f"after_{status}={counts.get(status, 0)}" for status in _ENFORCEMENT_STATUSES)
        )
    for entry in summary.get("entries", ()):
        if not isinstance(entry, dict):
            continue
        print(
            "  "
            f"{entry['path']} {entry['label']}: {entry['category']} "
            f"current={entry['current_type']} typeflow={entry['typeflow_type']}"
        )
    for failure in summary.get("failures", ()):
        if not isinstance(failure, dict):
            continue
        print(f"  {failure['path']} {failure['label']}: {failure['error_type']}: {failure['message']}")
    for diagnostic in summary.get("diagnostics", ()):
        if not isinstance(diagnostic, dict):
            continue
        print(f"  diagnostic {diagnostic['path']} {diagnostic['label']}: {diagnostic['message']}")
    for issue in summary.get("lowering_issues", ()):
        if not isinstance(issue, dict):
            continue
        print(
            "  lowering "
            f"{issue['path']} {issue['label']} {issue['subject']}: {issue['message']}"
        )
    for suggestion in summary.get("annotation_suggestions", ()):
        if not isinstance(suggestion, dict):
            continue
        print(
            "  annotation "
            f"{suggestion['path']} {suggestion['label']}: {suggestion['action']} "
            f"current={suggestion['current_type']} typeflow={suggestion['typeflow_type']}"
        )
    if isinstance(enforcement, dict):
        for decision in enforcement.get("decisions", ()):
            if not isinstance(decision, dict):
                continue
            print(
                "  enforcement "
                f"{decision['path']} {decision['label']}: {decision['enforcement_status']} "
                f"current={decision['current_type']} typeflow={decision['typeflow_type']}"
            )


def analyze_path_to_jsonable(
    path: str,
    *,
    search_paths: Iterable[str],
    functions: Iterable[str] | None = None,
    include_imported: bool = True,
    include_all_return_sites: bool = False,
    strict: bool = False,
    include_annotation_suggestions: bool = False,
    include_enforcement: bool = False,
    include_diagnostics: bool = False,
    include_lowering_issues: bool = False,
    validate_annotation_apply: bool = False,
) -> dict[str, object]:
    module = load_semantic_hir_for_report(path, search_paths=search_paths)
    adapter = CyHIRAdapter()
    builtin_classes = _builtin_exception_classes()
    builtin_functions = _runtime_intrinsic_functions()
    report = semantic_hir_report_return_batch_report(
        module,
        adapter=adapter,
        function_names=functions,
        include_imported=include_imported,
        builtin_classes=builtin_classes,
        builtin_functions=builtin_functions,
        continue_on_error=not strict,
        include_all_return_sites=include_all_return_sites,
    )
    payload = report_to_jsonable(
        path,
        report,
        include_annotation_suggestions=include_annotation_suggestions,
        include_enforcement=include_enforcement,
        include_diagnostics=include_diagnostics,
        include_lowering_issues=include_lowering_issues,
    )
    if validate_annotation_apply:
        applied_total = 0
        iteration_count = 0
        applied_report = report
        reached_iteration_limit = False
        for _ in range(ANNOTATION_APPLY_VALIDATION_MAX_ITERATIONS):
            plan = semantic_hir_return_enforcement_plan(applied_report)
            applied = apply_semantic_hir_enforcement_plan(
                plan,
                type_factory=cy_hir_type_from_typeflow_type,
            )
            if applied == 0:
                break
            iteration_count += 1
            applied_total += applied
            applied_report = semantic_hir_report_return_batch_report(
                module,
                adapter=adapter,
                function_names=functions,
                include_imported=include_imported,
                builtin_classes=builtin_classes,
                builtin_functions=builtin_functions,
                continue_on_error=not strict,
                include_all_return_sites=include_all_return_sites,
            )
        else:
            reached_iteration_limit = True
        payload["annotation_apply_validation"] = annotation_apply_validation_to_jsonable(
            report,
            applied_report,
            applied_write_count=applied_total,
            iteration_count=iteration_count,
            reached_iteration_limit=reached_iteration_limit,
        )
    return payload


def _analyze_path_worker(
    out: multiprocessing.Queue,
    path: str,
    search_paths: tuple[str, ...],
    functions: tuple[str, ...] | None,
    include_imported: bool,
    include_all_return_sites: bool,
    strict: bool,
    include_annotation_suggestions: bool,
    include_enforcement: bool,
    include_diagnostics: bool,
    include_lowering_issues: bool,
    validate_annotation_apply: bool,
) -> None:
    try:
        out.put(
            analyze_path_to_jsonable(
                path,
                search_paths=search_paths,
                functions=functions,
                include_imported=include_imported,
                include_all_return_sites=include_all_return_sites,
                strict=strict,
                include_annotation_suggestions=include_annotation_suggestions,
                include_enforcement=include_enforcement,
                include_diagnostics=include_diagnostics,
                include_lowering_issues=include_lowering_issues,
                validate_annotation_apply=validate_annotation_apply,
            )
        )
    except Exception as exc:
        out.put(failure_to_jsonable(path, exc))


def _close_worker_queue(out: multiprocessing.Queue) -> None:
    try:
        out.close()
        out.join_thread()
    except Exception:
        pass


def _terminate_worker_process(proc: multiprocessing.Process, *, grace_seconds: float = 1.0) -> None:
    if proc.is_alive():
        proc.terminate()
        proc.join(grace_seconds)
    if proc.is_alive():
        proc.kill()
        proc.join(grace_seconds)


def analyze_path_to_jsonable_with_timeout(
    path: str,
    *,
    search_paths: Iterable[str],
    functions: Iterable[str] | None = None,
    include_imported: bool = True,
    include_all_return_sites: bool = False,
    strict: bool = False,
    timeout: float | None = None,
    include_annotation_suggestions: bool = False,
    include_enforcement: bool = False,
    include_diagnostics: bool = False,
    include_lowering_issues: bool = False,
    validate_annotation_apply: bool = False,
) -> dict[str, object]:
    if timeout is None:
        return analyze_path_to_jsonable(
            path,
            search_paths=search_paths,
            functions=functions,
            include_imported=include_imported,
            include_all_return_sites=include_all_return_sites,
            strict=strict,
            include_annotation_suggestions=include_annotation_suggestions,
            include_enforcement=include_enforcement,
            include_diagnostics=include_diagnostics,
            include_lowering_issues=include_lowering_issues,
            validate_annotation_apply=validate_annotation_apply,
        )
    if timeout <= 0:
        return timeout_to_jsonable(path, timeout)
    ctx = multiprocessing.get_context("spawn")
    out = ctx.Queue()
    proc = ctx.Process(
        target=_analyze_path_worker,
        args=(
            out,
            path,
            tuple(search_paths),
            tuple(functions) if functions is not None else None,
            include_imported,
            include_all_return_sites,
            strict,
            include_annotation_suggestions,
            include_enforcement,
            include_diagnostics,
            include_lowering_issues,
            validate_annotation_apply,
        ),
    )
    proc.start()
    proc.join(timeout)
    if proc.is_alive():
        _terminate_worker_process(proc)
        _close_worker_queue(out)
        return timeout_to_jsonable(path, timeout)
    try:
        return out.get_nowait()
    except queue.Empty:
        return failure_record_to_jsonable(
            path,
            label="<load>",
            error_type="RuntimeError",
            message=f"semantic HIR report worker exited with code {proc.exitcode} without a report",
        )
    finally:
        _close_worker_queue(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="Cy source files or directories to load through semantic HIR")
    parser.add_argument(
        "--paths-from",
        action="append",
        default=[],
        help="Read Cy source paths from a newline-delimited file, or '-' for stdin. May be repeated.",
    )
    parser.add_argument(
        "--python-test-corpus",
        action="append",
        nargs="+",
        default=[],
        metavar="PATH",
        help=(
            "Extract positive embedded Cy source strings from Python test files or directories. "
            "May be repeated; calls inside unittest assertRaises/assertRaisesRegex blocks are skipped."
        ),
    )
    parser.add_argument(
        "--skip-unsafe-python-tests",
        action="store_true",
        help=(
            "When extracting --python-test-corpus, skip embedded Cy sources inside Python "
            "test functions whose name contains 'unsafe'. This is intended for strict "
            "lowering-readiness gates, not for complete corpus enumeration."
        ),
    )
    parser.add_argument("--offset", type=int, default=0, help="Skip the first N expanded Cy source paths before applying --limit.")
    parser.add_argument("--limit", type=int, help="Only analyze the first N expanded Cy source paths after --offset.")
    parser.add_argument(
        "--per-file-timeout",
        type=float,
        help="Run each file in an isolated worker and record a failure if it exceeds N seconds.",
    )
    parser.add_argument(
        "--search-path",
        action="append",
        default=[],
        help="Additional import search path. The repository root is always included.",
    )
    parser.add_argument(
        "--function",
        action="append",
        dest="functions",
        help="Function name or module-qualified function label to compare. May be repeated.",
    )
    parser.add_argument(
        "--no-imports",
        action="store_true",
        help="Only report functions declared by the root module, not imported semantic HIR modules.",
    )
    parser.add_argument(
        "--all-return-sites",
        action="store_true",
        help=(
            "Compare every resolved return expression in each selected function. "
            "By default, report mode preserves the historical last-return selection."
        ),
    )
    parser.add_argument("--strict", action="store_true", help="Abort on the first TypeFlow report failure.")
    parser.add_argument("--json", action="store_true", help="Emit a machine-readable JSON report.")
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help=(
            "Emit only aggregate counts plus non-same entries and failures. "
            "With --json, emits a single aggregate object instead of per-file reports."
        ),
    )
    parser.add_argument(
        "--suggest-annotations",
        action="store_true",
        help=(
            "Include TypeFlow-to-HIR annotation write-back suggestions in JSON output "
            "and non-unchanged suggestions in summary output. This does not mutate HIR."
        ),
    )
    parser.add_argument(
        "--fail-on-annotation-suggestion",
        action="store_true",
        help=(
            "Exit non-zero if --suggest-annotations finds any non-unchanged "
            "annotation suggestion."
        ),
    )
    parser.add_argument(
        "--enforce-annotations",
        action="store_true",
        help=(
            "Audit selected HIR return resolved_type entries as if TypeFlow were authoritative. "
            "This emits enforcement decisions and exits non-zero on any pending write, manual review, "
            "current-more-precise result, or blocked result. It does not mutate HIR."
        ),
    )
    parser.add_argument(
        "--validate-annotation-apply",
        action="store_true",
        help=(
            "Apply pending TypeFlow-more-precise return annotations to the in-memory semantic HIR, "
            "then re-run the report to verify the applied annotations converge to accepted results. "
            "This does not write source files."
        ),
    )
    parser.add_argument(
        "--fail-on-annotation-apply-validation",
        action="store_true",
        help="Exit non-zero if --validate-annotation-apply does not converge to accepted results.",
    )
    parser.add_argument(
        "--include-typeflow-diagnostics",
        action="store_true",
        help="Include TypeFlow diagnostics in JSON output and summary aggregation.",
    )
    parser.add_argument(
        "--include-lowering-issues",
        action="store_true",
        help="Include TypeFlow lowering-readiness issues in JSON output and summary aggregation.",
    )
    parser.add_argument("--fail-on-typeflow-diagnostic", action="store_true", help="Exit non-zero if TypeFlow emits any diagnostic.")
    parser.add_argument("--fail-on-lowering-issue", action="store_true", help="Exit non-zero if TypeFlow reports any lowering-readiness issue.")
    parser.add_argument("--fail-on-bug", action="store_true", help="Exit non-zero if any comparison is classified as bug.")
    parser.add_argument("--fail-on-failure", action="store_true", help="Exit non-zero if any function report fails.")
    parser.add_argument(
        "--allow-load-failure",
        action="append",
        default=[],
        metavar="PATH",
        help=(
            "Treat load-stage failures for PATH as expected for --fail-on-failure. "
            "Function-level TypeFlow report failures for the same path still fail."
        ),
    )
    args = parser.parse_args(argv)

    requested_paths = list(args.paths)
    for path_list in args.paths_from:
        requested_paths.extend(read_path_list(path_list))
    tempdirs: list[tempfile.TemporaryDirectory[str]] = []
    if args.python_test_corpus:
        tempdir = tempfile.TemporaryDirectory(prefix="typeflow_embedded_cy_")
        tempdirs.append(tempdir)
        requested_paths.extend(
            materialize_embedded_cy_sources(
                flatten_path_groups(args.python_test_corpus),
                tempdir.name,
                skip_unsafe_tests=args.skip_unsafe_python_tests,
            )
        )
    paths = expand_cy_paths(requested_paths)
    if args.offset < 0:
        parser.error("--offset must be non-negative")
    if args.offset:
        paths = paths[args.offset :]
    if args.limit is not None:
        if args.limit < 0:
            parser.error("--limit must be non-negative")
        paths = paths[:args.limit]
    if not paths:
        parser.error("at least one Cy source path, directory, or --paths-from entry is required")

    allowed_load_failure_paths = {os.path.abspath(path) for path in args.allow_load_failure}
    json_reports = []
    summary_report = _new_summary_report() if args.summary_only else None
    saw_bug = False
    saw_failure = False
    saw_annotation_suggestion = False
    saw_enforcement_violation = False
    saw_diagnostic = False
    saw_lowering_issue = False
    saw_annotation_apply_validation_failure = False
    for path in paths:
        abs_path = os.path.abspath(path)
        search_paths = [os.path.dirname(abs_path), ROOT, *args.search_path]
        try:
            report_json = analyze_path_to_jsonable_with_timeout(
                abs_path,
                search_paths=search_paths,
                functions=args.functions,
                include_imported=not args.no_imports,
                include_all_return_sites=args.all_return_sites,
                strict=args.strict,
                timeout=args.per_file_timeout,
                include_annotation_suggestions=args.suggest_annotations,
                include_enforcement=args.enforce_annotations,
                include_diagnostics=args.include_typeflow_diagnostics or args.fail_on_typeflow_diagnostic,
                include_lowering_issues=args.include_lowering_issues or args.fail_on_lowering_issue,
                validate_annotation_apply=args.validate_annotation_apply,
            )
        except Exception as exc:
            if args.strict:
                raise
            report_json = failure_to_jsonable(abs_path, exc)
        counts = report_json["counts"]
        report_json["failure_allowed"] = failure_is_allowed_load_failure(report_json, allowed_load_failure_paths)
        saw_bug = saw_bug or counts[DifferentialCategory.BUG.value] > 0
        saw_failure = saw_failure or (report_json["failure_count"] > 0 and not report_json["failure_allowed"])
        saw_annotation_suggestion = saw_annotation_suggestion or _has_non_unchanged_annotation_suggestion(report_json)
        saw_enforcement_violation = saw_enforcement_violation or _has_enforcement_violation(report_json)
        saw_diagnostic = saw_diagnostic or int(report_json.get("diagnostic_count", 0)) > 0
        saw_lowering_issue = saw_lowering_issue or int(report_json.get("lowering_issue_count", 0)) > 0
        saw_annotation_apply_validation_failure = (
            saw_annotation_apply_validation_failure or _has_annotation_apply_validation_failure(report_json)
        )
        if summary_report is not None:
            _add_to_summary_report(summary_report, report_json)
        elif args.json:
            json_reports.append(report_json)
        else:
            _print_jsonable_text_report(report_json)

    if summary_report is not None:
        if args.json:
            print(json.dumps(summary_report, indent=2, sort_keys=True))
        else:
            _print_summary_report(summary_report)
    elif args.json:
        print(json.dumps(json_reports, indent=2, sort_keys=True))
    for tempdir in tempdirs:
        tempdir.cleanup()
    if args.fail_on_bug and saw_bug:
        return 1
    if args.fail_on_failure and saw_failure:
        return 1
    if args.fail_on_annotation_suggestion and saw_annotation_suggestion:
        return 1
    if args.enforce_annotations and saw_enforcement_violation:
        return 1
    if args.fail_on_typeflow_diagnostic and saw_diagnostic:
        return 1
    if args.fail_on_lowering_issue and saw_lowering_issue:
        return 1
    if args.fail_on_annotation_apply_validation and saw_annotation_apply_validation_failure:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
