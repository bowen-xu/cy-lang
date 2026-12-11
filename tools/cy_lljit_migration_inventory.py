"""Summarize remaining backend dependencies and import-time isolation."""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict
from pathlib import Path
from typing import cast

from tools.cy_lljit_audit_models import (
    CURRENT_ALLOWED_HITS,
    PRODUCER_IR_IMPORT_TIME_FORBIDDEN_MODULES,
    PRODUCER_IR_IMPORT_TIME_TARGETS,
    BackendMigrationHit,
)
from tools.json_contracts import object_items, object_map

__all__: list[str] = []


def producer_ir_import_time_isolation_dict(root: Path) -> dict[str, object]:
    """Return whether key codegen/compiler imports avoid loading the llvmlite shim.

    This checks import-time behavior in fresh Python subprocesses. It proves the
    current provider boundary can be imported without pulling in
    ``cyc.codegen.ir`` / ``llvmlite.ir`` as a side effect, which is important for
    the future C++ producer backend.
    """

    root = root.resolve()
    targets: list[dict[str, object]] = []
    for target in PRODUCER_IR_IMPORT_TIME_TARGETS:
        script = (
            "import importlib, json, sys\n"
            "target = sys.argv[1]\n"
            "forbidden = tuple(sys.argv[2:])\n"
            "error = None\n"
            "try:\n"
            "    importlib.import_module(target)\n"
            "except Exception as exc:\n"
            "    error = f'{type(exc).__name__}: {exc}'\n"
            "loaded = sorted(name for name in forbidden if name in sys.modules)\n"
            "print(json.dumps({\n"
            "    'module': target,\n"
            "    'imported': error is None,\n"
            "    'error': error,\n"
            "    'loaded_forbidden_modules': loaded,\n"
            "    'clean': error is None and not loaded,\n"
            "}, sort_keys=True))\n"
        )
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                target,
                *PRODUCER_IR_IMPORT_TIME_FORBIDDEN_MODULES,
            ],
            cwd=str(root),
            text=True,
            capture_output=True,
            check=False,
        )
        target_report: dict[str, object]
        try:
            target_report = cast(dict[str, object], json.loads(result.stdout))
        except json.JSONDecodeError:
            target_report = {
                "module": target,
                "imported": False,
                "error": "invalid subprocess JSON output",
                "loaded_forbidden_modules": [],
                "clean": False,
            }
        target_report["returncode"] = result.returncode
        target_report["stderr"] = result.stderr.strip()
        if result.returncode != 0:
            target_report["clean"] = False
            if not target_report.get("error"):
                target_report["error"] = f"subprocess exited with {result.returncode}"
        targets.append(target_report)

    leaked_modules = sorted(
        {
            str(module)
            for target_report in targets
            for module in object_items(target_report.get("loaded_forbidden_modules"))
        },
    )
    failed_imports = [
        target_report["module"] for target_report in targets if not target_report.get("imported")
    ]
    clean = all(bool(target_report.get("clean")) for target_report in targets)
    return {
        "clean": clean,
        "targets": targets,
        "forbidden_modules": list(PRODUCER_IR_IMPORT_TIME_FORBIDDEN_MODULES),
        "leaked_modules": leaked_modules,
        "failed_imports": failed_imports,
    }


def migration_summary_dict(hits: Iterable[BackendMigrationHit]) -> dict[str, object]:
    """Provide the tooling-layer migration_summary_dict operation."""
    hit_tuple = tuple(hits)
    by_kind = Counter(hit.kind for hit in hit_tuple)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    by_scope_kind = Counter((hit.scope, hit.kind) for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_kind": dict(sorted(by_kind.items())),
        "by_scope": dict(sorted(by_scope.items())),
        "by_scope_kind": {
            f"{scope}:{kind}": count for (scope, kind), count in sorted(by_scope_kind.items())
        },
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def current_allowed_inventory(hits: Iterable[BackendMigrationHit]) -> bool:
    """Return whether hits match the current transitional migration inventory."""

    return (
        tuple((hit.path, hit.kind, hit.symbol, hit.scope) for hit in hits) == CURRENT_ALLOWED_HITS
    )


def external_build_tool_hits(
    hits: Iterable[BackendMigrationHit],
) -> tuple[BackendMigrationHit, ...]:
    """Return external compiler/linker/archive subprocess hits."""

    return tuple(hit for hit in hits if hit.kind == "compiler_subprocess")


def external_build_tools_allowed(hits: Iterable[BackendMigrationHit]) -> bool:
    """Return whether no external build-tool subprocess use remains."""

    return not external_build_tool_hits(hits)


def external_build_tool_summary_dict(
    hits: Iterable[BackendMigrationHit],
) -> dict[str, object]:
    """Provide the tooling-layer external_build_tool_summary_dict operation."""
    hit_tuple = external_build_tool_hits(hits)
    by_symbol = Counter(hit.symbol for hit in hit_tuple)
    by_scope = Counter(hit.scope for hit in hit_tuple)
    return {
        "total": len(hit_tuple),
        "by_symbol": dict(sorted(by_symbol.items())),
        "by_scope": dict(sorted(by_scope.items())),
        "hits": [asdict(hit) for hit in hit_tuple],
    }


def format_migration_summary(hits: Iterable[BackendMigrationHit]) -> str:
    """Provide the tooling-layer format_migration_summary operation."""
    data = migration_summary_dict(hits)
    lines = [
        "Cy LLJIT backend migration source audit:",
        f"Total: {data['total']}",
        "By kind:",
    ]
    for kind, count in object_map(data.get("by_kind")).items():
        lines.append(f"  {kind}: {count}")
    lines.append("By scope:")
    for scope, count in object_map(data.get("by_scope")).items():
        lines.append(f"  {scope}: {count}")
    return "\n".join(lines)
