"""TypeFlow static membership StopIteration effects."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["StaticMembershipEffects"]

from dataclasses import replace

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
)
from typeflow.model import (
    Expr,
    Literal,
)


class _StaticMembershipEffectsHost(Protocol):
    """lazy iterator static membership effects 所需的最小宿主契约。"""

    max_variant_members: int
    _apply_lazy_iterator_effect_batch: Callable[..., TypeEnv]
    _dunder_backed_builtin_value_may_raise_stop_iteration: Callable[..., bool]
    _apply_bool_like_value_effects: Callable[..., TypeEnv]
    _static_bool_like_value_truth: Callable[[AbstractValue], bool | None]
    _apply_lazy_iterator_static_consumption_effect: Callable[..., TypeEnv]
    _apply_lazy_iterator_next_effects: Callable[..., TypeEnv]
    _static_iter_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _static_iter_prefix_entries: Callable[
        [AbstractValue], tuple[AbstractValue, ...] | None
    ]
    _lazy_iterator_all_arg_group_batches: Callable[
        [LazyIteratorEffect], tuple[tuple[tuple[AbstractValue, ...], ...], ...]
    ]
    _apply_lazy_iterator_effect: Callable[..., TypeEnv]
    _lazy_iterator_effect_after_pending_groups: Callable[
        [LazyIteratorEffect], LazyIteratorEffect
    ]
    _advance_lazy_iterator_effects_by_count: Callable[
        [tuple[LazyIteratorEffect, ...], int], tuple[LazyIteratorEffect, ...]
    ]
    _replace_iter_prefix_value: Callable[..., AbstractValue]
    _values_local_ref_targets: Callable[[tuple[AbstractValue, ...]], frozenset[str]]
    _values_contained_object_ids: Callable[[tuple[AbstractValue, ...]], frozenset[str]]
    _assign_static_iterator_expr: Callable[..., TypeEnv]
    _type_sets_may_overlap: Callable[..., bool]

    def _lazy_iterator_static_bool_reduction_plans(
        self, name: str, entries: tuple[AbstractValue, ...], batch_count: int
    ) -> tuple[tuple[int, bool], ...]: ...

    def _static_bool_reduction_entry_truth(self, entry: AbstractValue) -> bool | None: ...

    def _apply_lazy_iterator_membership_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_static_membership_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _lazy_iterator_static_membership_consumption_plans(
        self,
        item: AbstractValue,
        entries: tuple[AbstractValue, ...],
        batch_count: int,
    ) -> tuple[tuple[int, bool], ...]: ...

    def _static_membership_entry_match(
        self, item: AbstractValue, entry: AbstractValue
    ) -> bool | None: ...


class StaticMembershipEffects:
    """应用 static membership consumption 和 truth plans。"""

    def _apply_lazy_iterator_static_prefix_stop_effect(
        self: _StaticMembershipEffectsHost,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        entries: tuple[AbstractValue, ...],
        batches: tuple[tuple[tuple[AbstractValue, ...], ...], ...],
        *,
        include_exhaustion: bool,
    ) -> TypeEnv:
        branch = TypeEnv.unreachable()
        prefix = env
        for index, batch in enumerate(batches):
            stopped = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                prefix,
                batch,
                next_source=True,
                stop_iteration_only=True,
            )
            if stopped.reachable:
                branch = branch.join(stopped, max_members=self.max_variant_members)
            prefix = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                prefix,
                batch,
                next_source=True,
            )
            if self._dunder_backed_builtin_value_may_raise_stop_iteration(
                "bool", entries[index], prefix
            ):
                stopped = self._apply_bool_like_value_effects(
                    Literal(index),
                    entries[index],
                    prefix,
                    call_site=f"lazy:{effect.kind}:bool-reduction{index}",
                    stop_iteration_only=True,
                )
                branch = branch.join(stopped, max_members=self.max_variant_members)
            prefix = self._apply_bool_like_value_effects(
                Literal(index),
                entries[index],
                prefix,
                call_site=f"lazy:{effect.kind}:bool-reduction{index}",
            )
        if include_exhaustion and effect.stop_arg_groups:
            stopped = self._apply_lazy_iterator_effect_batch(
                iterator_expr,
                effect,
                prefix,
                effect.stop_arg_groups,
                next_source=True,
                stop_iteration_only=True,
            )
            if stopped.reachable:
                branch = branch.join(stopped, max_members=self.max_variant_members)
        return branch

    def _lazy_iterator_static_bool_reduction_plans(
        self: _StaticMembershipEffectsHost,
        name: str,
        entries: tuple[AbstractValue, ...],
        batch_count: int,
    ) -> tuple[tuple[int, bool], ...]:
        if batch_count <= 0:
            return ((0, True),)
        plans: list[tuple[int, bool]] = []
        checked = min(len(entries), batch_count)
        for index, entry in enumerate(entries[:checked]):
            truth = self._static_bool_reduction_entry_truth(entry)
            if name == "all":
                if truth is False:
                    return ((index + 1, False),)
                if truth is None:
                    plans.append((index + 1, False))
                continue
            if truth is True:
                return ((index + 1, False),)
            if truth is None:
                plans.append((index + 1, False))
        plans.append((batch_count, True))
        return tuple(dict.fromkeys(plans))

    def _static_bool_reduction_entry_truth(
        self: _StaticMembershipEffectsHost, entry: AbstractValue
    ) -> bool | None:
        return self._static_bool_like_value_truth(entry)

    def _apply_lazy_iterator_membership_effects(
        self: _StaticMembershipEffectsHost,
        item: AbstractValue,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not iterator.lazy_iterator_effects:
            return env
        if stop_iteration_only:
            current = TypeEnv.unreachable()
            for effect in iterator.lazy_iterator_effects:
                branch = self._apply_lazy_iterator_static_consumption_effect(
                    iterator_expr,
                    effect,
                    env,
                    stop_iteration_only=True,
                )
                if not branch.reachable:
                    branch = self._apply_lazy_iterator_next_effects(
                        iterator_expr,
                        iterator,
                        env,
                        stop_iteration_only=True,
                    )
                current = current.join(branch, max_members=self.max_variant_members)
            return current if current.reachable else env
        entries = self._static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
            prefix_mode = entries is not None
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = self._apply_lazy_iterator_static_membership_effect(
                item,
                iterator_expr,
                iterator,
                effect,
                env,
                entries,
                prefix_mode=prefix_mode,
            )
            if not branch.reachable:
                branch = self._apply_lazy_iterator_next_effects(iterator_expr, iterator, env)
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env

    def _apply_lazy_iterator_static_membership_effect(
        self: _StaticMembershipEffectsHost,
        item: AbstractValue,
        iterator_expr: Expr,
        iterator: AbstractValue,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        entries: tuple[AbstractValue, ...] | None,
        *,
        prefix_mode: bool = False,
    ) -> TypeEnv:
        batches = self._lazy_iterator_all_arg_group_batches(effect)
        if entries is None or not batches:
            return TypeEnv.unreachable()
        plans = self._lazy_iterator_static_membership_consumption_plans(item, entries, len(batches))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            current = env
            for batch in batches[:count]:
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    batch,
                    next_source=True,
                )
            if include_exhaustion and effect.stop_arg_groups:
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    effect.stop_arg_groups,
                    next_source=True,
                )
            if include_exhaustion and prefix_mode and effect.pending_arg_groups:
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                current = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    self._lazy_iterator_effect_after_pending_groups(effect),
                    current,
                    next_source=True,
                )
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            lazy_iterator_effects = self._advance_lazy_iterator_effects_by_count(
                iterator.lazy_iterator_effects,
                consumed,
            )
            if include_exhaustion and prefix_mode:
                lazy_iterator_effects = tuple(
                    self._lazy_iterator_effect_after_pending_groups(lazy_effect)
                    for lazy_effect in lazy_iterator_effects
                )
            updated_iterator = (
                self._replace_iter_prefix_value(
                    iterator,
                    remaining,
                    lazy_iterator_effects=lazy_iterator_effects if prefix_mode or remaining else (),
                )
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=self._values_local_ref_targets(remaining),
                    contained_object_ids=self._values_contained_object_ids(remaining),
                    lazy_iterator_effects=lazy_iterator_effects if remaining else (),
                )
            )
            current = self._assign_static_iterator_expr(iterator_expr, updated_iterator, current)
            branch = branch.join(current, max_members=self.max_variant_members)
        return branch

    def _lazy_iterator_static_membership_consumption_plans(
        self: _StaticMembershipEffectsHost,
        item: AbstractValue,
        entries: tuple[AbstractValue, ...],
        batch_count: int,
    ) -> tuple[tuple[int, bool], ...]:
        if batch_count <= 0:
            return ((0, True),)
        plans: list[tuple[int, bool]] = []
        checked = min(len(entries), batch_count)
        for index, entry in enumerate(entries[:checked]):
            match = self._static_membership_entry_match(item, entry)
            if match is True:
                return ((index + 1, False),)
            if match is None:
                plans.append((index + 1, False))
        plans.append((batch_count, True))
        return tuple(dict.fromkeys(plans))

    def _static_membership_entry_match(
        self: _StaticMembershipEffectsHost, item: AbstractValue, entry: AbstractValue
    ) -> bool | None:
        if item.const_value is not UNKNOWN_CONST and entry.const_value is not UNKNOWN_CONST:
            return item.const_value == entry.const_value
        if not self._type_sets_may_overlap(item.type_set, entry.type_set):
            return False
        return None
