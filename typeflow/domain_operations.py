"""Stateless join and normalization functions shared by domain objects."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, TypeGuard, cast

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
    from typeflow.abstract_value import AbstractValue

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
    """Merge two sets of allocation generations by object key."""
    keys = set(left) | set(right)
    return {key: max(left.get(key, 0), right.get(key, 0)) for key in keys}


def join_possible_field_facts(
    left: dict[tuple[str, str], AbstractValue],
    right: dict[tuple[str, str], AbstractValue],
    *,
    max_members: int | None,
) -> dict[tuple[str, str], AbstractValue]:
    """Merge field facts and join values for common keys."""
    field_facts: dict[tuple[str, str], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            assert right_value is not None
            field_facts[key] = right_value
        elif right_value is None:
            assert left_value is not None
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
    """Merge index write facts and join values for common keys."""
    facts: dict[tuple[str, object], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            assert right_value is not None
            facts[key] = right_value
        elif right_value is None:
            assert left_value is not None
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
    """Merge field-then-index write facts."""
    facts: dict[tuple[str, tuple[str, ...], object], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            assert right_value is not None
            facts[key] = right_value
        elif right_value is None:
            assert left_value is not None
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
    """Merge index-then-field write facts."""
    facts: dict[tuple[str, object, tuple[str, ...]], AbstractValue] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            assert right_value is not None
            facts[key] = right_value
        elif right_value is None:
            assert left_value is not None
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
    """Merge field, index, and field-path write facts."""
    facts: dict[
        tuple[str, tuple[str, ...], object, tuple[str, ...]], AbstractValue
    ] = {}
    for key in set(left) | set(right):
        left_value = left.get(key)
        right_value = right.get(key)
        if left_value is None:
            assert right_value is not None
            facts[key] = right_value
        elif right_value is None:
            assert left_value is not None
            facts[key] = left_value
        else:
            facts[key] = left_value.join(right_value, max_members=max_members)
    return facts


def literal_type(value: object) -> str:
    """Return the Cy storage type name corresponding to a Python literal."""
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
    """Expand member types in a storage type."""
    return type_members_from_storage_type(storage_type)


def _is_abstract_value(value: object) -> TypeGuard[AbstractValue]:
    """Lazily resolve value objects at runtime to avoid import cycles between domain and value modules."""

    from typeflow.abstract_value import AbstractValue as AbstractValueType

    return isinstance(value, AbstractValueType)


def static_child_values(value: AbstractValue) -> Iterable[tuple[str, AbstractValue]]:
    """Iterate over static subvalues in a constant encoding."""
    const_value = value.const_value
    if not isinstance(const_value, tuple):
        return
    const_value = cast(tuple[object, ...], const_value)
    if (
        len(const_value) in {2, 4}
        and const_value[0] == "list_prefix"
        and isinstance(const_value[1], tuple)
    ):
        for index, child in enumerate(cast(tuple[object, ...], const_value[1])):
            if _is_abstract_value(child):
                yield f"[{index}]", child
        return
    if (
        len(const_value) == 3
        and const_value[0] == "tuple_static"
        and isinstance(const_value[2], tuple)
    ):
        for index, child in enumerate(cast(tuple[object, ...], const_value[2])):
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
        for key, child in _static_dict_child_values(cast(tuple[object, ...], entries)):
            suffix = "[1]" if view_name == "items" else ""
            yield f"[{key!r}]{suffix}", child
        return
    if (
        len(const_value) == 2
        and const_value[0] == "iter_static"
        and isinstance(const_value[1], tuple)
    ):
        for index, child in enumerate(cast(tuple[object, ...], const_value[1])):
            if _is_abstract_value(child):
                yield f"[{index}]", child
        return
    for index, item in enumerate(const_value):
        if _is_abstract_value(item):
            yield f"[{index}]", item
            continue
        if isinstance(item, tuple):
            item_tuple = cast(tuple[object, ...], item)
            if len(item_tuple) == 2 and _is_abstract_value(item_tuple[1]):
                yield f"[{item_tuple[0]!r}]", item_tuple[1]


def _static_dict_child_values(
    entries: tuple[object, ...],
) -> Iterable[tuple[object, AbstractValue]]:
    for item in entries:
        if isinstance(item, tuple):
            item_tuple = cast(tuple[object, ...], item)
            if len(item_tuple) == 2 and _is_abstract_value(item_tuple[1]):
                yield item_tuple[0], item_tuple[1]
