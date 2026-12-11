"""Provide the type, source expression, and iteration-element model for a dict view."""

from __future__ import annotations

from typing import TypeGuard

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirExpression,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)

__all__: list[str] = [
    "dict_view_iter_type",
    "dict_view_key_type",
    "dict_view_source_expr",
    "dict_view_storage_type",
    "dict_view_value_type",
    "is_dict_view_type",
]


def is_dict_view_type(typ: HirType | None) -> TypeGuard[HirUnresolvedType]:
    """Return whether a type is a `dict.values` or `dict.items` view."""

    return isinstance(typ, HirUnresolvedType) and typ.name in {
        "dict.values",
        "dict.items",
    }


def dict_view_source_expr(expr: HirExpression) -> HirExpression:
    """Extract the source dict expression corresponding to a dict view call."""

    if not (
        isinstance(expr, HirCall)
        and isinstance(expr.callee, HirAttr)
        and expr.callee.name in {"values", "items"}
        and not expr.args
        and not expr.kwargs
    ):
        raise TypeError("dict view iteration expects dict.values() or dict.items()")
    return expr.callee.obj


def dict_view_storage_type(typ: HirType) -> HirType:
    """Construct a MIR storage type from a canonical view type."""

    if not is_dict_view_type(typ):
        return typ
    storage = HirUnresolvedType(name=f"{typ.name}.view.storage")
    storage.dict_view_metadata.key = typ.dict_view_metadata.key
    storage.dict_view_metadata.value = typ.dict_view_metadata.value
    return storage


def dict_view_key_type(view_type: HirUnresolvedType) -> HirType:
    """Return the key type of a dict view and verify metadata completeness."""

    key = view_type.dict_view_metadata.key
    if key is None:
        raise TypeError(f"{view_type} is missing its key type")
    return key


def dict_view_value_type(view_type: HirUnresolvedType) -> HirType:
    """Return the value type of a dict view and verify metadata completeness."""

    value = view_type.dict_view_metadata.value
    if value is None:
        raise TypeError(f"{view_type} is missing its value type")
    return value


def dict_view_iter_type(view_type: HirUnresolvedType) -> HirType:
    """Return the element type for `values` or the 2-tuple type for `items`."""

    if view_type.name == "dict.values":
        return dict_view_value_type(view_type)
    return HirTupleType(
        elements=[
            dict_view_key_type(view_type),
            dict_view_value_type(view_type),
        ]
    )
