"""Allocate internal names within an HIR lexical scope without colliding with user names."""

from __future__ import annotations

from collections.abc import Iterable

from cyc.hir.nodes import (
    HirClass,
    HirFor,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirGlobal,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNode,
    HirNonlocal,
    HirTry,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.hir.traversal import walk_hir

__all__: list[str] = ["GeneratedNameAllocator"]


class GeneratedNameAllocator:
    """Maintain a deterministic occupied-name set for new internal declarations within a lexical scope."""

    def __init__(self, function: HirFunction, reserved: Iterable[str] = ()) -> None:
        self._occupied: set[str] = set(reserved)
        self._record_function(function)

    def allocate(self, preferred: str) -> str:
        """Return an unoccupied name and add it to the current allocation scope."""
        result = preferred
        suffix = 0
        while result in self._occupied:
            suffix += 1
            result = f"{preferred}__cy{suffix}"
        self._occupied.add(result)
        return result

    def _record_function(self, function: HirFunction) -> None:
        self._occupied.add(function.name)
        self._occupied.update(param.name for param in function.params)
        self._occupied.update(param.name for param in function.generic_params)
        roots: list[HirNode] = list(function.body)
        for param in function.params:
            if param.default is not None:
                roots.append(param.default)
        self._record_nodes(roots)

    def _record_nodes(self, roots: Iterable[HirNode]) -> None:
        for node in walk_hir(roots):
            if isinstance(
                node, (HirNameRef, HirVarDecl, HirTypeAlias, HirFunction, HirClass)
            ):
                self._occupied.add(node.name)
            if isinstance(
                node, (HirGenericClassConsExpr, HirGenericClassTypeObjectExpr)
            ):
                self._occupied.add(node.class_name)
            if isinstance(node, HirFunction):
                self._occupied.update(param.name for param in node.params)
                self._occupied.update(param.name for param in node.generic_params)
                for param in node.params:
                    if param.default is not None:
                        self._record_nodes([param.default])
            elif isinstance(node, HirFor):
                self._occupied.update(node.targets)
            elif isinstance(node, HirMatch):
                for case in node.cases:
                    self._record_match(case)
            elif isinstance(node, (HirGlobal, HirNonlocal)):
                self._occupied.update(node.names)
            elif isinstance(node, HirTry):
                self._occupied.update(
                    name for _, name, _ in node.except_clauses if name is not None
                )

    def _record_match(self, case: HirMatchCase) -> None:
        if case.bind_name is not None:
            self._occupied.add(case.bind_name)
        for child in (*case.pattern_elements, *case.pattern_fields):
            self._record_match(child)
