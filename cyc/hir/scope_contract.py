"""Neutral read-only scope contract consumed by HIR declaration nodes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Protocol

__all__: list[str] = [
    "CLONE_BOUNDARY_SCOPE_KEY",
    "CLONE_EXTERNAL_DECLARATION_KEY",
    "CloneKeepsRule",
    "CloneScopeBoundary",
    "OverloadSetView",
    "ParentScopeView",
    "ScopeOverloadView",
    "SemanticScopeView",
    "scope_is_within",
]

CLONE_BOUNDARY_SCOPE_KEY: Final[int] = -1
CLONE_EXTERNAL_DECLARATION_KEY: Final[int] = -2

type CloneKeepsRule = Callable[[dict[int, object], object], bool]


class ParentScopeView(Protocol):
    """Minimal parent-chain view used for lexical subtree boundary checks."""

    @property
    def parent(self) -> ParentScopeView | None:
        """Return the enclosing lexical scope, if any."""

        ...


@dataclass(frozen=True, slots=True)
class CloneScopeBoundary:
    """Marker stored in ``deepcopy`` memo tables to bound internal scope cloning."""

    root_scope: ParentScopeView


def scope_is_within(
    scope: ParentScopeView | None,
    boundary_scope: ParentScopeView | None,
) -> bool:
    """Report whether ``scope`` is ``boundary_scope`` or nested inside it."""

    if scope is None or boundary_scope is None:
        return False
    current: ParentScopeView | None = scope
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        if current is boundary_scope:
            return True
        seen.add(id(current))
        current = current.parent
    return False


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

    def binding_scope(self) -> SemanticScopeView[NodeT, FunctionT]:
        """Return the enclosing function or module scope that owns ordinary bindings."""

        ...
