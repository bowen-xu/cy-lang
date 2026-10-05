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
    """嵌套 field-index-field summary 写入所需的最小宿主能力。"""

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
    """物化参数嵌套字段路径下的 index field 必写与可能写。"""

    current = env
    # 通过 typed host contract 绑定单项写入，保持 delete-slot 和 join 规则唯一。
    apply_one = (
        # 跨界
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
