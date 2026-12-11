"""Neutral read-only scope contract consumed by HIR declaration nodes."""

from __future__ import annotations

from typing import Protocol

__all__: list[str] = ["OverloadSetView", "ScopeOverloadView", "SemanticScopeView"]


class OverloadSetView[FunctionT](Protocol):
    """Minimal read-only surface of a declaration-scope overload set."""

    funcs: list[FunctionT]


class ScopeOverloadView[FunctionT](Protocol):
    """Overload surface required by HIR nodes referencing a scope."""

    overloads: dict[str, OverloadSetView[FunctionT]]


class SemanticScopeView[NodeT, FunctionT](ScopeOverloadView[FunctionT], Protocol):
    """Scope surface required by semantic nodes to perform name and overload lookups."""

    parent: SemanticScopeView[NodeT, FunctionT] | None
    symbols: dict[str, NodeT]

    def lookup(self, name: str) -> NodeT | None:
        """Look up a name along parent scopes."""

        ...

    def lookup_local(self, name: str) -> NodeT | None:
        """Look up a name binding only in the current scope."""

        ...

    def define(self, name: str, node: NodeT) -> None:
        """Bind a name in the current scope."""

        ...

    def add_definition(self, func: FunctionT) -> OverloadSetView[FunctionT]:
        """Register a function overload in the current scope."""

        ...

    def lookup_overloads(self, name: str) -> OverloadSetView[FunctionT] | None:
        """Look up an overload set along the scope chain."""

        ...
