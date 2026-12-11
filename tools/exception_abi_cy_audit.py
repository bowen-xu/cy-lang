"""Compile Cy files and inspect their concrete MIR/LLVM exception ABI."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path
from typing import Protocol, cast

from cyc.compiler import CompileError
from cyc.grammar.lexer import LexerError, ParseError
from cyc.hir.modules import ModuleLoadError
from cyc.hir.semantic_analysis import NameResolutionError, TypeInferError
from cyc.mir.ir import MirModule
from tools.exception_abi_audit_models import CyFileExceptionAbiAudit
from tools.exception_abi_audit_summary import (
    ir_legacy_exception_marker_functions,
    mir_exception_abi_functions,
)
from typeflow.engine_model import TypeFlowError


class _ModuleLowerer(Protocol):
    """Declare module lowering capabilities required for exception ABI auditing."""

    def lower_module(self, hir_module: object) -> MirModule:
        """Lower an HIR module to MIR for ABI inspection."""
        ...


__all__: list[str] = [
    "CY_FILE_AUDIT_EXCEPTIONS",
    "audit_cy_file_exception_abi",
    "audit_cy_file_exception_abi_catching_error",
    "compile_cy_file_to_ir",
    "cy_file_exception_abi_batch_summary_dict",
    "dedupe_paths",
    "expand_cy_globs",
    "format_cy_file_exception_abi_batch_summary",
    "lower_cy_file_to_mir",
]

CY_FILE_AUDIT_EXCEPTIONS: tuple[type[Exception], ...] = (
    AttributeError,
    CompileError,
    KeyError,
    LexerError,
    ModuleLoadError,
    NameResolutionError,
    OSError,
    ParseError,
    RuntimeError,
    SyntaxError,
    TypeError,
    TypeFlowError,
    TypeInferError,
    ValueError,
)


def lower_cy_file_to_mir(
    path: Path, *, root: Path, search_paths: list[str] | None = None
) -> MirModule:
    """Provide the tool-layer lower_cy_file_to_mir operation."""
    root_path = str(root.resolve())
    if root_path not in sys.path:
        sys.path.insert(0, root_path)

    from cyc.compiler import run_post_inference_hir_passes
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
    hir_module = run_post_inference_hir_passes(hir_module)
    lowerer_type = cast(type[_ModuleLowerer], MirLowerer)
    mir_module = lowerer_type().lower_module(hir_module)
    return mir_module


def compile_cy_file_to_ir(path: Path, *, root: Path, search_paths: list[str] | None = None) -> str:
    """Provide the tool-layer compile_cy_file_to_ir operation."""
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
    """Provide the tool-layer audit_cy_file_exception_abi operation."""
    mir_module = lower_cy_file_to_mir(path, root=root, search_paths=search_paths)
    functions = mir_exception_abi_functions(mir_module)
    legacy_callable_storage_targets = tuple(sorted(mir_module.legacy_callable_storage_target_names))
    explicit = tuple(
        item for item in functions if item.mode == "explicit_state" or item.uses_explicit_state
    )
    ir = compile_cy_file_to_ir(path, root=root, search_paths=search_paths)
    markers = tuple(ir_legacy_exception_marker_functions(ir))
    return CyFileExceptionAbiAudit(
        path=path,
        total_functions=len(functions),
        explicit_functions=explicit,
        marker_functions=markers,
        legacy_callable_storage_targets=legacy_callable_storage_targets,
    )


def audit_cy_file_exception_abi_catching_error(
    path: Path,
    *,
    root: Path,
    search_paths: list[str] | None = None,
) -> CyFileExceptionAbiAudit:
    """Provide the tool-layer audit_cy_file_exception_abi_catching_error operation."""
    try:
        return audit_cy_file_exception_abi(path, root=root, search_paths=search_paths)
    # Batch audits must record per-file compile failures in the summary without aborting remaining inputs.
    except CY_FILE_AUDIT_EXCEPTIONS as exc:
        return CyFileExceptionAbiAudit(
            path=path,
            total_functions=0,
            explicit_functions=(),
            marker_functions=(),
            error=str(exc).splitlines()[0],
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
    include_files: bool = True,
) -> str:
    """Provide the tool-layer format_cy_file_exception_abi_batch_summary operation."""
    lines: list[str] = ["Cy source exception ABI summary:"]
    explicit_files = 0
    marker_files = 0
    error_files = 0
    explicit_function_count = 0
    legacy_shim_disabled_function_count = 0
    marker_hit_count = 0
    legacy_callable_storage_target_count = 0
    explicit_reason_counts: Counter[str] = Counter()
    marker_counts: Counter[str] = Counter()
    legacy_callable_storage_target_counts: Counter[str] = Counter()

    for audit in audits:
        rel_path = _format_cy_audit_path(audit.path, root)
        if audit.error is not None:
            error_files += 1
            if include_files:
                lines.append(f"- {rel_path}: error: {audit.error}")
            continue

        explicit_count = len(audit.explicit_functions)
        legacy_shim_disabled_count = sum(
            1
            for function in audit.explicit_functions
            if function.mode == "explicit_state" and not function.uses_explicit_state
        )
        marker_count = sum(sum(function.counts.values()) for function in audit.marker_functions)
        legacy_target_count = len(audit.legacy_callable_storage_targets)
        explicit_function_count += explicit_count
        legacy_shim_disabled_function_count += legacy_shim_disabled_count
        marker_hit_count += marker_count
        legacy_callable_storage_target_count += legacy_target_count
        for function in audit.explicit_functions:
            explicit_reason_counts[function.fallback_reason or "<missing>"] += 1
        for function in audit.marker_functions:
            marker_counts.update(function.counts)
        legacy_callable_storage_target_counts.update(audit.legacy_callable_storage_targets)
        if explicit_count:
            explicit_files += 1
        if marker_count:
            marker_files += 1

        if include_files:
            status = "clean" if explicit_count == 0 and marker_count == 0 else "legacy"
            lines.append(
                f"- {rel_path}: {status} "
                + f"(functions={audit.total_functions}, explicit={explicit_count}, "
                + f"markers={marker_count}, legacy_callable_targets={legacy_target_count})"
            )
            for target in audit.legacy_callable_storage_targets:
                lines.append(f"  legacy-callable-target: {target}")
            for function in audit.explicit_functions:
                suffix_parts: list[str] = []
                if function.uses_explicit_state:
                    suffix_parts.append("hidden-state-param")
                if function.fallback_reason:
                    suffix_parts.append(f"reason={function.fallback_reason}")
                suffix = f" {' '.join(suffix_parts)}" if suffix_parts else ""
                lines.append(f"  explicit: {function.name}: {function.mode}{suffix}")
            for function in audit.marker_functions:
                marker_text = ", ".join(
                    f"{marker}={count}" for marker, count in sorted(function.counts.items())
                )
                lines.append(f"  marker: {function.name}: {marker_text}")

    lines.append(
        "Totals: "
        + f"files={len(audits)}, "
        + f"explicit_files={explicit_files}, "
        + f"marker_files={marker_files}, "
        + f"error_files={error_files}, "
        + f"explicit_functions={explicit_function_count}, "
        + f"legacy_shim_disabled_functions={legacy_shim_disabled_function_count}, "
        + f"marker_hits={marker_hit_count}, "
        + f"legacy_callable_storage_targets={legacy_callable_storage_target_count}"
    )
    if explicit_reason_counts:
        lines.append("Explicit-state fallback reasons:")
        for reason, count in sorted(explicit_reason_counts.items()):
            lines.append(f"- {reason}: {count}")
    if marker_counts:
        lines.append("Legacy marker counts:")
        for marker, count in sorted(marker_counts.items()):
            lines.append(f"- {marker}: {count}")
    if legacy_callable_storage_target_counts:
        lines.append("Legacy callable storage targets:")
        for target, count in sorted(legacy_callable_storage_target_counts.items()):
            lines.append(f"- {target}: {count}")
    return "\n".join(lines)


def cy_file_exception_abi_batch_summary_dict(
    audits: list[CyFileExceptionAbiAudit],
    *,
    root: Path,
) -> dict[str, object]:
    """Provide the tool-layer cy_file_exception_abi_batch_summary_dict operation."""
    explicit_files = 0
    marker_files = 0
    error_files = 0
    explicit_function_count = 0
    legacy_shim_disabled_function_count = 0
    marker_hit_count = 0
    legacy_callable_storage_target_count = 0
    explicit_reason_counts: Counter[str] = Counter()
    marker_counts: Counter[str] = Counter()
    legacy_callable_storage_target_counts: Counter[str] = Counter()
    files: list[dict[str, object]] = []

    for audit in audits:
        explicit_count = len(audit.explicit_functions)
        legacy_shim_disabled_count = sum(
            1
            for function in audit.explicit_functions
            if function.mode == "explicit_state" and not function.uses_explicit_state
        )
        marker_count = sum(sum(function.counts.values()) for function in audit.marker_functions)
        legacy_target_count = len(audit.legacy_callable_storage_targets)
        explicit_function_count += explicit_count
        legacy_shim_disabled_function_count += legacy_shim_disabled_count
        marker_hit_count += marker_count
        legacy_callable_storage_target_count += legacy_target_count
        if audit.error is not None:
            error_files += 1
        if explicit_count:
            explicit_files += 1
        if marker_count:
            marker_files += 1
        for function in audit.explicit_functions:
            explicit_reason_counts[function.fallback_reason or "<missing>"] += 1
        for function in audit.marker_functions:
            marker_counts.update(function.counts)
        legacy_callable_storage_target_counts.update(audit.legacy_callable_storage_targets)

        files.append(
            {
                "path": _format_cy_audit_path(audit.path, root),
                "status": (
                    "error"
                    if audit.error is not None
                    else "legacy"
                    if explicit_count or marker_count
                    else "clean"
                ),
                "total_functions": audit.total_functions,
                "explicit_functions": [
                    {
                        "name": function.name,
                        "mode": function.mode,
                        "uses_explicit_state": function.uses_explicit_state,
                        "external": function.external,
                        "fallback_reason": function.fallback_reason,
                    }
                    for function in audit.explicit_functions
                ],
                "marker_functions": [
                    {
                        "name": function.name,
                        "counts": dict(sorted(function.counts.items())),
                    }
                    for function in audit.marker_functions
                ],
                "legacy_callable_storage_targets": list(audit.legacy_callable_storage_targets),
                "error": audit.error,
            }
        )

    return {
        "totals": {
            "files": len(audits),
            "explicit_files": explicit_files,
            "marker_files": marker_files,
            "error_files": error_files,
            "explicit_functions": explicit_function_count,
            "legacy_shim_disabled_functions": legacy_shim_disabled_function_count,
            "marker_hits": marker_hit_count,
            "legacy_callable_storage_targets": legacy_callable_storage_target_count,
        },
        "explicit_fallback_reasons": dict(sorted(explicit_reason_counts.items())),
        "legacy_marker_counts": dict(sorted(marker_counts.items())),
        "legacy_callable_storage_target_counts": dict(
            sorted(legacy_callable_storage_target_counts.items())
        ),
        "files": files,
    }


def expand_cy_globs(root: Path, patterns: list[str] | None) -> list[Path]:
    """Expand Cy file globs for exception ABI auditing."""
    if not patterns:
        return []
    files: list[Path] = []
    for pattern in patterns:
        files.extend(sorted(path for path in root.glob(pattern) if path.is_file()))
    return files


def dedupe_paths(paths: list[Path]) -> list[Path]:
    """Deduplicate audit inputs in stable path order."""
    seen: set[Path] = set()
    deduped: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        deduped.append(path)
    return deduped
