"""Audit remaining explicit exception ABI references in compiler sources."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import re
import sys
from typing import Any


TOKENS: tuple[str, ...] = (
    "ExceptionState",
    "__cy_exc_state",
    "call_exc_flag",
    "EXPLICIT_STATE",
    "uses_exception_abi",
)


@dataclass(frozen=True)
class ResidualCategory:
    name: str
    paths: frozenset[str]
    reason: str


@dataclass(frozen=True)
class ResidualHit:
    path: str
    line: int
    column: int
    token: str
    text: str
    category: str | None


@dataclass(frozen=True)
class MirExceptionAbiFunction:
    name: str
    mode: str
    uses_explicit_state: bool
    external: bool


@dataclass(frozen=True)
class IrLegacyMarkerFunction:
    name: str
    counts: Counter[str]


@dataclass(frozen=True)
class CyFileExceptionAbiAudit:
    path: Path
    total_functions: int
    explicit_functions: tuple[MirExceptionAbiFunction, ...]
    marker_functions: tuple[IrLegacyMarkerFunction, ...]
    error: str | None = None


IR_LEGACY_MARKERS: tuple[str, ...] = (
    "__cy_exc_state",
    "call_exc_flag",
    "legacy_callable_exc_state",
    "legacy_call_exc_state",
    "cy_call_legacy_callable_bridge",
)


CATEGORIES: tuple[ResidualCategory, ...] = (
    ResidualCategory(
        name="central_abi_definition",
        paths=frozenset({"cyc/mir/exception_abi.py"}),
        reason="central definitions for the migration-period explicit exception ABI",
    ),
    ResidualCategory(
        name="mir_metadata",
        paths=frozenset({"cyc/mir/ir.py"}),
        reason="MIR metadata used to identify legacy explicit-state functions",
    ),
    ResidualCategory(
        name="lowering_policy",
        paths=frozenset({"cyc/mir/functions.py"}),
        reason="function and module-lifecycle lowering policy gates",
    ),
    ResidualCategory(
        name="legacy_bridge_call_sites",
        paths=frozenset(
            {
                "cyc/mir/call_attr.py",
                "cyc/mir/class_assign.py",
                "cyc/mir/constructors.py",
                "cyc/mir/expression_calls.py",
                "cyc/mir/expressions.py",
                "cyc/mir/sequence_loops.py",
                "cyc/mir/variants.py",
            }
        ),
        reason="clean-to-legacy bridge and explicit caller dispatch points",
    ),
    ResidualCategory(
        name="mixed_abi_bridge_helpers",
        paths=frozenset({"cyc/mir/exception_bridges.py"}),
        reason="centralized migration-period bridges between zero-cost and explicit-state calls",
    ),
    ResidualCategory(
        name="exception_lowering_helpers",
        paths=frozenset({"cyc/mir/exceptions.py"}),
        reason="shared exception lowering, bridge cleanup, and legacy fallback helpers",
    ),
    ResidualCategory(
        name="exception_state_ops",
        paths=frozenset({"cyc/mir/exception_state_ops.py"}),
        reason="centralized migration-period explicit exception state load/store operations",
    ),
    ResidualCategory(
        name="iterator_local_state",
        paths=frozenset(
            {
                "cyc/mir/iterator_exceptions.py",
                "cyc/mir/iterator_loops.py",
            }
        ),
        reason="iterator-local exception state and StopIteration-compatible dispatch",
    ),
    ResidualCategory(
        name="codegen_legacy_layout_boundary",
        paths=frozenset(
            {
                "cyc/codegen/container_utils.py",
                "cyc/codegen/objects.py",
                "cyc/codegen/vref.py",
            }
        ),
        reason="LLVM lowering for legacy state/layout bridge boundaries",
    ),
    ResidualCategory(
        name="diagnostic_metadata",
        paths=frozenset({"cyc/profiler.py"}),
        reason="diagnostic reporting of selected exception ABI mode",
    ),
    ResidualCategory(
        name="transitional_docstring",
        paths=frozenset({"cyc/mir/eh.py"}),
        reason="non-lowering module note about the legacy explicit ABI",
    ),
)


CATEGORY_BY_PATH: dict[str, ResidualCategory] = {
    path: category
    for category in CATEGORIES
    for path in category.paths
}


def _relative_source_path(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def scan_exception_abi_residuals(root: Path) -> list[ResidualHit]:
    root = root.resolve()
    hits: list[ResidualHit] = []
    for path in sorted((root / "cyc").rglob("*.py")):
        rel_path = _relative_source_path(path, root)
        category = CATEGORY_BY_PATH.get(rel_path)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            lines = path.read_text().splitlines()
        for line_no, line in enumerate(lines, 1):
            for token in TOKENS:
                start = line.find(token)
                while start != -1:
                    hits.append(
                        ResidualHit(
                            path=rel_path,
                            line=line_no,
                            column=start + 1,
                            token=token,
                            text=line.strip(),
                            category=category.name if category is not None else None,
                        )
                    )
                    start = line.find(token, start + len(token))
    return hits


def uncategorized_residuals(hits: list[ResidualHit]) -> list[ResidualHit]:
    return [hit for hit in hits if hit.category is None]


def category_counts(hits: list[ResidualHit]) -> Counter[str]:
    return Counter(hit.category or "uncategorized" for hit in hits)


def format_residual_summary(hits: list[ResidualHit]) -> str:
    counts = category_counts(hits)
    lines = ["Exception ABI residual summary:"]
    for category in CATEGORIES:
        if counts[category.name]:
            lines.append(f"- {category.name}: {counts[category.name]}")
    if counts["uncategorized"]:
        lines.append(f"- uncategorized: {counts['uncategorized']}")
    lines.append(f"Total: {len(hits)}")
    return "\n".join(lines)


def mir_exception_abi_functions(mir_module: Any) -> list[MirExceptionAbiFunction]:
    functions: list[MirExceptionAbiFunction] = []
    for func in getattr(mir_module, "functions", []):
        mode = getattr(getattr(func, "exception_lowering_mode", None), "value", None)
        if mode is None:
            mode = str(getattr(func, "exception_lowering_mode", "unknown"))
        functions.append(
            MirExceptionAbiFunction(
                name=getattr(func, "name", "<unknown>"),
                mode=mode,
                uses_explicit_state=bool(getattr(func, "uses_explicit_exception_state_abi", False)),
                external=bool(getattr(func, "is_external_declaration", False)),
            )
        )
    return sorted(functions, key=lambda item: item.name)


def format_mir_exception_abi_summary(mir_module: Any) -> str:
    functions = mir_exception_abi_functions(mir_module)
    counts = Counter(item.mode for item in functions)
    explicit = [
        item
        for item in functions
        if item.mode == "explicit_state" or item.uses_explicit_state
    ]
    lines = ["MIR exception ABI summary:"]
    for mode, count in sorted(counts.items()):
        lines.append(f"- {mode}: {count}")
    lines.append(f"Total functions: {len(functions)}")
    if explicit:
        lines.append("Explicit-state functions:")
        for item in explicit:
            suffix = []
            if item.uses_explicit_state:
                suffix.append("hidden-state-param")
            if item.external:
                suffix.append("external")
            detail = f" ({', '.join(suffix)})" if suffix else ""
            lines.append(f"- {item.name}: {item.mode}{detail}")
    else:
        lines.append("Explicit-state functions: none")
    return "\n".join(lines)


def ir_legacy_exception_marker_counts(ir: str) -> Counter[str]:
    return Counter({marker: ir.count(marker) for marker in IR_LEGACY_MARKERS if marker in ir})


_LLVM_DEFINE_RE = re.compile(r"^\s*define\b.*?@(?:(?:\"([^\"]+)\")|([^\(\s]+))", re.MULTILINE)


def _llvm_function_segments(ir: str) -> list[tuple[str, str]]:
    matches = list(_LLVM_DEFINE_RE.finditer(ir))
    segments: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        name = match.group(1) or match.group(2) or "<unknown>"
        start = match.start()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(ir)
        segments.append((name, ir[start:end]))
    return segments


def ir_legacy_exception_marker_functions(ir: str) -> list[IrLegacyMarkerFunction]:
    functions: list[IrLegacyMarkerFunction] = []
    for name, body in _llvm_function_segments(ir):
        counts = ir_legacy_exception_marker_counts(body)
        if counts:
            functions.append(IrLegacyMarkerFunction(name=name, counts=counts))
    module_text = ir
    for _, body in _llvm_function_segments(ir):
        module_text = module_text.replace(body, "", 1)
    module_counts = ir_legacy_exception_marker_counts(module_text)
    if module_counts:
        functions.append(IrLegacyMarkerFunction(name="<module>", counts=module_counts))
    return sorted(functions, key=lambda item: item.name)


def format_ir_legacy_exception_marker_summary(ir: str) -> str:
    counts = ir_legacy_exception_marker_counts(ir)
    lines = ["LLVM IR legacy exception ABI marker summary:"]
    if counts:
        for marker, count in sorted(counts.items()):
            lines.append(f"- {marker}: {count}")
    else:
        lines.append("- none")
    lines.append(f"Total marker hits: {sum(counts.values())}")
    functions = ir_legacy_exception_marker_functions(ir)
    if functions:
        lines.append("Marker functions:")
        for function in functions:
            marker_text = ", ".join(
                f"{marker}={count}"
                for marker, count in sorted(function.counts.items())
            )
            lines.append(f"- {function.name}: {marker_text}")
    return "\n".join(lines)


def lower_cy_file_to_mir(path: Path, *, root: Path, search_paths: list[str] | None = None):
    root_path = str(root.resolve())
    if root_path not in sys.path:
        sys.path.insert(0, root_path)

    from cyc.compiler import _run_post_inference_hir_passes
    from cyc.hir.modules import load_semantic_hir
    from cyc.mir.lower import MirLowerer

    resolved = path.resolve()
    paths = search_paths or [str(resolved.parent), str(root)]
    hir_module = load_semantic_hir(
        str(resolved),
        search_paths=paths,
        compiled={},
        include_entry_declarations=True,
    )
    hir_module = _run_post_inference_hir_passes(hir_module)
    return MirLowerer().lower_module(hir_module)


def compile_cy_file_to_ir(path: Path, *, root: Path, search_paths: list[str] | None = None) -> str:
    root_path = str(root.resolve())
    if root_path not in sys.path:
        sys.path.insert(0, root_path)

    from cyc.compiler import compile_file

    resolved = path.resolve()
    paths = search_paths or [str(resolved.parent), str(root)]
    return compile_file(str(resolved), search_paths=paths, compiled={}, opt_level=0)


def audit_cy_file_exception_abi(
    path: Path,
    *,
    root: Path,
    search_paths: list[str] | None = None,
) -> CyFileExceptionAbiAudit:
    mir_module = lower_cy_file_to_mir(path, root=root, search_paths=search_paths)
    functions = mir_exception_abi_functions(mir_module)
    explicit = tuple(
        item
        for item in functions
        if item.mode == "explicit_state" or item.uses_explicit_state
    )
    ir = compile_cy_file_to_ir(path, root=root, search_paths=search_paths)
    markers = tuple(ir_legacy_exception_marker_functions(ir))
    return CyFileExceptionAbiAudit(
        path=path,
        total_functions=len(functions),
        explicit_functions=explicit,
        marker_functions=markers,
    )


def _format_cy_audit_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def format_cy_file_exception_abi_batch_summary(
    audits: list[CyFileExceptionAbiAudit],
    *,
    root: Path,
) -> str:
    lines = ["Cy source exception ABI summary:"]
    explicit_files = 0
    marker_files = 0
    error_files = 0
    explicit_function_count = 0
    marker_hit_count = 0

    for audit in audits:
        rel_path = _format_cy_audit_path(audit.path, root)
        if audit.error is not None:
            error_files += 1
            lines.append(f"- {rel_path}: error: {audit.error}")
            continue

        explicit_count = len(audit.explicit_functions)
        marker_count = sum(sum(function.counts.values()) for function in audit.marker_functions)
        explicit_function_count += explicit_count
        marker_hit_count += marker_count
        if explicit_count:
            explicit_files += 1
        if marker_count:
            marker_files += 1

        status = "clean" if explicit_count == 0 and marker_count == 0 else "legacy"
        lines.append(
            f"- {rel_path}: {status} "
            f"(functions={audit.total_functions}, explicit={explicit_count}, markers={marker_count})"
        )
        for function in audit.explicit_functions:
            suffix = " hidden-state-param" if function.uses_explicit_state else ""
            lines.append(f"  explicit: {function.name}: {function.mode}{suffix}")
        for function in audit.marker_functions:
            marker_text = ", ".join(
                f"{marker}={count}"
                for marker, count in sorted(function.counts.items())
            )
            lines.append(f"  marker: {function.name}: {marker_text}")

    lines.append(
        "Totals: "
        f"files={len(audits)}, "
        f"explicit_files={explicit_files}, "
        f"marker_files={marker_files}, "
        f"error_files={error_files}, "
        f"explicit_functions={explicit_function_count}, "
        f"marker_hits={marker_hit_count}"
    )
    return "\n".join(lines)


def _expand_cy_globs(root: Path, patterns: list[str] | None) -> list[Path]:
    if not patterns:
        return []
    files: list[Path] = []
    for pattern in patterns:
        files.extend(sorted(path for path in root.glob(pattern) if path.is_file()))
    return files


def _dedupe_paths(paths: list[Path]) -> list[Path]:
    seen: set[Path] = set()
    deduped: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        deduped.append(path)
    return deduped


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Repository root. Defaults to the parent of tools/.",
    )
    parser.add_argument(
        "--cy-file",
        action="append",
        type=Path,
        help="Also lower a Cy source file and print its MIR exception ABI mode inventory. Can be passed more than once.",
    )
    parser.add_argument(
        "--cy-glob",
        action="append",
        default=None,
        help="Repository-root-relative glob of Cy source files to audit. Can be passed more than once.",
    )
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="When auditing multiple Cy files, record per-file errors and continue.",
    )
    parser.add_argument(
        "--search-path",
        action="append",
        default=None,
        help="Extra Cy import search path for --cy-file. Can be passed more than once.",
    )
    args = parser.parse_args()

    hits = scan_exception_abi_residuals(args.root)
    print(format_residual_summary(hits))
    cy_files = _dedupe_paths((args.cy_file or []) + _expand_cy_globs(args.root, args.cy_glob))
    if len(cy_files) == 1 and not args.cy_glob:
        print()
        search_paths = args.search_path if args.search_path else None
        mir_module = lower_cy_file_to_mir(cy_files[0], root=args.root, search_paths=search_paths)
        print(format_mir_exception_abi_summary(mir_module))
        print()
        ir = compile_cy_file_to_ir(cy_files[0], root=args.root, search_paths=search_paths)
        print(format_ir_legacy_exception_marker_summary(ir))
    elif cy_files:
        print()
        search_paths = args.search_path if args.search_path else None
        audits: list[CyFileExceptionAbiAudit] = []
        for path in cy_files:
            try:
                audits.append(audit_cy_file_exception_abi(path, root=args.root, search_paths=search_paths))
            except Exception as exc:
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
        print(format_cy_file_exception_abi_batch_summary(audits, root=args.root))
    unknown = uncategorized_residuals(hits)
    failed_cy_audit = False
    if cy_files and not (len(cy_files) == 1 and not args.cy_glob):
        failed_cy_audit = any(audit.error is not None or audit.explicit_functions or audit.marker_functions for audit in audits)
    if not unknown and not failed_cy_audit:
        return 0
    if unknown:
        print()
        print("Uncategorized residuals:")
        for hit in unknown:
            print(f"{hit.path}:{hit.line}:{hit.column}: {hit.token}: {hit.text}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
