"""TypeFlow summary direct-field materialization responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.functions import FunctionSummary

__all__: list[str] = [
    "SummaryFieldWritesHost",
    "apply_summary_direct_field_writes",
]


class SummaryFieldWritesHost(Protocol):
    """Minimal host capabilities required for summary direct-field writes."""

    _materialize_summary_return: Callable[..., AbstractValue]


def apply_summary_direct_field_writes(
    host: SummaryFieldWritesHost,
    summary: FunctionSummary,
    args: list[AbstractValue],
    env: TypeEnv,
    deleted_param_field_write_slots: set[tuple[int, str]],
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """Materialize direct field writes and maybe writes on parameter objects."""

    current = env
    # Maintain compatibility with the existing summary materializer via the internal host contract.
    materialize_return = host._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
    for (index, field_name), value in summary.param_field_writes.items():
        if index >= len(args) or (index, field_name) in deleted_param_field_write_slots:
            continue
        materialized = materialize_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        current = current.with_value_field(args[index], field_name, materialized)

    for (index, field_name), value in summary.maybe_param_field_writes.items():
        if index >= len(args):
            continue
        materialized = materialize_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        current = current.with_maybe_value_field(args[index], field_name, materialized)
    return current
