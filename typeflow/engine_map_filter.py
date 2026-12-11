"""TypeFlow map and filter builtin responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

__all__ = ["MapFilter"]

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import Expr
from typeflow.types import type_members_from_storage_type


class _MapFilterHost(Protocol):
    """Declare the minimal host interface required for map/filter lazy effect inference."""

    _iter_element_value_from_storage: Callable[..., AbstractValue]
    _check_higher_order_callable_accepts_all: Callable[..., None]
    _infer_invoke_with_values: Callable[..., AbstractValue]
    _lazy_iterator_effect: Callable[..., LazyIteratorEffect]
    _values_local_ref_targets: Callable[..., frozenset[str]]
    _values_contained_object_ids: Callable[..., frozenset[str]]
    _static_iterable_len: Callable[..., int | None]
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_iterable_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _dynamic_entries_from_sized_iterable: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _static_map_entries: Callable[..., tuple[AbstractValue, ...]]
    _static_map_tail_child_facts: Callable[..., tuple[frozenset[str], frozenset[str]]]
    _iter_prefix_const: Callable[..., object]
    _iter_element_type_set: Callable[..., TypeSet]
    _iter_element_storage_type: Callable[..., str]
    _static_iterable_child_facts_after_prefix: Callable[
        ..., tuple[frozenset[str], frozenset[str]]
    ]
    _filter_predicate_is_none: Callable[..., bool]
    _check_filter_predicate: Callable[..., None]
    _static_filter_iter_const: Callable[..., object]
    _static_iterable_prefix_tail_child_facts: Callable[
        ..., tuple[frozenset[str], frozenset[str]] | None
    ]
    _iter_prefix_tail_child_facts_from_const: Callable[
        ..., tuple[frozenset[str], frozenset[str]] | None
    ]
    _iter_element_local_ref_targets: Callable[..., frozenset[str]]
    _iter_element_contained_object_ids: Callable[..., frozenset[str]]
    _static_bool_like_value_truth: Callable[..., bool | None]
    _infer_static_callable_item: Callable[..., AbstractValue]
    _check_bool_like: Callable[..., None]

    _infer_map_call: Callable[..., AbstractValue]
    _map_result_child_facts: Callable[..., tuple[frozenset[str], frozenset[str]]]
    _static_map_iter_const: Callable[..., object]
    _static_lazy_map_arg_groups: Callable[..., tuple[tuple[AbstractValue, ...], ...]]
    _static_lazy_map_arg_group_batches: Callable[
        ..., tuple[tuple[tuple[AbstractValue, ...], ...], ...]
    ]
    _infer_filter_call: Callable[..., AbstractValue]
    _filter_result_child_facts: Callable[..., tuple[frozenset[str], frozenset[str]]]
    _static_lazy_filter_arg_groups: Callable[..., tuple[tuple[AbstractValue, ...], ...]]
    _static_lazy_filter_arg_group_batches: Callable[
        ...,
        tuple[
            tuple[tuple[AbstractValue, ...], ...],
            tuple[tuple[AbstractValue, ...], ...],
            tuple[tuple[AbstractValue, ...], ...],
        ],
    ]


class MapFilter:
    """Infer lazy iterators, entries, and child facts for map/filter."""

    def _infer_map_call(
        self: _MapFilterHost,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        arg_exprs: tuple[Expr, ...] | None = None,
        call_site: str | None,
    ) -> AbstractValue:
        iter_element_value_from_storage = (
            # Cross-concern host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        check_higher_order_callable_accepts_all = (
            # Cross-concern host contract.
            self._check_higher_order_callable_accepts_all  # pyright: ignore[reportPrivateUsage]
        )
        infer_invoke_with_values = (
            # Cross-concern host contract.
            self._infer_invoke_with_values  # pyright: ignore[reportPrivateUsage]
        )
        static_map_iter_const = (
            # Cross-concern host contract.
            self._static_map_iter_const  # pyright: ignore[reportPrivateUsage]
        )
        map_result_child_facts = (
            # Cross-concern host contract.
            self._map_result_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        lazy_iterator_effect = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        static_lazy_map_arg_groups = (
            # Cross-responsibility host contract.
            self._static_lazy_map_arg_groups  # pyright: ignore[reportPrivateUsage]
        )
        static_lazy_map_arg_group_batches = (
            # Cross-responsibility host contract.
            self._static_lazy_map_arg_group_batches  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) < 2:
            raise TypeFlowError("map(...) expects callable and at least 1 iterable")
        callback = args[0]
        iterables = args[1:]
        item_args = [
            iter_element_value_from_storage(value, "map item") for value in iterables
        ]
        check_higher_order_callable_accepts_all("map", callback, item_args, env)
        item = infer_invoke_with_values(
            callback,
            item_args,
            None,
            env,
            call_site=f"{call_site or 'map'}:item",
        )
        const_value = static_map_iter_const(
            callback, iterables, env, call_site=call_site
        )
        local_ref_targets, contained_object_ids = map_result_child_facts(
            const_value,
            item,
            env,
        )
        return AbstractValue.of_type(
            f"iter[{item.type_set.to_storage_type()}]",
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
            lazy_iterator_effects=(
                lazy_iterator_effect(
                    "map",
                    callback,
                    item_args,
                    iterables,
                    arg_exprs[1:] if arg_exprs is not None else (),
                    arg_groups=static_lazy_map_arg_groups(iterables),
                    arg_group_batches=static_lazy_map_arg_group_batches(iterables),
                ),
            ),
            const_value=const_value,
            origin="map",
        )

    def _map_result_child_facts(
        self: _MapFilterHost,
        const_value: object,
        dynamic_item: AbstractValue,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]:
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_tail_child_facts_from_const = (
            # Cross-responsibility host contract.
            self._iter_prefix_tail_child_facts_from_const  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(const_value, tuple):
            const_values = cast(tuple[object, ...], const_value)
        else:
            const_values = ()
        if len(const_values) in {2, 4}:
            tag, entries = cast(tuple[object, object], const_values[:2])
            if tag == "iter_static" and isinstance(entries, tuple):
                typed_entries = cast(tuple[AbstractValue, ...], entries)
                return values_local_ref_targets(
                    typed_entries, env
                ), values_contained_object_ids(typed_entries, env)
            if tag == "iter_prefix" and isinstance(entries, tuple):
                typed_entries = cast(tuple[AbstractValue, ...], entries)
                tail_facts = iter_prefix_tail_child_facts_from_const(const_value)
                if tail_facts is not None:
                    tail_local_refs, tail_object_ids = tail_facts
                    return (
                        values_local_ref_targets(typed_entries, env) | tail_local_refs,
                        values_contained_object_ids(typed_entries, env)
                        | tail_object_ids,
                    )
                return (
                    values_local_ref_targets(typed_entries, env)
                    | env.value_local_ref_targets(dynamic_item),
                    values_contained_object_ids(typed_entries, env)
                    | env.value_contained_object_ids(dynamic_item),
                )
        return env.value_local_ref_targets(
            dynamic_item
        ), env.value_contained_object_ids(dynamic_item)

    def _static_map_iter_const(
        self: _MapFilterHost,
        callback: AbstractValue,
        iterables: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> object:
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_entries_from_sized_iterable = (
            # Cross-responsibility host contract.
            self._dynamic_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
        static_map_entries = (
            # Cross-responsibility host contract.
            self._static_map_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_map_tail_child_facts = (
            # Cross-responsibility host contract.
            self._static_map_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_const = (
            # Cross-responsibility host contract.
            self._iter_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        lengths = [static_iterable_len(value) for value in iterables]
        known_lengths = [length for length in lengths if length is not None]
        if any(length == 0 for length in lengths if length is not None):
            return ("iter_static", ())
        entry_sets: list[tuple[AbstractValue, ...]] = []
        prefix_sets: list[tuple[AbstractValue, ...]] = []
        for value in iterables:
            entries = static_iterable_entries(value)
            if entries is None:
                prefix_entries = static_iterable_prefix_entries(value)
                if prefix_entries is not None:
                    prefix_sets.append(prefix_entries)
                    continue
                dynamic_entries = dynamic_entries_from_sized_iterable(value, "zip")
                if dynamic_entries is not None:
                    entry_sets.append(dynamic_entries)
                    prefix_sets.append(dynamic_entries)
                    continue
                if all(length is not None for length in lengths):
                    return ("iter_len", min(known_lengths))
                return UNKNOWN_CONST
            entry_sets.append(entries)
            prefix_sets.append(entries)
        if len(entry_sets) != len(iterables):
            min_prefix = min((len(entries) for entries in prefix_sets), default=0)
            if min_prefix <= 0:
                if all(length is not None for length in lengths):
                    return ("iter_len", min(known_lengths))
                return UNKNOWN_CONST
            limit = (
                min(known_lengths)
                if known_lengths and min(known_lengths) <= min_prefix
                else min_prefix
            )
            mapped = static_map_entries(
                callback, prefix_sets, env, call_site=call_site, limit=limit
            )
            if known_lengths and min(known_lengths) <= min_prefix:
                return ("iter_static", mapped)
            tail_local_refs, tail_object_ids = static_map_tail_child_facts(
                callback,
                iterables,
                prefix_sets,
                limit,
                env,
                call_site=call_site,
            )
            return iter_prefix_const(
                mapped,
                tail_local_ref_targets=tail_local_refs,
                tail_contained_object_ids=tail_object_ids,
                tail_child_facts_known=True,
            )
        return (
            "iter_static",
            static_map_entries(
                callback, entry_sets, env, call_site=call_site, limit=None
            ),
        )

    def _static_map_tail_child_facts(
        self: _MapFilterHost,
        callback: AbstractValue,
        iterables: list[AbstractValue],
        prefix_sets: list[tuple[AbstractValue, ...]],
        consumed_prefix_count: int,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> tuple[frozenset[str], frozenset[str]]:
        static_iterable_child_facts_after_prefix = (
            # Cross-responsibility host contract.
            self._static_iterable_child_facts_after_prefix  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        infer_static_callable_item = (
            # Cross-responsibility host contract.
            self._infer_static_callable_item  # pyright: ignore[reportPrivateUsage]
        )
        tail_args: list[AbstractValue] = []
        for iterable, prefix_entries in zip(iterables, prefix_sets, strict=True):
            tail_local_refs, tail_object_ids = static_iterable_child_facts_after_prefix(
                iterable,
                prefix_entries,
                consumed_prefix_count,
                env,
            )
            element_set = iter_element_type_set(iterable)
            element_storage = iter_element_storage_type(iterable, element_set)
            tail_args.append(
                AbstractValue.from_type_set(
                    TypeSet.from_iterable(
                        type_members_from_storage_type(element_storage)
                    ),
                    storage_type=element_storage,
                    local_ref_targets=tail_local_refs,
                    object_ids=tail_object_ids,
                    origin="map tail item",
                )
            )
        tail_item = infer_static_callable_item(
            callback,
            tail_args,
            env,
            call_site=f"{call_site or 'map'}:tail",
        )
        return env.value_local_ref_targets(tail_item), env.value_contained_object_ids(
            tail_item
        )

    def _static_map_entries(
        self: _MapFilterHost,
        callback: AbstractValue,
        entry_sets: list[tuple[AbstractValue, ...]],
        env: TypeEnv,
        *,
        call_site: str | None,
        limit: int | None,
    ) -> tuple[AbstractValue, ...]:
        infer_static_callable_item = (
            # Cross-responsibility host contract.
            self._infer_static_callable_item  # pyright: ignore[reportPrivateUsage]
        )
        mapped: list[AbstractValue] = []
        groups = zip(
            *(
                entries[:limit] if limit is not None else entries
                for entries in entry_sets
            )
        )
        for index, group in enumerate(groups):
            item = infer_static_callable_item(
                callback,
                list(group),
                env,
                call_site=f"{call_site or 'map'}:item{index}",
            )
            mapped.append(item.with_type_set(item.type_set, origin="map item"))
        return tuple(mapped)

    def _static_lazy_map_arg_groups(
        self: _MapFilterHost, iterables: list[AbstractValue]
    ) -> tuple[tuple[AbstractValue, ...], ...]:
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        entry_sets: list[tuple[AbstractValue, ...]] = []
        for value in iterables:
            entries = static_iterable_entries(value)
            if entries is None:
                prefix_entries = static_iterable_prefix_entries(value)
                if prefix_entries is None:
                    return ()
                entry_sets.append(prefix_entries)
                continue
            entry_sets.append(entries)
        return tuple(tuple(group) for group in zip(*entry_sets))

    def _static_lazy_map_arg_group_batches(
        self: _MapFilterHost,
        iterables: list[AbstractValue],
    ) -> tuple[tuple[tuple[AbstractValue, ...], ...], ...]:
        static_lazy_map_arg_groups = (
            # Cross-responsibility host contract.
            self._static_lazy_map_arg_groups  # pyright: ignore[reportPrivateUsage]
        )
        return tuple((group,) for group in static_lazy_map_arg_groups(iterables))

    def _infer_filter_call(
        self: _MapFilterHost,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        arg_exprs: tuple[Expr, ...] | None = None,
        call_site: str | None,
    ) -> AbstractValue:
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_value_from_storage = (
            # Cross-responsibility host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        filter_predicate_is_none = (
            # Cross-responsibility host contract.
            self._filter_predicate_is_none  # pyright: ignore[reportPrivateUsage]
        )
        check_higher_order_callable_accepts_all = (
            # Cross-responsibility host contract.
            self._check_higher_order_callable_accepts_all  # pyright: ignore[reportPrivateUsage]
        )
        check_filter_predicate = (
            # Cross-responsibility host contract.
            self._check_filter_predicate  # pyright: ignore[reportPrivateUsage]
        )
        static_filter_iter_const = (
            # Cross-responsibility host contract.
            self._static_filter_iter_const  # pyright: ignore[reportPrivateUsage]
        )
        static_lazy_filter_arg_groups = (
            # Cross-responsibility host contract.
            self._static_lazy_filter_arg_groups  # pyright: ignore[reportPrivateUsage]
        )
        static_lazy_filter_arg_group_batches = (
            # Cross-responsibility host contract.
            self._static_lazy_filter_arg_group_batches  # pyright: ignore[reportPrivateUsage]
        )
        filter_result_child_facts = (
            # Cross-responsibility host contract.
            self._filter_result_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        lazy_iterator_effect = (
            # Cross-responsibility host contract.
            self._lazy_iterator_effect  # pyright: ignore[reportPrivateUsage]
        )
        if len(args) != 2:
            raise TypeFlowError("filter(...) expects predicate and iterable")
        predicate, iterable = args
        element_set = iter_element_type_set(iterable)
        element_type = iter_element_storage_type(iterable, element_set)
        item = iter_element_value_from_storage(iterable, "filter item", element_type)
        if not filter_predicate_is_none(predicate):
            check_higher_order_callable_accepts_all("filter", predicate, [item], env)
        check_filter_predicate(predicate, item, env, call_site=call_site)
        const_value = static_filter_iter_const(
            predicate, iterable, env, call_site=call_site
        )
        filter_arg_groups = (
            ()
            if filter_predicate_is_none(predicate)
            else static_lazy_filter_arg_groups(iterable)
        )
        filter_arg_group_batches, filter_pending_arg_groups, filter_stop_arg_groups = (
            static_lazy_filter_arg_group_batches(
                predicate,
                iterable,
                env,
                call_site=call_site,
            )
        )
        local_ref_targets, contained_object_ids = filter_result_child_facts(
            iterable, const_value, env
        )
        return AbstractValue.of_type(
            f"iter[{element_type}]",
            local_ref_targets=local_ref_targets,
            contained_object_ids=contained_object_ids,
            lazy_iterator_effects=(
                lazy_iterator_effect(
                    "filter_none" if filter_predicate_is_none(predicate) else "filter",
                    predicate,
                    [item],
                    [iterable],
                    arg_exprs[1:] if arg_exprs is not None else (),
                    arg_groups=filter_arg_groups,
                    arg_group_batches=filter_arg_group_batches,
                    pending_arg_groups=filter_pending_arg_groups,
                    stop_arg_groups=filter_stop_arg_groups,
                ),
            ),
            const_value=const_value,
            origin="filter",
        )

    def _filter_result_child_facts(
        self: _MapFilterHost,
        iterable: AbstractValue,
        const_value: object,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]:
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_tail_child_facts_from_const = (
            # Cross-responsibility host contract.
            self._iter_prefix_tail_child_facts_from_const  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_tail_child_facts = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_local_ref_targets = (
            # Cross-responsibility host contract.
            self._iter_element_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_contained_object_ids = (
            # Cross-responsibility host contract.
            self._iter_element_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(const_value, tuple):
            const_values = cast(tuple[object, ...], const_value)
        else:
            const_values = ()
        if len(const_values) in {2, 4}:
            tag, entries = cast(tuple[object, object], const_values[:2])
            if tag == "iter_static" and isinstance(entries, tuple):
                typed_entries = cast(tuple[AbstractValue, ...], entries)
                return values_local_ref_targets(
                    typed_entries, env
                ), values_contained_object_ids(typed_entries, env)
            if tag == "iter_prefix" and isinstance(entries, tuple):
                typed_entries = cast(tuple[AbstractValue, ...], entries)
                tail_facts = iter_prefix_tail_child_facts_from_const(const_value)
                if tail_facts is None:
                    tail_facts = static_iterable_prefix_tail_child_facts(iterable)
                if tail_facts is None:
                    tail_facts = (
                        iter_element_local_ref_targets(iterable),
                        iter_element_contained_object_ids(iterable),
                    )
                tail_local_refs, tail_object_ids = tail_facts
                return (
                    values_local_ref_targets(typed_entries, env) | tail_local_refs,
                    values_contained_object_ids(typed_entries, env) | tail_object_ids,
                )
        return iter_element_local_ref_targets(
            iterable
        ), iter_element_contained_object_ids(iterable)

    def _static_lazy_filter_arg_groups(
        self: _MapFilterHost, iterable: AbstractValue
    ) -> tuple[tuple[AbstractValue, ...], ...]:
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(iterable)
        if entries is None:
            entries = static_iterable_prefix_entries(iterable)
            if entries is None:
                return ()
        return tuple((entry,) for entry in entries)

    def _static_lazy_filter_arg_group_batches(
        self: _MapFilterHost,
        predicate: AbstractValue,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None,
    ) -> tuple[
        tuple[tuple[tuple[AbstractValue, ...], ...], ...],
        tuple[tuple[AbstractValue, ...], ...],
        tuple[tuple[AbstractValue, ...], ...],
    ]:
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        filter_predicate_is_none = (
            # Cross-responsibility host contract.
            self._filter_predicate_is_none  # pyright: ignore[reportPrivateUsage]
        )
        static_bool_like_value_truth = (
            # Cross-responsibility host contract.
            self._static_bool_like_value_truth  # pyright: ignore[reportPrivateUsage]
        )
        infer_static_callable_item = (
            # Cross-responsibility host contract.
            self._infer_static_callable_item  # pyright: ignore[reportPrivateUsage]
        )
        check_bool_like = (
            # Cross-responsibility host contract.
            self._check_bool_like  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(iterable)
        exact_entries = entries is not None
        if entries is None:
            entries = static_iterable_prefix_entries(iterable)
        if entries is None:
            return (), (), ()
        if filter_predicate_is_none(predicate):
            batches_for_none: list[tuple[tuple[AbstractValue, ...], ...]] = []
            current_for_none: list[tuple[AbstractValue, ...]] = []
            for entry in entries:
                group = (entry,)
                current_for_none.append(group)
                truth = static_bool_like_value_truth(entry)
                if truth is None:
                    return tuple(batches_for_none), tuple(current_for_none), ()
                if truth:
                    batches_for_none.append(tuple(current_for_none))
                    current_for_none = []
            return (
                tuple(batches_for_none),
                () if exact_entries else tuple(current_for_none),
                tuple(current_for_none) if exact_entries else (),
            )
        batches: list[tuple[tuple[AbstractValue, ...], ...]] = []
        current: list[tuple[AbstractValue, ...]] = []
        for index, entry in enumerate(entries):
            group = (entry,)
            current.append(group)
            result = infer_static_callable_item(
                predicate,
                [entry],
                env,
                call_site=f"{call_site or 'filter'}:predicate{index}",
            )
            check_bool_like(result, "filter(...) predicate result")
            if not isinstance(result.const_value, bool):
                return tuple(batches), tuple(current), ()
            if result.const_value:
                batches.append(tuple(current))
                current = []
        return (
            tuple(batches),
            () if exact_entries else tuple(current),
            tuple(current) if exact_entries else (),
        )
