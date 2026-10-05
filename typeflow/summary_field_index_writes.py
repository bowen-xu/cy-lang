"""TypeFlow summary field-path/index materialization responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import AbstractValue, TypeEnv
from typeflow.functions import FunctionSummary
from typeflow.model import Expr, Literal

__all__: list[str] = [
    "SummaryFieldIndexWritesHost",
    "apply_summary_field_index_writes",
]


class SummaryFieldIndexWritesHost(Protocol):
    """summary 字段路径下 index 写入所需的最小宿主能力。"""

    max_variant_members: int
    infer_expr: Callable[..., AbstractValue]

    _materialize_summary_return: Callable[..., AbstractValue]
    _summary_effect_index_value: Callable[..., AbstractValue]
    _summary_effect_index_is_unknown: Callable[..., bool]
    _maybe_update_unknown_index_static_facts: Callable[..., TypeEnv]
    _lookup_value_field_path: Callable[..., AbstractValue | None]
    _field_path_expr: Callable[..., Expr]
    _update_static_index_fact: Callable[..., TypeEnv]
    _existing_static_index_fact: Callable[..., AbstractValue | None]


def _apply_definite_field_index_writes(
    host: SummaryFieldIndexWritesHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    current: TypeEnv,
    delete_lookup_env: TypeEnv,
    deleted_param_field_write_slots: set[tuple[int, str]],
    deleted_param_field_index_write_slots: set[tuple[int, tuple[str, ...], object]],
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """应用参数字段路径下的 definite index 写入。"""
    # 跨模块 contract
    lookup_value_field_path = host._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    field_path_expr = host._field_path_expr  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    materialize_summary_return = host._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    summary_effect_index_value = host._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    summary_effect_index_is_unknown = host._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    maybe_update_unknown_index_static_facts = (
        host._maybe_update_unknown_index_static_facts  # pyright: ignore[reportPrivateUsage]  # 跨模块 contract
    )
    # 跨模块 contract
    update_static_index_fact = host._update_static_index_fact  # pyright: ignore[reportPrivateUsage]
    for (
        index,
        field_path,
        index_value,
    ), value in summary.param_field_index_writes.items():
        if index >= len(args) or not field_path:
            continue
        if (index, field_path[0]) in deleted_param_field_write_slots:
            continue
        if (
            index,
            field_path,
            index_value,
        ) in deleted_param_field_index_write_slots:
            continue
        receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
        receiver = host.infer_expr(receiver_expr, delete_lookup_env)
        container = lookup_value_field_path(receiver, field_path, delete_lookup_env)
        if container is None:
            continue
        container_expr = field_path_expr(receiver_expr, field_path)
        materialized = materialize_summary_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        index_fact = summary_effect_index_value(summary, index_value, args)
        if summary_effect_index_is_unknown(index_fact):
            current = maybe_update_unknown_index_static_facts(
                container_expr, container, materialized, current
            )
            continue
        current = update_static_index_fact(
            container_expr, container, index_fact, materialized, current
        )
    return current


def _apply_maybe_field_index_writes(
    host: SummaryFieldIndexWritesHost,
    summary: FunctionSummary,
    arg_exprs: tuple[Expr, ...],
    args: list[AbstractValue],
    current: TypeEnv,
    delete_lookup_env: TypeEnv,
    *,
    materialization_site: str | None,
) -> TypeEnv:
    """应用参数字段路径下的 maybe index 写入。"""
    # 跨模块 contract
    lookup_value_field_path = host._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    field_path_expr = host._field_path_expr  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    materialize_summary_return = host._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    summary_effect_index_value = host._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    summary_effect_index_is_unknown = host._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    maybe_update_unknown_index_static_facts = (
        host._maybe_update_unknown_index_static_facts  # pyright: ignore[reportPrivateUsage]  # 跨模块
    )
    # 跨模块 contract
    existing_static_index_fact = host._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]
    # 跨模块 contract
    update_static_index_fact = host._update_static_index_fact  # pyright: ignore[reportPrivateUsage]
    for (
        index,
        field_path,
        index_value,
    ), value in summary.maybe_param_field_index_writes.items():
        if index >= len(args) or not field_path:
            continue
        receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
        receiver = host.infer_expr(receiver_expr, delete_lookup_env)
        container = lookup_value_field_path(receiver, field_path, delete_lookup_env)
        if container is None:
            continue
        container_expr = field_path_expr(receiver_expr, field_path)
        materialized = materialize_summary_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        index_fact = summary_effect_index_value(summary, index_value, args)
        if summary_effect_index_is_unknown(index_fact):
            current = maybe_update_unknown_index_static_facts(
                container_expr, container, materialized, current
            )
            continue
        existing = existing_static_index_fact(container, index_fact)
        if existing is None:
            continue
        current = update_static_index_fact(
            container_expr,
            container,
            index_fact,
            existing.join(materialized, max_members=host.max_variant_members),
            current,
        )
    return current


def apply_summary_field_index_writes(
    host: SummaryFieldIndexWritesHost,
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
    """物化参数字段路径下的 index 必写与可能写。"""

    current = env
    current = _apply_definite_field_index_writes(
        host,
        summary,
        arg_exprs,
        args,
        current,
        delete_lookup_env,
        deleted_param_field_write_slots,
        deleted_param_field_index_write_slots,
        materialization_site=materialization_site,
    )
    return _apply_maybe_field_index_writes(
        host,
        summary,
        arg_exprs,
        args,
        current,
        delete_lookup_env,
        materialization_site=materialization_site,
    )
