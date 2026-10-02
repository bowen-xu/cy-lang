"""函数摘要 effect 中的绑定与字段物化阶段。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    BindingFact,
    TypeEnv,
)
from typeflow.functions import FunctionSummary
from typeflow.model import Expr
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
        current = self._apply_effect_set(summary.effects, arg_exprs, args, env)
        current = self._apply_summary_direct_binding_writes(
            summary,
            args,
            current,
            materialization_site=materialization_site,
        )

        current = self._apply_summary_definite_deletes(
            summary, arg_exprs, args, current, lookup_env=delete_lookup_env
        )
        return self._apply_summary_maybe_deletes(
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
        current = env
        for name, binding in summary.global_writes.items():
            existing = current.lookup(name)
            if existing is not None and existing.scope != "global":
                continue
            current = current.with_binding(
                self._materialize_summary_binding(
                    binding,
                    summary.key,
                    args,
                    env=current,
                    materialization_site=materialization_site,
                )
            )

        for name, binding in summary.maybe_global_writes.items():
            existing = current.lookup(name)
            if existing is not None and existing.scope != "global":
                continue
            materialized = self._materialize_summary_binding(
                binding,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            if existing is None:
                current = current.with_binding(materialized)
                continue
            joined_value = existing.value.join(
                materialized.value, max_members=self.max_variant_members
            )
            if (
                existing.storage_type is not None
                and joined_value.storage_type != existing.storage_type
            ):
                joined_value = replace(joined_value, storage_type=existing.storage_type)
            current = current.with_binding(
                replace(
                    existing,
                    value=joined_value,
                    initialized=existing.initialized or materialized.initialized,
                    version=max(existing.version, materialized.version),
                )
            )

        for name, binding in summary.captured_writes.items():
            existing = current.lookup(name)
            if existing is None:
                continue
            materialized = self._materialize_summary_binding(
                binding,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_binding(
                replace(materialized, scope=existing.scope)
            )
        return current
