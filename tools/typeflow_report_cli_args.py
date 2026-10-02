"""TypeFlow report CLI 参数构造。"""

from __future__ import annotations

import argparse

__all__: list[str] = ["build_parser"]


def build_parser(description: str) -> argparse.ArgumentParser:
    """构造 report CLI 的稳定参数解析器。"""

    parser = argparse.ArgumentParser(description=description)
    _ = parser.add_argument(
        "paths",
        nargs="*",
        help="Cy source files or directories to load through semantic HIR",
    )
    _ = parser.add_argument(
        "--paths-from",
        action="append",
        default=[],
        help=(
            "Read Cy source paths from a newline-delimited file, or '-' for stdin. May be repeated."
        ),
    )
    _ = parser.add_argument(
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
    _ = parser.add_argument(
        "--skip-unsafe-python-tests",
        action="store_true",
        help=(
            "When extracting --python-test-corpus, skip embedded Cy sources inside Python "
            "test functions whose name contains 'unsafe'. This is intended for strict "
            "lowering-readiness gates, not for complete corpus enumeration."
        ),
    )
    _ = parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Skip the first N expanded Cy source paths before applying --limit.",
    )
    _ = parser.add_argument(
        "--limit",
        type=int,
        help="Only analyze the first N expanded Cy source paths after --offset.",
    )
    _ = parser.add_argument(
        "--per-file-timeout",
        type=float,
        help="Run each file in an isolated worker and record a failure if it exceeds N seconds.",
    )
    _ = parser.add_argument(
        "--search-path",
        action="append",
        default=[],
        help="Additional import search path. The repository root is always included.",
    )
    _ = parser.add_argument(
        "--function",
        action="append",
        dest="functions",
        help="Function name or module-qualified function label to compare. May be repeated.",
    )
    _ = parser.add_argument(
        "--no-imports",
        action="store_true",
        help=(
            "Only report functions declared by the root module, not imported semantic HIR modules."
        ),
    )
    _ = parser.add_argument(
        "--all-return-sites",
        action="store_true",
        help=(
            "Compare every resolved return expression in each selected function. "
            "By default, report mode preserves the historical last-return selection."
        ),
    )
    _ = parser.add_argument(
        "--strict",
        action="store_true",
        help="Abort on the first TypeFlow report failure.",
    )
    _ = parser.add_argument("--json", action="store_true", help="Emit a machine-readable JSON report.")
    _ = parser.add_argument(
        "--summary-only",
        action="store_true",
        help=(
            "Emit only aggregate counts plus non-same entries and failures. "
            "With --json, emits a single aggregate object instead of per-file reports."
        ),
    )
    _ = parser.add_argument(
        "--suggest-annotations",
        action="store_true",
        help=(
            "Include TypeFlow-to-HIR annotation write-back suggestions in JSON output "
            "and non-unchanged suggestions in summary output. This does not mutate HIR."
        ),
    )
    _ = parser.add_argument(
        "--fail-on-annotation-suggestion",
        action="store_true",
        help=(
            "Exit non-zero if --suggest-annotations finds any non-unchanged annotation suggestion."
        ),
    )
    _ = parser.add_argument(
        "--enforce-annotations",
        action="store_true",
        help=(
            "Audit selected HIR return resolved_type entries as if TypeFlow were authoritative. "
            "This emits enforcement decisions and exits non-zero on any pending write, "
            "manual review, "
            "current-more-precise result, or blocked result. It does not mutate HIR."
        ),
    )
    _ = parser.add_argument(
        "--validate-annotation-apply",
        action="store_true",
        help=(
            "Apply pending TypeFlow-more-precise return annotations to the in-memory semantic HIR, "
            "then re-run the report to verify the applied annotations converge to "
            "accepted results. "
            "This does not write source files."
        ),
    )
    _ = parser.add_argument(
        "--fail-on-annotation-apply-validation",
        action="store_true",
        help="Exit non-zero if --validate-annotation-apply does not converge to accepted results.",
    )
    _ = parser.add_argument(
        "--include-typeflow-diagnostics",
        action="store_true",
        help="Include TypeFlow diagnostics in JSON output and summary aggregation.",
    )
    _ = parser.add_argument(
        "--include-lowering-issues",
        action="store_true",
        help="Include TypeFlow lowering-readiness issues in JSON output and summary aggregation.",
    )
    _ = parser.add_argument(
        "--fail-on-typeflow-diagnostic",
        action="store_true",
        help="Exit non-zero if TypeFlow emits any diagnostic.",
    )
    _ = parser.add_argument(
        "--fail-on-lowering-issue",
        action="store_true",
        help="Exit non-zero if TypeFlow reports any lowering-readiness issue.",
    )
    _ = parser.add_argument(
        "--fail-on-bug",
        action="store_true",
        help="Exit non-zero if any comparison is classified as bug.",
    )
    _ = parser.add_argument(
        "--fail-on-failure",
        action="store_true",
        help="Exit non-zero if any function report fails.",
    )
    _ = parser.add_argument(
        "--allow-load-failure",
        action="append",
        default=[],
        metavar="PATH",
        help=(
            "Treat load-stage failures for PATH as expected for --fail-on-failure. "
            "Function-level TypeFlow report failures for the same path still fail."
        ),
    )
    return parser
