"""TypeFlow summary delete effect application responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.functions import FunctionSummary
from typeflow.model import Expr, Literal

__all__: list[str] = [
    "SummaryDeleteEffectsHost",
    "apply_summary_definite_deletes",
    "apply_summary_maybe_deletes",
]


class SummaryDeleteEffectsHost(Protocol):
    """Minimal host collaboration contract required to materialize summary delete effects."""

    _lookup_value_field_path: Callable[..., AbstractValue | None]
    _assign_value_field_path: Callable[..., TypeEnv]
    _deleted_slot_value: Callable[..., AbstractValue]
    _mark_region_deleted: Callable[..., TypeEnv]
    _summary_effect_index_value: Callable[..., AbstractValue]
    _existing_static_index_fact: Callable[..., AbstractValue | None]
    _update_static_index_fact: Callable[..., TypeEnv]
    _summary_effect_index_is_unknown: Callable[..., bool]
    _mark_possible_index_values_maybe_deleted: Callable[..., TypeEnv]
    _indexed_receiver_value_after_assignment: Callable[..., AbstractValue]
    _mark_possible_index_field_values_maybe_deleted: Callable[..., TypeEnv]


def _apply_definite_param_field_deletes(
    host: SummaryDeleteEffectsHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    current: TypeEnv,
    *,
    lookup_env: TypeEnv,
) -> TypeEnv:
    """Apply definite parameter field delete effects."""

    lookup_value_field_path = (
        # Cross-responsibility host contract.
        host._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    assign_value_field_path = (
        # Cross-responsibility host contract.
        host._assign_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    deleted_slot_value = (
        # Cross-responsibility host contract.
        host._deleted_slot_value  # pyright: ignore[reportPrivateUsage]
    )
    mark_region_deleted = (
        # Cross-responsibility host contract.
        host._mark_region_deleted  # pyright: ignore[reportPrivateUsage]
    )
    for index, field_path in sorted(summary.param_field_deletes):
        if index >= len(args):
            continue
        deleted_value = lookup_value_field_path(args[index], field_path, lookup_env)
        if deleted_value is not None:
            current = assign_value_field_path(
                args[index], field_path, deleted_slot_value(deleted_value), current
            )
            current = mark_region_deleted(deleted_value, current)
    return current


def _apply_definite_param_index_deletes(
    host: SummaryDeleteEffectsHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    current: TypeEnv,
) -> TypeEnv:
    """Apply definite parameter index delete effects."""

    summary_effect_index_value = (
        # Cross-responsibility host contract.
        host._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
    )
    existing_static_index_fact = (
        # Cross-responsibility host contract.
        host._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]
    )
    update_static_index_fact = (
        # Cross-responsibility host contract.
        host._update_static_index_fact  # pyright: ignore[reportPrivateUsage]
    )
    deleted_slot_value = (
        # Cross-responsibility host contract.
        host._deleted_slot_value  # pyright: ignore[reportPrivateUsage]
    )
    mark_region_deleted = (
        # Cross-responsibility host contract.
        host._mark_region_deleted  # pyright: ignore[reportPrivateUsage]
    )
    summary_effect_index_is_unknown = (
        # Cross-responsibility host contract.
        host._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
    )
    mark_possible_index_values_maybe_deleted = (
        # Cross-responsibility host contract.
        host._mark_possible_index_values_maybe_deleted  # pyright: ignore[reportPrivateUsage]
    )
    for index, index_value in sorted(summary.param_index_deletes, key=repr):
        if index >= len(args):
            continue
        index_fact = summary_effect_index_value(summary, index_value, args)
        deleted_value = existing_static_index_fact(args[index], index_fact)
        if deleted_value is not None:
            receiver_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(index)
            )
            current = update_static_index_fact(
                receiver_expr,
                args[index],
                index_fact,
                deleted_slot_value(deleted_value),
                current,
            )
            current = mark_region_deleted(deleted_value, current)
        elif summary_effect_index_is_unknown(index_fact):
            current = mark_possible_index_values_maybe_deleted(args[index], current)
    return current


def _apply_definite_param_field_index_deletes(
    host: SummaryDeleteEffectsHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    current: TypeEnv,
    *,
    lookup_env: TypeEnv,
) -> TypeEnv:
    """Apply definite parameter field-index delete effects."""

    lookup_value_field_path = (
        # Cross-responsibility host contract.
        host._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    summary_effect_index_value = (
        # Cross-responsibility host contract.
        host._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
    )
    existing_static_index_fact = (
        # Cross-responsibility host contract.
        host._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]
    )
    indexed_receiver_value_after_assignment = (
        # Cross-responsibility host contract.
        host._indexed_receiver_value_after_assignment  # pyright: ignore[reportPrivateUsage]
    )
    deleted_slot_value = (
        # Cross-responsibility host contract.
        host._deleted_slot_value  # pyright: ignore[reportPrivateUsage]
    )
    assign_value_field_path = (
        # Cross-responsibility host contract.
        host._assign_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    mark_region_deleted = (
        # Cross-responsibility host contract.
        host._mark_region_deleted  # pyright: ignore[reportPrivateUsage]
    )
    summary_effect_index_is_unknown = (
        # Cross-responsibility host contract.
        host._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
    )
    mark_possible_index_values_maybe_deleted = (
        # Cross-responsibility host contract.
        host._mark_possible_index_values_maybe_deleted  # pyright: ignore[reportPrivateUsage]
    )
    for index, field_path, index_value in sorted(
        summary.param_field_index_deletes, key=repr
    ):
        if index >= len(args):
            continue
        container_value = lookup_value_field_path(args[index], field_path, lookup_env)
        if container_value is None:
            continue
        index_fact = summary_effect_index_value(summary, index_value, args)
        deleted_value = existing_static_index_fact(container_value, index_fact)
        if deleted_value is not None:
            updated_container = indexed_receiver_value_after_assignment(
                container_value,
                index_fact,
                deleted_slot_value(deleted_value),
                current,
            )
            current = assign_value_field_path(
                args[index], field_path, updated_container, current
            )
            current = mark_region_deleted(deleted_value, current)
        elif summary_effect_index_is_unknown(index_fact):
            current = mark_possible_index_values_maybe_deleted(container_value, current)
    return current


def _apply_definite_param_index_field_deletes(
    host: SummaryDeleteEffectsHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    current: TypeEnv,
    *,
    lookup_env: TypeEnv,
) -> TypeEnv:
    """Apply definite parameter index-field delete effects."""

    summary_effect_index_value = (
        # Cross-responsibility host contract.
        host._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
    )
    existing_static_index_fact = (
        # Cross-responsibility host contract.
        host._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]
    )
    summary_effect_index_is_unknown = (
        # Cross-responsibility host contract.
        host._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
    )
    mark_possible_index_field_values_maybe_deleted = (
        # Cross-responsibility host contract.
        host._mark_possible_index_field_values_maybe_deleted  # pyright: ignore[reportPrivateUsage]
    )
    lookup_value_field_path = (
        # Cross-responsibility host contract.
        host._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    assign_value_field_path = (
        # Cross-responsibility host contract.
        host._assign_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    deleted_slot_value = (
        # Cross-responsibility host contract.
        host._deleted_slot_value  # pyright: ignore[reportPrivateUsage]
    )
    mark_region_deleted = (
        # Cross-responsibility host contract.
        host._mark_region_deleted  # pyright: ignore[reportPrivateUsage]
    )
    for index, index_value, field_path in sorted(
        summary.param_index_field_deletes, key=repr
    ):
        if index >= len(args):
            continue
        index_fact = summary_effect_index_value(summary, index_value, args)
        owner_value = existing_static_index_fact(args[index], index_fact)
        if owner_value is None:
            if summary_effect_index_is_unknown(index_fact):
                current = mark_possible_index_field_values_maybe_deleted(
                    args[index],
                    field_path,
                    current,
                    lookup_env=lookup_env,
                )
            continue
        deleted_value = lookup_value_field_path(owner_value, field_path, lookup_env)
        if deleted_value is not None:
            current = assign_value_field_path(
                owner_value, field_path, deleted_slot_value(deleted_value), current
            )
            current = mark_region_deleted(deleted_value, current)
    return current


def _apply_definite_param_field_index_field_deletes(
    host: SummaryDeleteEffectsHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    current: TypeEnv,
    *,
    lookup_env: TypeEnv,
) -> TypeEnv:
    """Apply definite parameter field-index-field delete effects."""

    lookup_value_field_path = (
        # Cross-responsibility host contract.
        host._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    summary_effect_index_value = (
        # Cross-responsibility host contract.
        host._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
    )
    existing_static_index_fact = (
        # Cross-responsibility host contract.
        host._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]
    )
    summary_effect_index_is_unknown = (
        # Cross-responsibility host contract.
        host._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
    )
    mark_possible_index_field_values_maybe_deleted = (
        # Cross-responsibility host contract.
        host._mark_possible_index_field_values_maybe_deleted  # pyright: ignore[reportPrivateUsage]
    )
    deleted_slot_value = (
        # Cross-responsibility host contract.
        host._deleted_slot_value  # pyright: ignore[reportPrivateUsage]
    )
    assign_value_field_path = (
        # Cross-responsibility host contract.
        host._assign_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    mark_region_deleted = (
        # Cross-responsibility host contract.
        host._mark_region_deleted  # pyright: ignore[reportPrivateUsage]
    )
    for index, container_path, index_value, field_path in sorted(
        summary.param_field_index_field_deletes, key=repr
    ):
        if index >= len(args):
            continue
        container_value = lookup_value_field_path(
            args[index], container_path, lookup_env
        )
        if container_value is None:
            continue
        index_fact = summary_effect_index_value(summary, index_value, args)
        owner_value = existing_static_index_fact(container_value, index_fact)
        if owner_value is None:
            if summary_effect_index_is_unknown(index_fact):
                current = mark_possible_index_field_values_maybe_deleted(
                    container_value,
                    field_path,
                    current,
                    lookup_env=lookup_env,
                )
            continue
        deleted_value = lookup_value_field_path(owner_value, field_path, lookup_env)
        if deleted_value is not None:
            current = assign_value_field_path(
                owner_value, field_path, deleted_slot_value(deleted_value), current
            )
            current = mark_region_deleted(deleted_value, current)
    return current


def apply_summary_definite_deletes(
    host: SummaryDeleteEffectsHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    env: TypeEnv,
    *,
    lookup_env: TypeEnv,
) -> TypeEnv:
    """Apply summary definite field/index delete effects."""
    current = _apply_definite_param_field_deletes(
        host,
        summary,
        args,
        env,
        lookup_env=lookup_env,
    )
    current = _apply_definite_param_index_deletes(
        host,
        summary,
        arg_exprs,
        args,
        current,
    )
    current = _apply_definite_param_field_index_deletes(
        host,
        summary,
        args,
        current,
        lookup_env=lookup_env,
    )
    current = _apply_definite_param_index_field_deletes(
        host,
        summary,
        args,
        current,
        lookup_env=lookup_env,
    )
    current = _apply_definite_param_field_index_field_deletes(
        host,
        summary,
        args,
        current,
        lookup_env=lookup_env,
    )
    return current


def apply_summary_maybe_deletes(
    host: SummaryDeleteEffectsHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    env: TypeEnv,
    *,
    lookup_env: TypeEnv,
) -> TypeEnv:
    """Apply summary maybe-deleted field/index facts."""
    lookup_value_field_path = (
        # Cross-responsibility host contract.
        host._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
    )
    summary_effect_index_value = (
        # Cross-responsibility host contract.
        host._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
    )
    existing_static_index_fact = (
        # Cross-responsibility host contract.
        host._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]
    )
    summary_effect_index_is_unknown = (
        # Cross-responsibility host contract.
        host._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
    )
    mark_possible_index_values_maybe_deleted = (
        # Cross-responsibility host contract.
        host._mark_possible_index_values_maybe_deleted  # pyright: ignore[reportPrivateUsage]
    )
    mark_possible_index_field_values_maybe_deleted = (
        # Cross-responsibility host contract.
        host._mark_possible_index_field_values_maybe_deleted  # pyright: ignore[reportPrivateUsage]
    )
    current = env
    for index, field_path in sorted(summary.maybe_param_field_deletes):
        if index >= len(args):
            continue
        deleted_value = lookup_value_field_path(args[index], field_path, current)
        if deleted_value is not None:
            current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
    for index, index_value in sorted(summary.maybe_param_index_deletes, key=repr):
        if index >= len(args):
            continue
        index_fact = summary_effect_index_value(summary, index_value, args)
        deleted_value = existing_static_index_fact(args[index], index_fact)
        if deleted_value is not None:
            current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        elif summary_effect_index_is_unknown(index_fact):
            current = mark_possible_index_values_maybe_deleted(args[index], current)
    for index, field_path, index_value in sorted(
        summary.maybe_param_field_index_deletes, key=repr
    ):
        if index >= len(args):
            continue
        container_value = lookup_value_field_path(args[index], field_path, current)
        if container_value is None:
            continue
        index_fact = summary_effect_index_value(summary, index_value, args)
        deleted_value = existing_static_index_fact(container_value, index_fact)
        if deleted_value is not None:
            current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        elif summary_effect_index_is_unknown(index_fact):
            current = mark_possible_index_values_maybe_deleted(container_value, current)
    for index, index_value, field_path in sorted(
        summary.maybe_param_index_field_deletes, key=repr
    ):
        if index >= len(args):
            continue
        index_fact = summary_effect_index_value(summary, index_value, args)
        owner_value = existing_static_index_fact(args[index], index_fact)
        if owner_value is None:
            if summary_effect_index_is_unknown(index_fact):
                current = mark_possible_index_field_values_maybe_deleted(
                    args[index], field_path, current, lookup_env=lookup_env
                )
            continue
        deleted_value = lookup_value_field_path(owner_value, field_path, current)
        if deleted_value is not None:
            current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
    for index, container_path, index_value, field_path in sorted(
        summary.maybe_param_field_index_field_deletes, key=repr
    ):
        if index >= len(args):
            continue
        container_value = lookup_value_field_path(args[index], container_path, current)
        if container_value is None:
            continue
        index_fact = summary_effect_index_value(summary, index_value, args)
        owner_value = existing_static_index_fact(container_value, index_fact)
        if owner_value is None:
            if summary_effect_index_is_unknown(index_fact):
                current = mark_possible_index_field_values_maybe_deleted(
                    container_value, field_path, current, lookup_env=lookup_env
                )
            continue
        deleted_value = lookup_value_field_path(owner_value, field_path, current)
        if deleted_value is not None:
            current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
    return current
