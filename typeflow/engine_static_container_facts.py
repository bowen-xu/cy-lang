"""TypeFlow static container fact responsibilities."""

from __future__ import annotations

__all__ = ["StaticContainerFacts"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_constants import STATIC_SEARCH_MISSING
from typeflow.engine_helpers import (
    dynamic_dict_key_type_set,
    dynamic_dict_marker_static_key,
    dynamic_dict_remove_key_marker,
    is_dynamic_dict_key_marker,
    is_dynamic_dict_remove_key_marker,
    is_static_dict_key,
    normalize_static_dict_entries,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import Expr
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _StaticContainerFactsHost(Protocol):
    """Minimal host collaboration contract required for static iterable/dict/range facts."""

    max_static_iter_entries: int
    max_variant_members: int

    def _values_local_ref_targets(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _values_contained_object_ids(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _static_iterable_prefix_tail_child_facts(
        self, value: AbstractValue
    ) -> tuple[frozenset[str], frozenset[str]] | None: ...

    def _iter_element_local_ref_targets(
        self, iterable: AbstractValue
    ) -> frozenset[str]: ...

    def _iter_element_contained_object_ids(
        self, iterable: AbstractValue
    ) -> frozenset[str]: ...

    def _static_len_value(self, value: AbstractValue, typ: TypeKey) -> int | None: ...

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer expression values for static container facts analysis."""

        ...

    def _static_iter_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_list_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_tuple_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _tuple_runtime_const(self, receiver: AbstractValue) -> object: ...

    def _static_dict_entries(
        self, receiver: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _tuple_const_from_values(self, values: Iterable[AbstractValue]) -> object: ...

    def _type_sets_may_overlap(self, left: TypeSet, right: TypeSet) -> bool: ...

    def _type_set_assignable_to(self, actual: TypeSet, expected: str) -> bool: ...

    def _dispatch_classes_for_type(self, typ: TypeKey) -> tuple[object, ...]: ...

    def _lookup_method(self, class_def: object, method_name: str) -> object | None: ...

    def _narrow_args_for_params(
        self, function: object, args: list[AbstractValue]
    ) -> list[AbstractValue] | None: ...

    def _solve_method_summary(
        self,
        class_def: object,
        method: object,
        receiver: AbstractValue,
        args: list[AbstractValue],
    ) -> AbstractValue: ...

    def _static_iterable_child_facts_after_prefix(
        self: _StaticContainerFactsHost,
        value: AbstractValue,
        prefix_entries: tuple[AbstractValue, ...],
        consumed_prefix_count: int,
        env: TypeEnv | None = None,
    ) -> tuple[frozenset[str], frozenset[str]]: ...

    def _static_iterable_len(self, value: AbstractValue) -> int | None: ...

    def _static_iterable_nonempty(self, expr: Expr, env: TypeEnv) -> bool | None: ...

    def _static_iterable_entries(
        self, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_dict_entry_key_value(
        self, key: object, key_storage_type: str, *, origin: str
    ) -> AbstractValue: ...

    def _static_dict_entries_have_dynamic_remove_marker(
        self, entries: tuple[tuple[object, AbstractValue], ...]
    ) -> bool: ...

    def _static_dict_remove_marker_may_affect_entry(
        self, marker_key: object, entry_key: object
    ) -> bool: ...

    def _static_dict_remove_marker_may_affect_any_entry(
        self, marker_key: object, entries: tuple[tuple[object, AbstractValue], ...]
    ) -> bool: ...

    def _static_dict_entry_may_be_absent_from_remove_markers(
        self, entry_key: object, entries: tuple[tuple[object, AbstractValue], ...]
    ) -> bool: ...

    def _static_dict_popitem_updated_entries(
        self, entries: tuple[tuple[object, AbstractValue], ...]
    ) -> tuple[tuple[object, AbstractValue], ...]: ...

    def _apply_static_dict_update_entries(
        self,
        target_entries: tuple[tuple[object, AbstractValue], ...],
        update_entries: tuple[tuple[object, AbstractValue], ...],
    ) -> tuple[tuple[object, AbstractValue], ...]: ...

    def _static_entries_within_limit(
        self, entries: tuple[object, ...] | None
    ) -> bool: ...

    def _static_range_const(self, args: list[AbstractValue]) -> object: ...

    def _static_range_bounds(
        self, value: AbstractValue
    ) -> tuple[int, int, int] | None: ...

    def _static_range_search_result(
        self, name: str, bounds: tuple[int, int, int], target: AbstractValue
    ) -> int | object | None: ...

    def _static_dict_view_entries(
        self, value: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...


def _static_tuple_iterable_entries(
    host: _StaticContainerFactsHost,
    value: AbstractValue,
    typ: TypeKey,
) -> tuple[AbstractValue, ...] | None:
    """Project static tuple or runtime tuple constants into iterable elements."""

    static_tuple_entries = (
        # Cross-responsibility
        host._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
    )
    static_entries_within_limit = (
        # Cross-responsibility
        host._static_entries_within_limit  # pyright: ignore[reportPrivateUsage]
    )
    tuple_runtime_const = (
        # Cross-responsibility
        host._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
    )
    entries = static_tuple_entries(value)
    if entries is not None:
        return entries if static_entries_within_limit(entries) else None
    runtime_const = tuple_runtime_const(value)
    runtime_tuple = (
        cast(tuple[object, ...], runtime_const)
        if isinstance(runtime_const, tuple)
        else ()
    )
    if (
        len(runtime_tuple) != len(typ.args)
        or len(runtime_tuple) > host.max_static_iter_entries
    ):
        return None
    return tuple(
        AbstractValue.of_type(str(arg_type), const_value=item, origin="tuple iter item")
        for arg_type, item in zip(typ.args, runtime_tuple, strict=True)
    )


def _static_dict_iterable_entries(
    host: _StaticContainerFactsHost,
    value: AbstractValue,
    typ: TypeKey,
) -> tuple[AbstractValue, ...] | None:
    """Project static dict and its key/value/item views into iterable elements."""

    static_dict_entries = (
        # Cross-responsibility
        host._static_dict_entries  # pyright: ignore[reportPrivateUsage]
    )
    static_dict_view_entries = (
        # Cross-responsibility
        host._static_dict_view_entries  # pyright: ignore[reportPrivateUsage]
    )
    static_dict_entries_have_dynamic_remove_marker = (
        # Cross-responsibility
        host._static_dict_entries_have_dynamic_remove_marker  # pyright: ignore[reportPrivateUsage]
    )
    static_entries_within_limit = (
        # Cross-responsibility
        host._static_entries_within_limit  # pyright: ignore[reportPrivateUsage]
    )
    static_dict_entry_key_value = (
        # Cross-responsibility
        host._static_dict_entry_key_value  # pyright: ignore[reportPrivateUsage]
    )
    tuple_const_from_values = (
        # Cross-responsibility
        host._tuple_const_from_values  # pyright: ignore[reportPrivateUsage]
    )
    if typ.kind == TypeKind.DICT:
        entries = static_dict_entries(value)
        if (
            entries is None
            or static_dict_entries_have_dynamic_remove_marker(entries)
            or not static_entries_within_limit(entries)
        ):
            return None
        key_type = str(typ.args[0])
        return tuple(
            static_dict_entry_key_value(key, key_type, origin="dict iter key")
            for key, _ in entries
        )

    entries = static_dict_view_entries(value)
    if (
        entries is None
        or static_dict_entries_have_dynamic_remove_marker(entries)
        or not static_entries_within_limit(entries)
    ):
        return None
    if typ.kind == TypeKind.DICT_KEYS:
        key_type = str(typ.args[0])
        return tuple(
            static_dict_entry_key_value(key, key_type, origin="dict keys iter item")
            for key, _ in entries
        )
    if typ.kind == TypeKind.DICT_VALUES:
        return tuple(item for _, item in entries)
    key_type = str(typ.args[0])
    value_type = str(typ.args[1])
    return tuple(
        AbstractValue.of_type(
            f"tuple[{key_type}, {value_type}]",
            local_ref_targets=item.local_ref_targets,
            contained_object_ids=item.object_ids | item.contained_object_ids,
            const_value=tuple_const_from_values(
                (
                    static_dict_entry_key_value(key, key_type, origin="dict item key"),
                    item,
                )
            ),
            origin="dict items iter item",
        )
        for key, item in entries
    )


def _static_range_iterable_entries(
    host: _StaticContainerFactsHost, value: AbstractValue
) -> tuple[AbstractValue, ...] | None:
    """Project static range bounds into finite integer iterable elements."""

    static_range_bounds = (
        # Cross-responsibility
        host._static_range_bounds  # pyright: ignore[reportPrivateUsage]
    )
    bounds = static_range_bounds(value)
    if bounds is None:
        return None
    values = range(*bounds)
    if len(values) > host.max_static_iter_entries:
        return None
    return tuple(
        AbstractValue.of_type("int64", const_value=item, origin="range iter item")
        for item in values
    )


class StaticContainerFacts:
    """Compute static iterable/dict/range/sequence facts."""

    def _static_iterable_child_facts_after_prefix(
        self: _StaticContainerFactsHost,
        value: AbstractValue,
        prefix_entries: tuple[AbstractValue, ...],
        consumed_prefix_count: int,
        env: TypeEnv | None = None,
    ) -> tuple[frozenset[str], frozenset[str]]:
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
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
        tail_entries = prefix_entries[consumed_prefix_count:]
        local_refs = set(values_local_ref_targets(tail_entries, env))
        object_ids = set(values_contained_object_ids(tail_entries, env))
        if static_iterable_entries(value) is not None:
            return frozenset(local_refs), frozenset(object_ids)
        tail_facts = static_iterable_prefix_tail_child_facts(value)
        if tail_facts is None:
            tail_facts = (
                iter_element_local_ref_targets(value),
                iter_element_contained_object_ids(value),
            )
        tail_local_refs, tail_object_ids = tail_facts
        local_refs.update(tail_local_refs)
        object_ids.update(tail_object_ids)
        return frozenset(local_refs), frozenset(object_ids)

    def _static_iterable_len(
        self: _StaticContainerFactsHost, value: AbstractValue
    ) -> int | None:
        static_len_value = (
            # Cross-responsibility host contract.
            self._static_len_value  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top or value.type_set.is_bottom:
            return None
        lengths: list[int] = []
        for typ in value.type_set.members:
            length = static_len_value(value, typ)
            if length is None:
                return None
            lengths.append(length)
        if not lengths or len(set(lengths)) != 1:
            return None
        return lengths[0]

    def _static_iterable_nonempty(
        self: _StaticContainerFactsHost, expr: Expr, env: TypeEnv
    ) -> bool | None:
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        value = self.infer_expr(expr, env)
        length = static_iterable_len(value)
        if length is None:
            return None
        return length > 0

    def _static_iterable_entries(
        self: _StaticContainerFactsHost, value: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_entries_within_limit = (
            # Cross-responsibility host contract.
            self._static_entries_within_limit  # pyright: ignore[reportPrivateUsage]
        )
        if (
            value.type_set.is_top
            or value.type_set.is_bottom
            or len(value.type_set.members) != 1
        ):
            return None
        typ = next(iter(value.type_set.members))
        if typ.kind == TypeKind.ITER:
            return static_iter_entries(value)
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY}:
            entries = static_list_entries(value)
            return entries if static_entries_within_limit(entries) else None
        if typ.kind == TypeKind.TUPLE:
            return _static_tuple_iterable_entries(self, value, typ)
        if typ.kind in {
            TypeKind.DICT,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
        }:
            return _static_dict_iterable_entries(self, value, typ)
        if typ == parse_type("range"):
            return _static_range_iterable_entries(self, value)
        return None

    def _static_dict_entry_key_value(
        self: _StaticContainerFactsHost,
        key: object,
        key_storage_type: str,
        *,
        origin: str,
    ) -> AbstractValue:
        if is_dynamic_dict_key_marker(key):
            key_set = dynamic_dict_key_type_set(key)
            if key_set.is_top or key_set.is_bottom:
                key_set = TypeSet.from_iterable(
                    type_members_from_storage_type(key_storage_type)
                )
            return AbstractValue.from_type_set(
                key_set, storage_type=key_storage_type, origin=origin
            )
        return AbstractValue.of_type(key_storage_type, const_value=key, origin=origin)

    def _static_dict_entries_have_dynamic_remove_marker(
        self: _StaticContainerFactsHost,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool:
        return any(is_dynamic_dict_remove_key_marker(key) for key, _ in entries)

    def _static_dict_remove_marker_may_affect_entry(
        self: _StaticContainerFactsHost, marker_key: object, entry_key: object
    ) -> bool:
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if not is_dynamic_dict_remove_key_marker(marker_key):
            return False
        marker_static_key = dynamic_dict_marker_static_key(marker_key)
        if marker_static_key is not UNKNOWN_CONST:
            marker_type = TypeSet.of(literal_type(marker_static_key))
            if is_dynamic_dict_key_marker(entry_key):
                return type_sets_may_overlap(
                    dynamic_dict_key_type_set(entry_key), marker_type
                )
            return entry_key == marker_static_key
        entry_type = (
            dynamic_dict_key_type_set(entry_key)
            if is_dynamic_dict_key_marker(entry_key)
            else TypeSet.of(literal_type(entry_key))
        )
        return type_sets_may_overlap(dynamic_dict_key_type_set(marker_key), entry_type)

    def _static_dict_remove_marker_may_affect_any_entry(
        self: _StaticContainerFactsHost,
        marker_key: object,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool:
        static_dict_remove_marker_may_affect_entry = (
            # Cross-responsibility
            self._static_dict_remove_marker_may_affect_entry  # pyright: ignore[reportPrivateUsage]
        )
        return any(
            not is_dynamic_dict_remove_key_marker(entry_key)
            and static_dict_remove_marker_may_affect_entry(marker_key, entry_key)
            for entry_key, _ in entries
        )

    def _static_dict_entry_may_be_absent_from_remove_markers(
        self: _StaticContainerFactsHost,
        entry_key: object,
        remove_entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool:
        static_dict_remove_marker_may_affect_entry = (
            # Cross-responsibility
            self._static_dict_remove_marker_may_affect_entry  # pyright: ignore[reportPrivateUsage]
        )
        return any(
            static_dict_remove_marker_may_affect_entry(marker_key, entry_key)
            for marker_key, _ in remove_entries
        )

    def _static_dict_popitem_updated_entries(
        self: _StaticContainerFactsHost,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> tuple[tuple[object, AbstractValue], ...]:
        static_dict_remove_marker_may_affect_any_entry = (
            # Cross-responsibility
            self._static_dict_remove_marker_may_affect_any_entry  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_entry_may_be_absent_from_remove_markers = (
            # Cross-responsibility
            self._static_dict_entry_may_be_absent_from_remove_markers  # pyright: ignore[reportPrivateUsage]
        )
        if not entries:
            return entries
        trailing_start = len(entries)
        while trailing_start > 0 and is_dynamic_dict_remove_key_marker(
            entries[trailing_start - 1][0]
        ):
            trailing_start -= 1
        if trailing_start == len(entries):
            return entries[:-1]
        base_entries = entries[:trailing_start]
        trailing_remove_entries = entries[trailing_start:]
        if not base_entries:
            return ()

        updated_base = base_entries[:-1]
        retained_remove_entries = tuple(
            (marker_key, marker_value)
            for marker_key, marker_value in trailing_remove_entries
            if static_dict_remove_marker_may_affect_any_entry(marker_key, updated_base)
        )

        maybe_popped_entries: list[tuple[object, AbstractValue]] = []
        later_entries_may_be_absent = (
            static_dict_entry_may_be_absent_from_remove_markers(
                base_entries[-1][0],
                trailing_remove_entries,
            )
        )
        for entry_key, entry_value in reversed(updated_base):
            if not later_entries_may_be_absent:
                break
            if not is_dynamic_dict_key_marker(entry_key) and is_static_dict_key(
                entry_key
            ):
                maybe_popped_entries.append(
                    (
                        dynamic_dict_remove_key_marker(entry_value, entry_key),
                        entry_value,
                    )
                )
            later_entries_may_be_absent = (
                static_dict_entry_may_be_absent_from_remove_markers(
                    entry_key,
                    trailing_remove_entries,
                )
            )

        return normalize_static_dict_entries(
            (*updated_base, *retained_remove_entries, *reversed(maybe_popped_entries))
        )

    def _apply_static_dict_update_entries(
        self: _StaticContainerFactsHost,
        target_entries: tuple[tuple[object, AbstractValue], ...],
        update_entries: tuple[tuple[object, AbstractValue], ...],
    ) -> tuple[tuple[object, AbstractValue], ...]:
        static_dict_entries_have_dynamic_remove_marker = (
            # Cross-responsibility
            self._static_dict_entries_have_dynamic_remove_marker  # pyright: ignore[reportPrivateUsage]
        )
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if not static_dict_entries_have_dynamic_remove_marker(update_entries):
            updated = target_entries
            for update_key, update_value in update_entries:
                if is_dynamic_dict_key_marker(update_key):
                    updated = normalize_static_dict_entries(
                        (*updated, (update_key, update_value))
                    )
                    continue
                updated = tuple(
                    (key, item) for key, item in updated if key != update_key
                )
                updated = (*updated, (update_key, update_value))
            return updated

        updated = target_entries
        remove_types = tuple(
            dynamic_dict_key_type_set(key)
            for key, _ in update_entries
            if is_dynamic_dict_remove_key_marker(key)
        )
        dynamic_possible_writes: list[tuple[object, AbstractValue]] = []
        for update_key, update_value in update_entries:
            if is_dynamic_dict_remove_key_marker(update_key):
                continue
            if is_dynamic_dict_key_marker(update_key):
                updated = normalize_static_dict_entries(
                    (*updated, (update_key, update_value))
                )
                continue
            update_key_type = TypeSet.of(literal_type(update_key))
            maybe_absent = any(
                type_sets_may_overlap(update_key_type, remove_type)
                for remove_type in remove_types
            )
            if not maybe_absent:
                updated = tuple(
                    (key, item) for key, item in updated if key != update_key
                )
                updated = (*updated, (update_key, update_value))
                continue
            existing_value = None
            for key, item in reversed(updated):
                if key == update_key:
                    existing_value = item
                    break
            if existing_value is not None:
                joined = existing_value.join(
                    update_value, max_members=self.max_variant_members
                )
                updated = tuple(
                    (key, item) for key, item in updated if key != update_key
                )
                updated = (
                    *updated,
                    (
                        update_key,
                        joined.with_type_set(
                            joined.type_set, origin="dict.update maybe overwrite value"
                        ),
                    ),
                )
            else:
                updated = (*updated, (update_key, update_value))
                updated = normalize_static_dict_entries(
                    (
                        *updated,
                        (
                            dynamic_dict_remove_key_marker(
                                AbstractValue.of_type(
                                    literal_type(update_key),
                                    origin="dict.update maybe source key",
                                ),
                                static_key=update_key,
                            ),
                            update_value,
                        ),
                    )
                )
        if dynamic_possible_writes:
            updated = normalize_static_dict_entries(
                (*updated, *dynamic_possible_writes)
            )
        return updated

    def _static_entries_within_limit(
        self: _StaticContainerFactsHost, entries: tuple[object, ...] | None
    ) -> bool:
        return entries is not None and len(entries) <= self.max_static_iter_entries

    def _static_range_const(
        self: _StaticContainerFactsHost, args: list[AbstractValue]
    ) -> object:
        if not all(
            isinstance(arg.const_value, int) and not isinstance(arg.const_value, bool)
            for arg in args
        ):
            return UNKNOWN_CONST
        if len(args) == 1:
            bounds = (0, args[0].const_value, 1)
        elif len(args) == 2:
            bounds = (args[0].const_value, args[1].const_value, 1)
        else:
            bounds = (args[0].const_value, args[1].const_value, args[2].const_value)
        if bounds[2] == 0:
            return UNKNOWN_CONST
        return ("range", *bounds)

    def _static_range_bounds(
        self: _StaticContainerFactsHost, value: AbstractValue
    ) -> tuple[int, int, int] | None:
        if not isinstance(value.const_value, tuple):
            return None
        range_values = cast(tuple[object, ...], value.const_value)
        if len(range_values) != 4:
            return None
        marker, start, stop, step = range_values
        if marker != "range":
            return None
        if not all(
            isinstance(item, int) and not isinstance(item, bool)
            for item in (start, stop, step)
        ):
            return None
        if step == 0:
            return None
        return cast(tuple[int, int, int], (start, stop, step))

    def _static_range_search_result(
        self: _StaticContainerFactsHost,
        name: str,
        receiver: AbstractValue,
        target: AbstractValue,
    ) -> int | object | None:
        static_range_bounds = (
            # Cross-responsibility host contract.
            self._static_range_bounds  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        bounds = static_range_bounds(receiver)
        if bounds is None:
            return None
        if target.const_value is UNKNOWN_CONST:
            if not type_set_assignable_to(target.type_set, "int64"):
                return None
            empty = len(range(*bounds)) == 0
            if not empty:
                return None
            return 0 if name == "count" else STATIC_SEARCH_MISSING
        if not isinstance(target.const_value, int) or isinstance(
            target.const_value, bool
        ):
            return None
        value = target.const_value
        if value not in range(*bounds):
            return 0 if name == "count" else STATIC_SEARCH_MISSING
        if name == "count":
            return 1
        if name == "index":
            start, _, step = bounds
            return (value - start) // step
        return None

    def _static_dict_view_entries(
        self: _StaticContainerFactsHost, value: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        if not isinstance(value.const_value, tuple):
            return None
        view_values = cast(tuple[object, ...], value.const_value)
        if len(view_values) != 3:
            return None
        marker, _, entries = view_values
        if marker != "dict_view" or not isinstance(entries, tuple):
            return None
        entry_values = cast(tuple[tuple[object, AbstractValue], ...], entries)
        pseudo_dict = replace(value, const_value=entry_values)
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        return static_dict_entries(pseudo_dict)

    def _infer_sequence_len(
        self: _StaticContainerFactsHost, receiver: AbstractValue, receiver_type: TypeKey
    ) -> AbstractValue | None:
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method = (
            # Cross-responsibility host contract.
            self._lookup_method  # pyright: ignore[reportPrivateUsage]
        )
        narrow_args_for_params = (
            # Cross-responsibility host contract.
            self._narrow_args_for_params  # pyright: ignore[reportPrivateUsage]
        )
        solve_method_summary = (
            # Cross-responsibility host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        result = AbstractValue.bottom()
        matched = False
        narrowed_receiver = receiver.with_type_set(
            TypeSet.of(receiver_type), origin="sequence __len__ receiver"
        )
        for class_def in dispatch_classes_for_type(receiver_type):
            method = lookup_method(class_def, "__len__")
            if method is None:
                continue
            narrowed = narrow_args_for_params(method, [narrowed_receiver])
            if narrowed is None:
                continue
            matched = True
            length = solve_method_summary(class_def, method, narrowed[0], [])
            if not type_set_assignable_to(length.type_set, "int64"):
                raise TypeFlowError(
                    f"sequence __len__ must return int64, got {length.type_set.to_storage_type()}"
                )
            result = result.join(length, max_members=self.max_variant_members)
        return result if matched else None
