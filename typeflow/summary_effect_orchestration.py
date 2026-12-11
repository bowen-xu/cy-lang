"""TypeFlow function-summary effect phase orchestration."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.functions import FunctionSummary
from typeflow.model import Expr

__all__: list[str] = [
    "SummaryEffectOrchestrationHost",
    "apply_summary_effects",
]


class SummaryEffectOrchestrationHost(Protocol):
    """Minimal host capabilities required to orchestrate summary effect stages."""

    _apply_summary_binding_effects: Callable[..., TypeEnv]
    _apply_summary_direct_field_writes: Callable[..., TypeEnv]
    _apply_summary_field_index_writes: Callable[..., TypeEnv]
    _apply_summary_index_field_writes: Callable[..., TypeEnv]
    _apply_summary_field_index_field_writes: Callable[..., TypeEnv]
    _apply_summary_index_writes: Callable[..., TypeEnv]
    _apply_summary_contained_and_return_field_writes: Callable[..., TypeEnv]
    _apply_summary_delete_effects: Callable[..., TypeEnv]


def _summary_delete_write_slots(
    summary: FunctionSummary,
) -> tuple[
    set[tuple[int, str]],
    set[tuple[int, object]],
    set[tuple[int, tuple[str, ...], object]],
]:
    """Compute the write-masking slots corresponding to summary delete effects."""

    deleted_param_field_write_slots = (
        {
            (index, field_path[0])
            for index, field_path in summary.param_field_deletes
            if field_path
        }
        | {
            (index, field_path[0])
            for index, field_path, _ in summary.param_field_index_deletes
            if field_path
        }
        | {
            (index, container_path[0])
            for index, container_path, _, _ in summary.param_field_index_field_deletes
            if container_path
        }
    )
    deleted_param_index_write_slots = {
        (index, index_value) for index, index_value in summary.param_index_deletes
    } | {
        (index, index_value)
        for index, index_value, _ in summary.param_index_field_deletes
    }
    deleted_param_field_index_write_slots = {
        (index, field_path, index_value)
        for index, field_path, index_value in summary.param_field_index_deletes
    }
    return (
        deleted_param_field_write_slots,
        deleted_param_index_write_slots,
        deleted_param_field_index_write_slots,
    )


def apply_summary_effects(
    host: SummaryEffectOrchestrationHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    env: TypeEnv,
    *,
    materialization_site: str | None = None,
) -> TypeEnv:
    """Orchestrate summary binding, mutation, field, and delete effects in original order."""

    # These callbacks are provided by their respective stages; this only fixes execution order.
    apply_binding_effects = (
        # Cross-boundary
        host._apply_summary_binding_effects  # pyright: ignore[reportPrivateUsage]
    )
    apply_direct_field_writes = (
        # Cross-boundary
        host._apply_summary_direct_field_writes  # pyright: ignore[reportPrivateUsage]
    )
    apply_field_index_writes = (
        # Cross-boundary
        host._apply_summary_field_index_writes  # pyright: ignore[reportPrivateUsage]
    )
    apply_index_field_writes = (
        # Cross-boundary
        host._apply_summary_index_field_writes  # pyright: ignore[reportPrivateUsage]
    )
    apply_field_index_field_writes = (
        # Cross-boundary
        host._apply_summary_field_index_field_writes  # pyright: ignore[reportPrivateUsage]
    )
    apply_index_writes = (
        # Cross-boundary
        host._apply_summary_index_writes  # pyright: ignore[reportPrivateUsage]
    )
    apply_contained_return_writes = (
        # Cross-boundary
        host._apply_summary_contained_and_return_field_writes  # pyright: ignore[reportPrivateUsage]
    )
    apply_delete_effects = (
        # Cross-boundary
        host._apply_summary_delete_effects  # pyright: ignore[reportPrivateUsage]
    )

    delete_lookup_env = env
    current = apply_binding_effects(
        summary, arg_exprs, args, env, materialization_site=materialization_site
    )
    (
        deleted_param_field_write_slots,
        deleted_param_index_write_slots,
        deleted_param_field_index_write_slots,
    ) = _summary_delete_write_slots(summary)
    current = apply_direct_field_writes(
        summary,
        args,
        current,
        deleted_param_field_write_slots,
        materialization_site=materialization_site,
    )
    current = apply_field_index_writes(
        summary,
        arg_exprs,
        args,
        current,
        delete_lookup_env,
        deleted_param_field_write_slots,
        deleted_param_field_index_write_slots,
        materialization_site=materialization_site,
    )
    current = apply_index_field_writes(
        summary,
        arg_exprs,
        args,
        current,
        delete_lookup_env,
        deleted_param_index_write_slots,
        materialization_site=materialization_site,
    )
    current = apply_field_index_field_writes(
        summary,
        arg_exprs,
        args,
        current,
        delete_lookup_env,
        deleted_param_field_write_slots,
        deleted_param_field_index_write_slots,
        materialization_site=materialization_site,
    )
    current = apply_index_writes(
        summary,
        arg_exprs,
        args,
        current,
        delete_lookup_env,
        deleted_param_index_write_slots,
        materialization_site=materialization_site,
    )
    current = apply_contained_return_writes(
        summary,
        args,
        current,
        materialization_site=materialization_site,
    )
    return apply_delete_effects(summary, args, current)
