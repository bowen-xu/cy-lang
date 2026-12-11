"""Stateless operations shared by TypeFlow abstract values."""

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
    """Minimal structural contract required by abstract value operations."""

    @property
    def type_set(self) -> TypeSet:
        """Provide the value's finite type set."""

        ...

    @property
    def storage_type(self) -> str | None:
        """Provide the value's storage type text."""

        ...

    @property
    def origins(self) -> tuple[Origin, ...]:
        """Provide the value's origin tags."""

        ...


def join_lazy_iterator_effects(
    left: tuple[LazyIteratorEffect, ...],
    right: tuple[LazyIteratorEffect, ...],
) -> tuple[LazyIteratorEffect, ...]:
    """Merge and deduplicate lazy iterator effects."""

    joined: list[LazyIteratorEffect] = []
    for effect in (*left, *right):
        if not any(effect == existing for existing in joined):
            joined.append(effect)
    return tuple(joined)


def type_set_may_be_iterator(type_set: TypeSet) -> bool:
    """Return whether the type set may represent an iterator."""

    if type_set.is_top:
        return True
    if type_set.is_bottom:
        return False
    return any(member.kind == TypeKind.ITER for member in type_set.members)


def normalize_storage_type(typ: str) -> str:
    """Parse and normalize storage type text."""

    return str(parse_type(typ))


def variant_fact_for_storage(
    storage_type: str | None, type_set: TypeSet
) -> VariantFact | None:
    """Construct a variant fact from storage type and member set."""

    if not storage_type or type_set.is_top or type_set.is_bottom:
        return None
    members = type_members_from_storage_type(storage_type)
    if len(members) <= 1:
        return None
    return VariantFact.from_types(members, type_set.members)


def join_storage_type(
    left: str | None, right: str | None, type_set: TypeSet
) -> str | None:
    """Merge two storage types and handle bottom/top cases."""

    if left and right and normalize_storage_type(left) == normalize_storage_type(right):
        return normalize_storage_type(left)
    if type_set.is_bottom:
        return left or right
    return type_set.to_storage_type()


def top_bound_from_storage_type(storage_type: str | None) -> TypeKey | None:
    """Resolve the upper bound type from storage type text."""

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
    """Infer a common upper bound type from two joined values."""

    bound = join_top_bounds(left.type_set.top_bound, right.type_set.top_bound)
    if bound is not None:
        return bound
    left_storage = top_bound_from_storage_type(left.storage_type)
    right_storage = top_bound_from_storage_type(right.storage_type)
    if left_storage is not None and left_storage == right_storage:
        return left_storage
    return None


def join_origins(left: _AbstractValueLike, right: _AbstractValueLike) -> str:
    """Merge origin tags from two values."""

    origins = tuple(dict.fromkeys((*left.origins, *right.origins)))
    return ", ".join(origin.label() for origin in origins) if origins else "join"


def origin_tuple(origin: str | Origin | None) -> tuple[Origin, ...]:
    """Normalize origin inputs into an immutable tuple."""

    if origin is None:
        return ()
    if isinstance(origin, Origin):
        return (origin,)
    return (Origin(reason=origin),)
