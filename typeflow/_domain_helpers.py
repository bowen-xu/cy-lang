"""domain 对象共享的无状态合并与规范化函数。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

import typeflow.domain as _domain
from typeflow.diagnostics import Origin
from typeflow.types import TypeKey, TypeKind, parse_type, type_members_from_storage_type

if TYPE_CHECKING:
    from typeflow.domain import AbstractValue, LazyIteratorEffect, TypeSet, VariantFact

__all__: list[str] = []

def _join_allocation_generations(left: dict[object, int], right: dict[object, int]) -> dict[object, int]:
    keys = set(left) | set(right)
    return {key: max(left.get(key, 0), right.get(key, 0)) for key in keys}

def _join_possible_field_facts(
    left: dict[tuple[str, str], AbstractValue],
    right: dict[tuple[str, str], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, str], AbstractValue]:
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

def _join_possible_index_write_facts(
    left: dict[tuple[str, object], AbstractValue],
    right: dict[tuple[str, object], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, object], AbstractValue]:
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

def _join_possible_field_index_write_facts(
    left: dict[tuple[str, tuple[str, ...], object], AbstractValue],
    right: dict[tuple[str, tuple[str, ...], object], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, tuple[str, ...], object], AbstractValue]:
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

def _join_possible_index_field_write_facts(
    left: dict[tuple[str, object, tuple[str, ...]], AbstractValue],
    right: dict[tuple[str, object, tuple[str, ...]], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, object, tuple[str, ...]], AbstractValue]:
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

def _join_possible_field_index_field_write_facts(
    left: dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    right: dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue]:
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
    return type_members_from_storage_type(storage_type)

def _join_lazy_iterator_effects(
    left: tuple[LazyIteratorEffect, ...],
    right: tuple[LazyIteratorEffect, ...],
) -> tuple[LazyIteratorEffect, ...]:
    joined: list[LazyIteratorEffect] = []
    for effect in (*left, *right):
        if not any(effect == existing for existing in joined):
            joined.append(effect)
    return tuple(joined)

def _type_set_may_be_iterator(type_set: TypeSet) -> bool:
    if type_set.is_top:
        return True
    if type_set.is_bottom:
        return False
    return any(member.kind == TypeKind.ITER for member in type_set.members)

def _static_child_values(value: AbstractValue) -> Iterable[tuple[str, AbstractValue]]:
    const_value = value.const_value
    if not isinstance(const_value, tuple):
        return
    if len(const_value) in {2, 4} and const_value[0] == "list_prefix" and isinstance(const_value[1], tuple):
        for index, child in enumerate(const_value[1]):
            if isinstance(child, _domain.AbstractValue):
                yield f"[{index}]", child
        return
    if len(const_value) == 3 and const_value[0] == "tuple_static" and isinstance(const_value[2], tuple):
        for index, child in enumerate(const_value[2]):
            if isinstance(child, _domain.AbstractValue):
                yield f"[{index}]", child
        return
    if len(const_value) == 3 and const_value[0] == "dict_view" and isinstance(const_value[2], tuple):
        _, view_name, entries = const_value
        if view_name == "keys":
            return
        for key, child in _static_dict_child_values(entries):
            suffix = "[1]" if view_name == "items" else ""
            yield f"[{key!r}]{suffix}", child
        return
    if len(const_value) == 2 and const_value[0] == "iter_static" and isinstance(const_value[1], tuple):
        for index, child in enumerate(const_value[1]):
            if isinstance(child, _domain.AbstractValue):
                yield f"[{index}]", child
        return
    for index, item in enumerate(const_value):
        if isinstance(item, _domain.AbstractValue):
            yield f"[{index}]", item
            continue
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], _domain.AbstractValue):
            yield f"[{item[0]!r}]", item[1]

def _static_dict_child_values(entries: tuple[object, ...]) -> Iterable[tuple[object, AbstractValue]]:
    for item in entries:
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], _domain.AbstractValue):
            yield item[0], item[1]

def _normalize_storage_type(typ: str) -> str:
    return str(parse_type(typ))

def _variant_fact_for_storage(storage_type: str | None, type_set: TypeSet) -> VariantFact | None:
    if not storage_type or type_set.is_top or type_set.is_bottom:
        return None
    members = type_members_from_storage(storage_type)
    if len(members) <= 1:
        return None
    return _domain.VariantFact.from_types(members, type_set.members)

def _join_storage_type(left: str | None, right: str | None, type_set: TypeSet) -> str | None:
    if left and right and _normalize_storage_type(left) == _normalize_storage_type(right):
        return _normalize_storage_type(left)
    if type_set.is_bottom:
        return left or right
    return type_set.to_storage_type()

def _join_top_bounds(left: TypeKey | None, right: TypeKey | None) -> TypeKey | None:
    if left == right:
        return left
    if left is None or right is None:
        return None
    return None

def _top_bound_from_joined_values(left: AbstractValue, right: AbstractValue) -> TypeKey | None:
    bound = _join_top_bounds(left.type_set.top_bound, right.type_set.top_bound)
    if bound is not None:
        return bound
    left_storage = _top_bound_from_storage_type(left.storage_type)
    right_storage = _top_bound_from_storage_type(right.storage_type)
    if left_storage is not None and left_storage == right_storage:
        return left_storage
    return None

def _top_bound_from_storage_type(storage_type: str | None) -> TypeKey | None:
    if storage_type in {None, "unknown", "never"}:
        return None
    try:
        return parse_type(storage_type)
    except ValueError:
        return None

def _join_origins(left: AbstractValue, right: AbstractValue) -> str:
    origins = tuple(dict.fromkeys((*left.origins, *right.origins)))
    return ", ".join(origin.label() for origin in origins) if origins else "join"

def _origin_tuple(origin: str | Origin | None) -> tuple[Origin, ...]:
    if origin is None:
        return ()
    if isinstance(origin, Origin):
        return (origin,)
    return (Origin(reason=origin),)
