"""TypeFlow bool-reduction StopIteration effect responsibilities."""

from __future__ import annotations

__all__ = ["BoolReductionEffects"]

from collections.abc import Callable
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
    """Minimal host collaboration contract required to apply bool-reduction effects."""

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


def _apply_lazy_iterator_static_bool_reduction_plan(
    *,
    name: str,
    iterator_expr: Expr,
    iterator: AbstractValue,
    effect: LazyIteratorEffect,
    env: TypeEnv,
    entries: tuple[AbstractValue, ...],
    batches: tuple[tuple[tuple[AbstractValue, ...], ...], ...],
    count: int,
    include_exhaustion: bool,
    prefix_mode: bool,
    apply_batch: Callable[..., TypeEnv],
    apply_bool: Callable[..., TypeEnv],
    apply_effect: Callable[..., TypeEnv],
    after_pending: Callable[..., LazyIteratorEffect],
    element_type_set: Callable[..., TypeSet],
    advance_by_count: Callable[..., tuple[LazyIteratorEffect, ...]],
    replace_prefix: Callable[..., AbstractValue],
    local_refs: Callable[..., frozenset[str]],
    contained_ids: Callable[..., frozenset[str]],
    assign_static: Callable[..., TypeEnv],
) -> TypeEnv:
    """Apply a regular bool-reduction plan and update the iterator cursor."""

    current = env
    for index, batch in enumerate(batches[:count]):
        current = apply_batch(
            iterator_expr,
            effect,
            current,
            batch,
            next_source=True,
        )
        current = apply_bool(
            Literal(index),
            entries[index],
            current,
            call_site=f"lazy:{effect.kind}:bool-reduction{index}",
        )
    if include_exhaustion and effect.stop_arg_groups:
        current = apply_batch(
            iterator_expr,
            effect,
            current,
            effect.stop_arg_groups,
            next_source=True,
        )
    if include_exhaustion and prefix_mode and effect.pending_arg_groups:
        current = apply_batch(
            iterator_expr,
            effect,
            current,
            effect.pending_arg_groups,
            next_source=True,
        )
        current = apply_effect(
            iterator_expr,
            after_pending(effect),
            current,
            next_source=True,
        )
        dynamic_item = AbstractValue.from_type_set(
            element_type_set(iterator),
            origin=f"{name} dynamic tail item",
        )
        current = apply_bool(
            Literal(len(entries)),
            dynamic_item,
            current,
            call_site=f"lazy:{effect.kind}:bool-reduction-dynamic",
        )
    consumed = len(entries) if include_exhaustion else count
    remaining = entries[consumed:]
    lazy_iterator_effects = advance_by_count(iterator.lazy_iterator_effects, consumed)
    if include_exhaustion and prefix_mode:
        lazy_iterator_effects = tuple(
            after_pending(lazy_effect) for lazy_effect in lazy_iterator_effects
        )
    updated_iterator = (
        replace_prefix(
            iterator,
            remaining,
            lazy_iterator_effects=lazy_iterator_effects
            if prefix_mode or remaining
            else (),
        )
        if prefix_mode
        else replace(
            iterator,
            const_value=("iter_static", remaining),
            local_ref_targets=local_refs(remaining),
            contained_object_ids=contained_ids(remaining),
            lazy_iterator_effects=lazy_iterator_effects if remaining else (),
        )
    )
    return assign_static(iterator_expr, updated_iterator, current)


class BoolReductionEffects:
    """Handle static/lazy iterator bool-reduction cursor effects."""

    def _apply_static_iterator_bool_reduction_cursor_effects(
        self: _BoolReductionEffectsHost,
        name: str,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv | None:
        can_rewrite = (
            # Cross-responsibility host contract.
            self._can_rewrite_static_iterator_cursor  # pyright: ignore[reportPrivateUsage]
        )
        static_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        reduction_plans = (
            # Cross-responsibility host contract.
            self._lazy_iterator_static_bool_reduction_plans  # pyright: ignore[reportPrivateUsage]
        )
        prefix_stop = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_prefix_stop_effects  # pyright: ignore[reportPrivateUsage]
        )
        sequence_effects = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_sequence_effects  # pyright: ignore[reportPrivateUsage]
        )
        replace_prefix = (
            # Cross-responsibility host contract.
            self._replace_iter_prefix_value  # pyright: ignore[reportPrivateUsage]
        )
        local_refs = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        contained_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        assign_static = (
            # Cross-responsibility host contract.
            self._assign_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        if not can_rewrite(iterator):
            return None
        entries = static_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = prefix_entries(iterator)
            if entries is None:
                return None
            prefix_mode = True
        plans = reduction_plans(name, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            if stop_iteration_only:
                stopped = prefix_stop(entries[:count], env)
                branch = branch.join(stopped, max_members=self.max_variant_members)
                continue
            current = sequence_effects(entries[:count], env)
            consumed = len(entries) if include_exhaustion else count
            remaining = entries[consumed:]
            updated = (
                replace_prefix(iterator, remaining)
                if prefix_mode
                else replace(
                    iterator,
                    const_value=("iter_static", remaining),
                    local_ref_targets=local_refs(remaining),
                    contained_object_ids=contained_ids(remaining),
                )
            )
            branch = branch.join(
                assign_static(iterator_expr, updated, current),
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
        reduction_plans = (
            # Cross-responsibility host contract.
            self._lazy_iterator_static_bool_reduction_plans  # pyright: ignore[reportPrivateUsage]
        )
        prefix_stop = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_prefix_stop_effects  # pyright: ignore[reportPrivateUsage]
        )
        sequence_effects = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_sequence_effects  # pyright: ignore[reportPrivateUsage]
        )
        plans = reduction_plans(name, entries, len(entries))
        branch = TypeEnv.unreachable()
        for count, _ in plans:
            current = (
                prefix_stop(entries[:count], env)
                if stop_iteration_only
                else sequence_effects(entries[:count], env)
            )
            branch = branch.join(current, max_members=self.max_variant_members)
        return branch if branch.reachable else env

    def _apply_bool_like_value_sequence_effects(
        self: _BoolReductionEffectsHost,
        values: tuple[AbstractValue, ...],
        env: TypeEnv,
    ) -> TypeEnv:
        apply_bool = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        for index, value in enumerate(values):
            current = apply_bool(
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
        value_may_raise = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        branch = TypeEnv.unreachable()
        prefix = env
        for index, value in enumerate(values):
            if value_may_raise("bool", value, prefix):
                branch = branch.join(
                    apply_bool(
                        Literal(index),
                        value,
                        prefix,
                        call_site=f"bool-like:item{index}",
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            prefix = apply_bool(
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
        apply_static = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_static_consumption_effect  # pyright: ignore[reportPrivateUsage]
        )
        apply_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        if not iterator.lazy_iterator_effects:
            return env
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = apply_static(
                iterator_expr,
                effect,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            if not branch.reachable:
                branch = apply_effect(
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
        static_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_reduction = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_static_bool_reduction_effect  # pyright: ignore[reportPrivateUsage]
        )
        apply_effects = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effects  # pyright: ignore[reportPrivateUsage]
        )
        if not iterator.lazy_iterator_effects:
            return env
        entries = static_entries(iterator)
        prefix_mode = False
        if entries is None:
            entries = prefix_entries(iterator)
            prefix_mode = entries is not None
        current = TypeEnv.unreachable()
        for effect in iterator.lazy_iterator_effects:
            branch = static_reduction(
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
                branch = apply_effects(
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
        all_batches = (
            # Cross-responsibility host contract.
            self._lazy_iterator_all_arg_group_batches  # pyright: ignore[reportPrivateUsage]
        )
        reduction_plans = (
            # Cross-responsibility host contract.
            self._lazy_iterator_static_bool_reduction_plans  # pyright: ignore[reportPrivateUsage]
        )
        prefix_stop = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_static_prefix_stop_effect  # pyright: ignore[reportPrivateUsage]
        )
        apply_batch = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        after_pending = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_after_pending_groups  # pyright: ignore[reportPrivateUsage]
        )
        element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        advance_by_count = (
            # Cross-responsibility host contract.
            self._advance_lazy_iterator_effects_by_count  # pyright: ignore[reportPrivateUsage]
        )
        replace_prefix = (
            # Cross-responsibility host contract.
            self._replace_iter_prefix_value  # pyright: ignore[reportPrivateUsage]
        )
        local_refs = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        contained_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        assign_static = (
            # Cross-responsibility host contract.
            self._assign_static_iterator_expr  # pyright: ignore[reportPrivateUsage]
        )
        batches = all_batches(effect)
        if entries is None or not batches:
            return TypeEnv.unreachable()
        plans = reduction_plans(name, entries, len(batches))
        branch = TypeEnv.unreachable()
        for count, include_exhaustion in plans:
            if stop_iteration_only:
                stopped = prefix_stop(
                    iterator_expr,
                    effect,
                    env,
                    entries,
                    batches[:count],
                    include_exhaustion=include_exhaustion,
                )
                branch = branch.join(stopped, max_members=self.max_variant_members)
                continue
            current = _apply_lazy_iterator_static_bool_reduction_plan(
                name=name,
                iterator_expr=iterator_expr,
                iterator=iterator,
                effect=effect,
                env=env,
                entries=entries,
                batches=batches,
                count=count,
                include_exhaustion=include_exhaustion,
                prefix_mode=prefix_mode,
                apply_batch=apply_batch,
                apply_bool=apply_bool,
                apply_effect=apply_effect,
                after_pending=after_pending,
                element_type_set=element_type_set,
                advance_by_count=advance_by_count,
                replace_prefix=replace_prefix,
                local_refs=local_refs,
                contained_ids=contained_ids,
                assign_static=assign_static,
            )
            branch = branch.join(current, max_members=self.max_variant_members)
        return branch

    def _advance_lazy_iterator_effects_by_count(
        self: _BoolReductionEffectsHost,
        effects: tuple[LazyIteratorEffect, ...],
        count: int,
    ) -> tuple[LazyIteratorEffect, ...]:
        advance = (
            # Cross-responsibility host contract.
            self._advance_lazy_iterator_effects  # pyright: ignore[reportPrivateUsage]
        )
        advanced = effects
        for _ in range(count):
            advanced = advance(advanced)
        return advanced
