"""TypeFlow summary indexed-object field materialization responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.functions import FunctionSummary
from typeflow.model import Expr, Literal

__all__: list[str] = [
    "SummaryIndexFieldWritesHost",
    "apply_summary_index_field_writes",
]


class SummaryIndexFieldWritesHost(Protocol):
    """summary index-object field 写入所需的最小宿主能力。"""

    max_variant_members: int
    infer_expr: Callable[..., AbstractValue]

    _restore_static_container_fact: Callable[..., TypeEnv]
    _materialize_summary_return: Callable[..., AbstractValue]
    _summary_effect_index_value: Callable[..., AbstractValue]
    _summary_effect_index_is_unknown: Callable[..., bool]
    _maybe_update_unknown_index_field_static_facts: Callable[..., TypeEnv]
    _existing_static_index_fact: Callable[..., AbstractValue | None]
    _assign_value_field_path: Callable[..., TypeEnv]
    _lookup_value_field_path: Callable[..., AbstractValue | None]


def _apply_definite_index_field_writes(
    host: SummaryIndexFieldWritesHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    current: TypeEnv,
    delete_lookup_env: TypeEnv,
    deleted_param_index_write_slots: set[tuple[int, object]],
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """应用参数 index 所指对象的 definite field 写入。"""
    for (
        index,
        index_value,
        field_path,
    ), value in summary.param_index_field_writes.items():
        if index >= len(args) or not field_path:
            continue
        if (index, index_value) in deleted_param_index_write_slots:
            continue
        receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
        receiver = host.infer_expr(receiver_expr, delete_lookup_env)
        current = host._restore_static_container_fact(receiver_expr, receiver, current)
        materialized = host._materialize_summary_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        index_fact = host._summary_effect_index_value(summary, index_value, args)
        if host._summary_effect_index_is_unknown(index_fact):
            current = host._maybe_update_unknown_index_field_static_facts(
                receiver,
                field_path,
                materialized,
                current,
                lookup_env=delete_lookup_env,
            )
            continue
        owner = host._existing_static_index_fact(receiver, index_fact)
        if owner is None:
            continue
        current = host._assign_value_field_path(owner, field_path, materialized, current)
    return current


def _apply_maybe_index_field_writes(
    host: SummaryIndexFieldWritesHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    current: TypeEnv,
    delete_lookup_env: TypeEnv,
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """应用参数 index 所指对象的 maybe field 写入。"""
    for (
        index,
        index_value,
        field_path,
    ), value in summary.maybe_param_index_field_writes.items():
        if index >= len(args) or not field_path:
            continue
        receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
        receiver = host.infer_expr(receiver_expr, delete_lookup_env)
        current = host._restore_static_container_fact(receiver_expr, receiver, current)
        materialized = host._materialize_summary_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        index_fact = host._summary_effect_index_value(summary, index_value, args)
        if host._summary_effect_index_is_unknown(index_fact):
            current = host._maybe_update_unknown_index_field_static_facts(
                receiver,
                field_path,
                materialized,
                current,
                lookup_env=delete_lookup_env,
            )
            continue
        owner = host._existing_static_index_fact(receiver, index_fact)
        if owner is None:
            continue
        existing = host._lookup_value_field_path(owner, field_path, delete_lookup_env)
        if existing is None:
            continue
        current = host._assign_value_field_path(
            owner,
            field_path,
            existing.join(materialized, max_members=host.max_variant_members),
            current,
        )
    return current


def apply_summary_index_field_writes(
    host: SummaryIndexFieldWritesHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    env: TypeEnv,
    delete_lookup_env: TypeEnv,
    deleted_param_index_write_slots: set[tuple[int, object]],
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """物化参数 index 所指对象的 field 必写与可能写。"""

    current = env

    current = _apply_definite_index_field_writes(
        host,
        summary,
        arg_exprs,
        args,
        current,
        delete_lookup_env,
        deleted_param_index_write_slots,
        materialization_site=materialization_site,
    )
    return _apply_maybe_index_field_writes(
        host,
        summary,
        arg_exprs,
        args,
        current,
        delete_lookup_env,
        materialization_site=materialization_site,
    )
