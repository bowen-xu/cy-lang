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
    """Collaboration contract for binding, index, and field required by summary effect materialization."""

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
    """Materialize binding, mutation, and cleanup effects of a function summary."""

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
        """Materialize direct and may-write field writes on argument objects."""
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
        """Apply must-delete and may-delete effects from a summary."""
        # Deletion lifecycle is maintained by the named-call owner.
        mark_region_deleted = (
            # Consumes only narrow callable contracts across responsibilities.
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
        """Materialize direct index writes and may-writes on parameter objects."""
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
        """Materialize index must-writes and may-writes under parameter field paths."""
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
        """Materialize field must-writes and may-writes on objects referenced by parameter index."""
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
        """Apply a nested field-index-field summary write."""

        # Orchestrates only narrow callable contracts from other owners.
        infer_expr = self.infer_expr
        lookup_value_field_path = (
            # Consumes only narrow callable contracts across responsibilities.
            self._lookup_value_field_path  # pyright: ignore[reportPrivateUsage]
        )
        field_path_expr = (
            # Consumes only narrow callable contracts across responsibilities.
            self._field_path_expr  # pyright: ignore[reportPrivateUsage]
        )
        restore_static_container_fact = (
            # Consumes only narrow callable contracts across responsibilities.
            self._restore_static_container_fact  # pyright: ignore[reportPrivateUsage]
        )
        materialize_summary_return = (
            # Consumes only narrow callable contracts across responsibilities.
            self._materialize_summary_return  # pyright: ignore[reportPrivateUsage]
        )
        summary_effect_index_value = (
            # Consumes only narrow callable contracts across responsibilities.
            self._summary_effect_index_value  # pyright: ignore[reportPrivateUsage]
        )
        summary_effect_index_is_unknown = (
            # Consumes only narrow callable contracts across responsibilities.
            self._summary_effect_index_is_unknown  # pyright: ignore[reportPrivateUsage]
        )
        update_unknown_index_field_facts = (
            self
            # Consumes only narrow callable contracts across responsibilities.
            ._maybe_update_unknown_index_field_static_facts  # pyright: ignore[reportPrivateUsage]
        )
        existing_static_index_fact = (
            # Consumes only narrow callable contracts across responsibilities.
            self._existing_static_index_fact  # pyright: ignore[reportPrivateUsage]
        )
        assign_value_field_path = (
            # Consumes only narrow callable contracts across responsibilities.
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
        """Materialize index field must-writes and may-writes under nested parameter field paths."""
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
        """Materialize field writes on contained objects and the returned object."""
        return apply_summary_contained_and_return_field_writes(
            self,
            summary,
            args,
            env,
            materialization_site=materialization_site,
        )
