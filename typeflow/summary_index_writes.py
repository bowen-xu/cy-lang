"""TypeFlow summary direct-index materialization responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.functions import FunctionSummary
from typeflow.model import Expr, Literal

__all__: list[str] = [
    "SummaryIndexWritesHost",
    "apply_summary_index_writes",
]


class SummaryIndexWritesHost(Protocol):
    """Minimal host capabilities required for summary direct index writes."""

    max_variant_members: int
    infer_expr: Callable[..., AbstractValue]

    _materialize_summary_return: Callable[..., AbstractValue]
    _summary_effect_index_value: Callable[..., AbstractValue]
    _summary_effect_index_is_unknown: Callable[..., bool]
    _maybe_update_unknown_index_static_facts: Callable[..., TypeEnv]
    _update_static_index_fact: Callable[..., TypeEnv]
    _existing_static_index_fact: Callable[..., AbstractValue | None]


def apply_summary_index_writes(
    host: SummaryIndexWritesHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    env: TypeEnv,
    delete_lookup_env: TypeEnv,
    deleted_param_index_write_slots: set[tuple[int, object]],
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """Materialize definite and maybe direct index writes on parameter objects."""

    current = env
    # Bind internal collaborators via a typed host contract to keep a single owner for index facts.
    infer_expr = host.infer_expr
    # Cross-module contract
    materialize_return = host._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    summary_effect_index_value = host._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    summary_effect_index_is_unknown = host._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    maybe_update_unknown_index_static_facts = (
        host._maybe_update_unknown_index_static_facts  # pyright: ignore[reportPrivateUsage]  # Cross-module contract
    )
    # Cross-module contract
    update_static_index_fact = host._update_static_index_fact  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    existing_static_index_fact = host._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]

    for (index, index_value), value in summary.param_index_writes.items():
        if (
            index >= len(args)
            or (index, index_value) in deleted_param_index_write_slots
        ):
            continue
        receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
        receiver = infer_expr(receiver_expr, delete_lookup_env)
        materialized = materialize_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        index_fact = summary_effect_index_value(summary, index_value, args)
        if summary_effect_index_is_unknown(index_fact):
            current = maybe_update_unknown_index_static_facts(
                receiver_expr, receiver, materialized, current
            )
            continue
        current = update_static_index_fact(
            receiver_expr, receiver, index_fact, materialized, current
        )

    for (index, index_value), value in summary.maybe_param_index_writes.items():
        if index >= len(args):
            continue
        receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
        receiver = infer_expr(receiver_expr, delete_lookup_env)
        materialized = materialize_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        index_fact = summary_effect_index_value(summary, index_value, args)
        if summary_effect_index_is_unknown(index_fact):
            current = maybe_update_unknown_index_static_facts(
                receiver_expr, receiver, materialized, current
            )
            continue
        existing = existing_static_index_fact(receiver, index_fact)
        if existing is None:
            continue
        current = update_static_index_fact(
            receiver_expr,
            receiver,
            index_fact,
            existing.join(materialized, max_members=host.max_variant_members),
            current,
        )
    return current
