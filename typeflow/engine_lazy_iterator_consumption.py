"""TypeFlow lazy-iterator consumption responsibilities."""

from __future__ import annotations

__all__ = ["LazyIteratorConsumption"]

from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
)
from typeflow.model import (
    Expr,
    Literal,
)
from typeflow.types import (
    TypeKind,
    parse_type,
)


class _LazyIteratorConsumptionHost(Protocol):
    """Minimal host collaboration contract required for lazy iterator consumption."""

    max_variant_members: int

    def _lazy_iterator_all_arg_group_batches(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]: ...

    def _apply_lazy_iterator_effect_batch(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _apply_lazy_iterator_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _lazy_iterator_effect_after_pending_groups(
        self, effect: LazyIteratorEffect
    ) -> LazyIteratorEffect: ...

    def _apply_lazy_iterator_next_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _lazy_iterator_source_exprs(
        self, effect: LazyIteratorEffect
    ) -> tuple[Expr, ...]: ...

    def _lazy_iterator_source_may_stop(
        self, *args: object, **kwargs: object
    ) -> bool: ...

    def _apply_lazy_iterator_source_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _lazy_iterator_callback_may_raise_stop_iteration(
        self, *args: object, **kwargs: object
    ) -> bool: ...

    def _apply_lazy_iterator_callback_effect(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _dict_type_object_has_builtin_method(
        self, type_name: TypeKind | object, name: str
    ) -> bool: ...

    def _apply_membership_effects(self, *args: object, **kwargs: object) -> TypeEnv: ...

    def _apply_iterable_consumption_stop_prefix_and_normal_effects(
        self, *args: object, **kwargs: object
    ) -> tuple[TypeEnv, TypeEnv]: ...

    def _read_ref_like_value(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _apply_iterable_consumption_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _list_sort_key_reverse_args(
        self, args: list[AbstractValue]
    ) -> tuple[AbstractValue | None, AbstractValue | None]: ...

    def _dunder_backed_builtin_value_may_raise_stop_iteration(
        self, *args: object, **kwargs: object
    ) -> bool: ...

    def _apply_bool_like_value_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _sort_key_callback_may_raise_stop_iteration(
        self, *args: object, **kwargs: object
    ) -> bool: ...

    def _iterable_consumption_may_raise_stop_iteration(
        self, *args: object, **kwargs: object
    ) -> bool: ...

    def _apply_builtin_method_iterable_consumption_effects(
        self, *args: object, **kwargs: object
    ) -> TypeEnv: ...

    def _builtin_method_consumed_iterable_indices(
        self, *args: object, **kwargs: object
    ) -> tuple[int, ...]: ...


class LazyIteratorConsumption:
    """Orchestrate lazy iterator consumption batches and builtin method effects."""

    def _apply_lazy_iterator_current_stop_effects(
        self: _LazyIteratorConsumptionHost,
        iterator_expr: Expr,
        iterator: AbstractValue,
        env: TypeEnv,
    ) -> TypeEnv:
        lazy_iterator_all_arg_group_batches = (
            # Cross-responsibility host contract.
            self._lazy_iterator_all_arg_group_batches  # pyright: ignore[reportPrivateUsage]
        )
        apply_lazy_iterator_effect_batch = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect_batch  # pyright: ignore[reportPrivateUsage]
        )
        apply_lazy_iterator_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        lazy_iterator_effect_after_pending_groups = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect_after_pending_groups  # pyright: ignore[reportPrivateUsage]
        )
        apply_lazy_iterator_next_effects = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_next_effects  # pyright: ignore[reportPrivateUsage]
        )
        branch = TypeEnv.unreachable()
        saw_static_cursor = False
        for effect in iterator.lazy_iterator_effects:
            batches = lazy_iterator_all_arg_group_batches(effect)
            if batches or effect.pending_arg_groups or effect.stop_arg_groups:
                saw_static_cursor = True
            prefix = env
            for batch in batches:
                stopped = apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    batch,
                    next_source=True,
                )
            if effect.pending_arg_groups:
                stopped = apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.pending_arg_groups,
                    next_source=True,
                )
                tail_stopped = apply_lazy_iterator_effect(
                    iterator_expr,
                    lazy_iterator_effect_after_pending_groups(effect),
                    prefix,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if tail_stopped.reachable:
                    branch = branch.join(
                        tail_stopped, max_members=self.max_variant_members
                    )
            if effect.stop_arg_groups:
                stopped = apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                    stop_iteration_only=True,
                )
                if stopped.reachable:
                    branch = branch.join(stopped, max_members=self.max_variant_members)
                prefix = apply_lazy_iterator_effect_batch(
                    iterator_expr,
                    effect,
                    prefix,
                    effect.stop_arg_groups,
                    next_source=True,
                )
            branch = branch.join(prefix, max_members=self.max_variant_members)
        if not saw_static_cursor:
            return apply_lazy_iterator_next_effects(
                iterator_expr,
                iterator,
                env,
                stop_iteration_only=True,
            )
        return branch if branch.reachable else env

    def _apply_lazy_iterator_effect_batch(
        self: _LazyIteratorConsumptionHost,
        iterator_expr: Expr,
        effect: LazyIteratorEffect,
        env: TypeEnv,
        batch: tuple[tuple[AbstractValue, ...], ...],
        *,
        next_source: bool,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        lazy_iterator_source_exprs = (
            # Cross-responsibility host contract.
            self._lazy_iterator_source_exprs  # pyright: ignore[reportPrivateUsage]
        )
        lazy_iterator_source_may_stop = (
            # Cross-responsibility host contract.
            self._lazy_iterator_source_may_stop  # pyright: ignore[reportPrivateUsage]
        )
        apply_lazy_iterator_source_effects = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_source_effects  # pyright: ignore[reportPrivateUsage]
        )
        lazy_iterator_callback_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._lazy_iterator_callback_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_lazy_iterator_callback_effect = (
            # Cross-responsibility host contract.
            self._apply_lazy_iterator_callback_effect  # pyright: ignore[reportPrivateUsage]
        )
        if not batch:
            return env
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            prefix = env
            for callback_args in batch:
                for source_expr, source_value in zip(
                    lazy_iterator_source_exprs(effect),
                    effect.source_values,
                    strict=True,
                ):
                    if lazy_iterator_source_may_stop(
                        source_value, prefix, next_source=next_source
                    ):
                        branch = branch.join(
                            apply_lazy_iterator_source_effects(
                                source_expr,
                                source_value,
                                prefix,
                                next_source=next_source,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    prefix = apply_lazy_iterator_source_effects(
                        source_expr,
                        source_value,
                        prefix,
                        next_source=next_source,
                    )
                if lazy_iterator_callback_may_raise_stop_iteration(
                    effect, prefix, callback_args=callback_args
                ):
                    branch = branch.join(
                        apply_lazy_iterator_callback_effect(
                            iterator_expr,
                            effect,
                            prefix,
                            callback_args=callback_args,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                prefix = apply_lazy_iterator_callback_effect(
                    iterator_expr,
                    effect,
                    prefix,
                    callback_args=callback_args,
                )
            return branch
        current = env
        for callback_args in batch:
            for source_expr, source_value in zip(
                lazy_iterator_source_exprs(effect),
                effect.source_values,
                strict=True,
            ):
                current = apply_lazy_iterator_source_effects(
                    source_expr,
                    source_value,
                    current,
                    next_source=next_source,
                )
            current = apply_lazy_iterator_callback_effect(
                iterator_expr,
                effect,
                current,
                callback_args=callback_args,
            )
        return current

    def _builtin_consumed_iterable_indices(
        self: _LazyIteratorConsumptionHost, name: str, args: list[AbstractValue]
    ) -> tuple[int, ...]:
        if name in {"list", "set", "tuple", "reversed"} and len(args) == 1:
            return (0,)
        if name == "sorted" and len(args) in {1, 2, 3}:
            return (0,)
        if name == "sum" and len(args) in {1, 2}:
            return (0,)
        if name in {"min", "max"} and len(args) == 1:
            return (0,)
        if name == "dict" and args:
            return tuple(range(len(args)))
        return ()

    def _builtin_method_consumed_iterable_indices(
        self: _LazyIteratorConsumptionHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> tuple[int, ...]:
        dict_type_object_has_builtin_method = (
            # Cross-responsibility host contract.
            self._dict_type_object_has_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top:
            return ()
        consumed: set[int] = set()
        for typ in receiver.type_set.members:
            if typ == parse_type("str"):
                if name == "join" and len(args) == 1:
                    consumed.add(0)
                continue
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST}:
                if name == "extend" and len(args) == 1:
                    consumed.add(0)
                continue
            if typ.kind == TypeKind.DICT:
                if name == "update":
                    consumed.update(range(len(args)))
                continue
            if typ.kind == TypeKind.SET:
                if name in {
                    "update",
                    "union",
                    "intersection",
                    "difference",
                } or name in {
                    "intersection_update",
                    "difference_update",
                }:
                    consumed.update(range(len(args)))
                elif (
                    name
                    in {
                        "symmetric_difference_update",
                        "symmetric_difference",
                        "issubset",
                        "issuperset",
                        "isdisjoint",
                    }
                    and len(args) == 1
                ):
                    consumed.add(0)
                continue
            if (
                typ.kind == TypeKind.TYPE_OBJECT
                and typ.args
                and dict_type_object_has_builtin_method(typ.args[0], name)
                and name == "fromkeys"
                and args
            ):
                consumed.add(0)
        return tuple(sorted(consumed))

    def _apply_builtin_readonly_method_effects(
        self: _LazyIteratorConsumptionHost,
        method_name: str,
        receiver_expr: Expr,
        arg_exprs: tuple[Expr, ...],
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        apply_membership_effects = (
            # Cross-responsibility host contract.
            self._apply_membership_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_builtin_method_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_builtin_method_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if method_name == "contains" and len(args) == 1:
            item_expr = arg_exprs[0] if arg_exprs else Literal(0)
            current = apply_membership_effects(
                item_expr,
                args[0],
                receiver_expr,
                receiver,
                current,
                stop_iteration_only=stop_iteration_only,
            )
        return apply_builtin_method_iterable_consumption_effects(
            method_name,
            arg_exprs,
            receiver,
            args,
            current,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_builtin_method_iterable_consumption_effects(
        self: _LazyIteratorConsumptionHost,
        method_name: str,
        arg_exprs: tuple[Expr, ...],
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        builtin_method_consumed_iterable_indices = (
            # Cross-responsibility host contract.
            self._builtin_method_consumed_iterable_indices  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterable_consumption_stop_prefix_and_normal_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_stop_prefix_and_normal_effects  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            for index in builtin_method_consumed_iterable_indices(
                method_name, receiver, args
            ):
                if index >= len(args):
                    continue
                iterable_expr = (
                    arg_exprs[index] if index < len(arg_exprs) else Literal(index)
                )
                stopped, current = (
                    apply_iterable_consumption_stop_prefix_and_normal_effects(
                        iterable_expr,
                        read_ref_like_value(args[index], current),
                        current,
                    )
                )
                branch = branch.join(stopped, max_members=self.max_variant_members)
            return branch if branch.reachable else env
        for index in builtin_method_consumed_iterable_indices(
            method_name, receiver, args
        ):
            if index >= len(args):
                continue
            iterable_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(index)
            )
            current = apply_iterable_consumption_effects(
                iterable_expr,
                read_ref_like_value(args[index], current),
                current,
                stop_iteration_only=stop_iteration_only,
            )
        return current

    def _builtin_method_iterable_consumption_may_raise_stop_iteration(
        self: _LazyIteratorConsumptionHost,
        method_name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv | None,
        arg_exprs: tuple[Expr, ...] = (),
    ) -> bool:
        list_sort_key_reverse_args = (
            # Cross-responsibility host contract.
            self._list_sort_key_reverse_args  # pyright: ignore[reportPrivateUsage]
        )
        dunder_backed_builtin_value_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_bool_like_value_effects = (
            # Cross-responsibility host contract.
            self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage]
        )
        sort_key_callback_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._sort_key_callback_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_consumed_iterable_indices = (
            # Cross-responsibility host contract.
            self._builtin_method_consumed_iterable_indices  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        iterable_consumption_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._iterable_consumption_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        apply_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        current = env or TypeEnv()
        if method_name == "sort":
            key, reverse = list_sort_key_reverse_args(args)
            if (
                reverse is not None
                and dunder_backed_builtin_value_may_raise_stop_iteration(
                    "bool", reverse, current
                )
            ):
                return True
            if reverse is not None:
                current = apply_bool_like_value_effects(Literal(0), reverse, current)
            if sort_key_callback_may_raise_stop_iteration(
                "list.sort", key, receiver, current
            ):
                return True
        for index in builtin_method_consumed_iterable_indices(
            method_name, receiver, args
        ):
            if index >= len(args):
                continue
            iterable = read_ref_like_value(args[index], current)
            if iterable_consumption_may_raise_stop_iteration(iterable, current):
                return True
            iterable_expr = (
                arg_exprs[index] if index < len(arg_exprs) else Literal(index)
            )
            current = apply_iterable_consumption_effects(
                iterable_expr, iterable, current
            )
        return False
