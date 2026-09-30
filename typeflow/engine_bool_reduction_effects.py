"""TypeFlow bool-reduction StopIteration effect responsibilities."""

from __future__ import annotations

__all__ = ["BoolReductionEffects"]

from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
    TypeSet,
)
from typeflow.model import (
    Expr,
    Literal,
)


class _BoolReductionEffectsHost(Protocol):
    """bool-reduction effect 应用所需的最小宿主协作契约。"""

    max_variant_members: int

    def _can_rewrite_static_iterator_cursor(self, value: AbstractValue) -> bool: ...

    def _static_iter_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_iter_prefix_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _lazy_iterator_static_bool_reduction_plans(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[int, bool], ...]: ...

    def _replace_iter_prefix_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _values_local_ref_targets(
        self, values: tuple[AbstractValue, ...]
    ) -> frozenset[str]: ...

    def _values_contained_object_ids(
        self, values: tuple[AbstractValue, ...]
    ) -> frozenset[str]: ...

    def _assign_static_iterator_expr(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_bool_like_value_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _dunder_backed_builtin_value_may_raise_stop_iteration(
        self, *args: object, **kwargs: object
    ) -> bool: ...

    def _apply_lazy_iterator_static_consumption_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _lazy_iterator_all_arg_group_batches(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]: ...

    def _apply_lazy_iterator_static_prefix_stop_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_effect_batch(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _lazy_iterator_effect_after_pending_groups(
        self, effect: LazyIteratorEffect
    ) -> LazyIteratorEffect: ...

    def _iter_element_type_set(self, value: AbstractValue) -> TypeSet: ...

    def _advance_lazy_iterator_effects(
        self, effects: tuple[LazyIteratorEffect, ...]
    ) -> tuple[LazyIteratorEffect, ...]: ...

    def _apply_bool_like_value_sequence_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_bool_like_value_prefix_stop_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_static_bool_reduction_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _advance_lazy_iterator_effects_by_count(
        self, *args: object, **kwargs: object
    ) -> tuple[LazyIteratorEffect, ...]: ...


class BoolReductionEffects:
    """处理 static/lazy iterator bool-reduction cursor effects。"""

    def _apply_static_iterator_bool_reduction_cursor_effects(
        self: _BoolReductionEffectsHost,
        name: str,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv | None:
        if not self._can_rewrite_static_iterator_cursor(iterator):
            return None
        entries = self._static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
            if entries is None:
                return None
            prefix_mode = True
        plans = self._lazy_iterator_static_bool_reduction_plans(name, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            if stop_iteration_only:
                stopped = self._apply_bool_like_value_prefix_stop_effects(entries[:count], env)
                branch = branch.join(stopped, max_members=self.max_variant_members)
                continue
            current = self._apply_bool_like_value_sequence_effects(entries[:count], env)
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            updated = (
                self._replace_iter_prefix_value(iterator, remaining)
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=self._values_local_ref_targets(remaining),
                    contained_object_ids=self._values_contained_object_ids(remaining),
                )
            )
            branch = branch.join(
                self._assign_static_iterator_expr(iterator_expr, updated, current),
                max_members=self.max_variant_members,
            )
        return branch if branch.reachable else env

    def _apply_static_bool_reduction_entry_effects(
        self: _BoolReductionEffectsHost,
        name: str,
        entries: tuple[AbstractValue, ...],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        plans = self._lazy_iterator_static_bool_reduction_plans(name, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, _ in plans:
            current = (
                self._apply_bool_like_value_prefix_stop_effects(entries[:count], env)
                if stop_iteration_only
                else self._apply_bool_like_value_sequence_effects(entries[:count], env)
            )
            branch = branch.join(current, max_members=self.max_variant_members)
        return branch if branch.reachable else env

    def _apply_bool_like_value_sequence_effects(
        self: _BoolReductionEffectsHost,
        values: tuple[AbstractValue, ...],
        env: TypeEnv,
    ) -> TypeEnv:
        current = env
        for index, value in enumerate(values):
            current = self._apply_bool_like_value_effects(
                Literal(index),
                value,
                current,
                call_site=f"bool-like:item{index}",
            )
        return current

    def _apply_bool_like_value_prefix_stop_effects(
        self: _BoolReductionEffectsHost,
        values: tuple[AbstractValue, ...],
        env: TypeEnv,
    ) -> TypeEnv:
        branch = TypeEnv.unreachable()
        prefix = env
        for index, value in enumerate(values):
            if self._dunder_backed_builtin_value_may_raise_stop_iteration("bool", value, prefix):
                branch = branch.join(
                    self._apply_bool_like_value_effects(
                        Literal(index),
                        value,
                        prefix,
                        call_site=f"bool-like:item{index}",
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            prefix = self._apply_bool_like_value_effects(
                Literal(index),
                value,
                prefix,
                call_site=f"bool-like:item{index}",
            )
        return branch

    def _apply_lazy_iterator_effects(
        self: _BoolReductionEffectsHost,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not iterator.lazy_iterator_effects:
            return env
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = self._apply_lazy_iterator_static_consumption_effect(
                iterator_expr,
                effect,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            if not branch.reachable:
                branch = self._apply_lazy_iterator_effect(
                    iterator_expr,
                    effect,
                    env,
                    stop_iteration_only=stop_iteration_only,
                )
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env

    def _apply_lazy_iterator_bool_reduction_effects(
        self: _BoolReductionEffectsHost,
        name: str,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if not iterator.lazy_iterator_effects:
            return env
        entries = self._static_iter_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = self._static_iter_prefix_entries(iterator)
            prefix_mode = entries is not None
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = self._apply_lazy_iterator_static_bool_reduction_effect(
                name,
                iterator_expr,
                iterator,
                effect,
                env,
                entries,
                prefix_mode=prefix_mode,
                stop_iteration_only=stop_iteration_only,
            )
            if not branch.reachable:
                branch = self._apply_lazy_iterator_effects(
                    iterator_expr,
                    iterator,
                    env,
                    stop_iteration_only=stop_iteration_only,
                )
            current = current.join(branch, max_members=self.max_variant_members)
        return current if current.reachable else env

    def _apply_lazy_iterator_static_bool_reduction_effect(
        self: _BoolReductionEffectsHost,
        name: str,
        iterator_expr: Expr,
        iterator: AbstractValue,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        entries: tuple[AbstractValue, ...] | None,
        *,
        prefix_mode: bool = False,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        batches = self._lazy_iterator_all_arg_group_batches(effect)
        if entries is None or not batches:
            return TypeEnv.unreachable()
        plans = self._lazy_iterator_static_bool_reduction_plans(name, entries, len(batches))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            if stop_iteration_only:
                stopped = self._apply_lazy_iterator_static_prefix_stop_effect(
                    iterator_expr,
                    effect,
                    env,
                    entries,
                    batches[:count],
                    include_exhaustion=include_exhaustion,
                )
                branch = branch.join(stopped, max_members=self.max_variant_members)
                continue
            current = env
            for index, batch in enumerate(batches[:count]):
                current = self._apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    current,
                    batch,
                    next_source=True,
                )
                current = self._apply_bool_like_value_effects(
                    Literal(index),
                    entries[index],
                    current,
                    call_site=f"lazy:{effect.kind}:bool-reduction{index}",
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
                dynamic_item = AbstractValue.from_type_set(
                    self._iter_element_type_set(iterator),
                    origin=f"{name} dynamic tail item",
                )
                current = self._apply_bool_like_value_effects(
                    Literal(len(entries)),
                    dynamic_item,
                    current,
                    call_site=f"lazy:{effect.kind}:bool-reduction-dynamic",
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

    def _advance_lazy_iterator_effects_by_count(
        self: _BoolReductionEffectsHost,
        effects: tuple[LazyIteratorEffect, ...],
        count: int,
    ) -> tuple[LazyIteratorEffect, ...]:
        advanced = effects
        for _ in range(count):
            advanced = self._advance_lazy_iterator_effects(advanced)
        return advanced
