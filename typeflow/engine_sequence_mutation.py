"""TypeFlow static sequence mutation responsibilities."""

from __future__ import annotations

__all__ = ["SequenceMutation"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import STATIC_SEARCH_MISSING
from typeflow.engine_helpers import (
    slice_const,
)
from typeflow.model import (
    Expr,
    SliceExpr,
)


class _ComparableConst(Protocol):
    def __lt__(self, other: object, /) -> bool: ...

    def __gt__(self, other: object, /) -> bool: ...


class _SequenceMutationHost(Protocol):
    """Minimal host collaboration contract required for static sequence mutation."""

    max_variant_members: int

    def _static_list_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_list_prefix_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_or_dynamic_sized_iterable_entries(
        self, source: AbstractValue, origin: str
    ) -> tuple[AbstractValue, ...] | None: ...

    def _slice_has_constant_bounds(self, expr: SliceExpr) -> bool: ...

    def _replace_static_container_facts(
        self,
        receiver_expr: Expr,
        receiver: AbstractValue,
        const_value: object,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> TypeEnv: ...

    def _type_sets_may_overlap(self, left: TypeSet, right: TypeSet) -> bool: ...

    def _list_prefix_const(
        self, entries: Iterable[AbstractValue]
    ) -> (
        tuple[str, tuple[AbstractValue, ...]]
        | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]
    ): ...

    def _infer_static_callable_item(
        self,
        callback: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        call_site: str | None = None,
    ) -> AbstractValue: ...

    def _check_orderable_candidates(
        self, name: str, candidates: tuple[AbstractValue, ...]
    ) -> None: ...

    def _static_list_prefix_search_result(
        self,
        name: str,
        prefix: tuple[AbstractValue, ...],
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None: ...

    def _list_prefix_search_bounds_within_prefix(
        self, prefix: tuple[AbstractValue, ...], bounds: tuple[int, ...]
    ) -> bool: ...

    def _static_sequence_search_result(
        self,
        name: str,
        entries: tuple[AbstractValue, ...] | None,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None: ...


class SequenceMutation:
    """Handle static slice, search, and mutation facts for lists/sequences."""

    def _static_list_slice_assignment(
        self: _SequenceMutationHost,
        receiver: AbstractValue,
        slice_expr: SliceExpr,
        value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_or_dynamic_sized_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_or_dynamic_sized_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_list_entries(receiver)
        replacement = static_or_dynamic_sized_iterable_entries(
            value, "list slice assignment"
        )
        if (
            entries is None
            or replacement is None
            or not slice_has_constant_bounds(slice_expr)
        ):
            return None
        start = slice_const(slice_expr.start)
        stop = slice_const(slice_expr.stop)
        step = slice_const(slice_expr.step)
        updated = list(entries)
        selection = slice(start, stop, step)
        if (
            step is not None
            and step != 1
            and len(updated[selection]) != len(replacement)
        ):
            return None
        updated[selection] = list(replacement)
        return tuple(updated)

    def _static_list_prefix_slice_assignment(
        self: _SequenceMutationHost,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
        value: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        static_or_dynamic_sized_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_or_dynamic_sized_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        replacement = static_or_dynamic_sized_iterable_entries(
            value, "list slice assignment"
        )
        if replacement is None or not slice_has_constant_bounds(slice_expr):
            return None
        start = slice_const(slice_expr.start)
        stop = slice_const(slice_expr.stop)
        step = slice_const(slice_expr.step)
        if (
            (start is not None and start < 0)
            or not isinstance(stop, int)
            or stop < 0
            or stop > len(prefix)
            or (step is not None and step <= 0)
        ):
            return None
        if isinstance(start, int) and start > len(prefix):
            return None
        selected_indices = tuple(range(len(prefix))[slice(start, stop, step)])
        if step is not None and step != 1 and len(selected_indices) != len(replacement):
            return None
        updated = list(prefix)
        updated[slice(start, stop, step)] = list(replacement)
        return tuple(updated)

    def _list_prefix_tail_slice_assignment_preserves_prefix(
        self: _SequenceMutationHost,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
    ) -> bool:
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if not slice_has_constant_bounds(slice_expr):
            return False
        start = slice_const(slice_expr.start)
        step = slice_const(slice_expr.step)
        return (
            isinstance(start, int)
            and start >= len(prefix)
            and (step is None or step > 0)
        )

    def _list_prefix_slice_assignment_safe_prefix_entries(
        self: _SequenceMutationHost,
        prefix: tuple[AbstractValue, ...],
        slice_expr: SliceExpr,
    ) -> tuple[AbstractValue, ...] | None:
        slice_has_constant_bounds = (
            # Cross-responsibility host contract.
            self._slice_has_constant_bounds  # pyright: ignore[reportPrivateUsage]
        )
        if not slice_has_constant_bounds(slice_expr):
            return None
        start = slice_const(slice_expr.start)
        step = slice_const(slice_expr.step)
        if start is None:
            start = 0
        if start < 0:
            start = max(0, len(prefix) + start)
        if start <= 0 or start >= len(prefix):
            return None
        if step is not None and step <= 0:
            return None
        return prefix[:start]

    def _clear_static_container_facts(
        self: _SequenceMutationHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        env: TypeEnv,
        extra_values: Iterable[AbstractValue] = (),
    ) -> TypeEnv:
        replace_static_container_facts = (
            # Cross-responsibility host contract.
            self._replace_static_container_facts  # pyright: ignore[reportPrivateUsage]
        )
        return replace_static_container_facts(
            receiver_expr, receiver, UNKNOWN_CONST, env, extra_values=extra_values
        )

    def _dynamic_static_list_pop_entries(
        self: _SequenceMutationHost, entries: tuple[AbstractValue, ...]
    ) -> tuple[AbstractValue, ...]:
        if not entries:
            return ()
        updated: list[AbstractValue] = []
        for position in range(len(entries) - 1):
            possible = AbstractValue.bottom()
            for removed in range(len(entries)):
                if position < removed:
                    source = position
                else:
                    source = position + 1
                possible = possible.join(
                    entries[source], max_members=self.max_variant_members
                )
            updated.append(possible)
        return tuple(updated)

    def _dynamic_static_list_insert_entries(
        self: _SequenceMutationHost,
        entries: tuple[AbstractValue, ...],
        item: AbstractValue,
    ) -> tuple[AbstractValue, ...]:
        updated: list[AbstractValue] = []
        for position in range(len(entries) + 1):
            possible = item
            if position < len(entries):
                possible = possible.join(
                    entries[position], max_members=self.max_variant_members
                )
            if position > 0:
                possible = possible.join(
                    entries[position - 1], max_members=self.max_variant_members
                )
            updated.append(possible)
        return tuple(updated)

    def _dynamic_list_prefix_insert_entries(
        self: _SequenceMutationHost,
        prefix: tuple[AbstractValue, ...],
        item: AbstractValue,
    ) -> tuple[AbstractValue, ...]:
        updated: list[AbstractValue] = []
        for position in range(len(prefix)):
            possible = item.join(prefix[position], max_members=self.max_variant_members)
            if position > 0:
                possible = possible.join(
                    prefix[position - 1], max_members=self.max_variant_members
                )
            updated.append(possible)
        return tuple(updated)

    def _dynamic_static_set_pop_entries(
        self: _SequenceMutationHost, entries: tuple[AbstractValue, ...]
    ) -> tuple[AbstractValue, ...]:
        if not entries:
            return ()
        possible = AbstractValue.bottom()
        for entry in entries:
            possible = possible.join(entry, max_members=self.max_variant_members)
        possible = replace(possible, const_value=UNKNOWN_CONST)
        return tuple(possible for _ in range(len(entries) - 1))

    def _normalize_list_insert_index(
        self: _SequenceMutationHost, index: int, length: int
    ) -> int:
        if index < 0:
            index += length
        if index < 0:
            return 0
        if index > length:
            return length
        return index

    def _static_list_remove_entries(
        self: _SequenceMutationHost,
        entries: tuple[AbstractValue, ...],
        target: AbstractValue,
    ) -> (
        tuple[AbstractValue, ...]
        | tuple[str, tuple[AbstractValue, ...]]
        | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]
        | None
    ):
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_const = (
            # Cross-responsibility host contract.
            self._list_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        if target.const_value is UNKNOWN_CONST:
            possible_match_indices = [
                index
                for index, entry in enumerate(entries)
                if type_sets_may_overlap(entry.type_set, target.type_set)
            ]
            if not possible_match_indices:
                return entries
            return list_prefix_const(entries[: possible_match_indices[0]])
        all_entries_known = True
        for index, entry in enumerate(entries):
            if entry.const_value is UNKNOWN_CONST:
                all_entries_known = False
                continue
            if entry.const_value == target.const_value:
                updated = list(entries)
                _ = updated.pop(index)
                return tuple(updated)
        if all_entries_known:
            return entries
        return None

    def _static_list_sort_entries(
        self: _SequenceMutationHost,
        entries: tuple[AbstractValue, ...],
        *,
        reverse: bool = False,
    ) -> tuple[AbstractValue, ...] | None:
        if any(entry.const_value is UNKNOWN_CONST for entry in entries):
            return None
        try:
            return tuple(
                sorted(
                    entries,
                    key=lambda entry: cast(_ComparableConst, entry.const_value),
                    reverse=reverse,
                )
            )
        except TypeError:
            return None

    def _static_list_sort_entries_by_key(
        self: _SequenceMutationHost,
        entries: tuple[AbstractValue, ...],
        key: AbstractValue,
        env: TypeEnv,
        *,
        reverse: bool = False,
        call_site: str | None = None,
    ) -> tuple[AbstractValue, ...] | None:
        infer_static_callable_item = (
            # Cross-responsibility host contract.
            self._infer_static_callable_item  # pyright: ignore[reportPrivateUsage]
        )
        check_orderable_candidates = (
            # Cross-responsibility host contract.
            self._check_orderable_candidates  # pyright: ignore[reportPrivateUsage]
        )
        keyed_entries: list[tuple[AbstractValue, AbstractValue]] = []
        for index, entry in enumerate(entries):
            key_value = infer_static_callable_item(
                key,
                [entry],
                env,
                call_site=f"{call_site or 'sort'}:key{index}",
            )
            if key_value.const_value is UNKNOWN_CONST:
                return None
            keyed_entries.append((key_value, entry))
        check_orderable_candidates("sort key", tuple(key for key, _ in keyed_entries))
        try:
            return tuple(
                entry
                for _, entry in sorted(
                    keyed_entries,
                    key=lambda item: cast(_ComparableConst, item[0].const_value),
                    reverse=reverse,
                )
            )
        except TypeError:
            return None

    def _static_list_search_result(
        self: _SequenceMutationHost,
        name: str,
        receiver: AbstractValue,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_sequence_search_result = (
            # Cross-responsibility host contract.
            self._static_sequence_search_result  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_search_result = (
            # Cross-responsibility host contract.
            self._static_list_prefix_search_result  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_list_entries(receiver)
        if entries is not None:
            return static_sequence_search_result(name, entries, target, bounds)
        prefix = static_list_prefix_entries(receiver)
        if prefix is None:
            return None
        return static_list_prefix_search_result(name, prefix, target, bounds)

    def _static_list_prefix_search_result(
        self: _SequenceMutationHost,
        name: str,
        prefix: tuple[AbstractValue, ...],
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        list_prefix_search_bounds_within_prefix = (
            # Cross-responsibility host contract.
            self._list_prefix_search_bounds_within_prefix  # pyright: ignore[reportPrivateUsage]
        )
        static_sequence_search_result = (
            # Cross-responsibility host contract.
            self._static_sequence_search_result  # pyright: ignore[reportPrivateUsage]
        )
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if name != "index":
            return None
        if any(bound < 0 for bound in bounds):
            return None
        if list_prefix_search_bounds_within_prefix(prefix, bounds):
            return static_sequence_search_result(name, prefix, target, bounds)
        if target.const_value is UNKNOWN_CONST:
            return None
        indices = tuple(range(len(prefix)))
        if bounds:
            start = bounds[0]
            stop = bounds[1] if len(bounds) > 1 else None
            indices = indices[slice(start, stop)]
        possible_prior_match = False
        for index in indices:
            entry = prefix[index]
            if entry.const_value is not UNKNOWN_CONST:
                if entry.const_value == target.const_value:
                    return None if possible_prior_match else index
                continue
            if type_sets_may_overlap(entry.type_set, target.type_set):
                possible_prior_match = True
        return None

    def _list_prefix_search_bounds_within_prefix(
        self: _SequenceMutationHost,
        prefix: tuple[AbstractValue, ...],
        bounds: tuple[int, ...],
    ) -> bool:
        if len(bounds) < 2:
            return False
        start, stop = bounds[:2]
        return start >= 0 and stop >= 0 and stop <= len(prefix)

    def _static_sequence_search_result(
        self: _SequenceMutationHost,
        name: str,
        entries: tuple[AbstractValue, ...] | None,
        target: AbstractValue,
        bounds: tuple[int, ...] = (),
    ) -> int | object | None:
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if entries is None:
            return None
        indices = tuple(range(len(entries)))
        if name == "index" and bounds:
            start = bounds[0]
            stop = bounds[1] if len(bounds) > 1 else None
            indices = indices[slice(start, stop)]
        if target.const_value is UNKNOWN_CONST:
            possible_match = any(
                type_sets_may_overlap(entries[index].type_set, target.type_set)
                for index in indices
            )
            if possible_match:
                return None
            return 0 if name == "count" else STATIC_SEARCH_MISSING
        matches = [
            index
            for index in indices
            for entry in (entries[index],)
            if entry.const_value is not UNKNOWN_CONST
            and entry.const_value == target.const_value
        ]
        if name == "index":
            possible_prior_match = False
            for index in indices:
                entry = entries[index]
                if entry.const_value is not UNKNOWN_CONST:
                    if entry.const_value == target.const_value:
                        return None if possible_prior_match else index
                    continue
                if type_sets_may_overlap(entry.type_set, target.type_set):
                    possible_prior_match = True
            return None if possible_prior_match else STATIC_SEARCH_MISSING
        if name == "count":
            for index in indices:
                entry = entries[index]
                if entry.const_value is UNKNOWN_CONST and type_sets_may_overlap(
                    entry.type_set, target.type_set
                ):
                    return None
            return len(matches)
        return None

    def _static_sequence_missing_search_message(
        self: _SequenceMutationHost, receiver_name: str, target: AbstractValue
    ) -> str:
        if target.const_value is UNKNOWN_CONST:
            return (
                f"{receiver_name}.index missing value type {target.type_set.to_storage_type()} "
                f"in static {receiver_name}"
            )
        return f"{receiver_name}.index missing static value {target.const_value!r}"
