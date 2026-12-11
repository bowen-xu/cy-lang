"""Define explicit state for exception payload borrow analysis."""

from __future__ import annotations

from dataclasses import dataclass, field

__all__: list[str] = ["PayloadAliasState", "PayloadVisitKey"]


PayloadVisitKey = tuple[int, str, str]


@dataclass(slots=True)
class PayloadAliasState:
    """Maintain alias and recursion state along a payload borrow-analysis path."""

    reference_names: set[str] = field(default_factory=set)
    container_names: set[str] = field(default_factory=set)
    local_alias_groups: dict[str, set[str]] = field(default_factory=dict)
    visiting: set[PayloadVisitKey] = field(default_factory=set)
