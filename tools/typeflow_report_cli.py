"""Run TypeFlow report-mode comparisons over semantic Cy HIR files."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass

from cyc.hir.modules import ModuleLoadError
from tools.json_contracts import int_value, object_map
from tools.typeflow_report_analysis import analyze_path_to_jsonable_with_timeout
from tools.typeflow_report_core import (
    expand_cy_paths,
    failure_is_allowed_load_failure,
    failure_to_jsonable,
    flatten_path_groups,
    read_path_list,
)
from tools.typeflow_report_embedded import materialize_embedded_cy_sources
from tools.typeflow_report_summary import (
    add_to_summary_report,
    has_annotation_apply_validation_failure,
    has_enforcement_violation,
    has_non_unchanged_annotation_suggestion,
    new_summary_report,
    print_jsonable_text_report,
    print_summary_report,
)
from typeflow import DifferentialCategory

__all__: list[str] = []


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass(slots=True)
class _ReportExecution:
    """保存逐路径 TypeFlow report 执行结果与 fail gate 状态。"""

    json_reports: list[dict[str, object]]
    summary_report: dict[str, object] | None
    saw_bug: bool
    saw_failure: bool
    saw_annotation_suggestion: bool
    saw_enforcement_violation: bool
    saw_diagnostic: bool
    saw_lowering_issue: bool
    saw_annotation_apply_validation_failure: bool


def _execute_reports(
    args: argparse.Namespace,
    paths: Sequence[str],
    allowed_load_failure_paths: set[str],
) -> _ReportExecution:
    """分析选定路径并聚合 report 与退出门禁状态。"""

    json_reports: list[dict[str, object]] = []
    summary_report = new_summary_report() if args.summary_only else None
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
                include_diagnostics=args.include_typeflow_diagnostics
                or args.fail_on_typeflow_diagnostic,
                include_lowering_issues=args.include_lowering_issues
                or args.fail_on_lowering_issue,
                validate_annotation_apply=args.validate_annotation_apply,
            )
        except (
            AttributeError,
            KeyError,
            ModuleLoadError,
            OSError,
            RuntimeError,
            SyntaxError,
            TypeError,
            ValueError,
        ) as exc:
            if args.strict:
                raise
            report_json = failure_to_jsonable(abs_path, exc)
        counts = object_map(report_json.get("counts"))
        report_json["failure_allowed"] = failure_is_allowed_load_failure(
            report_json, allowed_load_failure_paths
        )
        saw_bug = saw_bug or int_value(counts.get(DifferentialCategory.BUG.value)) > 0
        saw_failure = saw_failure or (
            int_value(report_json.get("failure_count")) > 0
            and report_json.get("failure_allowed") is not True
        )
        saw_annotation_suggestion = (
            saw_annotation_suggestion
            or has_non_unchanged_annotation_suggestion(report_json)
        )
        saw_enforcement_violation = saw_enforcement_violation or has_enforcement_violation(
            report_json
        )
        saw_diagnostic = saw_diagnostic or int_value(report_json.get("diagnostic_count")) > 0
        saw_lowering_issue = saw_lowering_issue or int_value(
            report_json.get("lowering_issue_count")
        ) > 0
        saw_annotation_apply_validation_failure = (
            saw_annotation_apply_validation_failure
            or has_annotation_apply_validation_failure(report_json)
        )
        if summary_report is not None:
            add_to_summary_report(summary_report, report_json)
        elif args.json:
            json_reports.append(report_json)
        else:
            print_jsonable_text_report(report_json)
    return _ReportExecution(
        json_reports=json_reports,
        summary_report=summary_report,
        saw_bug=saw_bug,
        saw_failure=saw_failure,
        saw_annotation_suggestion=saw_annotation_suggestion,
        saw_enforcement_violation=saw_enforcement_violation,
        saw_diagnostic=saw_diagnostic,
        saw_lowering_issue=saw_lowering_issue,
        saw_annotation_apply_validation_failure=saw_annotation_apply_validation_failure,
    )


def main(argv: list[str] | None = None) -> int:
    """执行命令行入口。

    Returns:
        进程退出码。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "paths",
        nargs="*",
        help="Cy source files or directories to load through semantic HIR",
    )
    parser.add_argument(
        "--paths-from",
        action="append",
        default=[],
        help=(
            "Read Cy source paths from a newline-delimited file, or '-' for stdin. May be repeated."
        ),
    )
    parser.add_argument(
        "--python-test-corpus",
        action="append",
        nargs="+",
        default=[],
        metavar="PATH",
        help=(
            "Extract positive embedded Cy source strings from Python test files or directories. "
            "May be repeated; calls inside unittest assertRaises/assertRaisesRegex "
            "blocks are skipped."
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
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Skip the first N expanded Cy source paths before applying --limit.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        help="Only analyze the first N expanded Cy source paths after --offset.",
    )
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
        help=(
            "Only report functions declared by the root module, not imported semantic HIR modules."
        ),
    )
    parser.add_argument(
        "--all-return-sites",
        action="store_true",
        help=(
            "Compare every resolved return expression in each selected function. "
            "By default, report mode preserves the historical last-return selection."
        ),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Abort on the first TypeFlow report failure.",
    )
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
            "Exit non-zero if --suggest-annotations finds any non-unchanged annotation suggestion."
        ),
    )
    parser.add_argument(
        "--enforce-annotations",
        action="store_true",
        help=(
            "Audit selected HIR return resolved_type entries as if TypeFlow were authoritative. "
            "This emits enforcement decisions and exits non-zero on any pending write, "
            "manual review, "
            "current-more-precise result, or blocked result. It does not mutate HIR."
        ),
    )
    parser.add_argument(
        "--validate-annotation-apply",
        action="store_true",
        help=(
            "Apply pending TypeFlow-more-precise return annotations to the in-memory semantic HIR, "
            "then re-run the report to verify the applied annotations converge to "
            "accepted results. "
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
    parser.add_argument(
        "--fail-on-typeflow-diagnostic",
        action="store_true",
        help="Exit non-zero if TypeFlow emits any diagnostic.",
    )
    parser.add_argument(
        "--fail-on-lowering-issue",
        action="store_true",
        help="Exit non-zero if TypeFlow reports any lowering-readiness issue.",
    )
    parser.add_argument(
        "--fail-on-bug",
        action="store_true",
        help="Exit non-zero if any comparison is classified as bug.",
    )
    parser.add_argument(
        "--fail-on-failure",
        action="store_true",
        help="Exit non-zero if any function report fails.",
    )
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
        paths = paths[: args.limit]
    if not paths:
        parser.error("at least one Cy source path, directory, or --paths-from entry is required")

    allowed_load_failure_paths = {os.path.abspath(path) for path in args.allow_load_failure}
    execution = _execute_reports(args, paths, allowed_load_failure_paths)
    if execution.summary_report is not None:
        if args.json:
            print(json.dumps(execution.summary_report, indent=2, sort_keys=True))
        else:
            print_summary_report(execution.summary_report)
    elif args.json:
        print(json.dumps(execution.json_reports, indent=2, sort_keys=True))
    for tempdir in tempdirs:
        tempdir.cleanup()
    if args.fail_on_bug and execution.saw_bug:
        return 1
    if args.fail_on_failure and execution.saw_failure:
        return 1
    if args.fail_on_annotation_suggestion and execution.saw_annotation_suggestion:
        return 1
    if args.enforce_annotations and execution.saw_enforcement_violation:
        return 1
    if args.fail_on_typeflow_diagnostic and execution.saw_diagnostic:
        return 1
    if args.fail_on_lowering_issue and execution.saw_lowering_issue:
        return 1
    if (
        args.fail_on_annotation_apply_validation
        and execution.saw_annotation_apply_validation_failure
    ):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
