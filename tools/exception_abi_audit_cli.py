"""Command-line orchestration for exception ABI source and Cy-file audits."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from tools.exception_abi_audit_models import CyFileExceptionAbiAudit
from tools.exception_abi_audit_scanning import (
    scan_exception_abi_residuals,
    scan_legacy_exception_abi_api_usage,
    scan_remaining_legacy_callable_adapter_inventory,
    source_residual_budget_violations,
    uncategorized_residuals,
)
from tools.exception_abi_audit_summary import (
    format_ir_legacy_exception_marker_summary,
    format_legacy_api_usage_violations,
    format_legacy_callable_adapter_inventory,
    format_mir_exception_abi_summary,
    format_residual_details,
    format_residual_summary,
    format_user_exception_payload_escape_guard,
    legacy_api_usage_summary_dict,
    legacy_callable_adapter_inventory_summary_dict,
    legacy_exception_abi_boundary_policy_summary_dict,
    parse_source_residual_budget,
    residual_summary_dict,
    user_exception_payload_escape_guard_summary,
)
from tools.exception_abi_cy_audit import (
    CY_FILE_AUDIT_EXCEPTIONS,
    audit_cy_file_exception_abi,
    audit_cy_file_exception_abi_catching_error,
    compile_cy_file_to_ir,
    cy_file_exception_abi_batch_summary_dict,
    dedupe_paths,
    expand_cy_globs,
    format_cy_file_exception_abi_batch_summary,
    lower_cy_file_to_mir,
)

__all__: list[str] = []



@dataclass(frozen=True, slots=True)
class ExceptionAbiAuditArguments:
    """exception ABI audit CLI 的显式参数模型。"""

    root: Path
    cy_file: list[Path] | None
    cy_glob: list[str] | None
    keep_going: bool
    search_path: list[str] | None
    summary_only: bool
    list_residuals: bool
    summary_json: Path | None
    enforce_source_budget: bool
    source_budget: list[str] | None


def _parse_args(argv: list[str] | None) -> ExceptionAbiAuditArguments:
    """解析 exception ABI audit CLI 参数。"""

    parser = argparse.ArgumentParser()
    _ = parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root. Defaults to the parent of tools/.",
    )
    _ = parser.add_argument(
        "--cy-file",
        action="append",
        type=Path,
        help=(
            "Also lower a Cy source file and print its MIR exception ABI mode inventory. "
            "Can be passed more than once."
        ),
    )
    _ = parser.add_argument(
        "--cy-glob",
        action="append",
        default=None,
        help=(
            "Repository-root-relative glob of Cy source files to audit. Can be passed "
            "more than once."
        ),
    )
    _ = parser.add_argument(
        "--keep-going",
        action="store_true",
        help="When auditing multiple Cy files, record per-file errors and continue.",
    )
    _ = parser.add_argument(
        "--search-path",
        action="append",
        default=None,
        help="Extra Cy import search path for --cy-file. Can be passed more than once.",
    )
    _ = parser.add_argument(
        "--summary-only",
        action="store_true",
        help=(
            "For Cy file audits, print only aggregate totals, fallback reasons, and marker counts."
        ),
    )
    _ = parser.add_argument(
        "--list-residuals",
        action="store_true",
        help=(
            "Print categorized compiler-source residual hits with file, line, token, "
            "and category reason."
        ),
    )
    _ = parser.add_argument(
        "--summary-json",
        type=Path,
        default=None,
        help="Write a machine-readable exception ABI residual audit summary to this JSON file.",
    )
    _ = parser.add_argument(
        "--enforce-source-budget",
        action="store_true",
        help="Fail if compiler-source residual counts exceed the current migration budget.",
    )
    _ = parser.add_argument(
        "--source-budget",
        action="append",
        default=None,
        metavar="CATEGORY=COUNT",
        help="Override one compiler-source residual budget category. Can be passed more than once.",
    )
    values = parser.parse_args(argv)
    return ExceptionAbiAuditArguments(
        root=cast(Path, values.root),
        cy_file=cast(list[Path] | None, values.cy_file),
        cy_glob=cast(list[str] | None, values.cy_glob),
        keep_going=cast(bool, values.keep_going),
        search_path=cast(list[str] | None, values.search_path),
        summary_only=cast(bool, values.summary_only),
        list_residuals=cast(bool, values.list_residuals),
        summary_json=cast(Path | None, values.summary_json),
        enforce_source_budget=cast(bool, values.enforce_source_budget),
        source_budget=cast(list[str] | None, values.source_budget),
    )


def main(argv: list[str] | None = None) -> int:
    """执行命令行入口。

    Returns:
        进程退出码。"""
    args = _parse_args(argv)
    try:
        source_budget = parse_source_residual_budget(args.source_budget)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    hits = scan_exception_abi_residuals(args.root)
    legacy_api_violations = scan_legacy_exception_abi_api_usage(args.root)
    legacy_callable_adapter_inventory = (
        scan_remaining_legacy_callable_adapter_inventory(args.root)
    )
    payload_escape_guard = user_exception_payload_escape_guard_summary(args.root)
    print(format_residual_summary(hits))
    print()
    print(format_legacy_callable_adapter_inventory(legacy_callable_adapter_inventory))
    print()
    print(format_user_exception_payload_escape_guard(payload_escape_guard))
    if args.list_residuals:
        print()
        print(format_residual_details(hits))
    cy_files = dedupe_paths(
        (args.cy_file or []) + expand_cy_globs(args.root, args.cy_glob)
    )
    single_file_audit: CyFileExceptionAbiAudit | None = None
    audits: list[CyFileExceptionAbiAudit] = []
    cy_audits: list[CyFileExceptionAbiAudit] = []
    if len(cy_files) == 1 and not args.cy_glob:
        print()
        search_paths = args.search_path if args.search_path else None
        single_file_audit = audit_cy_file_exception_abi_catching_error(
            cy_files[0],
            root=args.root,
            search_paths=search_paths,
        )
        cy_audits = [single_file_audit]
        if single_file_audit.error is not None:
            print(
                format_cy_file_exception_abi_batch_summary(
                    [single_file_audit],
                    root=args.root,
                    include_files=not args.summary_only,
                )
            )
        if args.summary_only:
            if single_file_audit.error is None:
                print(
                    format_cy_file_exception_abi_batch_summary(
                        [single_file_audit],
                        root=args.root,
                        include_files=False,
                    )
                )
        else:
            if single_file_audit.error is None:
                mir_module = lower_cy_file_to_mir(
                    cy_files[0], root=args.root, search_paths=search_paths
                )
                print(format_mir_exception_abi_summary(mir_module))
                print()
                ir = compile_cy_file_to_ir(
                    cy_files[0], root=args.root, search_paths=search_paths
                )
                print(format_ir_legacy_exception_marker_summary(ir))
    elif cy_files:
        print()
        search_paths = args.search_path if args.search_path else None
        for path in cy_files:
            try:
                audits.append(
                    audit_cy_file_exception_abi(
                        path, root=args.root, search_paths=search_paths
                    )
                )
            except CY_FILE_AUDIT_EXCEPTIONS as exc:
                if not args.keep_going:
                    raise
                audits.append(
                    CyFileExceptionAbiAudit(
                        path=path,
                        total_functions=0,
                        explicit_functions=(),
                        marker_functions=(),
                        error=str(exc).splitlines()[0],
                    )
                )
        cy_audits = audits
        print(
            format_cy_file_exception_abi_batch_summary(
                audits,
                root=args.root,
                include_files=not args.summary_only,
            )
        )
    unknown = uncategorized_residuals(hits)
    budget_violations = (
        source_residual_budget_violations(hits, source_budget)
        if args.enforce_source_budget
        else []
    )
    failed_cy_audit = False
    if cy_files and not (len(cy_files) == 1 and not args.cy_glob):
        failed_cy_audit = any(
            audit.error is not None
            or audit.explicit_functions
            or audit.marker_functions
            for audit in audits
        )
    if single_file_audit is not None:
        failed_cy_audit = (
            single_file_audit.error is not None
            or bool(single_file_audit.explicit_functions)
            or bool(single_file_audit.marker_functions)
        )
    if args.summary_json is not None:
        args.summary_json.parent.mkdir(parents=True, exist_ok=True)
        _ = args.summary_json.write_text(
            json.dumps(
                {
                    "compiler_source": residual_summary_dict(hits),
                    "legacy_exception_abi_api_usage": legacy_api_usage_summary_dict(
                        legacy_api_violations
                    ),
                    "legacy_callable_adapter_inventory": (
                        legacy_callable_adapter_inventory_summary_dict(
                            legacy_callable_adapter_inventory
                        )
                    ),
                    "legacy_exception_abi_boundary_policy": (
                        legacy_exception_abi_boundary_policy_summary_dict()
                    ),
                    "user_exception_payload_escape_guard": payload_escape_guard,
                    "cy_sources": cy_file_exception_abi_batch_summary_dict(
                        cy_audits, root=args.root
                    ),
                    "source_residual_budget": source_budget
                    if args.enforce_source_budget
                    else None,
                    "source_residual_budget_violations": budget_violations,
                    "passed": (
                        not unknown
                        and not legacy_api_violations
                        and not budget_violations
                        and not failed_cy_audit
                        and payload_escape_guard["passed"]
                    ),
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
    if (
        not unknown
        and not legacy_api_violations
        and not budget_violations
        and not failed_cy_audit
        and payload_escape_guard["passed"]
    ):
        return 0
    if unknown:
        print()
        print("Uncategorized residuals:")
        for hit in unknown:
            print(f"{hit.path}:{hit.line}:{hit.column}: {hit.token}: {hit.text}")
    if legacy_api_violations:
        print()
        print(format_legacy_api_usage_violations(legacy_api_violations))
    if budget_violations:
        print()
        print("Source residual budget violations:")
        for violation in budget_violations:
            print(f"- {violation}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
