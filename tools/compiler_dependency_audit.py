"""Audit compiler stage dependencies and import strongly connected components."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, cast

from tools.python_source_inventory import iter_python_sources, module_name_for_path

__all__: list[str] = [
    "CompilerDependencyAuditResult",
    "DependencyPolicy",
    "ImportEdge",
    "ImportScc",
    "audit_compiler_dependencies",
    "dependency_policy_from_json",
]


_STAGE_PACKAGE_PREFIXES: Final[tuple[tuple[str, str], ...]] = (
    ("hir", "cyc.hir"),
    ("mir", "cyc.mir"),
    ("codegen", "cyc.codegen"),
)
_FORBIDDEN_STAGE_TARGETS: Final[Mapping[str, frozenset[str]]] = {
    "hir": frozenset({"mir", "codegen"}),
    "mir": frozenset({"codegen"}),
}


@dataclass(frozen=True, order=True, slots=True)
class ImportEdge:
    """Represent a static import edge between two Python modules."""

    source: str
    target: str

    def as_json(self) -> dict[str, str]:
        """Return a stable, machine-readable JSON object."""

        return {"source": self.source, "target": self.target}


@dataclass(frozen=True, slots=True)
class ImportScc:
    """Represent a nontrivial strongly connected component in the import graph."""

    stage: str
    category: str
    members: tuple[str, ...]

    def as_json(self) -> dict[str, object]:
        """Return a stable, machine-readable JSON object."""

        return {
            "stage": self.stage,
            "category": self.category,
            "members": list(self.members),
        }


@dataclass(frozen=True, slots=True)
class DependencyPolicy:
    """Record the exact stage edges and SCC member sets allowed during migration."""

    schema_version: int
    stage_edges: frozenset[ImportEdge]
    scc_edges: frozenset[ImportEdge]
    sccs: tuple[ImportScc, ...]


@dataclass(frozen=True, slots=True)
class CompilerDependencyAuditResult:
    """Summarize reverse stage dependencies, SCCs, and baseline comparison results."""

    module_count: int
    edge_count: int
    forbidden_stage_edges: tuple[ImportEdge, ...]
    scc_edges: tuple[ImportEdge, ...]
    sccs: tuple[ImportScc, ...]
    violations: tuple[str, ...]

    @property
    def passed(self) -> bool:
        """Report whether the current dependency policy is satisfied."""

        return not self.violations

    def as_json(self) -> dict[str, object]:
        """Return the full machine-readable report categorized by stage and SCC."""

        stage_reports: dict[str, dict[str, object]] = {}
        for stage, _prefix in _STAGE_PACKAGE_PREFIXES:
            stage_reports[stage] = {
                "forbidden_edges": [
                    edge.as_json()
                    for edge in self.forbidden_stage_edges
                    if _stage_for_module(edge.source) == stage
                ],
                "sccs": [scc.as_json() for scc in self.sccs if scc.stage == stage],
            }
        return {
            "passed": self.passed,
            "summary": {
                "module_count": self.module_count,
                "edge_count": self.edge_count,
                "forbidden_stage_edge_count": len(self.forbidden_stage_edges),
                "scc_edge_count": len(self.scc_edges),
                "scc_count": len(self.sccs),
            },
            "stages": stage_reports,
            "scc_edges": [edge.as_json() for edge in self.scc_edges],
            "sccs": [scc.as_json() for scc in self.sccs],
            "violations": list(self.violations),
        }


def dependency_policy_from_json(payload: object) -> DependencyPolicy:
    """Construct a dependency audit policy from parsed JSON.

    Args:
        payload: Root policy object returned by `json.loads()`.

    Returns:
        Schema-validated dependency policy.

    Raises:
        TypeError: If the root policy object or any member has an invalid type.
        ValueError: If the policy structure or schema version is unsupported.
    """

    if not isinstance(payload, dict):
        raise TypeError("compiler dependency policy root must be an object")
    policy_mapping = cast(Mapping[str, object], payload)
    schema_version = policy_mapping.get("schema_version")
    if schema_version != 1:
        raise ValueError(f"unsupported compiler dependency policy schema: {schema_version!r}")
    raw_stage_edges = policy_mapping.get("stage_edges")
    raw_scc_edges = policy_mapping.get("scc_edges")
    raw_sccs = policy_mapping.get("sccs")
    if (
        not isinstance(raw_stage_edges, list)
        or not isinstance(raw_scc_edges, list)
        or not isinstance(raw_sccs, list)
    ):
        raise TypeError(
            "compiler dependency policy requires stage_edges, scc_edges, and sccs lists"
        )
    stage_edges = frozenset(
        _import_edge_from_json(item) for item in cast(list[object], raw_stage_edges)
    )
    scc_edges = frozenset(
        _import_edge_from_json(item) for item in cast(list[object], raw_scc_edges)
    )
    sccs = tuple(
        sorted(
            (_import_scc_from_json(item) for item in cast(list[object], raw_sccs)),
            key=_scc_sort_key,
        )
    )
    return DependencyPolicy(
        schema_version=1,
        stage_edges=stage_edges,
        scc_edges=scc_edges,
        sccs=sccs,
    )


def audit_compiler_dependencies(
    root: Path,
    *,
    policy: DependencyPolicy | None = None,
) -> CompilerDependencyAuditResult:
    """Scan the compiler import graph and check stage edges and the SCC baseline.

    Args:
        root: Repository root directory.
        policy: Allowed migration residuals; when `None`, only an inventory is generated.

    Returns:
        Immutable report containing the categorized inventory and policy violations.
    """

    module_paths = _compiler_module_paths(root)
    edges = _scan_import_edges(module_paths)
    forbidden_stage_edges = tuple(sorted(_forbidden_stage_edges(edges)))
    sccs = tuple(sorted(_import_sccs(module_paths, edges), key=_scc_sort_key))
    scc_edges = tuple(sorted(_edges_within_sccs(edges, sccs)))
    violations = _policy_violations(forbidden_stage_edges, scc_edges, sccs, policy)
    return CompilerDependencyAuditResult(
        module_count=len(module_paths),
        edge_count=len(edges),
        forbidden_stage_edges=forbidden_stage_edges,
        scc_edges=scc_edges,
        sccs=sccs,
        violations=violations,
    )


def _import_edge_from_json(payload: object) -> ImportEdge:
    if not isinstance(payload, dict):
        raise TypeError("stage edge entries must be objects")
    edge_mapping = cast(Mapping[str, object], payload)
    source = edge_mapping.get("source")
    target = edge_mapping.get("target")
    if not isinstance(source, str) or not isinstance(target, str):
        raise TypeError("stage edge source and target must be strings")
    return ImportEdge(source=source, target=target)


def _import_scc_from_json(payload: object) -> ImportScc:
    if not isinstance(payload, dict):
        raise TypeError("SCC entries must be objects")
    scc_mapping = cast(Mapping[str, object], payload)
    stage = scc_mapping.get("stage")
    category = scc_mapping.get("category")
    members = scc_mapping.get("members")
    if not isinstance(stage, str) or not isinstance(category, str) or not isinstance(members, list):
        raise TypeError("SCC entries require stage, category, and members")
    if not members:
        raise ValueError("SCC members must be a non-empty string list")
    member_names: set[str] = set()
    for member in cast(list[object], members):
        if not isinstance(member, str):
            raise TypeError("SCC members must be a non-empty string list")
        member_names.add(member)
    return ImportScc(stage=stage, category=category, members=tuple(sorted(member_names)))


def _compiler_module_paths(root: Path) -> dict[str, Path]:
    source_roots = tuple(
        package_prefix.replace(".", "/") for _stage, package_prefix in _STAGE_PACKAGE_PREFIXES
    )
    return {
        module_name_for_path(root, path): path
        for path in iter_python_sources(root, source_roots=source_roots)
    }


def _scan_import_edges(module_paths: Mapping[str, Path]) -> frozenset[ImportEdge]:
    known_modules = frozenset(module_paths)
    edges: set[ImportEdge] = set()
    for source, path in module_paths.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = _known_import_target(alias.name, known_modules)
                    if target is not None:
                        edges.add(ImportEdge(source=source, target=target))
            elif isinstance(node, ast.ImportFrom):
                for target in _resolve_import_from(source, node, known_modules):
                    edges.add(ImportEdge(source=source, target=target))
    return frozenset(edges)


def _known_import_target(name: str, known_modules: frozenset[str]) -> str | None:
    candidate = name
    while candidate:
        if candidate in known_modules:
            return candidate
        candidate = candidate.rpartition(".")[0]
    return None


def _resolve_import_from(
    source: str,
    node: ast.ImportFrom,
    known_modules: frozenset[str],
) -> frozenset[str]:
    if node.level:
        package_parts = source.split(".")[:-1]
        retained = len(package_parts) - node.level + 1
        if retained < 0:
            return frozenset()
        prefix = package_parts[:retained]
        if node.module:
            prefix.extend(node.module.split("."))
        imported_name = ".".join(prefix)
    else:
        imported_name = node.module or ""
    targets: set[str] = set()
    if imported_name in known_modules:
        targets.add(imported_name)
    for alias in node.names:
        child = f"{imported_name}.{alias.name}" if imported_name else alias.name
        if child in known_modules:
            targets.add(child)
    if targets:
        return frozenset(targets)
    fallback = _known_import_target(imported_name, known_modules)
    return frozenset({fallback}) if fallback is not None else frozenset()


def _stage_for_module(module_name: str) -> str | None:
    for stage, prefix in _STAGE_PACKAGE_PREFIXES:
        if module_name == prefix or module_name.startswith(f"{prefix}."):
            return stage
    return None


def _forbidden_stage_edges(edges: Iterable[ImportEdge]) -> set[ImportEdge]:
    findings: set[ImportEdge] = set()
    for edge in edges:
        source_stage = _stage_for_module(edge.source)
        target_stage = _stage_for_module(edge.target)
        if source_stage is None or target_stage is None:
            continue
        if target_stage in _FORBIDDEN_STAGE_TARGETS.get(source_stage, frozenset()):
            findings.add(edge)
    return findings


def _import_sccs(
    module_paths: Mapping[str, Path],
    edges: Iterable[ImportEdge],
) -> list[ImportScc]:
    adjacency: dict[str, set[str]] = {module: set() for module in module_paths}
    for edge in edges:
        adjacency[edge.source].add(edge.target)
    result: list[ImportScc] = []
    for members in _strongly_connected_components(adjacency):
        if len(members) == 1 and members[0] not in adjacency[members[0]]:
            continue
        stages = {_stage_for_module(member) for member in members}
        stage = stages.pop() if len(stages) == 1 else "cross_stage"
        result.append(
            ImportScc(
                stage=stage or "unknown",
                category=_scc_category(members),
                members=tuple(sorted(members)),
            )
        )
    return result


def _strongly_connected_components(
    adjacency: Mapping[str, set[str]],
) -> list[tuple[str, ...]]:
    index = 0
    indexes: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    active: set[str] = set()
    components: list[tuple[str, ...]] = []

    def visit(module: str) -> None:
        nonlocal index
        indexes[module] = index
        lowlinks[module] = index
        index += 1
        stack.append(module)
        active.add(module)
        for target in sorted(adjacency[module]):
            if target not in indexes:
                visit(target)
                lowlinks[module] = min(lowlinks[module], lowlinks[target])
            elif target in active:
                lowlinks[module] = min(lowlinks[module], indexes[target])
        if lowlinks[module] != indexes[module]:
            return
        component: list[str] = []
        while stack:
            target = stack.pop()
            active.remove(target)
            component.append(target)
            if target == module:
                break
        components.append(tuple(sorted(component)))

    for module in sorted(adjacency):
        if module not in indexes:
            visit(module)
    return components


def _edges_within_sccs(
    edges: Iterable[ImportEdge],
    sccs: Sequence[ImportScc],
) -> set[ImportEdge]:
    member_groups = tuple(frozenset(scc.members) for scc in sccs)
    return {
        edge
        for edge in edges
        if any(edge.source in members and edge.target in members for members in member_groups)
    }


def _scc_category(members: Sequence[str]) -> str:
    has_fragment = any(_is_private_fragment(member) for member in members)
    has_facade = any(not _is_private_fragment(member) for member in members)
    return "facade_fragment" if has_fragment and has_facade else "module_cycle"


def _is_private_fragment(module_name: str) -> bool:
    return module_name.rpartition(".")[2].startswith("_")


def _policy_violations(
    forbidden_stage_edges: Sequence[ImportEdge],
    scc_edges: Sequence[ImportEdge],
    sccs: Sequence[ImportScc],
    policy: DependencyPolicy | None,
) -> tuple[str, ...]:
    if policy is None:
        return ()
    violations: list[str] = []
    for edge in forbidden_stage_edges:
        if edge not in policy.stage_edges:
            violations.append(f"new forbidden stage edge: {edge.source} -> {edge.target}")
    for edge in scc_edges:
        if edge not in policy.scc_edges:
            violations.append(
                f"new import edge inside residual SCC: {edge.source} -> {edge.target}"
            )
    for current in sccs:
        if not _scc_is_within_policy(current, policy.sccs):
            members = ", ".join(current.members)
            violations.append(f"new or expanded {current.stage}/{current.category} SCC: {members}")
    return tuple(violations)


def _scc_is_within_policy(current: ImportScc, allowed_sccs: Sequence[ImportScc]) -> bool:
    current_members = frozenset(current.members)
    return any(
        current.stage == allowed.stage
        and current.category == allowed.category
        and current_members <= frozenset(allowed.members)
        for allowed in allowed_sccs
    )


def _scc_sort_key(scc: ImportScc) -> tuple[str, str, tuple[str, ...]]:
    return scc.stage, scc.category, scc.members
