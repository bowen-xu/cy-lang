"""domain 对象共享的无状态合并与规范化函数。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

import typeflow.domain as _domain
from typeflow.diagnostics import Origin
from typeflow.types import TypeKey, TypeKind, parse_type, type_members_from_storage_type

if TYPE_CHECKING:
    from typeflow.domain import AbstractValue, LazyIteratorEffect, TypeSet, VariantFact

__all__ = [
    "join_allocation_generations",
    "join_lazy_iterator_effects",
    "join_origins",
    "join_possible_field_facts",
    "join_possible_field_index_field_write_facts",
    "join_possible_field_index_write_facts",
    "join_possible_index_field_write_facts",
    "join_possible_index_write_facts",
    "join_storage_type",
    "join_top_bounds",
    "literal_type",
    "normalize_storage_type",
    "origin_tuple",
    "static_child_values",
    "top_bound_from_joined_values",
    "top_bound_from_storage_type",
    "type_members_from_storage",
    "type_set_may_be_iterator",
    "variant_fact_for_storage",
]


def join_allocation_generations(
    left: dict[object, int], right: dict[object, int]
) -> dict[object, int]:
    """按对象键合并两组 allocation generation。"""
    keys = set(left) | set(right)
    return {key: max(left.get(key, 0), right.get(key, 0)) for key in keys}


def join_possible_field_facts(
    left: dict[tuple[str, str], AbstractValue],
    right: dict[tuple[str, str], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, str], AbstractValue]:
    """合并字段事实并对共同键执行值 join。"""
    field_facts: dict[tuple[str, str], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            field_facts[key] = right_value
        elif right_value is None:
            field_facts[key] = left_value
        else:
            field_facts[key] = left_value.join(right_value, max_members=max_members)
    return field_facts


def join_possible_index_write_facts(
    left: dict[tuple[str, object], AbstractValue],
    right: dict[tuple[str, object], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, object], AbstractValue]:
    """合并索引写入事实并对共同键执行值 join。"""
    facts: dict[tuple[str, object], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            facts[key] = right_value
        elif right_value is None:
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def join_possible_field_index_write_facts(
    left: dict[tuple[str, tuple[str, ...], object], AbstractValue],
    right: dict[tuple[str, tuple[str, ...], object], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, tuple[str, ...], object], AbstractValue]:
    """合并字段后索引写入事实。"""
    facts: dict[tuple[str, tuple[str, ...], object], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            facts[key] = right_value
        elif right_value is None:
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def join_possible_index_field_write_facts(
    left: dict[tuple[str, object, tuple[str, ...]], AbstractValue],
    right: dict[tuple[str, object, tuple[str, ...]], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, object, tuple[str, ...]], AbstractValue]:
    """合并索引后字段写入事实。"""
    facts: dict[tuple[str, object, tuple[str, ...]], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            facts[key] = right_value
        elif right_value is None:
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def join_possible_field_index_field_write_facts(
    left: dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    right: dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
    """合并字段、索引和字段路径写入事实。"""
    facts: dict[
        tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue
    ] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            facts[key] = right_value
        elif right_value is None:
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def literal_type(value: object) -> str:
    """返回 Python 字面量对应的 Cy 存储类型名称。"""
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int64"
    if isinstance(value, float):
        return "float64"
    if isinstance(value, str):
        return "str"
    if value is None:
        return "NoneType"
    return type(value).__name__


def type_members_from_storage(storage_type: str) -> tuple[TypeKey, ...]:
    """展开存储类型中的成员类型。"""
    return type_members_from_storage_type(storage_type)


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


def static_child_values(value: AbstractValue) -> Iterable[tuple[str, AbstractValue]]:
    """遍历常量编码中的静态子值。"""
    const_value = value.const_value
    if not isinstance(const_value, tuple):
        return
    if (
        len(const_value) in {2, 4}
        and const_value[0] == "list_prefix"
        and isinstance(const_value[1], tuple)
    ):
        for index, child in enumerate(const_value[1]):
            if isinstance(child, _domain.AbstractValue):
                yield f"[{index}]", child
        return
    if (
        len(const_value) == 3
        and const_value[0] == "tuple_static"
        and isinstance(const_value[2], tuple)
    ):
        for index, child in enumerate(const_value[2]):
            if isinstance(child, _domain.AbstractValue):
                yield f"[{index}]", child
        return
    if (
        len(const_value) == 3
        and const_value[0] == "dict_view"
        and isinstance(const_value[2], tuple)
    ):
        _, view_name, entries = const_value
        if view_name == "keys":
            return
        for key, child in _static_dict_child_values(entries):
            suffix = "[1]" if view_name == "items" else ""
            yield f"[{key!r}]{suffix}", child
        return
    if (
        len(const_value) == 2
        and const_value[0] == "iter_static"
        and isinstance(const_value[1], tuple)
    ):
        for index, child in enumerate(const_value[1]):
            if isinstance(child, _domain.AbstractValue):
                yield f"[{index}]", child
        return
    for index, item in enumerate(const_value):
        if isinstance(item, _domain.AbstractValue):
            yield f"[{index}]", item
            continue
        if (
            isinstance(item, tuple)
            and len(item) == 2
            and isinstance(item[1], _domain.AbstractValue)
        ):
            yield f"[{item[0]!r}]", item[1]


def _static_dict_child_values(
    entries: tuple[object, ...],
) -> Iterable[tuple[object, AbstractValue]]:
    for item in entries:
        if (
            isinstance(item, tuple)
            and len(item) == 2
            and isinstance(item[1], _domain.AbstractValue)
        ):
            yield item[0], item[1]


def normalize_storage_type(typ: str) -> str:
    """解析并规范化存储类型文本。"""
    return str(parse_type(typ))


def variant_fact_for_storage(
    storage_type: str | None, type_set: TypeSet
) -> VariantFact | None:
    """根据存储类型和成员集合构造 variant fact。"""
    if not storage_type or type_set.is_top or type_set.is_bottom:
        return None
    members = type_members_from_storage(storage_type)
    if len(members) <= 1:
        return None
    return _domain.VariantFact.from_types(members, type_set.members)


def join_storage_type(
    left: str | None, right: str | None, type_set: TypeSet
) -> str | None:
    """合并两个存储类型并处理 bottom/top 情况。"""
    if left and right and normalize_storage_type(left) == normalize_storage_type(right):
        return normalize_storage_type(left)
    if type_set.is_bottom:
        return left or right
    return type_set.to_storage_type()


def join_top_bounds(left: TypeKey | None, right: TypeKey | None) -> TypeKey | None:
    """合并两个兼容的类型上界。"""
    if left == right:
        return left
    if left is None or right is None:
        return None
    return None


def top_bound_from_joined_values(
    left: AbstractValue, right: AbstractValue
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


def top_bound_from_storage_type(storage_type: str | None) -> TypeKey | None:
    """从存储类型文本解析类型上界。"""
    if storage_type in {None, "unknown", "never"}:
        return None
    try:
        return parse_type(storage_type)
    except ValueError:
        return None


def join_origins(left: AbstractValue, right: AbstractValue) -> str:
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
