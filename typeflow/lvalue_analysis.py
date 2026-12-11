"""Provide stateless queries on TypeFlow lvalue expressions and target encodings."""

from __future__ import annotations

from typing import cast

from typeflow.model import Expr, FieldAccess, IndexAccess, Literal, Name

__all__: list[str] = [
    "is_potential_lvalue_expression",
    "lvalue_expression_root_name",
    "lvalue_owner_expression_from_target",
]


def is_potential_lvalue_expression(expr: Expr) -> bool:
    """Return whether an expression shape can represent an addressable lvalue."""

    return lvalue_expression_root_name(expr) is not None


def lvalue_expression_root_name(expr: Expr) -> str | None:
    """Return the root name of a name, field, or index lvalue."""

    if isinstance(expr, Name):
        return expr.name
    if isinstance(expr, (FieldAccess, IndexAccess)):
        return lvalue_expression_root_name(expr.receiver)
    return None


def lvalue_owner_expression_from_target(owner: object) -> Expr | None:
    """Recover a stable owner expression from a TypeFlow lvalue target encoding."""

    if isinstance(owner, str):
        return Name(owner)
    if not isinstance(owner, tuple) or not owner:
        return None
    target = cast("tuple[object, ...]", owner)
    kind = target[0]
    if kind == "field" and len(target) == 3 and isinstance(target[2], str):
        receiver = lvalue_owner_expression_from_target(target[1])
        return FieldAccess(receiver, target[2]) if receiver is not None else None
    if kind == "index" and len(target) == 3:
        receiver = lvalue_owner_expression_from_target(target[1])
        return (
            IndexAccess(receiver, Literal(target[2])) if receiver is not None else None
        )
    if kind == "index_dynamic" and len(target) == 3:
        receiver = lvalue_owner_expression_from_target(target[1])
        index_expr = _expression_from_target_marker(target[2])
        return (
            IndexAccess(receiver, index_expr)
            if receiver is not None and index_expr is not None
            else None
        )
    return None


def _expression_from_target_marker(marker: object) -> Expr | None:
    if isinstance(marker, Expr):
        return marker
    try:
        _ = hash(marker)
    except TypeError:
        return None
    return Literal(marker)
