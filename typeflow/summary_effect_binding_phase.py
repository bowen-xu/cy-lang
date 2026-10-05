"""函数摘要 effect 中的绑定与字段物化阶段。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
)
from typeflow.functions import FunctionSummary
from typeflow.model import Expr
from typeflow.summary_binding_writes import apply_summary_direct_binding_writes
from typeflow.summary_delete_effects import (
    apply_summary_definite_deletes,
    apply_summary_maybe_deletes,
)

__all__: list[str] = [
    "SummaryEffectBindingPhase",
]


class _SummaryEffectBindingHost(Protocol):
    """summary binding/delete effect 物化所需的最小宿主协作契约。"""

    max_variant_members: int
    _apply_effect_set: Callable[..., TypeEnv]
    _materialize_summary_binding: Callable[..., BindingFact]
    _lookup_value_field_path: Callable[..., AbstractValue | None]
    _assign_value_field_path: Callable[..., TypeEnv]
    _deleted_slot_value: Callable[[AbstractValue], AbstractValue]
    _mark_region_deleted: Callable[[AbstractValue, TypeEnv], TypeEnv]
    _summary_effect_index_value: Callable[
        [FunctionSummary, object, list[AbstractValue]], AbstractValue
    ]
    _existing_static_index_fact: Callable[
        [AbstractValue, AbstractValue], AbstractValue | None
    ]
    _update_static_index_fact: Callable[..., TypeEnv]
    _summary_effect_index_is_unknown: Callable[[AbstractValue], bool]
    _mark_possible_index_values_maybe_deleted: Callable[..., TypeEnv]
    _indexed_receiver_value_after_assignment: Callable[..., AbstractValue]
    _mark_possible_index_field_values_maybe_deleted: Callable[..., TypeEnv]
    _apply_summary_binding_effects: Callable[..., TypeEnv]
    _apply_summary_direct_binding_writes: Callable[..., TypeEnv]
    _apply_summary_definite_deletes: Callable[..., TypeEnv]
    _apply_summary_maybe_deletes: Callable[..., TypeEnv]


class SummaryEffectBindingPhase:
    """先物化直接写入，再交由后续阶段处理容器 effect。"""

    def _apply_summary_binding_effects(
        self: _SummaryEffectBindingHost,
        summary: FunctionSummary,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        materialization_site: str | None,
    ) -> TypeEnv:
        delete_lookup_env = env
        # 跨界
        current = self._apply_effect_set(  # pyright: ignore[reportPrivateUsage]
            summary.effects, arg_exprs, args, env
        )
        # 跨界
        current = self._apply_summary_direct_binding_writes(  # pyright: ignore[reportPrivateUsage]
            summary,
            args,
            current,
            materialization_site=materialization_site,
        )

        # 跨界
        current = self._apply_summary_definite_deletes(  # pyright: ignore[reportPrivateUsage]
            summary, arg_exprs, args, current, lookup_env=delete_lookup_env
        )
        # 跨界
        return self._apply_summary_maybe_deletes(  # pyright: ignore[reportPrivateUsage]
            summary, args, current, lookup_env=delete_lookup_env
        )

    def _apply_summary_definite_deletes(
        self: _SummaryEffectBindingHost,
        summary: FunctionSummary,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        lookup_env: TypeEnv,
    ) -> TypeEnv:
        """应用 summary 的 definite field/index delete effects。"""
        return apply_summary_definite_deletes(
            self, summary, arg_exprs, args, env, lookup_env=lookup_env
        )

    def _apply_summary_maybe_deletes(
        self: _SummaryEffectBindingHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        lookup_env: TypeEnv,
    ) -> TypeEnv:
        """应用 summary 的 maybe-deleted field/index facts。"""
        return apply_summary_maybe_deletes(
            self, summary, args, env, lookup_env=lookup_env
        )

    def _apply_summary_direct_binding_writes(
        self: _SummaryEffectBindingHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        materialization_site: str | None,
    ) -> TypeEnv:
        """物化 summary 的 global、maybe-global 与 captured 直接写入。"""
        return apply_summary_direct_binding_writes(
            self,
            summary,
            args,
            env,
            materialization_site=materialization_site,
        )
