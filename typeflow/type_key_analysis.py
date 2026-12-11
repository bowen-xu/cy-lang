"""Provide stateless structural queries over TypeKey trees."""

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
    """Check whether any node in the type tree satisfies the given predicate."""

    return predicate(typ) or any(type_key_contains(arg, predicate) for arg in typ.args)


def type_key_contains_in_invariant_position(
    typ: TypeKey,
    predicate: Callable[[TypeKey], bool],
    invariant_kinds: Collection[TypeKind],
    *,
    invariant_context: bool = False,
) -> bool:
    """Check whether a node satisfying the predicate appears inside an invariant container path."""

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
    """Check whether the type tree references any generic parameter in the given name set."""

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
    """Check whether any named generic parameter is located inside an invariant container path."""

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
    """Check whether the type tree contains a variant or union constraint."""

    return type_key_contains(
        typ, lambda item: item.kind in {TypeKind.VARIANT, TypeKind.UNION_CONSTRAINT}
    )
