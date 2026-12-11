"""Pure mapping helpers for TypeFlow summary return values."""

from __future__ import annotations

from typeflow.domain import AbstractValue
from typeflow.engine_helpers import (
    summary_param_contained_object_id,
    summary_param_local_ref_id,
    summary_param_object_id,
    summary_return_object_id,
)
from typeflow.functions import FunctionKey

__all__: list[str] = [
    "map_summary_object_ids",
    "map_summary_reference_targets",
]


def map_summary_object_ids(
    value: AbstractValue,
    key: FunctionKey,
    args: list[AbstractValue],
    materialization_site: str | None,
) -> tuple[frozenset[str], frozenset[str], bool]:
    """Map summary parameter/return object IDs to caller ownership."""

    mapped_ids: set[str] = set()
    mapped_contained_object_ids: set[str] = set()
    changed = False
    for object_id in value.object_ids:
        mapped = False
        for index, arg in enumerate(args):
            if object_id == summary_param_object_id(key, index):
                mapped_ids.update(arg.object_ids)
                mapped = True
                changed = True
                break
            if object_id == summary_param_contained_object_id(key, index):
                mapped_ids.update(arg.contained_object_ids)
                mapped = True
                changed = True
                break
        if not mapped:
            mapped_ids.add(
                summary_return_object_id(key, materialization_site, object_id)
            )
            changed = True
    for object_id in value.contained_object_ids:
        mapped = False
        for index, arg in enumerate(args):
            if object_id == summary_param_object_id(key, index):
                mapped_contained_object_ids.update(arg.object_ids)
                mapped = True
                changed = True
                break
            if object_id == summary_param_contained_object_id(key, index):
                mapped_contained_object_ids.update(arg.contained_object_ids)
                mapped = True
                changed = True
                break
        if not mapped:
            mapped_contained_object_ids.add(
                summary_return_object_id(key, materialization_site, object_id)
            )
            changed = True
    return frozenset(mapped_ids), frozenset(mapped_contained_object_ids), changed


def map_summary_reference_targets(
    value: AbstractValue,
    key: FunctionKey,
    args: list[AbstractValue],
    param_names: tuple[str, ...],
) -> tuple[
    frozenset[str],
    frozenset[str],
    frozenset[str],
    frozenset[tuple[object, ...]],
    bool,
]:
    """Map summary local/ref targets to caller reference and lvalue targets."""

    mapped_local_ref_targets: set[str] = set()
    changed = False
    for target in value.local_ref_targets:
        mapped = False
        for index, arg in enumerate(args):
            if target == summary_param_local_ref_id(key, index):
                mapped_local_ref_targets.update(arg.local_ref_targets)
                mapped = True
                changed = True
                break
        if not mapped:
            mapped_local_ref_targets.add(target)

    mapped_ref_targets: set[str] = set()
    mapped_param_ref_targets: set[str] = set()
    extra_lvalue_targets: set[tuple[object, ...]] = set()
    for target in value.ref_targets:
        if target in param_names:
            index = param_names.index(target)
            if index < len(args):
                arg = args[index]
                mapped_ref_targets.update(arg.ref_targets)
                mapped_param_ref_targets.update(arg.param_ref_targets)
                extra_lvalue_targets.update(arg.lvalue_targets)
                changed = True
                continue
        mapped_ref_targets.add(target)
    for target in value.param_ref_targets:
        if target in param_names:
            index = param_names.index(target)
            if index < len(args):
                arg = args[index]
                mapped_ref_targets.update(arg.ref_targets)
                mapped_param_ref_targets.update(arg.param_ref_targets)
                extra_lvalue_targets.update(arg.lvalue_targets)
                changed = True
                continue
        mapped_param_ref_targets.add(target)
    return (
        frozenset(mapped_local_ref_targets),
        frozenset(mapped_ref_targets),
        frozenset(mapped_param_ref_targets),
        frozenset(extra_lvalue_targets),
        changed,
    )
