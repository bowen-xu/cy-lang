"""TypeFlow static iterator value responsibilities."""

from __future__ import annotations

__all__ = ["IteratorValues"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    LazyIteratorEffect,
    TypeEnv,
)


class _IteratorValuesHost(Protocol):
    """Minimal host collaboration contract required for lazy iterator value materialization."""

    def _static_iterable_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_iterable_prefix_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_list_prefix_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_list_prefix_tail_child_facts(
        self, value: AbstractValue
    ) -> tuple[frozenset[str], frozenset[str]] | None: ...

    def _static_iter_prefix_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_iterable_prefix_tail_child_facts(
        self, value: AbstractValue
    ) -> tuple[frozenset[str], frozenset[str]] | None: ...

    def _dynamic_entries_from_sized_iterable(
        self, source: AbstractValue, origin: str
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_iterable_len(self, value: AbstractValue) -> int | None: ...

    def _tuple_const_from_values(self, values: Iterable[AbstractValue]) -> object: ...

    def _values_local_ref_targets(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _values_contained_object_ids(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _iter_element_local_ref_targets(
        self, iterable: AbstractValue
    ) -> frozenset[str]: ...

    def _iter_element_contained_object_ids(
        self, iterable: AbstractValue
    ) -> frozenset[str]: ...

    def _static_iterable_child_facts_after_prefix(
        self,
        value: AbstractValue,
        prefix_entries: tuple[AbstractValue, ...],
        consumed_prefix_count: int,
        env: TypeEnv | None = None,
    ) -> tuple[frozenset[str], frozenset[str]]: ...

    def _static_enumerate_entry(
        self, index: int, entry: AbstractValue, static_start: int | None
    ) -> AbstractValue: ...

    def _static_zip_entries(
        self, entry_sets: list[tuple[AbstractValue, ...]], limit: int | None
    ) -> tuple[AbstractValue, ...]: ...

    def _static_zip_tail_child_facts(
        self,
        values: list[AbstractValue],
        prefix_sets: list[tuple[AbstractValue, ...]],
        consumed_prefix_count: int,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]: ...

    def _iter_prefix_const(
        self,
        entries: Iterable[AbstractValue],
        *,
        # Immutable contract default value
        tail_local_ref_targets: frozenset[str] = frozenset(),  # pyright: ignore[reportCallInDefaultInitializer]
        # Immutable contract default value
        tail_contained_object_ids: frozenset[str] = frozenset(),  # pyright: ignore[reportCallInDefaultInitializer]
        tail_child_facts_known: bool = False,
    ) -> (
        tuple[str, tuple[AbstractValue, ...]]
        | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]
    ): ...

    def _iter_prefix_tail_child_facts_from_const(
        self, const_value: object
    ) -> tuple[frozenset[str], frozenset[str]] | None: ...

    def _static_iter_prefix_tail_child_facts(
        self, value: AbstractValue
    ) -> tuple[frozenset[str], frozenset[str]] | None: ...

    def _limit_lazy_iterator_effects(
        self,
        effects: tuple[LazyIteratorEffect, ...],
        limit: int,
        *,
        include_stop_arg_groups: bool = False,
        include_next_batch_as_stop: bool = False,
    ) -> tuple[LazyIteratorEffect, ...]: ...


class IteratorValues:
    """Materialize enumerate/zip/iter prefix entries and lazy iterator facts."""

    def _static_enumerate_iter_const(
        self: _IteratorValuesHost, value: AbstractValue, start: AbstractValue
    ) -> object:
        iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        enumerate_entry = (
            # Cross-responsibility host contract.
            self._static_enumerate_entry  # pyright: ignore[reportPrivateUsage]
        )
        prefix_entries_fn = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        prefix_facts = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_const = (
            # Cross-responsibility host contract.
            self._iter_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_entries_fn = (
            # Cross-responsibility host contract.
            self._dynamic_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
        iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        static_start = (
            start.const_value
            if isinstance(start.const_value, int)
            and not isinstance(start.const_value, bool)
            else None
        )
        entries = iterable_entries(value)
        if entries is not None:
            enumerated = tuple(
                enumerate_entry(index, entry, static_start)
                for index, entry in enumerate(entries)
            )
            return ("iter_static", enumerated)
        prefix_entries = prefix_entries_fn(value)
        if prefix_entries is not None:
            enumerated_prefix = tuple(
                enumerate_entry(index, entry, static_start)
                for index, entry in enumerate(prefix_entries)
            )
            tail_facts = prefix_facts(value)
            if tail_facts is None:
                return iter_prefix_const(enumerated_prefix)
            tail_local_ref_targets, tail_contained_object_ids = tail_facts
            return iter_prefix_const(
                enumerated_prefix,
                tail_local_ref_targets=tail_local_ref_targets,
                tail_contained_object_ids=tail_contained_object_ids,
                tail_child_facts_known=True,
            )
        dynamic_entries = dynamic_entries_fn(value, "enumerate")
        if dynamic_entries is not None:
            enumerated = tuple(
                enumerate_entry(index, entry, static_start)
                for index, entry in enumerate(dynamic_entries)
            )
            return ("iter_static", enumerated)
        length = iterable_len(value)
        return ("iter_len", length) if length is not None else UNKNOWN_CONST

    def _static_enumerate_entry(
        self: _IteratorValuesHost,
        index: int,
        entry: AbstractValue,
        static_start: int | None,
    ) -> AbstractValue:
        tuple_const = (
            # Cross-responsibility host contract.
            self._tuple_const_from_values  # pyright: ignore[reportPrivateUsage]
        )
        contained_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        index_value = AbstractValue.of_type(
            "int64",
            const_value=static_start + index
            if static_start is not None
            else UNKNOWN_CONST,
            origin="enumerate index",
        )
        values = (index_value, entry)
        const_value = tuple_const(values)
        if static_start is None and const_value is UNKNOWN_CONST:
            const_value = ("tuple_static", UNKNOWN_CONST, values)
        return AbstractValue.of_type(
            f"tuple[int64, {entry.type_set.to_storage_type()}]",
            local_ref_targets=entry.local_ref_targets,
            contained_object_ids=contained_ids(values),
            const_value=const_value,
            origin="enumerate item",
        )

    def _static_zip_iter_const(
        self: _IteratorValuesHost, values: list[AbstractValue], env: TypeEnv
    ) -> object:
        iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        prefix_entries_fn = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        zip_entries = (
            # Cross-responsibility host contract.
            self._static_zip_entries  # pyright: ignore[reportPrivateUsage]
        )
        zip_tail_facts = (
            # Cross-responsibility host contract.
            self._static_zip_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_const = (
            # Cross-responsibility host contract.
            self._iter_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        if not values:
            return ("iter_static", ())
        lengths = [iterable_len(value) for value in values]
        if any(length == 0 for length in lengths if length is not None):
            return ("iter_static", ())
        entry_sets: list[tuple[AbstractValue, ...]] = []
        prefix_sets: list[tuple[AbstractValue, ...]] = []
        for value in values:
            entries = iterable_entries(value)
            if entries is None:
                prefix_entries = prefix_entries_fn(value)
                if prefix_entries is not None:
                    prefix_sets.append(prefix_entries)
                    continue
                known_lengths = [length for length in lengths if length is not None]
                if len(known_lengths) == len(lengths):
                    return ("iter_len", min(known_lengths))
                return UNKNOWN_CONST
            entry_sets.append(entries)
            prefix_sets.append(entries)
        if len(entry_sets) != len(values):
            min_prefix = min((len(entries) for entries in prefix_sets), default=0)
            if min_prefix <= 0:
                if len(
                    known_lengths := [
                        length for length in lengths if length is not None
                    ]
                ) == len(lengths):
                    return ("iter_len", min(known_lengths))
                return UNKNOWN_CONST
            known_lengths = [length for length in lengths if length is not None]
            if known_lengths and min(known_lengths) <= min_prefix:
                return (
                    "iter_static",
                    zip_entries(prefix_sets, min(known_lengths)),
                )
            tail_local_refs, tail_object_ids = zip_tail_facts(
                values, prefix_sets, min_prefix, env
            )
            return iter_prefix_const(
                zip_entries(prefix_sets, min_prefix),
                tail_local_ref_targets=tail_local_refs,
                tail_contained_object_ids=tail_object_ids,
                tail_child_facts_known=True,
            )
        return ("iter_static", zip_entries(entry_sets, None))

    def _static_zip_tail_child_facts(
        self: _IteratorValuesHost,
        values: list[AbstractValue],
        prefix_sets: list[tuple[AbstractValue, ...]],
        consumed_prefix_count: int,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]:
        child_facts = (
            # Cross-responsibility host contract.
            self._static_iterable_child_facts_after_prefix  # pyright: ignore[reportPrivateUsage]
        )
        local_refs: set[str] = set()
        object_ids: set[str] = set()
        for value, prefix_entries in zip(values, prefix_sets, strict=True):
            tail_local_refs, tail_object_ids = child_facts(
                value,
                prefix_entries,
                consumed_prefix_count,
                env,
            )
            local_refs.update(tail_local_refs)
            object_ids.update(tail_object_ids)
        return frozenset(local_refs), frozenset(object_ids)

    def _zip_result_child_facts(
        self: _IteratorValuesHost,
        values: list[AbstractValue],
        const_value: object,
        env: TypeEnv,
    ) -> tuple[frozenset[str], frozenset[str]]:
        local_refs = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        contained_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        tail_facts_fn = (
            # Cross-responsibility host contract.
            self._iter_prefix_tail_child_facts_from_const  # pyright: ignore[reportPrivateUsage]
        )
        iter_local_refs = (
            # Cross-responsibility host contract.
            self._iter_element_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        iter_contained_ids = (
            # Cross-responsibility host contract.
            self._iter_element_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(const_value, tuple):
            const_tuple = cast(tuple[object, ...], const_value)
            if len(const_tuple) not in {2, 4}:
                return frozenset(), frozenset()
            tag, entries = const_tuple[:2]
            if tag == "iter_static" and isinstance(entries, tuple):
                entries = cast(tuple[AbstractValue, ...], entries)
                return local_refs(entries, env), contained_ids(entries, env)
            if tag == "iter_prefix" and isinstance(entries, tuple):
                entries = cast(tuple[AbstractValue, ...], entries)
                tail_facts = tail_facts_fn(const_tuple)
                if tail_facts is not None:
                    tail_local_refs, tail_object_ids = tail_facts
                    return (
                        local_refs(entries, env) | tail_local_refs,
                        contained_ids(entries, env) | tail_object_ids,
                    )
                return (
                    local_refs(entries, env)
                    | frozenset(
                        target for value in values for target in iter_local_refs(value)
                    ),
                    contained_ids(entries, env)
                    | frozenset(
                        object_id
                        for value in values
                        for object_id in iter_contained_ids(value)
                    ),
                )
        return (
            frozenset(target for value in values for target in iter_local_refs(value)),
            frozenset(
                object_id for value in values for object_id in iter_contained_ids(value)
            ),
        )

    def _static_zip_entries(
        self: _IteratorValuesHost,
        entry_sets: list[tuple[AbstractValue, ...]],
        limit: int | None,
    ) -> tuple[AbstractValue, ...]:
        contained_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        tuple_const = (
            # Cross-responsibility host contract.
            self._tuple_const_from_values  # pyright: ignore[reportPrivateUsage]
        )
        groups = cast(
            Iterable[tuple[AbstractValue, ...]],
            zip(
                *(
                    entries[:limit] if limit is not None else entries
                    for entries in entry_sets
                )
            ),
        )
        zipped_entries = tuple(
            AbstractValue.of_type(
                f"tuple[{', '.join(entry.type_set.to_storage_type() for entry in group)}]",
                local_ref_targets=frozenset(
                    target for entry in group for target in entry.local_ref_targets
                ),
                contained_object_ids=contained_ids(group),
                const_value=tuple_const(group),
                origin="zip item",
            )
            for group in groups
        )
        return zipped_entries

    def _zip_lazy_iterator_effects(
        self: _IteratorValuesHost, values: list[AbstractValue]
    ) -> tuple[LazyIteratorEffect, ...]:
        iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        prefix_entries_fn = (
            # Cross-responsibility host contract.
            self._static_iterable_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        limit_effects = (
            # Cross-responsibility host contract.
            self._limit_lazy_iterator_effects  # pyright: ignore[reportPrivateUsage]
        )
        if not values:
            return ()
        lengths = [iterable_len(value) for value in values]
        known_lengths = [length for length in lengths if length is not None]
        if not known_lengths:
            return ()
        output_len = min(known_lengths)
        for value, length in zip(values, lengths, strict=True):
            if length is not None:
                continue
            prefix = prefix_entries_fn(value)
            if prefix is None or len(prefix) < output_len:
                return ()
        first_stop_index = next(
            index for index, length in enumerate(lengths) if length == output_len
        )
        effects: list[LazyIteratorEffect] = []
        for index, value in enumerate(values):
            current_length = lengths[index]
            include_next_batch_as_stop = index < first_stop_index and (
                current_length is None or current_length > output_len
            )
            effects.extend(
                limit_effects(
                    value.lazy_iterator_effects,
                    output_len,
                    include_stop_arg_groups=index == first_stop_index,
                    include_next_batch_as_stop=include_next_batch_as_stop,
                )
            )
        return tuple(effects)

    def _limit_lazy_iterator_effects(
        self: _IteratorValuesHost,
        effects: tuple[LazyIteratorEffect, ...],
        limit: int,
        *,
        include_stop_arg_groups: bool = False,
        include_next_batch_as_stop: bool = False,
    ) -> tuple[LazyIteratorEffect, ...]:
        if (
            limit <= 0
            and not include_stop_arg_groups
            and not include_next_batch_as_stop
        ):
            return ()
        limited: list[LazyIteratorEffect] = []
        for effect in effects:
            stop_arg_groups = effect.stop_arg_groups if include_stop_arg_groups else ()
            pending_arg_groups: tuple[tuple[AbstractValue, ...], ...] = ()
            if effect.arg_group_batches:
                batches = effect.arg_group_batches[:limit]
                arg_group_count = sum(len(batch) for batch in batches)
                if include_next_batch_as_stop and len(effect.arg_group_batches) > limit:
                    stop_arg_groups = tuple(effect.arg_group_batches[limit])
                elif (
                    include_next_batch_as_stop
                    and len(effect.arg_group_batches) <= limit
                ):
                    pending_arg_groups = cast(
                        tuple[tuple[AbstractValue, ...], ...], effect.pending_arg_groups
                    )
                limited.append(
                    replace(
                        effect,
                        arg_groups=effect.arg_groups[:arg_group_count],
                        arg_group_batches=batches,
                        pending_arg_groups=pending_arg_groups,
                        stop_arg_groups=stop_arg_groups,
                    )
                )
                continue
            if effect.arg_groups:
                if include_next_batch_as_stop and len(effect.arg_groups) > limit:
                    stop_arg_groups = (effect.arg_groups[limit],)
                limited.append(
                    replace(
                        effect,
                        arg_groups=effect.arg_groups[:limit],
                        stop_arg_groups=stop_arg_groups,
                    )
                )
                continue
            if include_next_batch_as_stop:
                pending_arg_groups = cast(
                    tuple[tuple[AbstractValue, ...], ...], effect.pending_arg_groups
                )
            limited.append(
                replace(
                    effect,
                    pending_arg_groups=pending_arg_groups,
                    stop_arg_groups=stop_arg_groups,
                )
            )
        return tuple(limited)

    def _static_iter_entries(
        self: _IteratorValuesHost, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        if not isinstance(value.const_value, tuple):
            return None
        const_tuple = cast(tuple[object, ...], value.const_value)
        if len(const_tuple) != 2:
            return None
        marker, entries = const_tuple
        if marker != "iter_static" or not isinstance(entries, tuple):
            return None
        entries_tuple = cast(tuple[object, ...], entries)
        if not all(isinstance(entry, AbstractValue) for entry in entries_tuple):
            return None
        return cast(tuple[AbstractValue, ...], entries_tuple)

    def _static_iter_prefix_entries(
        self: _IteratorValuesHost, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        if not isinstance(value.const_value, tuple):
            return None
        const_tuple = cast(tuple[object, ...], value.const_value)
        if len(const_tuple) not in {2, 4}:
            return None
        marker, entries = const_tuple[:2]
        if marker != "iter_prefix" or not isinstance(entries, tuple):
            return None
        entries_tuple = cast(tuple[object, ...], entries)
        if not all(isinstance(entry, AbstractValue) for entry in entries_tuple):
            return None
        return cast(tuple[AbstractValue, ...], entries_tuple)

    def _iter_prefix_const(
        self: _IteratorValuesHost,
        entries: Iterable[AbstractValue],
        *,
        # Immutable contract default value
        tail_local_ref_targets: frozenset[str] = frozenset(),  # pyright: ignore[reportCallInDefaultInitializer]
        # Immutable contract default value
        tail_contained_object_ids: frozenset[str] = frozenset(),  # pyright: ignore[reportCallInDefaultInitializer]
        tail_child_facts_known: bool = False,
    ) -> (
        tuple[str, tuple[AbstractValue, ...]]
        | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]
    ):
        prefix = tuple(entries)
        if (
            tail_child_facts_known
            or tail_local_ref_targets
            or tail_contained_object_ids
        ):
            return (
                "iter_prefix",
                prefix,
                tail_local_ref_targets,
                tail_contained_object_ids,
            )
        return ("iter_prefix", prefix)

    def _static_iter_prefix_tail_child_facts(
        self: _IteratorValuesHost,
        value: AbstractValue,
    ) -> tuple[frozenset[str], frozenset[str]] | None:
        tail_facts = (
            # Cross-responsibility host contract.
            self._iter_prefix_tail_child_facts_from_const  # pyright: ignore[reportPrivateUsage]
        )
        return tail_facts(value.const_value)

    def _iter_prefix_tail_child_facts_from_const(
        self: _IteratorValuesHost,
        const_value: object,
    ) -> tuple[frozenset[str], frozenset[str]] | None:
        if not isinstance(const_value, tuple):
            return None
        const_tuple = cast(tuple[object, ...], const_value)
        if len(const_tuple) != 4:
            return None
        marker, entries, local_ref_targets, contained_object_ids = const_tuple
        if marker != "iter_prefix" or not isinstance(entries, tuple):
            return None
        if not isinstance(local_ref_targets, frozenset) or not isinstance(
            contained_object_ids, frozenset
        ):
            return None
        return cast(frozenset[str], local_ref_targets), cast(
            frozenset[str], contained_object_ids
        )

    def _replace_iter_prefix_value(
        self: _IteratorValuesHost,
        iterator: AbstractValue,
        entries: Iterable[AbstractValue],
        *,
        lazy_iterator_effects: tuple[LazyIteratorEffect, ...] | None = None,
    ) -> AbstractValue:
        prefix = tuple(entries)
        prefix_tail_facts = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_const = (
            # Cross-responsibility host contract.
            self._iter_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        local_refs = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        contained_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        tail_facts = prefix_tail_facts(iterator)
        if tail_facts is None:
            tail_facts = (
                iterator.local_ref_targets,
                iterator.contained_object_ids,
            )
        tail_local_ref_targets, tail_contained_object_ids = tail_facts
        return replace(
            iterator,
            const_value=iter_prefix_const(
                prefix,
                tail_local_ref_targets=tail_local_ref_targets,
                tail_contained_object_ids=tail_contained_object_ids,
                tail_child_facts_known=True,
            ),
            local_ref_targets=local_refs(prefix) | tail_local_ref_targets,
            contained_object_ids=contained_ids(prefix) | tail_contained_object_ids,
            lazy_iterator_effects=iterator.lazy_iterator_effects
            if lazy_iterator_effects is None
            else lazy_iterator_effects,
        )

    def _static_iterable_prefix_entries(
        self: _IteratorValuesHost, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        iter_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        entries = iterable_entries(value)
        if entries is not None:
            return entries
        iter_prefix = iter_prefix_entries(value)
        if iter_prefix is not None:
            return iter_prefix
        return list_prefix_entries(value)

    def _static_iterable_prefix_tail_child_facts(
        self: _IteratorValuesHost,
        value: AbstractValue,
    ) -> tuple[frozenset[str], frozenset[str]] | None:
        iter_tail_facts = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_tail_facts = (
            # Cross-responsibility host contract.
            self._static_list_prefix_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        return iter_tail_facts(value) or list_tail_facts(value)
