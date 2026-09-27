"""审计 TypeFlow engine 方法调用图与真实递归职责闭包。"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

__all__: list[str] = [
    "MethodEdge",
    "MethodNode",
    "TypeFlowMethodAuditResult",
    "audit_typeflow_method_dependencies",
]

_ENGINE_PART_GLOBS: Final[tuple[str, ...]] = (
    "_engine_*_part_*.py",
    "engine_*.py",
)


@dataclass(frozen=True, order=True, slots=True)
class MethodNode:
    """表示 TypeFlow engine 中一个有明确职责归属的方法。"""

    owner: str
    method: str
    path: str
    line: int

    @property
    def key(self) -> str:
        """返回稳定的方法节点标识。"""

        return f"{self.owner}.{self.method}"

    def as_json(self) -> dict[str, object]:
        """返回机器可读节点。"""

        return {
            "key": self.key,
            "owner": self.owner,
            "method": self.method,
            "path": self.path,
            "line": self.line,
        }


@dataclass(frozen=True, order=True, slots=True)
class MethodEdge:
    """表示两个 TypeFlow engine 方法间的一条静态调用边。"""

    source: str
    target: str

    def as_json(self) -> dict[str, str]:
        """返回机器可读调用边。"""

        return {"source": self.source, "target": self.target}


@dataclass(frozen=True, slots=True)
class TypeFlowMethodAuditResult:
    """汇总 TypeFlow 方法图、递归闭包和未解析 capability。"""

    nodes: tuple[MethodNode, ...]
    edges: tuple[MethodEdge, ...]
    recursive_sccs: tuple[tuple[str, ...], ...]
    cross_owner_edges: tuple[MethodEdge, ...]
    unresolved_calls: tuple[tuple[str, str], ...]

    def as_json(self) -> dict[str, object]:
        """返回稳定的机器可读报告。"""

        return {
            "summary": {
                "method_count": len(self.nodes),
                "edge_count": len(self.edges),
                "recursive_scc_count": len(self.recursive_sccs),
                "cross_owner_edge_count": len(self.cross_owner_edges),
                "unresolved_call_count": len(self.unresolved_calls),
            },
            "nodes": [node.as_json() for node in self.nodes],
            "edges": [edge.as_json() for edge in self.edges],
            "recursive_sccs": [list(members) for members in self.recursive_sccs],
            "cross_owner_edges": [edge.as_json() for edge in self.cross_owner_edges],
            "unresolved_calls": [
                {"source": source, "method": method}
                for source, method in self.unresolved_calls
            ],
        }


def audit_typeflow_method_dependencies(root: Path) -> TypeFlowMethodAuditResult:
    """扫描 TypeFlow engine 分片并构造方法调用图。

    Args:
        root: 仓库根目录。

    Returns:
        方法节点、调用边、递归 SCC、跨职责边与未解析调用的审计结果。
    """

    typeflow_root = root / "typeflow"
    paths = {
        path for pattern in _ENGINE_PART_GLOBS for path in typeflow_root.glob(pattern)
    }
    parsed = tuple(_parsed_part(path, root) for path in sorted(paths))
    nodes = tuple(sorted(node for part in parsed for node, _method in part))
    nodes_by_method = _nodes_by_method(nodes)
    edges: set[MethodEdge] = set()
    unresolved_calls: set[tuple[str, str]] = set()
    for part in parsed:
        for source, method in part:
            for called_method in _self_calls(method):
                targets = nodes_by_method.get(called_method, ())
                if len(targets) != 1:
                    unresolved_calls.add((source.key, called_method))
                    continue
                edges.add(MethodEdge(source=source.key, target=targets[0].key))
    sorted_edges = tuple(sorted(edges))
    owner_by_key = {node.key: node.owner for node in nodes}
    cross_owner_edges = tuple(
        edge
        for edge in sorted_edges
        if owner_by_key[edge.source] != owner_by_key[edge.target]
    )
    recursive_sccs = _recursive_sccs(tuple(node.key for node in nodes), sorted_edges)
    return TypeFlowMethodAuditResult(
        nodes=nodes,
        edges=sorted_edges,
        recursive_sccs=recursive_sccs,
        cross_owner_edges=cross_owner_edges,
        unresolved_calls=tuple(sorted(unresolved_calls)),
    )


def _parsed_part(
    path: Path, root: Path
) -> tuple[tuple[MethodNode, ast.FunctionDef | ast.AsyncFunctionDef], ...]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    owner = _owner_from_path(path)
    relative_path = path.relative_to(root).as_posix()
    methods: list[tuple[MethodNode, ast.FunctionDef | ast.AsyncFunctionDef]] = []
    for statement in tree.body:
        if not isinstance(statement, ast.ClassDef):
            continue
        for member in statement.body:
            if not isinstance(member, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            methods.append(
                (
                    MethodNode(
                        owner=owner,
                        method=member.name,
                        path=relative_path,
                        line=member.lineno,
                    ),
                    member,
                )
            )
    return tuple(methods)


def _owner_from_path(path: Path) -> str:
    stem = path.stem
    if stem.startswith("_engine_") and "_part_" in stem:
        prefix = "_engine_"
        suffix = "_part_"
        return stem[len(prefix) : stem.index(suffix)]
    if stem.startswith("engine_"):
        return stem[len("engine_") :]
    if not stem.startswith("engine_"):
        raise ValueError(f"not a TypeFlow engine part path: {path}")
    return stem[len("engine_") :]


def _nodes_by_method(
    nodes: Iterable[MethodNode],
) -> Mapping[str, tuple[MethodNode, ...]]:
    grouped: dict[str, list[MethodNode]] = {}
    for node in nodes:
        grouped.setdefault(node.method, []).append(node)
    return {method: tuple(values) for method, values in grouped.items()}


def _self_calls(method: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[str, ...]:
    calls: set[str] = set()
    for node in ast.walk(method):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        receiver = node.func.value
        if isinstance(receiver, ast.Name) and receiver.id in {"self", "cls"}:
            calls.add(node.func.attr)
    return tuple(sorted(calls))


def _recursive_sccs(
    nodes: tuple[str, ...], edges: tuple[MethodEdge, ...]
) -> tuple[tuple[str, ...], ...]:
    adjacency: dict[str, tuple[str, ...]] = {node: () for node in nodes}
    targets: dict[str, set[str]] = {node: set() for node in nodes}
    for edge in edges:
        targets[edge.source].add(edge.target)
    adjacency = {node: tuple(sorted(values)) for node, values in targets.items()}

    index = 0
    indices: dict[str, int] = {}
    lowlinks: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[tuple[str, ...]] = []

    def visit(node: str) -> None:
        nonlocal index
        indices[node] = index
        lowlinks[node] = index
        index += 1
        stack.append(node)
        on_stack.add(node)
        for target in adjacency[node]:
            if target not in indices:
                visit(target)
                lowlinks[node] = min(lowlinks[node], lowlinks[target])
            elif target in on_stack:
                lowlinks[node] = min(lowlinks[node], indices[target])
        if lowlinks[node] != indices[node]:
            return
        component: list[str] = []
        while stack:
            member = stack.pop()
            on_stack.remove(member)
            component.append(member)
            if member == node:
                break
        members = tuple(sorted(component))
        if len(members) > 1 or MethodEdge(node, node) in edges:
            components.append(members)

    for node in nodes:
        if node not in indices:
            visit(node)
    return tuple(sorted(components, key=lambda members: (-len(members), members)))
