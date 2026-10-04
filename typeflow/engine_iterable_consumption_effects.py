"""TypeFlow iterable consumption effect responsibilities."""

from __future__ import annotations

__all__ = ["IterableConsumptionEffects"]

from collections.abc import Callable
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Expr,
    Literal,
)
from typeflow.types import TypeKind


class _IterableConsumptionEffectsHost(Protocol):
    """iterable consumption effect 分析所需的最小宿主协作契约。"""

    max_variant_members: int
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _callable_value_may_raise_stop_iteration: Callable[..., bool]
    _iter_element_storage_type: Callable[..., str]
    _iter_element_type_set: Callable[..., TypeSet]
    _iter_element_value_from_storage: Callable[..., AbstractValue]
    _membership_may_raise_stop_iteration: Callable[..., bool]
    _apply_lazy_iterator_effects: Callable[..., TypeEnv]
    _exhaust_static_iterator_expr: Callable[..., TypeEnv]
    _is_builtin_iterable_type: Callable[..., bool]
    _is_ref_like_type: Callable[..., bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _sequence_protocol_element_type_set: Callable[..., TypeSet | None]
    _sequence_len_may_raise_stop_iteration: Callable[..., bool]
    _apply_sequence_len_effects: Callable[..., TypeEnv]
    _sequence_getitem_may_raise_stop_iteration: Callable[..., bool]
    _apply_sequence_getitem_effects: Callable[..., TypeEnv]
    _iterator_protocol_iter_value: Callable[..., AbstractValue | None]
    _iterator_iter_may_raise_stop_iteration: Callable[..., bool]
    _apply_iterator_iter_effects: Callable[..., TypeEnv]
    _iterator_next_may_raise_stop_iteration: Callable[..., bool]
    _apply_iterator_next_effects: Callable[..., TypeEnv]
    _apply_lazy_iterator_bool_reduction_effects: Callable[..., TypeEnv]
    _apply_static_iterator_bool_reduction_cursor_effects: Callable[
        ..., TypeEnv | None
    ]
    _apply_static_bool_reduction_entry_effects: Callable[..., TypeEnv]
    _iterable_consumption_may_raise_stop_iteration: Callable[..., bool]
    _dunder_backed_builtin_value_may_raise_stop_iteration: Callable[..., bool]
    _apply_bool_like_value_effects: Callable[..., TypeEnv]
    _infer_sequence_getitem: Callable[..., AbstractValue | None]
    _infer_iterator_next_value: Callable[..., AbstractValue | None]
    _apply_iterable_consumption_effects: Callable[..., TypeEnv]
    _apply_iterable_bool_reduction_effects: Callable[..., TypeEnv]
    _apply_dynamic_iterable_bool_reduction_effects: Callable[..., TypeEnv]
    _dynamic_iterable_bool_reduction_items: Callable[..., tuple[AbstractValue, ...]]


class IterableConsumptionEffects:
    """应用 sort/min-max callback 和 iterable bool-reduction effects。"""

    def _sort_key_callback_may_raise_stop_iteration(
        self: _IterableConsumptionEffectsHost,
        name: str,
        key: AbstractValue | None,
        iterable: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        static_iterable_entries = self._static_iterable_entries  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        callable_value_may_raise_stop_iteration = self._callable_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iter_element_storage_type = self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iter_element_type_set = self._iter_element_type_set  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iter_element_value_from_storage = self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if key is None:
            return False
        current = env or TypeEnv()
        entries = static_iterable_entries(iterable)
        if entries is not None:
            return any(
                callable_value_may_raise_stop_iteration(
                    key,
                    [entry],
                    (Literal(index),),
                    current,
                    original_env=env,
                )
                for index, entry in enumerate(entries)
            )
        element_type = iter_element_storage_type(
            iterable, iter_element_type_set(iterable)
        )
        item = iter_element_value_from_storage(iterable, f"{name} key item", element_type)
        return callable_value_may_raise_stop_iteration(
            key,
            [item],
            (Literal(0),),
            current,
            original_env=env,
        )

    def _min_max_key_callback_may_raise_stop_iteration(
        self: _IterableConsumptionEffectsHost,
        name: str,
        key: AbstractValue | None,
        candidates: list[AbstractValue],
        is_single_iterable: bool,
        env: TypeEnv | None,
    ) -> bool:
        static_iterable_entries = self._static_iterable_entries  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        callable_value_may_raise_stop_iteration = self._callable_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iter_element_storage_type = self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iter_element_type_set = self._iter_element_type_set  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iter_element_value_from_storage = self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if key is None:
            return False
        current = env or TypeEnv()
        if is_single_iterable:
            iterable = candidates[0]
            entries = static_iterable_entries(iterable)
            if entries is not None:
                callback_values = list(entries)
            else:
                element_type = iter_element_storage_type(
                    iterable, iter_element_type_set(iterable)
                )
                callback_values = [
                    iter_element_value_from_storage(
                        iterable, f"{name} key item", element_type
                    )
                ]
        else:
            callback_values = candidates
        return any(
            callable_value_may_raise_stop_iteration(
                key,
                [candidate],
                (Literal(index),),
                current,
                original_env=env,
            )
            for index, candidate in enumerate(callback_values)
        )

    def _builtin_readonly_method_may_raise_stop_iteration(
        self: _IterableConsumptionEffectsHost,
        method_name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv | None,
    ) -> bool:
        membership_may_raise_stop_iteration = self._membership_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if method_name == "contains" and len(args) == 1:
            return membership_may_raise_stop_iteration(args[0], receiver, env)
        return False

    def _apply_iterable_consumption_effects(
        self: _IterableConsumptionEffectsHost,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        apply_lazy_iterator_effects = self._apply_lazy_iterator_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        exhaust_static_iterator_expr = self._exhaust_static_iterator_expr  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        is_builtin_iterable_type = self._is_builtin_iterable_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        is_ref_like_type = self._is_ref_like_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        read_ref_like_value = self._read_ref_like_value  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_iterable_consumption_effects = self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        sequence_protocol_element_type_set = self._sequence_protocol_element_type_set  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        sequence_len_may_raise_stop_iteration = self._sequence_len_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_sequence_len_effects = self._apply_sequence_len_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        sequence_getitem_may_raise_stop_iteration = self._sequence_getitem_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_sequence_getitem_effects = self._apply_sequence_getitem_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iterator_protocol_iter_value = self._iterator_protocol_iter_value  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iterator_iter_may_raise_stop_iteration = self._iterator_iter_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_iterator_iter_effects = self._apply_iterator_iter_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iterator_next_may_raise_stop_iteration = self._iterator_next_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_iterator_next_effects = self._apply_iterator_next_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if iterable.type_set.is_top:
            return env.invalidate_value_fields(iterable, preserve_possible=True)
        if iterable.lazy_iterator_effects:
            current = apply_lazy_iterator_effects(
                iterable_expr,
                iterable,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            if stop_iteration_only:
                return current
            return exhaust_static_iterator_expr(iterable_expr, iterable, current)
        current = env
        for iterable_type in iterable.type_set.members:
            member_iterable = iterable.with_type_set(
                TypeSet.of(iterable_type), origin="iterable consumption"
            )
            if is_builtin_iterable_type(iterable_type):
                if iterable_type.kind == TypeKind.ITER and not stop_iteration_only:
                    current = exhaust_static_iterator_expr(iterable_expr, iterable, current)
                continue
            if is_ref_like_type(iterable_type):
                inner = read_ref_like_value(member_iterable)
                current = apply_iterable_consumption_effects(
                    iterable_expr,
                    inner,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            if sequence_protocol_element_type_set(member_iterable, iterable_type) is not None:
                index = AbstractValue.of_type("int64", origin="iterable consumption sequence index")
                index_expr = Literal(0)
                if stop_iteration_only:
                    branch = TypeEnv.unreachable()
                    if sequence_len_may_raise_stop_iteration(member_iterable, current):
                        branch = branch.join(
                            apply_sequence_len_effects(
                                iterable_expr,
                                member_iterable,
                                current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    len_current = apply_sequence_len_effects(
                        iterable_expr, member_iterable, current
                    )
                    if sequence_getitem_may_raise_stop_iteration(
                        member_iterable, index, len_current
                    ):
                        branch = branch.join(
                            apply_sequence_getitem_effects(
                                iterable_expr,
                                member_iterable,
                                index_expr,
                                index,
                                len_current,
                                stop_iteration_only=True,
                            ),
                            max_members=self.max_variant_members,
                        )
                    if branch.reachable:
                        current = branch
                    continue
                current = apply_sequence_len_effects(iterable_expr, member_iterable, current)
                current = apply_sequence_getitem_effects(
                    iterable_expr,
                    member_iterable,
                    index_expr,
                    index,
                    current,
                )
                continue
            iterator = iterator_protocol_iter_value(member_iterable, iterable_type)
            if iterator is None:
                continue
            if stop_iteration_only:
                branch = TypeEnv.unreachable()
                if iterator_iter_may_raise_stop_iteration(
                    member_iterable, iterable_type, current
                ):
                    branch = branch.join(
                        apply_iterator_iter_effects(
                            iterable_expr,
                            member_iterable,
                            current,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                iter_current = apply_iterator_iter_effects(
                    iterable_expr, member_iterable, current
                )
                if iterator_next_may_raise_stop_iteration(iterator, iter_current):
                    branch = branch.join(
                        apply_iterator_next_effects(
                            iterable_expr,
                            iterator,
                            iter_current,
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
                if branch.reachable:
                    current = branch
                continue
            current = apply_iterator_iter_effects(iterable_expr, member_iterable, current)
            current = apply_iterator_next_effects(iterable_expr, iterator, current)
        return current

    def _apply_iterable_bool_reduction_effects(
        self: _IterableConsumptionEffectsHost,
        name: str,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        apply_lazy_iterator_bool_reduction_effects = self._apply_lazy_iterator_bool_reduction_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_static_iterator_bool_reduction_cursor_effects = self._apply_static_iterator_bool_reduction_cursor_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        static_iterable_entries = self._static_iterable_entries  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_static_bool_reduction_entry_effects = self._apply_static_bool_reduction_entry_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_dynamic_iterable_bool_reduction_effects = self._apply_dynamic_iterable_bool_reduction_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if iterable.type_set.is_top:
            return env.invalidate_value_fields(iterable, preserve_possible=True)
        if iterable.lazy_iterator_effects:
            return apply_lazy_iterator_bool_reduction_effects(
                name,
                iterable_expr,
                iterable,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        static_cursor = apply_static_iterator_bool_reduction_cursor_effects(
            name,
            iterable_expr,
            iterable,
            env,
            stop_iteration_only=stop_iteration_only,
        )
        if static_cursor is not None:
            return static_cursor
        static_entries = static_iterable_entries(iterable)
        if static_entries is not None:
            return apply_static_bool_reduction_entry_effects(
                name,
                static_entries,
                env,
                stop_iteration_only=stop_iteration_only,
            )
        return apply_dynamic_iterable_bool_reduction_effects(
            name,
            iterable_expr,
            iterable,
            env,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_dynamic_iterable_bool_reduction_effects(
        self: _IterableConsumptionEffectsHost,
        name: str,
        iterable_expr: Expr,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        dynamic_iterable_bool_reduction_items = self._dynamic_iterable_bool_reduction_items  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iterable_consumption_may_raise_stop_iteration = self._iterable_consumption_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_iterable_consumption_effects = self._apply_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        dunder_backed_builtin_value_may_raise_stop_iteration = self._dunder_backed_builtin_value_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        apply_bool_like_value_effects = self._apply_bool_like_value_effects  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        items = dynamic_iterable_bool_reduction_items(name, iterable, env)
        if stop_iteration_only:
            branch = TypeEnv.unreachable()
            if iterable_consumption_may_raise_stop_iteration(iterable, env):
                branch = branch.join(
                    apply_iterable_consumption_effects(
                        iterable_expr,
                        iterable,
                        env,
                        stop_iteration_only=True,
                    ),
                    max_members=self.max_variant_members,
                )
            consumed = apply_iterable_consumption_effects(iterable_expr, iterable, env)
            for index, item in enumerate(items):
                if dunder_backed_builtin_value_may_raise_stop_iteration(
                    "bool", item, consumed
                ):
                    branch = branch.join(
                        apply_bool_like_value_effects(
                            Literal(index),
                            item,
                            consumed,
                            call_site=f"{name}:dynamic-bool-reduction{index}",
                            stop_iteration_only=True,
                        ),
                        max_members=self.max_variant_members,
                    )
            return branch if branch.reachable else env
        current = apply_iterable_consumption_effects(iterable_expr, iterable, env)
        for index, item in enumerate(items):
            current = apply_bool_like_value_effects(
                Literal(index),
                item,
                current,
                call_site=f"{name}:dynamic-bool-reduction{index}",
            )
        return current

    def _dynamic_iterable_bool_reduction_items(
        self: _IterableConsumptionEffectsHost,
        name: str,
        iterable: AbstractValue,
        env: TypeEnv,
    ) -> tuple[AbstractValue, ...]:
        is_ref_like_type = self._is_ref_like_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        read_ref_like_value = self._read_ref_like_value  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        dynamic_iterable_bool_reduction_items = self._dynamic_iterable_bool_reduction_items  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        is_builtin_iterable_type = self._is_builtin_iterable_type  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iter_element_value_from_storage = self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        infer_sequence_getitem = self._infer_sequence_getitem  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        iterator_protocol_iter_value = self._iterator_protocol_iter_value  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        infer_iterator_next_value = self._infer_iterator_next_value  # pyright: ignore[reportPrivateUsage] 跨职责 host contract
        if iterable.type_set.is_top:
            return ()
        items: list[AbstractValue] = []
        for iterable_type in iterable.type_set.members:
            member_iterable = iterable.with_type_set(
                TypeSet.of(iterable_type), origin=f"{name} iterable"
            )
            if is_ref_like_type(iterable_type):
                items.extend(
                    dynamic_iterable_bool_reduction_items(
                        name, read_ref_like_value(member_iterable), env
                    )
                )
                continue
            if is_builtin_iterable_type(iterable_type):
                items.append(iter_element_value_from_storage(member_iterable, f"{name} item"))
                continue
            index = AbstractValue.of_type("int64", origin=f"{name} sequence index")
            item = infer_sequence_getitem(member_iterable, iterable_type, index, env)
            if item is not None:
                items.append(item.with_type_set(item.type_set, origin=f"{name} item"))
                continue
            iterator = iterator_protocol_iter_value(member_iterable, iterable_type)
            if iterator is None:
                continue
            for iterator_type in iterator.type_set.members:
                item = infer_iterator_next_value(iterator, iterator_type, env)
                if item is not None:
                    items.append(item.with_type_set(item.type_set, origin=f"{name} item"))
        if items:
            return tuple(items)
        try:
            return (iter_element_value_from_storage(iterable, f"{name} item"),)
        except TypeFlowError:
            return ()
