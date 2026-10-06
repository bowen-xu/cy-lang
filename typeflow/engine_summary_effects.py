"""TypeFlow function-summary effect application responsibilities."""

from __future__ import annotations

__all__ = ["SummaryEffectApplication"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
)
from typeflow.functions import FunctionSummary
from typeflow.model import (
    Expr,
    Literal,
)
from typeflow.summary_contained_return_writes import (
    apply_summary_contained_and_return_field_writes,
)
from typeflow.summary_effect_binding_phase import SummaryEffectBindingPhase
from typeflow.summary_effect_orchestration import apply_summary_effects
from typeflow.summary_field_index_field_writes import (
    apply_summary_field_index_field_writes,
)
from typeflow.summary_field_index_writes import apply_summary_field_index_writes
from typeflow.summary_field_writes import apply_summary_direct_field_writes
from typeflow.summary_index_field_writes import apply_summary_index_field_writes
from typeflow.summary_index_writes import apply_summary_index_writes


class _SummaryEffectApplicationHost(Protocol):
    """summary effect 物化所需的 binding、index 和 field 协作契约。"""

    max_variant_members: int
    infer_expr: Callable[[Expr, TypeEnv], AbstractValue]

    _apply_summary_binding_effects: Callable[..., TypeEnv]
    _materialize_summary_return: Callable[..., AbstractValue]
    _mark_region_deleted: Callable[[AbstractValue, TypeEnv], TypeEnv]
    _summary_effect_index_value: Callable[
        [FunctionSummary, object, list[AbstractValue]], AbstractValue
    ]
    _summary_effect_index_is_unknown: Callable[[object], bool]
    _maybe_update_unknown_index_static_facts: Callable[..., TypeEnv]
    _maybe_update_unknown_index_field_static_facts: Callable[..., TypeEnv]
    _update_static_index_fact: Callable[
        [Expr, AbstractValue, AbstractValue, AbstractValue, TypeEnv], TypeEnv
    ]
    _existing_static_index_fact: Callable[
        [AbstractValue, AbstractValue], AbstractValue | None
    ]
    _field_path_expr: Callable[[Expr, tuple[str, ...]], Expr]
    _lookup_value_field_path: Callable[
        [AbstractValue, tuple[str, ...], TypeEnv], AbstractValue | None
    ]
    _assign_value_field_path: Callable[
        [AbstractValue, tuple[str, ...], AbstractValue, TypeEnv], TypeEnv
    ]
    _restore_static_container_fact: Callable[[Expr, AbstractValue, TypeEnv], TypeEnv]

    _apply_summary_effects: Callable[..., TypeEnv]
    _apply_summary_direct_field_writes: Callable[..., TypeEnv]
    _apply_summary_delete_effects: Callable[..., TypeEnv]
    _apply_summary_index_writes: Callable[..., TypeEnv]
    _apply_summary_field_index_writes: Callable[..., TypeEnv]
    _apply_summary_index_field_writes: Callable[..., TypeEnv]
    _apply_summary_field_index_field_writes: Callable[..., TypeEnv]
    _apply_summary_field_index_field_write: Callable[..., TypeEnv]
    _apply_summary_contained_and_return_field_writes: Callable[..., TypeEnv]


class SummaryEffectApplication(SummaryEffectBindingPhase):
    """物化函数 summary 的 binding、mutation 和 cleanup effects。"""

    def _apply_summary_effects(
        self: _SummaryEffectApplicationHost,
        summary: FunctionSummary,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        materialization_site: str | None = None,
    ) -> TypeEnv:
        return apply_summary_effects(
            self,
            summary,
            arg_exprs,
            args,
            env,
            materialization_site=materialization_site,
        )

    def _apply_summary_direct_field_writes(
        self: _SummaryEffectApplicationHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
        deleted_param_field_write_slots: set[tuple[int, str]],
        *,
        materialization_site: str | None,
    ) -> TypeEnv:
        """物化参数对象的直接字段写入及其可能写入。"""
        return apply_summary_direct_field_writes(
            self,
            summary,
            args,
            env,
            deleted_param_field_write_slots,
            materialization_site=materialization_site,
        )

    def _apply_summary_delete_effects(
        self: _SummaryEffectApplicationHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        """应用 summary 的必删与可能删除 effects。"""
        # 删除生命周期由 named-call owner 维护。
        mark_region_deleted = (
            # 跨职责只消费窄 callable contract。
            self._mark_region_deleted  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        for index in sorted(summary.param_deletes):
            if index >= len(args):
                continue
            current = mark_region_deleted(args[index], current)
        for index in sorted(summary.maybe_param_deletes):
            if index >= len(args):
                continue
            current = current.mark_object_ids_maybe_deleted(args[index].object_ids)
        return current

    def _apply_summary_index_writes(
        self: _SummaryEffectApplicationHost,
        summary: FunctionSummary,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        delete_lookup_env: TypeEnv,
        deleted_param_index_write_slots: set[tuple[int, object]],
        *,
        materialization_site: str | None,
    ) -> TypeEnv:
        """物化参数对象的直接 index 写入及其可能写入。"""
        return apply_summary_index_writes(
            self,
            summary,
            arg_exprs,
            args,
            env,
            delete_lookup_env,
            deleted_param_index_write_slots,
            materialization_site=materialization_site,
        )

    def _apply_summary_field_index_writes(
        self: _SummaryEffectApplicationHost,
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
        return apply_summary_field_index_writes(
            self,
            summary,
            arg_exprs,
            args,
            env,
            delete_lookup_env,
            deleted_param_field_write_slots,
            deleted_param_field_index_write_slots,
            materialization_site=materialization_site,
        )

    def _apply_summary_index_field_writes(
        self: _SummaryEffectApplicationHost,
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
        return apply_summary_index_field_writes(
            self,
            summary,
            arg_exprs,
            args,
            env,
            delete_lookup_env,
            deleted_param_index_write_slots,
            materialization_site=materialization_site,
        )

    def _apply_summary_field_index_field_write(
        self: _SummaryEffectApplicationHost,
        summary: FunctionSummary,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        delete_lookup_env: TypeEnv,
        index: int,
        container_path: tuple[str, ...],
        index_value: object,
        field_path: tuple[str, ...],
        value: AbstractValue,
        deleted_param_field_write_slots: set[tuple[int, str]],
        deleted_param_field_index_write_slots: set[tuple[int, tuple[str, ...], object]],
        *,
        maybe: bool,
        materialization_site: str | None,
    ) -> TypeEnv:
        """应用一条嵌套 field-index-field summary 写入。"""

        # 该流程只编排其他 owner 的窄 callable contract。
        infer_expr = self.infer_expr
        lookup_value_field_path = (
            # 跨职责只消费窄 callable contract。
            self._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
        )
        field_path_expr = (
            # 跨职责只消费窄 callable contract。
            self._field_path_expr  # pyright: ignore[reportPrivateUsage]
        )
        restore_static_container_fact = (
            # 跨职责只消费窄 callable contract。
            self._restore_static_container_fact  # pyright: ignore[reportPrivateUsage]
        )
        materialize_summary_return = (
            # 跨职责只消费窄 callable contract。
            self._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
        )
        summary_effect_index_value = (
            # 跨职责只消费窄 callable contract。
            self._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
        )
        summary_effect_index_is_unknown = (
            # 跨职责只消费窄 callable contract。
            self._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
        )
        update_unknown_index_field_facts = (
            self
            # 跨职责只消费窄 callable contract。
            ._maybe_update_unknown_index_field_static_facts  # pyright: ignore[reportPrivateUsage]
        )
        existing_static_index_fact = (
            # 跨职责只消费窄 callable contract。
            self._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_field_path = (
            # 跨职责只消费窄 callable contract。
            self._assign_value_field_path  # pyright: ignore[reportPrivateUsage]
        )

        if index >= len(args) or not container_path or not field_path:
            return env
        if not maybe:
            if (index, container_path[0]) in deleted_param_field_write_slots:
                return env
            if (
                index,
                container_path,
                index_value,
            ) in deleted_param_field_index_write_slots:
                return env

        receiver_expr = arg_exprs[index] if index < len(arg_exprs) else Literal(None)
        receiver = infer_expr(receiver_expr, delete_lookup_env)
        container = lookup_value_field_path(receiver, container_path, delete_lookup_env)
        if container is None:
            return env
        container_expr = field_path_expr(receiver_expr, container_path)
        current = restore_static_container_fact(container_expr, container, env)
        materialized = materialize_summary_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        index_fact = summary_effect_index_value(summary, index_value, args)
        if summary_effect_index_is_unknown(index_fact):
            return update_unknown_index_field_facts(
                container,
                field_path,
                materialized,
                current,
                lookup_env=delete_lookup_env,
            )
        owner = existing_static_index_fact(container, index_fact)
        if owner is None:
            return current
        if not maybe:
            return assign_value_field_path(owner, field_path, materialized, current)
        existing = lookup_value_field_path(owner, field_path, delete_lookup_env)
        if existing is None:
            return current
        return assign_value_field_path(
            owner,
            field_path,
            existing.join(materialized, max_members=self.max_variant_members),
            current,
        )

    def _apply_summary_field_index_field_writes(
        self: _SummaryEffectApplicationHost,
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
        return apply_summary_field_index_field_writes(
            self,
            summary,
            arg_exprs,
            args,
            env,
            delete_lookup_env,
            deleted_param_field_write_slots,
            deleted_param_field_index_write_slots,
            materialization_site=materialization_site,
        )

    def _apply_summary_contained_and_return_field_writes(
        self: _SummaryEffectApplicationHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        materialization_site: str | None,
    ) -> TypeEnv:
        """物化 contained object 与返回对象上的字段写入。"""
        return apply_summary_contained_and_return_field_writes(
            self,
            summary,
            args,
            env,
            materialization_site=materialization_site,
        )
