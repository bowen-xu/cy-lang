"""提供 TypeKey 树的无状态结构查询。"""

from __future__ import annotations

from collections.abc import Callable, Collection

from typeflow.types import TypeKey, TypeKind

__all__: list[str] = [
    "type_key_contains",
    "type_key_contains_in_invariant_position",
    "type_key_contains_named_generic",
    "type_key_contains_named_generic_in_invariant_position",
    "type_key_contains_storage_sum",
]


def type_key_contains(typ: TypeKey, predicate: Callable[[TypeKey], bool]) -> bool:
    """判断类型树中是否有节点满足给定谓词。"""

    return predicate(typ) or any(type_key_contains(arg, predicate) for arg in typ.args)


def type_key_contains_in_invariant_position(
    typ: TypeKey,
    predicate: Callable[[TypeKey], bool],
    invariant_kinds: Collection[TypeKind],
    *,
    invariant_context: bool = False,
) -> bool:
    """判断满足谓词的节点是否出现在不变型容器路径内。"""

    if predicate(typ):
        return invariant_context
    nested_invariant = invariant_context or typ.kind in invariant_kinds
    return any(
        type_key_contains_in_invariant_position(
            arg,
            predicate,
            invariant_kinds,
            invariant_context=nested_invariant,
        )
        for arg in typ.args
    )


def type_key_contains_named_generic(typ: TypeKey, type_params: Collection[str]) -> bool:
    """判断类型树是否引用给定名称集合中的泛型参数。"""

    return type_key_contains(
        typ,
        lambda item: (
            item.kind == TypeKind.CLASS
            and item.name is not None
            and item.name in type_params
        ),
    )


def type_key_contains_named_generic_in_invariant_position(
    typ: TypeKey,
    type_params: Collection[str],
    invariant_kinds: Collection[TypeKind],
    *,
    invariant_context: bool = False,
) -> bool:
    """判断命名泛型参数是否位于不变型容器路径内。"""

    return type_key_contains_in_invariant_position(
        typ,
        lambda item: (
            item.kind == TypeKind.CLASS
            and item.name is not None
            and item.name in type_params
        ),
        invariant_kinds,
        invariant_context=invariant_context,
    )


def type_key_contains_storage_sum(typ: TypeKey) -> bool:
    """判断类型树是否包含 variant 或 union constraint。"""

    return type_key_contains(
        typ, lambda item: item.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
    )
