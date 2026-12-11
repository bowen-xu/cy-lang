"""TypeFlow summary nested field-index-field write orchestration."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.functions import FunctionSummary
from typeflow.model import Expr

__all__: list[str] = [
    "SummaryFieldIndexFieldWritesHost",
    "apply_summary_field_index_field_writes",
]


class SummaryFieldIndexFieldWritesHost(Protocol):
    """Minimal host capabilities required for nested field-index-field summary writes."""

    _apply_summary_field_index_field_write: Callable[..., TypeEnv]


def apply_summary_field_index_field_writes(
    host: SummaryFieldIndexFieldWritesHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    env: TypeEnv,
    delete_lookup_env: TypeEnv,
    deleted_param_field_write_slots: set[tuple[int, str]],
    deleted_param_field_index_write_slots: set[tuple[int, tuple[str, ...], object]],
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """Materialize definite and maybe index field writes along nested parameter field paths."""

    current = env
    # Bind single writes via typed host contract to keep delete-slot and join rules unique.
    apply_one = (
        # Cross-boundary
        host._apply_summary_field_index_field_write  # pyright: ignore[reportPrivateUsage]
    )
    for (
        index,
        container_path,
        index_value,
        field_path,
    ), value in summary.param_field_index_field_writes.items():
        current = apply_one(
            summary,
            arg_exprs,
            args,
            current,
            delete_lookup_env,
            index,
            container_path,
            index_value,
            field_path,
            value,
            deleted_param_field_write_slots,
            deleted_param_field_index_write_slots,
            maybe=False,
            materialization_site=materialization_site,
        )

    for (
        index,
        container_path,
        index_value,
        field_path,
    ), value in summary.maybe_param_field_index_field_writes.items():
        current = apply_one(
            summary,
            arg_exprs,
            args,
            current,
            delete_lookup_env,
            index,
            container_path,
            index_value,
            field_path,
            value,
            deleted_param_field_write_slots,
            deleted_param_field_index_write_slots,
            maybe=True,
            materialization_site=materialization_site,
        )
    return current
