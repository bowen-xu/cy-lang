"""TypeFlow static membership result responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, cast

__all__ = ["StaticMembership"]

from dataclasses import replace

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeSet,
    literal_type,
)
from typeflow.engine_helpers import (
    dynamic_dict_key_type_set,
    dynamic_dict_marker_static_key,
    is_dynamic_dict_key_marker,
    is_dynamic_dict_remove_key_marker,
    is_static_dict_key,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _StaticMembershipHost(Protocol):
    """Minimal host collaboration contract required for static membership result analysis."""

    max_variant_members: int
    _static_tuple_search_entries: Callable[
        [AbstractValue, TypeKey], tuple[AbstractValue, ...] | None
    ]
    _tuple_runtime_const: Callable[[AbstractValue], object]
    _static_list_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _static_list_prefix_entries: Callable[
        [AbstractValue], tuple[AbstractValue, ...] | None
    ]
    _static_set_entries_value_present: Callable[..., bool | None]
    _static_dict_entries: Callable[
        [AbstractValue], tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_dict_dynamic_key_cannot_match: Callable[..., bool]
    _static_dict_key_present: Callable[..., bool | None]
    _static_dict_view_entries: Callable[
        [AbstractValue], tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_dict_dynamic_value_cannot_match: Callable[..., bool]
    _static_range_bounds: Callable[[AbstractValue], tuple[int, int, int] | None]
    _static_iter_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _static_iter_prefix_entries: Callable[
        [AbstractValue], tuple[AbstractValue, ...] | None
    ]
    _dynamic_entries_from_sized_iterable: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _type_sets_may_overlap: Callable[[TypeSet, TypeSet], bool]
    _static_tuple_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]

    def _static_sequence_membership_result(
        self,
        item: AbstractValue,
        container: AbstractValue,
        container_type: TypeKey,
    ) -> bool | None: ...

    def _static_dict_membership_result(
        self,
        item: AbstractValue,
        container: AbstractValue,
        container_type: TypeKey,
    ) -> bool | None: ...

    def _static_iter_membership_result(
        self, item: AbstractValue, container: AbstractValue
    ) -> bool | None: ...

    def _static_entries_membership_result(
        self, item: AbstractValue, entries: tuple[AbstractValue, ...]
    ) -> bool | None: ...

    def _static_entries_contain_type_objects(
        self, entries: tuple[AbstractValue, ...]
    ) -> bool: ...

    def _static_dict_items_membership_result(
        self,
        item: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool | None: ...

    def _static_dict_values_membership_result(
        self,
        item: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool | None: ...

    def _static_dict_static_key_item_membership_result(
        self,
        entries: tuple[tuple[object, AbstractValue], ...],
        key_value: AbstractValue,
        value_value: AbstractValue,
    ) -> bool | None: ...

    def _dict_item_value_definitely_matches(
        self, value: AbstractValue, value_value: AbstractValue
    ) -> bool: ...

    def _dict_item_value_may_match(
        self, value: AbstractValue, value_value: AbstractValue
    ) -> bool: ...

    def _dynamic_tuple_pair_membership_parts(
        self, item: AbstractValue
    ) -> tuple[AbstractValue, AbstractValue] | None: ...


class StaticMembership:
    """Compute the deterministic result for tuple/dict/static-entry membership."""

    def _static_sequence_membership_result(
        self: _StaticMembershipHost,
        item: AbstractValue,
        container: AbstractValue,
        container_type: TypeKey,
    ) -> bool | None:
        """Compute static membership for tuple/list/array/set."""
        static_tuple_search_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_search_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        static_entries_contain_type_objects = (
            # Cross-responsibility host contract.
            self._static_entries_contain_type_objects  # pyright: ignore[reportPrivateUsage]
        )
        static_entries_membership_result = (
            # Cross-responsibility host contract.
            self._static_entries_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_set_entries_value_present = (
            # Cross-responsibility host contract.
            self._static_set_entries_value_present  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        if container_type.kind == TypeKind.TUPLE:
            entries = static_tuple_search_entries(container, container_type)
            if entries is None:
                runtime_const = tuple_runtime_const(container)
                if not isinstance(runtime_const, tuple):
                    return None
                runtime_tuple = cast(tuple[object, ...], runtime_const)
                entries = tuple(
                    AbstractValue.of_type(
                        str(element_type),
                        const_value=value,
                        origin="tuple membership item",
                    )
                    for element_type, value in zip(
                        container_type.args, runtime_tuple, strict=True
                    )
                )
            if (
                item.const_value is UNKNOWN_CONST
                and static_entries_contain_type_objects(entries)
            ):
                return None
            return static_entries_membership_result(item, entries)
        entries = static_list_entries(container)
        if container_type.kind == TypeKind.SET:
            if entries is None:
                return None
            if (
                item.const_value is UNKNOWN_CONST
                and static_entries_contain_type_objects(entries)
            ):
                return None
            return static_set_entries_value_present(entries, item)
        if entries is None:
            prefix = static_list_prefix_entries(container)
            if prefix is None:
                return None
            if (
                item.const_value is UNKNOWN_CONST
                and static_entries_contain_type_objects(prefix)
            ):
                return None
            return (
                True if static_entries_membership_result(item, prefix) is True else None
            )
        if item.const_value is UNKNOWN_CONST and static_entries_contain_type_objects(
            entries
        ):
            return None
        return static_entries_membership_result(item, entries)

    def _static_dict_membership_result(
        self: _StaticMembershipHost,
        item: AbstractValue,
        container: AbstractValue,
        container_type: TypeKey,
    ) -> bool | None:
        """Compute static membership for a dict and its keys/values/items views."""
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_view_entries = (
            # Cross-responsibility host contract.
            self._static_dict_view_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_dynamic_key_cannot_match = (
            # Cross-responsibility host contract.
            self._static_dict_dynamic_key_cannot_match  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_key_present = (
            # Cross-responsibility host contract.
            self._static_dict_key_present  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_dynamic_value_cannot_match = (
            # Cross-responsibility host contract.
            self._static_dict_dynamic_value_cannot_match  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_values_membership_result = (
            # Cross-responsibility host contract.
            self._static_dict_values_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_items_membership_result = (
            # Cross-responsibility host contract.
            self._static_dict_items_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_dict_entries(container)
        if container_type.kind != TypeKind.DICT:
            entries = static_dict_view_entries(container)
        if entries is None:
            return None
        if container_type.kind in {TypeKind.DICT, TypeKind.DICT_KEYS}:
            if item.const_value is UNKNOWN_CONST:
                return (
                    False
                    if static_dict_dynamic_key_cannot_match(entries, item)
                    else None
                )
            if container_type.kind == TypeKind.DICT_KEYS:
                container = replace(container, const_value=entries)
            return static_dict_key_present(container, item)
        if container_type.kind == TypeKind.DICT_VALUES:
            if item.const_value is UNKNOWN_CONST:
                return (
                    False
                    if static_dict_dynamic_value_cannot_match(entries, item)
                    else None
                )
            return static_dict_values_membership_result(item, entries)
        return static_dict_items_membership_result(item, entries)

    def _static_iter_membership_result(
        self: _StaticMembershipHost,
        item: AbstractValue,
        container: AbstractValue,
    ) -> bool | None:
        """Compute membership for a static or prefix/dynamic iterator."""
        static_iter_entries = (
            # Cross-responsibility host contract.
            self._static_iter_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_entries_membership_result = (
            # Cross-responsibility host contract.
            self._static_entries_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_iter_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_entries_from_sized_iterable = (
            # Cross-responsibility host contract.
            self._dynamic_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iter_entries(container)
        if entries is not None:
            return static_entries_membership_result(item, entries)
        prefix_entries = static_iter_prefix_entries(container)
        if prefix_entries is None:
            dynamic_entries = dynamic_entries_from_sized_iterable(
                container, "membership iterator"
            )
            if dynamic_entries is None:
                return None
            return static_entries_membership_result(item, dynamic_entries)
        prefix_result = static_entries_membership_result(item, prefix_entries)
        return True if prefix_result is True else None

    def _static_membership_result(
        self: _StaticMembershipHost,
        item: AbstractValue,
        container: AbstractValue,
        container_type: TypeKey,
    ) -> bool | None:
        static_sequence_membership_result = (
            # Cross-responsibility host contract.
            self._static_sequence_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_membership_result = (
            # Cross-responsibility host contract.
            self._static_dict_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        static_range_bounds = (
            # Cross-responsibility host contract.
            self._static_range_bounds  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_membership_result = (
            # Cross-responsibility host contract.
            self._static_iter_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        if item.const_value is UNKNOWN_CONST and container_type.kind not in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.TUPLE,
            TypeKind.DICT,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
        }:
            return None
        if container_type == parse_type("str"):
            if item.const_value is UNKNOWN_CONST:
                return None
            if isinstance(item.const_value, str) and isinstance(
                container.const_value, str
            ):
                return item.const_value in container.const_value
            return None
        if container_type.kind in {
            TypeKind.TUPLE,
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.ARRAY,
            TypeKind.SET,
        }:
            return static_sequence_membership_result(item, container, container_type)
        if container_type.kind in {
            TypeKind.DICT,
            TypeKind.DICT_KEYS,
            TypeKind.DICT_VALUES,
            TypeKind.DICT_ITEMS,
        }:
            return static_dict_membership_result(item, container, container_type)
        if container_type == parse_type("range"):
            if item.const_value is UNKNOWN_CONST:
                return None
            bounds = static_range_bounds(container)
            if (
                bounds is None
                or not isinstance(item.const_value, int)
                or isinstance(item.const_value, bool)
            ):
                return None
            return item.const_value in range(*bounds)
        if container_type.kind == TypeKind.ITER:
            return static_iter_membership_result(item, container)
        return None

    def _static_entries_membership_result(
        self: _StaticMembershipHost,
        item: AbstractValue,
        entries: tuple[AbstractValue, ...],
    ) -> bool | None:
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        possible_unknown_match = False
        for entry in entries:
            if entry.const_value is not UNKNOWN_CONST:
                if entry.const_value == item.const_value:
                    return True
                continue
            if type_sets_may_overlap(entry.type_set, item.type_set):
                possible_unknown_match = True
        if possible_unknown_match:
            return None
        return False

    def _static_entries_contain_type_objects(
        self: _StaticMembershipHost, entries: tuple[AbstractValue, ...]
    ) -> bool:
        return any(
            any(
                member.kind == TypeKind.TYPE_OBJECT for member in entry.type_set.members
            )
            for entry in entries
            if not entry.type_set.is_top and not entry.type_set.is_bottom
        )

    def _static_dict_items_membership_result(
        self: _StaticMembershipHost,
        item: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool | None:
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_tuple_pair_membership_parts = (
            # Cross-responsibility host contract.
            self._dynamic_tuple_pair_membership_parts  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_static_key_item_membership_result = (
            # Cross-responsibility host contract.
            self._static_dict_static_key_item_membership_result  # pyright: ignore[reportPrivateUsage]
        )
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        item_entries = static_tuple_entries(item)
        if item_entries is not None and len(item_entries) == 2:
            key_value, value_value = item_entries
        else:
            pair = tuple_runtime_const(item)
            if isinstance(pair, tuple):
                pair_values = cast(tuple[object, ...], pair)
            else:
                pair_values = ()
            if len(pair_values) == 2:
                exact_pair = pair_values
                key_value = AbstractValue.of_type(
                    literal_type(exact_pair[0]),
                    const_value=exact_pair[0],
                    origin="dict items membership key",
                )
                value_value = AbstractValue.of_type(
                    literal_type(exact_pair[1]),
                    const_value=exact_pair[1],
                    origin="dict items membership value",
                )
            else:
                dynamic_parts = dynamic_tuple_pair_membership_parts(item)
                if dynamic_parts is None:
                    return None
                key_value, value_value = dynamic_parts
        if key_value.const_value is not UNKNOWN_CONST:
            return static_dict_static_key_item_membership_result(
                entries, key_value, value_value
            )
        possible_unknown_match = False
        for key, value in entries:
            key_exact = (
                key_value.const_value is not UNKNOWN_CONST
                and key == key_value.const_value
            )
            if not key_exact:
                entry_key_type = (
                    dynamic_dict_key_type_set(key)
                    if is_dynamic_dict_key_marker(key)
                    else TypeSet.of(literal_type(key))
                )
                key_possible = (
                    key_value.const_value is UNKNOWN_CONST
                    and type_sets_may_overlap(entry_key_type, key_value.type_set)
                ) or (
                    is_dynamic_dict_key_marker(key)
                    and key_value.const_value is not UNKNOWN_CONST
                    and type_sets_may_overlap(
                        entry_key_type, TypeSet.of(literal_type(key_value.const_value))
                    )
                )
                if not key_possible:
                    continue
            if (
                value_value.const_value is not UNKNOWN_CONST
                and value.const_value is not UNKNOWN_CONST
            ):
                if value.const_value != value_value.const_value:
                    continue
                if key_exact:
                    return True
                possible_unknown_match = True
                continue
            if (
                value_value.const_value is not UNKNOWN_CONST
                and value.const_value is UNKNOWN_CONST
                and not type_sets_may_overlap(value.type_set, value_value.type_set)
            ):
                continue
            if value_value.const_value is UNKNOWN_CONST and not type_sets_may_overlap(
                value.type_set, value_value.type_set
            ):
                continue
            if (
                key_exact
                and value_value.const_value is not UNKNOWN_CONST
                and value.const_value == value_value.const_value
            ):
                return True
            if type_sets_may_overlap(value.type_set, value_value.type_set):
                possible_unknown_match = True
        if possible_unknown_match:
            return None
        return False

    def _static_dict_values_membership_result(
        self: _StaticMembershipHost,
        item: AbstractValue,
        entries: tuple[tuple[object, AbstractValue], ...],
    ) -> bool | None:
        dict_item_value_may_match = (
            # Cross-responsibility host contract.
            self._dict_item_value_may_match  # pyright: ignore[reportPrivateUsage]
        )
        dict_item_value_definitely_matches = (
            # Cross-concern host contract.
            self._dict_item_value_definitely_matches  # pyright: ignore[reportPrivateUsage]
        )
        type_sets_may_overlap = (
            # Cross-concern host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        static_key_states: dict[object, bool | None] = {}
        possible_dynamic_match = False
        for key, value in entries:
            if is_dynamic_dict_key_marker(key):
                key_set = dynamic_dict_key_type_set(key)
                marker_may_match = dict_item_value_may_match(value, item)
                marker_definitely_matches = dict_item_value_definitely_matches(
                    value, item
                )
                for static_key, state in tuple(static_key_states.items()):
                    marker_static_key = dynamic_dict_marker_static_key(key)
                    if (
                        marker_static_key is not UNKNOWN_CONST
                        and marker_static_key != static_key
                    ):
                        continue
                    if not type_sets_may_overlap(
                        TypeSet.of(literal_type(static_key)), key_set
                    ):
                        continue
                    if is_dynamic_dict_remove_key_marker(key):
                        if state is True or state is None:
                            static_key_states[static_key] = None
                        continue
                    if (
                        state is True
                        and not marker_definitely_matches
                        or state is False
                        and marker_may_match
                    ):
                        static_key_states[static_key] = None
                if not is_dynamic_dict_remove_key_marker(key) and marker_may_match:
                    possible_dynamic_match = True
                continue
            if dict_item_value_definitely_matches(value, item):
                static_key_states[key] = True
            elif dict_item_value_may_match(value, item):
                static_key_states[key] = None
            else:
                static_key_states[key] = False
        if any(state is True for state in static_key_states.values()):
            return True
        if possible_dynamic_match or any(
            state is None for state in static_key_states.values()
        ):
            return None
        return False

    def _static_dict_static_key_item_membership_result(
        self: _StaticMembershipHost,
        entries: tuple[tuple[object, AbstractValue], ...],
        key_value: AbstractValue,
        value_value: AbstractValue,
    ) -> bool | None:
        type_sets_may_overlap = (
            # Cross-concern host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        dict_item_value_may_match = (
            # Cross-concern host contract.
            self._dict_item_value_may_match  # pyright: ignore[reportPrivateUsage]
        )
        dict_item_value_definitely_matches = (
            # Cross-concern host contract.
            self._dict_item_value_definitely_matches  # pyright: ignore[reportPrivateUsage]
        )
        if not is_static_dict_key(key_value.const_value):
            return None
        state: bool | None = False
        key_type = TypeSet.of(literal_type(key_value.const_value))
        for key, value in entries:
            if is_dynamic_dict_key_marker(key):
                marker_static_key = dynamic_dict_marker_static_key(key)
                if (
                    marker_static_key is not UNKNOWN_CONST
                    and marker_static_key != key_value.const_value
                ):
                    continue
                if not type_sets_may_overlap(dynamic_dict_key_type_set(key), key_type):
                    continue
                if is_dynamic_dict_remove_key_marker(key):
                    if state is True or state is None:
                        state = None
                    continue
                if (
                    state is True
                    or state is False
                    and dict_item_value_may_match(value, value_value)
                ):
                    state = None
                continue
            if key != key_value.const_value:
                continue
            if dict_item_value_definitely_matches(value, value_value):
                state = True
            elif dict_item_value_may_match(value, value_value):
                state = None
            else:
                state = False
        return state

    def _dict_item_value_definitely_matches(
        self: _StaticMembershipHost, value: AbstractValue, value_value: AbstractValue
    ) -> bool:
        return (
            value.const_value is not UNKNOWN_CONST
            and value_value.const_value is not UNKNOWN_CONST
            and value.const_value == value_value.const_value
        )

    def _dict_item_value_may_match(
        self: _StaticMembershipHost, value: AbstractValue, value_value: AbstractValue
    ) -> bool:
        type_sets_may_overlap = (
            # Cross-concern host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if (
            value.const_value is not UNKNOWN_CONST
            and value_value.const_value is not UNKNOWN_CONST
        ):
            return value.const_value == value_value.const_value
        if (
            value_value.const_value is not UNKNOWN_CONST
            and value.const_value is UNKNOWN_CONST
        ):
            return type_sets_may_overlap(value.type_set, value_value.type_set)
        if value_value.const_value is UNKNOWN_CONST:
            return type_sets_may_overlap(value.type_set, value_value.type_set)
        return False

    def _dynamic_tuple_pair_membership_parts(
        self: _StaticMembershipHost, item: AbstractValue
    ) -> tuple[AbstractValue, AbstractValue] | None:
        if (
            item.const_value is not UNKNOWN_CONST
            or item.type_set.is_top
            or item.type_set.is_bottom
        ):
            return None
        key_set = TypeSet.bottom()
        value_set = TypeSet.bottom()
        matched = False
        for member in item.type_set.members:
            if member.kind != TypeKind.TUPLE or len(member.args) != 2:
                return None
            key_set = key_set.join(
                TypeSet.from_iterable(type_members_from_storage_type(member.args[0])),
                max_members=self.max_variant_members,
            )
            value_set = value_set.join(
                TypeSet.from_iterable(type_members_from_storage_type(member.args[1])),
                max_members=self.max_variant_members,
            )
            matched = True
        if not matched:
            return None
        return (
            AbstractValue.from_type_set(key_set, origin="dict items membership key"),
            AbstractValue.from_type_set(
                value_set, origin="dict items membership value"
            ),
        )
