"""domain 对象共享的无状态合并与规范化函数。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, TypeGuard

from typeflow.type_bounds import join_top_bounds
from typeflow.types import TypeKey, type_members_from_storage_type
from typeflow.value_operations import (
    join_lazy_iterator_effects,
    join_origins,
    join_storage_type,
    normalize_storage_type,
    origin_tuple,
    top_bound_from_joined_values,
    top_bound_from_storage_type,
    type_set_may_be_iterator,
    variant_fact_for_storage,
)

if TYPE_CHECKING:
    from typeflow.domain import AbstractValue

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
    facts: dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue] = {}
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


def _is_abstract_value(value: object) -> TypeGuard[AbstractValue]:
    """在运行时延迟解析值对象，避免 domain 与 value module 的导入环。"""

    from typeflow.abstract_value import AbstractValue as AbstractValueType

    return isinstance(value, AbstractValueType)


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
            if _is_abstract_value(child):
                yield f"[{index}]", child
        return
    if (
        len(const_value) == 3
        and const_value[0] == "tuple_static"
        and isinstance(const_value[2], tuple)
    ):
        for index, child in enumerate(const_value[2]):
            if _is_abstract_value(child):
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
            if _is_abstract_value(child):
                yield f"[{index}]", child
        return
    for index, item in enumerate(const_value):
        if _is_abstract_value(item):
            yield f"[{index}]", item
            continue
        if (
            isinstance(item, tuple)
            and len(item) == 2
            and _is_abstract_value(item[1])
        ):
            yield f"[{item[0]!r}]", item[1]


def _static_dict_child_values(
    entries: tuple[object, ...],
) -> Iterable[tuple[object, AbstractValue]]:
    for item in entries:
        if (
            isinstance(item, tuple)
            and len(item) == 2
            and _is_abstract_value(item[1])
        ):
            yield item[0], item[1]
