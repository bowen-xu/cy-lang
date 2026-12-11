"""Run TypeFlow report-mode comparisons over semantic Cy HIR files."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass

from cyc.hir.modules import ModuleLoadError
from tools.json_contracts import int_value, object_map
from tools.typeflow_report_analysis import analyze_path_to_jsonable_with_timeout
from tools.typeflow_report_cli_args import ReportArguments, build_parser, parse_args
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
    """Store per-path TypeFlow report execution results and fail gate status."""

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
    args: ReportArguments,
    paths: Sequence[str],
    allowed_load_failure_paths: set[str],
) -> _ReportExecution:
    """Analyze selected paths and aggregate the report and exit gate status."""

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
                include_lowering_issues=args.include_lowering_issues or args.fail_on_lowering_issue,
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
            saw_annotation_suggestion or has_non_unchanged_annotation_suggestion(report_json)
        )
        saw_enforcement_violation = saw_enforcement_violation or has_enforcement_violation(
            report_json
        )
        saw_diagnostic = saw_diagnostic or int_value(report_json.get("diagnostic_count")) > 0
        saw_lowering_issue = (
            saw_lowering_issue or int_value(report_json.get("lowering_issue_count")) > 0
        )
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
    """Run the CLI entry point.

    Returns:
        Process exit code.
    """
    parser = build_parser(__doc__ or "")
    args = parse_args(argv, description=__doc__ or "", parser=parser)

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
