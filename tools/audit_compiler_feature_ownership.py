"""Audit ownership and import boundaries for HIR/MIR/codegen grammar units."""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tools.python_source_inventory import (
    COMPILER_SOURCE_ROOTS,
    iter_python_sources,
    module_name_for_path,
)

__all__: list[str] = [
    "FeatureOwnershipFinding",
    "audit_compiler_feature_ownership",
    "main",
]

_MANIFEST_NAME: Final[str] = "compiler_feature_ownership.json"
_SCHEMA_VERSION: Final[int] = 1
_STAGE_BY_ROOT: Final[dict[str, str]] = {
    "cyc/hir": "hir",
    "cyc/mir": "mir",
    "cyc/codegen": "codegen",
}
_COMPOSITION_ROOT_ROLE: Final[str] = "composition_root"
_IMPLEMENTATION_ROLE: Final[str] = "implementation"
_BOUNDARY_ROLES: Final[frozenset[str]] = frozenset({"contract", "host", "model"})


@dataclass(frozen=True, slots=True)
class FeatureOwnershipFinding:
    """Represent a locatable feature ownership or import-policy violation."""

    code: str
    path: str
    line: int
    detail: str

    def as_json(self) -> dict[str, object]:
        """Return a stable machine-readable result."""

        return {
            "code": self.code,
            "path": self.path,
            "line": self.line,
            "detail": self.detail,
        }


@dataclass(frozen=True, slots=True)
class _ModuleOwner:
    path: str
    stage: str
    feature: str
    role: str


@dataclass(frozen=True, slots=True)
class _Arguments:
    """Store typed CLI arguments for the ownership audit."""

    root: Path
    as_json: bool


def audit_compiler_feature_ownership(
    root: Path,
) -> tuple[FeatureOwnershipFinding, ...]:
    """Audit compiler feature manifests, composition roots, and concrete implementation imports."""

    manifest = _load_manifest(root)
    paths = iter_python_sources(root, source_roots=COMPILER_SOURCE_ROOTS)
    owners: dict[str, _ModuleOwner] = {}
    findings: list[FeatureOwnershipFinding] = []
    for path in paths:
        relative = path.relative_to(root).as_posix()
        stage = _stage_for_path(relative)
        feature = _feature_for_path(relative, manifest)
        role = _role_for_path(relative, manifest, manifest["composition_roots"])
        if feature is None:
            findings.append(
                FeatureOwnershipFinding(
                    "unclassified-module",
                    relative,
                    1,
                    "module is missing feature ownership",
                )
            )
            continue
        module = module_name_for_path(root, path)
        owners[module] = _ModuleOwner(relative, stage, feature, role)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        findings.extend(_audit_module_imports(tree, relative, module, owners, manifest))
        findings.extend(_audit_host_bases(tree, relative, module, owners))

    # Imports are resolved only after all source owners are known.
    findings = [finding for finding in findings if finding.code != "concrete-cross-feature-import"]
    findings.extend(_audit_all_imports(root, paths, owners, manifest))
    return tuple(sorted(findings, key=lambda item: (item.path, item.line, item.code)))


def _load_manifest(root: Path) -> dict[str, object]:
    raw_payload = cast(object, json.loads((root / "tools" / _MANIFEST_NAME).read_text()))
    if not isinstance(raw_payload, dict):
        raise TypeError("invalid compiler feature ownership manifest")
    payload = cast(dict[str, object], raw_payload)
    if payload.get("schema_version") != _SCHEMA_VERSION:
        raise ValueError("invalid compiler feature ownership manifest")
    return payload


def _stage_for_path(relative: str) -> str:
    for prefix, stage in _STAGE_BY_ROOT.items():
        if relative == prefix or relative.startswith(prefix + "/"):
            return stage
    raise ValueError(f"path is outside compiler roots: {relative}")


def _feature_for_path(relative: str, manifest: dict[str, object]) -> str | None:
    raw_patterns = cast(dict[str, object], manifest["feature_patterns"])
    for feature, patterns in raw_patterns.items():
        if any(fnmatch.fnmatch(relative, pattern) for pattern in cast(list[str], patterns)):
            return feature
    return None


def _role_for_path(
    relative: str,
    manifest: dict[str, object],
    composition_roots: object,
) -> str:
    module = ".".join(Path(relative).with_suffix("").parts)
    if module in cast(list[str], composition_roots):
        return _COMPOSITION_ROOT_ROLE
    raw_patterns = cast(dict[str, object], manifest["role_patterns"])
    for role, patterns in raw_patterns.items():
        if any(fnmatch.fnmatch(relative, pattern) for pattern in cast(list[str], patterns)):
            return role
    return _IMPLEMENTATION_ROLE


def _audit_module_imports(
    tree: ast.AST,
    relative: str,
    module: str,
    owners: dict[str, _ModuleOwner],
    manifest: dict[str, object],
) -> tuple[FeatureOwnershipFinding, ...]:
    del module, owners
    findings: list[FeatureOwnershipFinding] = []
    source_role = _role_for_path(
        relative,
        manifest,
        manifest["composition_roots"],
    )
    for node in ast.walk(tree):
        imported = _import_target(node)
        if imported is None:
            continue
        target, line = imported
        if source_role != _COMPOSITION_ROOT_ROLE and target in {
            "cyc.hir.semantic_analysis.type_inference",
            "cyc.mir.lower",
            "cyc.codegen.llvm_gen",
        }:
            findings.append(
                FeatureOwnershipFinding("composition-root-import", relative, line, target)
            )
    return tuple(findings)


def _audit_host_bases(
    tree: ast.AST,
    relative: str,
    module: str,
    owners: dict[str, _ModuleOwner],
) -> tuple[FeatureOwnershipFinding, ...]:
    del module, owners
    if not relative.endswith("_host.py"):
        return ()
    findings: list[FeatureOwnershipFinding] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for base in node.bases:
            if isinstance(base, ast.Name) and base.id.endswith("Mixin"):
                findings.append(
                    FeatureOwnershipFinding(
                        "host-inherits-concrete-mixin",
                        relative,
                        base.lineno,
                        base.id,
                    )
                )
    return tuple(findings)


def _audit_all_imports(
    root: Path,
    paths: tuple[Path, ...],
    owners: dict[str, _ModuleOwner],
    manifest: dict[str, object],
) -> tuple[FeatureOwnershipFinding, ...]:
    del manifest
    findings: list[FeatureOwnershipFinding] = []
    for path in paths:
        relative = path.relative_to(root).as_posix()
        source = owners.get(module_name_for_path(root, path))
        if source is None or source.role != _IMPLEMENTATION_ROLE:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        type_checking_import_lines = _type_checking_import_lines(tree)
        for node in ast.walk(tree):
            imported = _import_target(node)
            if imported is None:
                continue
            target_name, line = imported
            if line in type_checking_import_lines:
                # Type-only contracts may name the composition root without creating
                # a runtime feature dependency or service-locator edge.
                continue
            target = owners.get(target_name)
            if target is None or target.stage != source.stage:
                continue
            if target.role == _COMPOSITION_ROOT_ROLE:
                findings.append(
                    FeatureOwnershipFinding("composition-root-import", relative, line, target_name)
                )
            elif target.role in _BOUNDARY_ROLES:
                continue
            elif (
                target.role == _IMPLEMENTATION_ROLE
                and target.feature != source.feature
                and target.feature != "shared"
            ):
                findings.append(
                    FeatureOwnershipFinding(
                        "concrete-cross-feature-import",
                        relative,
                        line,
                        f"{source.feature} -> {target.feature}: {target_name}",
                    )
                )
    return tuple(findings)


def _type_checking_import_lines(tree: ast.AST) -> set[int]:
    """Return line numbers of imports inside ``if TYPE_CHECKING`` branches."""

    lines: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.If):
            continue
        test = node.test
        is_type_checking = isinstance(test, ast.Name) and test.id == "TYPE_CHECKING"
        if not is_type_checking:
            continue
        for child in ast.walk(node):
            if isinstance(child, (ast.Import, ast.ImportFrom)):
                lines.add(child.lineno)
    return lines


def _import_target(node: ast.AST) -> tuple[str, int] | None:
    if isinstance(node, ast.Import):
        return (node.names[0].name, node.lineno) if node.names else None
    if isinstance(node, ast.ImportFrom) and node.level == 0:
        return (node.module, node.lineno) if node.module is not None else None
    return None


def _parse_args(argv: Sequence[str] | None) -> _Arguments:
    """Parse and narrow CLI arguments for the ownership audit."""

    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("--root", type=Path, default=_ROOT)
    _ = parser.add_argument("--json", action="store_true")
    values = cast(Mapping[str, object], vars(parser.parse_args(argv)))
    root = values.get("root")
    as_json = values.get("json")
    if not isinstance(root, Path) or not isinstance(as_json, bool):
        raise TypeError("feature ownership audit arguments have invalid types")
    return _Arguments(root=root, as_json=as_json)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the ownership/import-policy audit and emit JSON."""

    args = _parse_args(argv)
    root = args.root
    findings = audit_compiler_feature_ownership(root.resolve())
    payload = {
        "passed": not findings,
        "findings": [finding.as_json() for finding in findings],
    }
    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print("Compiler feature ownership audit: " + ("passed" if not findings else "failed"))
        for finding in findings:
            print(f"  {finding.path}:{finding.line}: {finding.code}: {finding.detail}")
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
