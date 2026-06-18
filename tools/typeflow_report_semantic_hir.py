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
from typing import Iterable

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_matches
from cyc.hir import nodes as hir
from cyc.hir.modules import load_semantic_hir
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
    semantic_hir_report_return_batch_report,
)
from typeflow.adapters import CyHIRAdapter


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


def report_to_jsonable(path: str, report: SemanticHIRBatchReport) -> dict[str, object]:
    counts = report.counts()
    return {
        "path": path,
        "ok_count": report.ok_count,
        "failure_count": report.failure_count,
        "counts": {category.value: counts[category] for category in DifferentialCategory},
        "entries": [
            {
                "label": entry.label,
                "category": entry.result.category.value,
                "current_type": str(entry.result.current_type),
                "typeflow_type": str(entry.result.typeflow_type),
                "reason": entry.result.reason,
            }
            for entry in report.differential_report.entries
        ],
        "failures": [
            {
                "label": failure.label,
                "error_type": failure.error_type,
                "message": failure.message,
            }
            for failure in report.failures
        ],
    }


def failure_record_to_jsonable(path: str, *, label: str, error_type: str, message: str) -> dict[str, object]:
    return {
        "path": path,
        "ok_count": 0,
        "failure_count": 1,
        "counts": {category.value: 0 for category in DifferentialCategory},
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


_EMBEDDED_CY_SOURCE_CALLS = {
    "_load_semantic_hir_source",
    "compile_source",
    "compile_source_to_executable_result",
}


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


class _EmbeddedCySourceExtractor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.sources: list[tuple[int, str]] = []
        self._assert_raises_depth = 0

    def visit_With(self, node: ast.With) -> None:
        if any(_is_assert_raises_context(item.context_expr) for item in node.items):
            self._assert_raises_depth += 1
            try:
                for stmt in node.body:
                    self.visit(stmt)
            finally:
                self._assert_raises_depth -= 1
            return
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        if self._assert_raises_depth == 0 and _call_name(node.func) in _EMBEDDED_CY_SOURCE_CALLS:
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                source = textwrap.dedent(node.args[0].value).lstrip()
                if source:
                    self.sources.append((node.lineno, source))
        self.generic_visit(node)


def extract_embedded_cy_sources_from_python_test(path: str) -> tuple[tuple[int, str], ...]:
    with open(path) as f:
        tree = ast.parse(f.read(), filename=path)
    extractor = _EmbeddedCySourceExtractor()
    extractor.visit(tree)
    return tuple(extractor.sources)


def materialize_embedded_cy_sources(paths: Iterable[str], root: str) -> tuple[str, ...]:
    result: list[str] = []
    for path in paths:
        abs_path = os.path.abspath(path)
        rel = os.path.relpath(abs_path, ROOT)
        stem = os.path.splitext(rel.replace(os.sep, "__"))[0]
        for index, (lineno, source) in enumerate(extract_embedded_cy_sources_from_python_test(abs_path), 1):
            out_path = os.path.join(root, f"{stem}__L{lineno}__{index}.cy")
            with open(out_path, "w") as f:
                f.write(source)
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


def analyze_path_to_jsonable(
    path: str,
    *,
    search_paths: Iterable[str],
    functions: Iterable[str] | None = None,
    include_imported: bool = True,
    strict: bool = False,
) -> dict[str, object]:
    module = load_semantic_hir_for_report(path, search_paths=search_paths)
    report = semantic_hir_report_return_batch_report(
        module,
        adapter=CyHIRAdapter(),
        function_names=functions,
        include_imported=include_imported,
        builtin_classes=_builtin_exception_classes(),
        builtin_functions=_runtime_intrinsic_functions(),
        continue_on_error=not strict,
    )
    return report_to_jsonable(path, report)


def _analyze_path_worker(
    out: multiprocessing.Queue,
    path: str,
    search_paths: tuple[str, ...],
    functions: tuple[str, ...] | None,
    include_imported: bool,
    strict: bool,
) -> None:
    try:
        out.put(
            analyze_path_to_jsonable(
                path,
                search_paths=search_paths,
                functions=functions,
                include_imported=include_imported,
                strict=strict,
            )
        )
    except Exception as exc:
        out.put(failure_to_jsonable(path, exc))


def analyze_path_to_jsonable_with_timeout(
    path: str,
    *,
    search_paths: Iterable[str],
    functions: Iterable[str] | None = None,
    include_imported: bool = True,
    strict: bool = False,
    timeout: float | None = None,
) -> dict[str, object]:
    if timeout is None:
        return analyze_path_to_jsonable(
            path,
            search_paths=search_paths,
            functions=functions,
            include_imported=include_imported,
            strict=strict,
        )
    if timeout <= 0:
        return timeout_to_jsonable(path, timeout)
    ctx = multiprocessing.get_context("spawn")
    out = ctx.Queue()
    proc = ctx.Process(
        target=_analyze_path_worker,
        args=(out, path, tuple(search_paths), tuple(functions) if functions is not None else None, include_imported, strict),
    )
    proc.start()
    proc.join(timeout)
    if proc.is_alive():
        proc.terminate()
        proc.join(1)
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
        default=[],
        metavar="PATH",
        help=(
            "Extract positive embedded Cy source strings from a Python test file. "
            "Calls inside unittest assertRaises/assertRaisesRegex blocks are skipped."
        ),
    )
    parser.add_argument("--limit", type=int, help="Only analyze the first N expanded Cy source paths.")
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
    parser.add_argument("--strict", action="store_true", help="Abort on the first TypeFlow report failure.")
    parser.add_argument("--json", action="store_true", help="Emit a machine-readable JSON report.")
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
        requested_paths.extend(materialize_embedded_cy_sources(args.python_test_corpus, tempdir.name))
    paths = expand_cy_paths(requested_paths)
    if args.limit is not None:
        if args.limit < 0:
            parser.error("--limit must be non-negative")
        paths = paths[:args.limit]
    if not paths:
        parser.error("at least one Cy source path, directory, or --paths-from entry is required")

    allowed_load_failure_paths = {os.path.abspath(path) for path in args.allow_load_failure}
    json_reports = []
    saw_bug = False
    saw_failure = False
    for path in paths:
        abs_path = os.path.abspath(path)
        search_paths = [os.path.dirname(abs_path), ROOT, *args.search_path]
        try:
            report_json = analyze_path_to_jsonable_with_timeout(
                abs_path,
                search_paths=search_paths,
                functions=args.functions,
                include_imported=not args.no_imports,
                strict=args.strict,
                timeout=args.per_file_timeout,
            )
        except Exception as exc:
            if args.strict:
                raise
            report_json = failure_to_jsonable(abs_path, exc)
        counts = report_json["counts"]
        report_json["failure_allowed"] = failure_is_allowed_load_failure(report_json, allowed_load_failure_paths)
        saw_bug = saw_bug or counts[DifferentialCategory.BUG.value] > 0
        saw_failure = saw_failure or (report_json["failure_count"] > 0 and not report_json["failure_allowed"])
        if args.json:
            json_reports.append(report_json)
        else:
            _print_jsonable_text_report(report_json)

    if args.json:
        print(json.dumps(json_reports, indent=2, sort_keys=True))
    for tempdir in tempdirs:
        tempdir.cleanup()
    if args.fail_on_bug and saw_bug:
        return 1
    if args.fail_on_failure and saw_failure:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
