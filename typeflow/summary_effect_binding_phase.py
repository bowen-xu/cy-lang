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
from typeflow.model import Expr, Literal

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
        current = env
        for index, field_path in sorted(summary.param_field_deletes):
            if index >= len(args):
                continue
            deleted_value = self._lookup_value_field_path(args[index], field_path, lookup_env)
            if deleted_value is not None:
                current = self._assign_value_field_path(
                    args[index], field_path, self._deleted_slot_value(deleted_value), current
                )
                current = self._mark_region_deleted(deleted_value, current)

        for index, index_value in sorted(summary.param_index_deletes, key=repr):
            if index >= len(args):
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            deleted_value = self._existing_static_index_fact(
                args[index],
                index_fact,
            )
            if deleted_value is not None:
                receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(index)
                current = self._update_static_index_fact(
                    receiver_expr,
                    args[index],
                    index_fact,
                    self._deleted_slot_value(deleted_value),
                    current,
                )
                current = self._mark_region_deleted(deleted_value, current)
            elif self._summary_effect_index_is_unknown(index_fact):
                current = self._mark_possible_index_values_maybe_deleted(args[index], current)

        for index, field_path, index_value in sorted(summary.param_field_index_deletes, key=repr):
            if index >= len(args):
                continue
            container_value = self._lookup_value_field_path(args[index], field_path, lookup_env)
            if container_value is None:
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            deleted_value = self._existing_static_index_fact(
                container_value,
                index_fact,
            )
            if deleted_value is not None:
                updated_container = self._indexed_receiver_value_after_assignment(
                    container_value,
                    index_fact,
                    self._deleted_slot_value(deleted_value),
                    current,
                )
                current = self._assign_value_field_path(
                    args[index], field_path, updated_container, current
                )
                current = self._mark_region_deleted(deleted_value, current)
            elif self._summary_effect_index_is_unknown(index_fact):
                current = self._mark_possible_index_values_maybe_deleted(container_value, current)

        for index, index_value, field_path in sorted(summary.param_index_field_deletes, key=repr):
            if index >= len(args):
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            owner_value = self._existing_static_index_fact(
                args[index],
                index_fact,
            )
            if owner_value is None:
                if self._summary_effect_index_is_unknown(index_fact):
                    current = self._mark_possible_index_field_values_maybe_deleted(
                        args[index],
                        field_path,
                        current,
                        lookup_env=lookup_env,
                    )
                continue
            deleted_value = self._lookup_value_field_path(owner_value, field_path, lookup_env)
            if deleted_value is not None:
                current = self._assign_value_field_path(
                    owner_value, field_path, self._deleted_slot_value(deleted_value), current
                )
                current = self._mark_region_deleted(deleted_value, current)

        for index, container_path, index_value, field_path in sorted(
            summary.param_field_index_field_deletes, key=repr
        ):
            if index >= len(args):
                continue
            container_value = self._lookup_value_field_path(args[index], container_path, lookup_env)
            if container_value is None:
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            owner_value = self._existing_static_index_fact(
                container_value,
                index_fact,
            )
            if owner_value is None:
                if self._summary_effect_index_is_unknown(index_fact):
                    current = self._mark_possible_index_field_values_maybe_deleted(
                        container_value,
                        field_path,
                        current,
                        lookup_env=lookup_env,
                    )
                continue
            deleted_value = self._lookup_value_field_path(owner_value, field_path, lookup_env)
            if deleted_value is not None:
                current = self._assign_value_field_path(
                    owner_value, field_path, self._deleted_slot_value(deleted_value), current
                )
                current = self._mark_region_deleted(deleted_value, current)
        return current

    def _apply_summary_maybe_deletes(
        self: _SummaryEffectBindingHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        lookup_env: TypeEnv,
    ) -> TypeEnv:
        """应用 summary 的 maybe-deleted field/index facts。"""
        current = env
        for index, field_path in sorted(summary.maybe_param_field_deletes):
            if index >= len(args):
                continue
            deleted_value = self._lookup_value_field_path(args[index], field_path, current)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        for index, index_value in sorted(summary.maybe_param_index_deletes, key=repr):
            if index >= len(args):
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            deleted_value = self._existing_static_index_fact(args[index], index_fact)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
            elif self._summary_effect_index_is_unknown(index_fact):
                current = self._mark_possible_index_values_maybe_deleted(args[index], current)
        for index, field_path, index_value in sorted(
            summary.maybe_param_field_index_deletes, key=repr
        ):
            if index >= len(args):
                continue
            container_value = self._lookup_value_field_path(args[index], field_path, current)
            if container_value is None:
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            deleted_value = self._existing_static_index_fact(container_value, index_fact)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
            elif self._summary_effect_index_is_unknown(index_fact):
                current = self._mark_possible_index_values_maybe_deleted(container_value, current)
        for index, index_value, field_path in sorted(
            summary.maybe_param_index_field_deletes, key=repr
        ):
            if index >= len(args):
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            owner_value = self._existing_static_index_fact(args[index], index_fact)
            if owner_value is None:
                if self._summary_effect_index_is_unknown(index_fact):
                    current = self._mark_possible_index_field_values_maybe_deleted(
                        args[index], field_path, current, lookup_env=lookup_env
                    )
                continue
            deleted_value = self._lookup_value_field_path(owner_value, field_path, current)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        for index, container_path, index_value, field_path in sorted(
            summary.maybe_param_field_index_field_deletes, key=repr
        ):
            if index >= len(args):
                continue
            container_value = self._lookup_value_field_path(args[index], container_path, current)
            if container_value is None:
                continue
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            owner_value = self._existing_static_index_fact(container_value, index_fact)
            if owner_value is None:
                if self._summary_effect_index_is_unknown(index_fact):
                    current = self._mark_possible_index_field_values_maybe_deleted(
                        container_value, field_path, current, lookup_env=lookup_env
                    )
                continue
            deleted_value = self._lookup_value_field_path(owner_value, field_path, current)
            if deleted_value is not None:
                current = current.mark_object_ids_maybe_deleted(deleted_value.object_ids)
        return current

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
