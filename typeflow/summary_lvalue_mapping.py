"""Pure lvalue-target mapping helpers for TypeFlow summary values."""

from __future__ import annotations

from typing import cast

from typeflow.domain import UNKNOWN_CONST, AbstractValue
from typeflow.model import Literal, Name

__all__: list[str] = ["materialize_summary_lvalue_targets"]


def materialize_summary_lvalue_targets(
    targets: frozenset[tuple[object, ...]],
    param_names: tuple[str, ...],
    args: list[AbstractValue],
) -> frozenset[tuple[object, ...]]:
    """Map a set of summary lvalue targets to caller arguments."""

    if not targets:
        return targets
    return frozenset(
        materialize_summary_lvalue_target(target, param_names, args)
        for target in targets
    )


def materialize_summary_lvalue_target(
    target: tuple[object, ...],
    param_names: tuple[str, ...],
    args: list[AbstractValue],
) -> tuple[object, ...]:
    """Map a single field/index/index-dynamic lvalue target."""

    if not target:
        return target
    kind = target[0]
    if kind in {"field", "index"} and len(target) == 3:
        owner = materialize_summary_lvalue_owner(target[1], param_names, args)
        return (kind, owner, target[2])
    if kind == "index_dynamic" and len(target) in {2, 3}:
        owner = materialize_summary_lvalue_owner(target[1], param_names, args)
        if len(target) == 3:
            index_value = materialize_summary_dynamic_index(
                target[2], param_names, args
            )
            if index_value is not None:
                return ("index", owner, index_value)
            return (kind, owner, target[2])
        return (kind, owner)
    return target


def materialize_summary_dynamic_index(
    marker: object,
    param_names: tuple[str, ...],
    args: list[AbstractValue],
) -> object | None:
    """Resolve a parameter name or literal marker into a hashable static index."""

    if isinstance(marker, Name) and marker.name in param_names:
        index = param_names.index(marker.name)
        if index < len(args) and args[index].const_value is not UNKNOWN_CONST:
            try:
                _ = hash(args[index].const_value)
            except TypeError:
                return None
            return args[index].const_value
    if isinstance(marker, Literal):
        try:
            _ = hash(marker.value)
        except TypeError:
            return None
        return marker.value
    return None


def materialize_summary_lvalue_owner(
    owner: object,
    param_names: tuple[str, ...],
    args: list[AbstractValue],
) -> object:
    """Recursively map an lvalue owner and its nested field/index path."""

    if isinstance(owner, str) and owner in param_names:
        index = param_names.index(owner)
        if index < len(args):
            arg = args[index]
            if arg.object_ids:
                return ("object", tuple(sorted(arg.object_ids)), arg.storage_type)
            if len(arg.lvalue_targets) == 1:
                return next(iter(arg.lvalue_targets))
        return owner
    if not isinstance(owner, tuple):
        return owner
    owner_tuple = cast(tuple[object, ...], owner)
    if not owner_tuple:
        return owner_tuple
    kind = owner_tuple[0]
    if kind in {"field", "index"} and len(owner_tuple) == 3:
        nested = materialize_summary_lvalue_owner(owner_tuple[1], param_names, args)
        return (kind, nested, owner_tuple[2])
    if kind == "index_dynamic" and len(owner_tuple) in {2, 3}:
        nested = materialize_summary_lvalue_owner(owner_tuple[1], param_names, args)
        if len(owner_tuple) == 3:
            index_value = materialize_summary_dynamic_index(
                owner_tuple[2], param_names, args
            )
            if index_value is not None:
                return ("index", nested, index_value)
        return (
            (kind, nested, owner_tuple[2]) if len(owner_tuple) == 3 else (kind, nested)
        )
    return owner_tuple
