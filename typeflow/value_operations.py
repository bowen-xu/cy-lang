"""TypeFlow 抽象值共享的无状态运算。"""

from __future__ import annotations

from typing import Protocol

from typeflow.diagnostics import Origin
from typeflow.type_bounds import join_top_bounds
from typeflow.type_set import TypeSet
from typeflow.types import TypeKey, TypeKind, parse_type, type_members_from_storage_type
from typeflow.value_metadata import LazyIteratorEffect
from typeflow.variant_fact import VariantFact

__all__: list[str] = [
    "join_lazy_iterator_effects",
    "join_origins",
    "join_storage_type",
    "normalize_storage_type",
    "origin_tuple",
    "top_bound_from_joined_values",
    "top_bound_from_storage_type",
    "type_set_may_be_iterator",
    "variant_fact_for_storage",
]


class _AbstractValueLike(Protocol):
    """抽象值运算所需的最小结构化契约。"""

    @property
    def type_set(self) -> TypeSet:
        """提供值的有限类型集合。"""

        ...

    @property
    def storage_type(self) -> str | None:
        """提供值的存储类型文本。"""

        ...

    @property
    def origins(self) -> tuple[Origin, ...]:
        """提供值的来源标签。"""

        ...


def join_lazy_iterator_effects(
    left: tuple[LazyIteratorEffect, ...],
    right: tuple[LazyIteratorEffect, ...],
) -> tuple[LazyIteratorEffect, ...]:
    """去重合并 lazy iterator effect。"""

    joined: list[LazyIteratorEffect] = []
    for effect in (*left, *right):
        if not any(effect == existing for existing in joined):
            joined.append(effect)
    return tuple(joined)


def type_set_may_be_iterator(type_set: TypeSet) -> bool:
    """判断类型集合是否可能表示 iterator。"""

    if type_set.is_top:
        return True
    if type_set.is_bottom:
        return False
    return any(member.kind == TypeKind.ITER for member in type_set.members)


def normalize_storage_type(typ: str) -> str:
    """解析并规范化存储类型文本。"""

    return str(parse_type(typ))


def variant_fact_for_storage(
    storage_type: str | None, type_set: TypeSet
) -> VariantFact | None:
    """根据存储类型和成员集合构造 variant fact。"""

    if not storage_type or type_set.is_top or type_set.is_bottom:
        return None
    members = type_members_from_storage_type(storage_type)
    if len(members) <= 1:
        return None
    return VariantFact.from_types(members, type_set.members)


def join_storage_type(
    left: str | None, right: str | None, type_set: TypeSet
) -> str | None:
    """合并两个存储类型并处理 bottom/top 情况。"""

    if left and right and normalize_storage_type(left) == normalize_storage_type(right):
        return normalize_storage_type(left)
    if type_set.is_bottom:
        return left or right
    return type_set.to_storage_type()


def top_bound_from_storage_type(storage_type: str | None) -> TypeKey | None:
    """从存储类型文本解析类型上界。"""

    if storage_type is None or storage_type in {"unknown", "never"}:
        return None
    try:
        return parse_type(storage_type)
    except ValueError:
        return None


def top_bound_from_joined_values(
    left: _AbstractValueLike,
    right: _AbstractValueLike,
) -> TypeKey | None:
    """从两个已合并值推导共同类型上界。"""

    bound = join_top_bounds(left.type_set.top_bound, right.type_set.top_bound)
    if bound is not None:
        return bound
    left_storage = top_bound_from_storage_type(left.storage_type)
    right_storage = top_bound_from_storage_type(right.storage_type)
    if left_storage is not None and left_storage == right_storage:
        return left_storage
    return None


def join_origins(left: _AbstractValueLike, right: _AbstractValueLike) -> str:
    """合并两个值的来源标签。"""

    origins = tuple(dict.fromkeys((*left.origins, *right.origins)))
    return ", ".join(origin.label() for origin in origins) if origins else "join"


def origin_tuple(origin: str | Origin | None) -> tuple[Origin, ...]:
    """将来源输入规范化为不可变元组。"""

    if origin is None:
        return ()
    if isinstance(origin, Origin):
        return (origin,)
    return (Origin(reason=origin),)
