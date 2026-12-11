"""Audit compiler stages for leaky dependencies on HIR semantic implementations."""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tools.python_source_inventory import iter_python_sources

__all__: list[str] = [
    "ForbiddenFeatureImport",
    "audit_forbidden_feature_imports",
    "main",
]

_LOWER_STAGES: Final[tuple[str, ...]] = ("cyc/mir", "cyc/codegen")
_FORBIDDEN_PREFIX: Final[str] = "cyc.hir.semantic_analysis"


@dataclass(frozen=True, slots=True)
class ForbiddenFeatureImport:
    """Represent a site where a lower layer imports a concrete HIR semantic-analysis implementation."""

    path: str
    line: int
    target: str

    def as_json(self) -> dict[str, object]:
        """Return a stable machine-readable report."""

        return {"path": self.path, "line": self.line, "target": self.target}


def audit_forbidden_feature_imports(root: Path) -> tuple[ForbiddenFeatureImport, ...]:
    """Scan MIR/codegen for direct imports of HIR semantic-analysis implementations.

    Args:
        root: Repository root directory.

    Returns:
        Violating imports sorted by path, line number, and target.
    """

    findings: list[ForbiddenFeatureImport] = []
    for path in iter_python_sources(root, source_roots=_LOWER_STAGES):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            target = _import_target(node)
            if target is None or not target.startswith(_FORBIDDEN_PREFIX):
                continue
            findings.append(
                ForbiddenFeatureImport(
                    path=path.relative_to(root).as_posix(),
                    line=cast(ast.Import | ast.ImportFrom, node).lineno,
                    target=target,
                )
            )
    return tuple(sorted(findings, key=lambda item: (item.path, item.line, item.target)))


def _import_target(node: ast.AST) -> str | None:
    if isinstance(node, ast.Import):
        names = tuple(alias.name for alias in node.names)
        return names[0] if names else None
    if isinstance(node, ast.ImportFrom):
        if node.level != 0 or node.module is None:
            return None
        return node.module
    return None


def main(argv: list[str] | None = None) -> int:
    """Run the feature-import audit and emit JSON."""

    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    _ = parser.add_argument("--json", action="store_true")
    parsed = cast(dict[str, object], vars(parser.parse_args(argv)))
    root = parsed.get("root")
    as_json = parsed.get("json")
    if not isinstance(root, Path) or not isinstance(as_json, bool):
        raise TypeError("feature dependency audit arguments have invalid types")
    findings = audit_forbidden_feature_imports(root.resolve())
    payload = {
        "passed": not findings,
        "findings": [item.as_json() for item in findings],
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("Feature dependency audit: " + ("passed" if not findings else "failed"))
        for item in findings:
            print(f"  {item.path}:{item.line}: {item.target}")
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
