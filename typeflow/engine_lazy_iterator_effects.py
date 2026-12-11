"""TypeFlow lazy-iterator StopIteration effect responsibilities."""

from __future__ import annotations

__all__ = ["LazyIteratorEffects"]

from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
)
from typeflow.model import Expr


class _LazyIteratorEffectsHost(Protocol):
    """Minimal host collaboration contract required for applying lazy iterator effects."""

    max_variant_members: int

    def _apply_lazy_iterator_effect_batch(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_next_stop_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_next_normal_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_next_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _lazy_iterator_all_arg_group_batches(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]: ...

    def _lazy_iterator_effect_after_pending_groups(
        self, effect: LazyIteratorEffect
    ) -> LazyIteratorEffect: ...

    def _lazy_iterator_current_arg_groups(
        self, effect: LazyIteratorEffect
    ) -> tuple[tuple[AbstractValue, ...], ...]: ...

    def _lazy_iterator_current_arg_group_batch(
        self, effect: LazyIteratorEffect
    ) -> tuple[tuple[AbstractValue, ...], ...]: ...

    def _lazy_iterator_remaining_arg_group_batches(
        self, effect: LazyIteratorEffect
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]: ...


class LazyIteratorEffects:
    """Apply pending/current/remaining group effects for a lazy iterator."""

    def _apply_lazy_iterator_next_normal_effect(
        self: _LazyIteratorEffectsHost,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
    ) -> TypeEnv:
        """Apply pending/current argument group effects for a normal next step."""
        current_batch = (
            # Cross-responsibility host contract.
            self._lazy_iterator_current_arg_group_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_batch = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        after_pending = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_after_pending_groups  # pyright: ignore[reportPrivateUsage]
        )
        current_groups = (
            # Cross-responsibility host contract.
            self._lazy_iterator_current_arg_groups  # pyright: ignore[reportPrivateUsage]
        )
        batch = current_batch(effect)
        if effect.arg_group_batches:
            if not batch:
                return env
            return apply_batch(
                iterator_expr,
                effect,
                env,
                batch,
                next_source=True,
            )
        if effect.pending_arg_groups:
            prefix = apply_batch(
                iterator_expr,
                effect,
                env,
                effect.pending_arg_groups,
                next_source=True,
            )
            return apply_effect(
                iterator_expr,
                after_pending(effect),
                prefix,
                next_source=True,
            )
        entries = current_groups(effect)
        if effect.arg_groups and not entries:
            return env
        return apply_effect(
            iterator_expr,
            effect,
            env,
            callback_args=entries[0] if entries else None,
            next_source=True,
        )

    def _apply_lazy_iterator_next_stop_effect(
        self: _LazyIteratorEffectsHost,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
    ) -> TypeEnv:
        """Apply the StopIteration-only branch of a next step and merge reachable states."""
        current_batch = (
            # Cross-responsibility host contract.
            self._lazy_iterator_current_arg_group_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_batch = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        after_pending = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_after_pending_groups  # pyright: ignore[reportPrivateUsage]
        )
        current_groups = (
            # Cross-responsibility host contract.
            self._lazy_iterator_current_arg_groups  # pyright: ignore[reportPrivateUsage]
        )
        batch = current_batch(effect)
        if effect.arg_group_batches:
            if not batch:
                return env
            branch = apply_batch(
                iterator_expr,
                effect,
                env,
                batch,
                next_source=True,
                stop_iteration_only=True,
            )
            return branch if branch.reachable else env
        if effect.pending_arg_groups:
            branch = apply_batch(
                iterator_expr,
                effect,
                env,
                effect.pending_arg_groups,
                next_source=True,
                stop_iteration_only=True,
            )
            prefix = apply_batch(
                iterator_expr,
                effect,
                env,
                effect.pending_arg_groups,
                next_source=True,
            )
            tail_branch = apply_effect(
                iterator_expr,
                after_pending(effect),
                prefix,
                next_source=True,
                stop_iteration_only=True,
            )
            branch = branch.join(tail_branch, max_members=self.max_variant_members)
            return branch if branch.reachable else env
        if effect.stop_arg_groups:
            branch = apply_batch(
                iterator_expr,
                effect,
                env,
                effect.stop_arg_groups,
                next_source=True,
                stop_iteration_only=True,
            )
            exhausted_prefix = apply_batch(
                iterator_expr,
                effect,
                env,
                effect.stop_arg_groups,
                next_source=True,
            )
            branch = branch.join(exhausted_prefix, max_members=self.max_variant_members)
            return branch if branch.reachable else env
        entries = current_groups(effect)
        branch = TypeEnv.unreachable()
        if effect.arg_groups and not entries:
            branch = branch.join(env, max_members=self.max_variant_members)
        else:
            effect_branch = apply_effect(
                iterator_expr,
                effect,
                env,
                callback_args=entries[0] if entries else None,
                next_source=True,
                stop_iteration_only=True,
            )
            if effect_branch.reachable:
                branch = branch.join(
                    effect_branch, max_members=self.max_variant_members
                )
        return branch if branch.reachable else env

    def _apply_lazy_iterator_next_effect(
        self: _LazyIteratorEffectsHost,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        stop_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_next_stop_effect  # pyright: ignore[reportPrivateUsage]
        )
        normal_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_next_normal_effect  # pyright: ignore[reportPrivateUsage]
        )
        if stop_iteration_only:
            return stop_effect(iterator_expr, effect, env)
        return normal_effect(iterator_expr, effect, env)

    def _lazy_iterator_effect_after_pending_groups(
        self: _LazyIteratorEffectsHost, effect: LazyIteratorEffect
    ) -> LazyIteratorEffect:
        if not effect.pending_arg_groups:
            return effect
        drop = len(effect.pending_arg_groups)
        return replace(
            effect,
            arg_groups=effect.arg_groups[drop:] if effect.arg_groups else (),
            pending_arg_groups=(),
        )

    def _lazy_iterator_current_arg_groups(
        self: _LazyIteratorEffectsHost, effect: LazyIteratorEffect
    ) -> tuple[tuple[AbstractValue, ...], ...]:
        return cast(tuple[tuple[AbstractValue, ...], ...], effect.arg_groups)

    def _lazy_iterator_current_arg_group_batch(
        self: _LazyIteratorEffectsHost,
        effect: LazyIteratorEffect,
    ) -> tuple[tuple[AbstractValue, ...], ...]:
        return cast(
            tuple[tuple[AbstractValue, ...], ...],
            effect.arg_group_batches[0] if effect.arg_group_batches else (),
        )

    def _lazy_iterator_remaining_arg_group_batches(
        self: _LazyIteratorEffectsHost,
        effect: LazyIteratorEffect,
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]:
        if effect.arg_group_batches:
            return cast(
                tuple[tuple[tuple[AbstractValue, ...], ...], ...],
                effect.arg_group_batches[1:],
            )
        if effect.arg_groups:
            return cast(
                tuple[tuple[tuple[AbstractValue, ...], ...], ...],
                tuple((group,) for group in effect.arg_groups[1:]),
            )
        return ()

    def _apply_lazy_iterator_remaining_success_effects(
        self: _LazyIteratorEffectsHost,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        remaining_batches = (
            # Cross-responsibility host contract.
            self._lazy_iterator_remaining_arg_group_batches  # pyright: ignore[reportPrivateUsage]
        )
        apply_batch = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        after_pending = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_after_pending_groups  # pyright: ignore[reportPrivateUsage]
        )
        next_effects = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        branch = TypeEnv.unreachable()
        saw_static_cursor = False
        for effect in iterator.lazy_iterator_effects:
            if (
                effect.arg_group_batches
                or effect.arg_groups
                or effect.pending_arg_groups
            ):
                saw_static_cursor = True
            prefix = env
            for batch in remaining_batches(effect):
                prefix = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
                branch = branch.join(prefix, max_members=self.max_variant_members)
            if effect.pending_arg_groups:
                prefix = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail = apply_effect(
                    iterator_expr,
                    after_pending(effect),
                    prefix,
                    next_source=True,
                )
                branch = branch.join(tail, max_members=self.max_variant_members)
        if not saw_static_cursor:
            return next_effects(iterator_expr, iterator, env)
        return branch

    def _apply_lazy_iterator_current_success_effects(
        self: _LazyIteratorEffectsHost,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        all_batches = (
            # Cross-responsibility host contract.
            self._lazy_iterator_all_arg_group_batches  # pyright: ignore[reportPrivateUsage]
        )
        apply_batch = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        after_pending = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_after_pending_groups  # pyright: ignore[reportPrivateUsage]
        )
        next_effects = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        branch = TypeEnv.unreachable()
        saw_static_cursor = False
        for effect in iterator.lazy_iterator_effects:
            batches = all_batches(effect)
            if batches or effect.pending_arg_groups:
                saw_static_cursor = True
            prefix = env
            for batch in batches:
                prefix = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
                branch = branch.join(prefix, max_members=self.max_variant_members)
            if effect.pending_arg_groups:
                prefix = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail = apply_effect(
                    iterator_expr,
                    after_pending(effect),
                    prefix,
                    next_source=True,
                )
                branch = branch.join(tail, max_members=self.max_variant_members)
        if not saw_static_cursor:
            return next_effects(iterator_expr, iterator, env)
        return branch

    def _apply_lazy_iterator_after_first_stop_effects(
        self: _LazyIteratorEffectsHost,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        remaining_batches = (
            # Cross-responsibility host contract.
            self._lazy_iterator_remaining_arg_group_batches  # pyright: ignore[reportPrivateUsage]
        )
        apply_batch = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        after_pending = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_after_pending_groups  # pyright: ignore[reportPrivateUsage]
        )
        next_effects = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        branch = TypeEnv.unreachable()
        saw_static_cursor = False
        for effect in iterator.lazy_iterator_effects:
            if (
                effect.arg_group_batches
                or effect.arg_groups
                or effect.pending_arg_groups
                or effect.stop_arg_groups
            ):
                saw_static_cursor = True
            prefix = env
            for batch in remaining_batches(effect):
                stopped = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
            if effect.pending_arg_groups:
                stopped = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail_stopped = apply_effect(
                    iterator_expr,
                    after_pending(effect),
                    prefix,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if tail_stopped.reachable:
                    branch = branch.join(
                        tail_stopped, max_members=self.max_variant_members
                    )
            if effect.stop_arg_groups:
                stopped = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = apply_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                )
            branch = branch.join(prefix, max_members=self.max_variant_members)
        if not saw_static_cursor:
            return next_effects(
                iterator_expr,
                iterator,
                env,
                stop_iteration_only=True,
            )
        return branch if branch.reachable else env
