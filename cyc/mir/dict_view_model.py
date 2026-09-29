"""提供 dict view 的类型、来源表达式和迭代元素模型。"""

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
    """判断类型是否为 `dict.values` 或 `dict.items` view。"""

    return isinstance(typ, HirUnresolvedType) and typ.name in {
        "dict.values",
        "dict.items",
    }


def dict_view_source_expr(expr: HirExpression) -> HirExpression:
    """提取 dict view 调用对应的源 dict 表达式。"""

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
    """由 canonical view type 构造 MIR storage type。"""

    if not is_dict_view_type(typ):
        return typ
    storage = HirUnresolvedType(name=f"{typ.name}.view.storage")
    storage.dict_view_metadata.key = typ.dict_view_metadata.key
    storage.dict_view_metadata.value = typ.dict_view_metadata.value
    return storage


def dict_view_key_type(view_type: HirUnresolvedType) -> HirType:
    """返回 dict view 的 key type，并检查 metadata 完整性。"""

    key = view_type.dict_view_metadata.key
    if key is None:
        raise TypeError(f"{view_type} is missing its key type")
    return key


def dict_view_value_type(view_type: HirUnresolvedType) -> HirType:
    """返回 dict view 的 value type，并检查 metadata 完整性。"""

    value = view_type.dict_view_metadata.value
    if value is None:
        raise TypeError(f"{view_type} is missing its value type")
    return value


def dict_view_iter_type(view_type: HirUnresolvedType) -> HirType:
    """返回 `values` 的元素类型或 `items` 的二元 tuple 类型。"""

    if view_type.name == "dict.values":
        return dict_view_value_type(view_type)
    return HirTupleType(
        elements=[
            dict_view_key_type(view_type),
            dict_view_value_type(view_type),
        ]
    )
