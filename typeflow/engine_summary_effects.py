"""TypeFlow function-summary effect application responsibilities."""

from __future__ import annotations

__all__ = ["SummaryEffectApplication"]

from collections.abc import Callable
from dataclasses import replace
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
from typeflow.summary_effect_binding_phase import SummaryEffectBindingPhase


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


def _summary_delete_write_slots(
    summary: FunctionSummary,
) -> tuple[
    set[tuple[int, str]],
    set[tuple[int, object]],
    set[tuple[int, tuple[str, ...], object]],
]:
    """计算 summary 删除 effect 对应的写入屏蔽槽位。"""

    deleted_param_field_write_slots = (
        {
            (index, field_path[0])
            for index, field_path in summary.param_field_deletes
            if field_path
        }
        | {
            (index, field_path[0])
            for index, field_path, _ in summary.param_field_index_deletes
            if field_path
        }
        | {
            (index, container_path[0])
            for index, container_path, _, _ in summary.param_field_index_field_deletes
            if container_path
        }
    )
    deleted_param_index_write_slots = {
        (index, index_value) for index, index_value in summary.param_index_deletes
    } | {
        (index, index_value)
        for index, index_value, _ in summary.param_index_field_deletes
    }
    deleted_param_field_index_write_slots = {
        (index, field_path, index_value)
        for index, field_path, index_value in summary.param_field_index_deletes
    }
    return (
        deleted_param_field_write_slots,
        deleted_param_index_write_slots,
        deleted_param_field_index_write_slots,
    )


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
        delete_lookup_env = env
        # 第一步：先物化直接绑定与字段写入。
        # 后续阶段只处理容器及删除 effect。
        current = self._apply_summary_binding_effects(
            summary, arg_exprs, args, env, materialization_site=materialization_site
        )
        (
            deleted_param_field_write_slots,
            deleted_param_index_write_slots,
            deleted_param_field_index_write_slots,
        ) = _summary_delete_write_slots(summary)

        current = self._apply_summary_direct_field_writes(
            summary,
            args,
            current,
            deleted_param_field_write_slots,
            materialization_site=materialization_site,
        )

        current = self._apply_summary_field_index_writes(
            summary,
            arg_exprs,
            args,
            current,
            delete_lookup_env,
            deleted_param_field_write_slots,
            deleted_param_field_index_write_slots,
            materialization_site=materialization_site,
        )

        current = self._apply_summary_index_field_writes(
            summary,
            arg_exprs,
            args,
            current,
            delete_lookup_env,
            deleted_param_index_write_slots,
            materialization_site=materialization_site,
        )

        current = self._apply_summary_field_index_field_writes(
            summary,
            arg_exprs,
            args,
            current,
            delete_lookup_env,
            deleted_param_field_write_slots,
            deleted_param_field_index_write_slots,
            materialization_site=materialization_site,
        )

        current = self._apply_summary_index_writes(
            summary,
            arg_exprs,
            args,
            current,
            delete_lookup_env,
            deleted_param_index_write_slots,
            materialization_site=materialization_site,
        )

        current = self._apply_summary_contained_and_return_field_writes(
            summary,
            args,
            current,
            materialization_site=materialization_site,
        )

        return self._apply_summary_delete_effects(summary, args, current)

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
        current = env
        for (index, field_name), value in summary.param_field_writes.items():
            if (
                index >= len(args)
                or (index, field_name) in deleted_param_field_write_slots
            ):
                continue
            materialized = self._materialize_summary_return(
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
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_maybe_value_field(
                args[index], field_name, materialized
            )
        return current

    def _apply_summary_delete_effects(
        self: _SummaryEffectApplicationHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        """应用 summary 的必删与可能删除 effects。"""
        current = env
        for index in sorted(summary.param_deletes):
            if index >= len(args):
                continue
            current = self._mark_region_deleted(args[index], current)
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
        current = env
        for (index, index_value), value in summary.param_index_writes.items():
            if (
                index >= len(args)
                or (index, index_value) in deleted_param_index_write_slots
            ):
                continue
            receiver_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            )
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_static_facts(
                    receiver_expr, receiver, materialized, current
                )
                continue
            current = self._update_static_index_fact(
                receiver_expr, receiver, index_fact, materialized, current
            )

        for (index, index_value), value in summary.maybe_param_index_writes.items():
            if index >= len(args):
                continue
            receiver_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            )
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_static_facts(
                    receiver_expr, receiver, materialized, current
                )
                continue
            existing = self._existing_static_index_fact(receiver, index_fact)
            if existing is None:
                continue
            current = self._update_static_index_fact(
                receiver_expr,
                receiver,
                index_fact,
                existing.join(materialized, max_members=self.max_variant_members),
                current,
            )
        return current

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
        current = env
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
            receiver_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            )
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            container = self._lookup_value_field_path(
                receiver, field_path, delete_lookup_env
            )
            if container is None:
                continue
            container_expr = self._field_path_expr(receiver_expr, field_path)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_static_facts(
                    container_expr, container, materialized, current
                )
                continue
            current = self._update_static_index_fact(
                container_expr, container, index_fact, materialized, current
            )

        for (
            index,
            field_path,
            index_value,
        ), value in summary.maybe_param_field_index_writes.items():
            if index >= len(args) or not field_path:
                continue
            receiver_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            )
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            container = self._lookup_value_field_path(
                receiver, field_path, delete_lookup_env
            )
            if container is None:
                continue
            container_expr = self._field_path_expr(receiver_expr, field_path)
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_static_facts(
                    container_expr, container, materialized, current
                )
                continue
            existing = self._existing_static_index_fact(container, index_fact)
            if existing is None:
                continue
            current = self._update_static_index_fact(
                container_expr,
                container,
                index_fact,
                existing.join(materialized, max_members=self.max_variant_members),
                current,
            )
        return current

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
        current = env
        for (
            index,
            index_value,
            field_path,
        ), value in summary.param_index_field_writes.items():
            if index >= len(args) or not field_path:
                continue
            if (index, index_value) in deleted_param_index_write_slots:
                continue
            receiver_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            )
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            current = self._restore_static_container_fact(
                receiver_expr, receiver, current
            )
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_field_static_facts(
                    receiver,
                    field_path,
                    materialized,
                    current,
                    lookup_env=delete_lookup_env,
                )
                continue
            owner = self._existing_static_index_fact(receiver, index_fact)
            if owner is None:
                continue
            current = self._assign_value_field_path(
                owner, field_path, materialized, current
            )

        for (
            index,
            index_value,
            field_path,
        ), value in summary.maybe_param_index_field_writes.items():
            if index >= len(args) or not field_path:
                continue
            receiver_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(None)
            )
            receiver = self.infer_expr(receiver_expr, delete_lookup_env)
            current = self._restore_static_container_fact(
                receiver_expr, receiver, current
            )
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            index_fact = self._summary_effect_index_value(summary, index_value, args)
            if self._summary_effect_index_is_unknown(index_fact):
                current = self._maybe_update_unknown_index_field_static_facts(
                    receiver,
                    field_path,
                    materialized,
                    current,
                    lookup_env=delete_lookup_env,
                )
                continue
            owner = self._existing_static_index_fact(receiver, index_fact)
            if owner is None:
                continue
            existing = self._lookup_value_field_path(
                owner, field_path, delete_lookup_env
            )
            if existing is None:
                continue
            current = self._assign_value_field_path(
                owner,
                field_path,
                existing.join(materialized, max_members=self.max_variant_members),
                current,
            )
        return current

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
        deleted_param_field_index_write_slots: set[
            tuple[int, tuple[str, ...], object]
        ],
        *,
        maybe: bool,
        materialization_site: str | None,
    ) -> TypeEnv:
        """应用一条嵌套 field-index-field summary 写入。"""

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

        receiver_expr = (
            arg_exprs[index] if index < len(arg_exprs) else Literal(None)
        )
        receiver = self.infer_expr(receiver_expr, delete_lookup_env)
        container = self._lookup_value_field_path(
            receiver, container_path, delete_lookup_env
        )
        if container is None:
            return env
        container_expr = self._field_path_expr(receiver_expr, container_path)
        current = self._restore_static_container_fact(
            container_expr, container, env
        )
        materialized = self._materialize_summary_return(
            value,
            summary.key,
            args,
            env=current,
            materialization_site=materialization_site,
        )
        index_fact = self._summary_effect_index_value(summary, index_value, args)
        if self._summary_effect_index_is_unknown(index_fact):
            return self._maybe_update_unknown_index_field_static_facts(
                container,
                field_path,
                materialized,
                current,
                lookup_env=delete_lookup_env,
            )
        owner = self._existing_static_index_fact(container, index_fact)
        if owner is None:
            return current
        if not maybe:
            return self._assign_value_field_path(
                owner, field_path, materialized, current
            )
        existing = self._lookup_value_field_path(owner, field_path, delete_lookup_env)
        if existing is None:
            return current
        return self._assign_value_field_path(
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
        current = env
        for (
            index,
            container_path,
            index_value,
            field_path,
        ), value in summary.param_field_index_field_writes.items():
            current = self._apply_summary_field_index_field_write(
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
            current = self._apply_summary_field_index_field_write(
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

    def _apply_summary_contained_and_return_field_writes(
        self: _SummaryEffectApplicationHost,
        summary: FunctionSummary,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        materialization_site: str | None,
    ) -> TypeEnv:
        """物化 contained object 与返回对象上的字段写入。"""
        current = env
        for (index, field_name), value in summary.param_contained_field_writes.items():
            if index >= len(args):
                continue
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            contained = replace(
                AbstractValue.bottom(),
                object_ids=args[index].contained_object_ids,
            )
            current = current.with_value_field(contained, field_name, materialized)

        for (
            index,
            field_name,
        ), value in summary.maybe_param_contained_field_writes.items():
            if index >= len(args):
                continue
            materialized = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            contained = replace(
                AbstractValue.bottom(),
                object_ids=args[index].contained_object_ids,
            )
            current = current.with_maybe_value_field(
                contained, field_name, materialized
            )

        for (object_id, field_name), value in summary.return_field_writes.items():
            materialized_object = self._materialize_summary_return(
                replace(AbstractValue.bottom(), object_ids=frozenset({object_id})),
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            materialized_value = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_value_field(
                materialized_object, field_name, materialized_value
            )

        for (object_id, field_name), value in summary.maybe_return_field_writes.items():
            materialized_object = self._materialize_summary_return(
                replace(AbstractValue.bottom(), object_ids=frozenset({object_id})),
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            materialized_value = self._materialize_summary_return(
                value,
                summary.key,
                args,
                env=current,
                materialization_site=materialization_site,
            )
            current = current.with_maybe_value_field(
                materialized_object, field_name, materialized_value
            )
        return current
