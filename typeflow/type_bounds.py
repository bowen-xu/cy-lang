"""Stateless join rules for TypeFlow upper type bounds."""

from __future__ import annotations

from typeflow.types import TypeKey

__all__: list[str] = ["join_top_bounds"]


def join_top_bounds(left: TypeKey | None, right: TypeKey | None) -> TypeKey | None:
    """Join two compatible upper type bounds."""

    if left == right:
        return left
    if left is None or right is None:
        return None
    return None
