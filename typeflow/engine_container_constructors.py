"""TypeFlow container constructor responsibilities."""

from __future__ import annotations

__all__ = ["ContainerConstructors"]

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeSet,
)
from typeflow.engine_helpers import (
    dynamic_dict_key_type_set,
    is_dynamic_dict_key_marker,
    join_static_set_entries,
    normalize_static_dict_entries,
)
from typeflow.engine_model import TypeFlowError
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _ContainerConstructorsHost(Protocol):
    """Minimal host collaboration contract required for container constructor inference."""

    max_variant_members: int
    max_static_iter_entries: int
    _tuple_literal_from_values: Callable[[list[AbstractValue]], AbstractValue]
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _iter_element_type_set: Callable[[AbstractValue], TypeSet]
    _check_hashable_type_set: Callable[..., None]
    _iter_element_contained_object_ids: Callable[[AbstractValue], frozenset[str]]
    _values_local_ref_targets: Callable[..., frozenset[str]]
    _values_contained_object_ids: Callable[..., frozenset[str]]
    _static_iterable_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _list_prefix_const_preserving_tail: Callable[..., object]
    _static_set_maybe_present_entry: Callable[[AbstractValue], AbstractValue]
    _static_set_prefix_update_entries: Callable[
        ..., tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_iterable_len: Callable[[AbstractValue], int | None]
    _can_expand_dynamic_sized_iterable: Callable[[AbstractValue], bool]
    _iter_element_storage_type: Callable[..., str]
    _iter_element_value_from_storage: Callable[..., AbstractValue]
    _static_len_value: Callable[..., int | None]
    _static_iter_len_value: Callable[[AbstractValue], int | None]
    _dict_constructor_storage_types: Callable[..., tuple[str, str]]
    _check_hashable_type: Callable[..., None]
    _static_dict_entries: Callable[..., tuple[tuple[object, AbstractValue], ...] | None]
    _dict_constructor_pair_type: Callable[..., tuple[TypeKey, TypeKey] | None]
    _static_dict_constructor_entries: Callable[
        ..., tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_dict_prefix_update_entries: Callable[
        ..., tuple[tuple[object, AbstractValue], ...] | None
    ]
    _dict_update_source_key_value_types: Callable[..., tuple[TypeKey, TypeKey] | None]
    _static_dict_dynamic_update_entry: Callable[
        ..., tuple[object, AbstractValue] | None
    ]
    _static_dict_dynamic_key_cannot_match: Callable[..., bool]
    _infer_container_constructor_call: Callable[..., AbstractValue]
    _dynamic_tuple_entries_from_sized_iterable: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _dynamic_entries_from_sized_iterable: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _static_or_dynamic_sized_iterable_entries: Callable[
        ..., tuple[AbstractValue, ...] | None
    ]
    _container_constructor_element_storage: Callable[..., str]
    _infer_dict_constructor_call: Callable[..., AbstractValue]
    _infer_multi_source_dict_constructor_call: Callable[..., AbstractValue]


def _infer_tuple_constructor(
    host: _ContainerConstructorsHost,
    args: list[AbstractValue],
) -> AbstractValue:
    """Infer tuple constructor, requiring source to have a static length."""

    tuple_literal_from_values = (
        # Cross-responsibility host contract.
        host._tuple_literal_from_values  # pyright: ignore[reportPrivateUsage]
    )
    static_iterable_entries = (
        # Cross-responsibility host contract.
        host._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
    )
    dynamic_tuple_entries_from_sized_iterable = (
        # Cross-responsibility host contract.
        host._dynamic_tuple_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
    )

    if not args:
        return tuple_literal_from_values([])
    entries = static_iterable_entries(args[0])
    if entries is not None:
        return tuple_literal_from_values(list(entries))
    if not args[0].type_set.is_top and len(args[0].type_set.members) == 1:
        typ = next(iter(args[0].type_set.members))
        if typ.kind == TypeKind.TUPLE:
            return args[0].with_type_set(args[0].type_set, origin="tuple constructor")
    dynamic_entries = dynamic_tuple_entries_from_sized_iterable(args[0])
    if dynamic_entries is not None:
        return tuple_literal_from_values(list(dynamic_entries))
    raise TypeFlowError("tuple(...) requires a statically sized iterable")


def _materialize_dynamic_list_constructor(
    host: _ContainerConstructorsHost,
    source: AbstractValue,
    result: AbstractValue,
) -> AbstractValue | None:
    """Materialize dynamic list entries or a statically known prefix."""

    # Cross-responsibility host contract.
    dynamic_entries = host._dynamic_entries_from_sized_iterable(  # pyright: ignore[reportPrivateUsage]
        source, "list constructor"
    )
    if dynamic_entries is not None:
        return replace(
            result,
            # Cross-responsibility host contract.
            local_ref_targets=host._values_local_ref_targets(  # pyright: ignore[reportPrivateUsage]
                dynamic_entries
            ),
            # Cross-responsibility host contract.
            contained_object_ids=host._values_contained_object_ids(  # pyright: ignore[reportPrivateUsage]
                dynamic_entries
            ),
            const_value=dynamic_entries,
        )
    # Cross-responsibility host contract.
    prefix = host._static_iterable_prefix_entries(  # pyright: ignore[reportPrivateUsage]
        source
    )
    if prefix is None:
        return None
    return replace(
        result,
        local_ref_targets=source.local_ref_targets
        # Cross-responsibility host contract.
        | host._values_local_ref_targets(prefix),  # pyright: ignore[reportPrivateUsage]
        contained_object_ids=source.contained_object_ids
        # Cross-responsibility host contract.
        | host._values_contained_object_ids(prefix),  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        const_value=host._list_prefix_const_preserving_tail(  # pyright: ignore[reportPrivateUsage]
            source, prefix
        ),
    )


def _materialize_dynamic_set_constructor(
    host: _ContainerConstructorsHost,
    source: AbstractValue,
    result: AbstractValue,
) -> AbstractValue | None:
    """Materialize dynamic set entries or a statically known prefix."""

    # Cross-responsibility host contract.
    dynamic_entries = host._dynamic_entries_from_sized_iterable(  # pyright: ignore[reportPrivateUsage]
        source, "set constructor"
    )
    if dynamic_entries is not None:
        set_entries = join_static_set_entries(
            (),
            tuple(
                # Cross-responsibility host contract.
                host._static_set_maybe_present_entry(item)  # pyright: ignore[reportPrivateUsage]
                if item.const_value is UNKNOWN_CONST
                else item
                for item in dynamic_entries
            ),
        )
        return replace(
            result,
            local_ref_targets=source.local_ref_targets
            # Cross-responsibility host contract.
            | host._values_local_ref_targets(set_entries),  # pyright: ignore[reportPrivateUsage]
            contained_object_ids=source.contained_object_ids
            # Cross-responsibility host contract.
            | host._values_contained_object_ids(set_entries),  # pyright: ignore[reportPrivateUsage]
            const_value=set_entries,
        )
    # Cross-responsibility host contract.
    prefix = host._static_set_prefix_update_entries(  # pyright: ignore[reportPrivateUsage]
        (), source
    )
    if prefix is None:
        return None
    return replace(
        result,
        local_ref_targets=source.local_ref_targets
        # Cross-responsibility host contract.
        | host._values_local_ref_targets(prefix),  # pyright: ignore[reportPrivateUsage]
        contained_object_ids=source.contained_object_ids
        # Cross-responsibility host contract.
        | host._values_contained_object_ids(prefix),  # pyright: ignore[reportPrivateUsage]
        const_value=prefix,
    )


def _infer_list_or_set_constructor(
    host: _ContainerConstructorsHost,
    name: str,
    args: list[AbstractValue],
    call_site: str | None,
) -> AbstractValue:
    """Infer list/set constructor and its static entry/ownership facts."""

    iter_element_type_set = (
        # Cross-responsibility host contract.
        host._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
    )
    container_constructor_element_storage = (
        # Cross-responsibility host contract.
        host._container_constructor_element_storage  # pyright: ignore[reportPrivateUsage]
    )
    check_hashable_type_set = (
        # Cross-responsibility host contract.
        host._check_hashable_type_set  # pyright: ignore[reportPrivateUsage]
    )
    iter_element_contained_object_ids = (
        # Cross-responsibility host contract.
        host._iter_element_contained_object_ids  # pyright: ignore[reportPrivateUsage]
    )
    static_iterable_entries = (
        # Cross-responsibility host contract.
        host._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
    )

    if not args:
        return AbstractValue.of_type(
            f"{name}[unknown]",
            object_ids=(call_site,) if call_site is not None else (),
            const_value=(),
            origin=f"{name} constructor",
        )
    element_set = iter_element_type_set(args[0])
    element_storage_type = container_constructor_element_storage(
        name, args[0], element_set
    )
    if name == "set":
        check_hashable_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_storage_type)),
            "set element",
        )
    result = AbstractValue.of_type(
        f"{name}[{element_storage_type}]",
        object_ids=(call_site,) if call_site is not None else (),
        local_ref_targets=args[0].local_ref_targets,
        contained_object_ids=iter_element_contained_object_ids(args[0]),
        origin=f"{name} constructor",
    )
    entries = static_iterable_entries(args[0])
    if entries is None:
        if name == "list":
            dynamic_result = _materialize_dynamic_list_constructor(
                host, args[0], result
            )
            if dynamic_result is not None:
                return dynamic_result
        if name == "set":
            dynamic_result = _materialize_dynamic_set_constructor(host, args[0], result)
            if dynamic_result is not None:
                return dynamic_result
        return result
    if name == "set":
        entries = join_static_set_entries((), entries)
    return replace(
        result,
        # Cross-responsibility host contract.
        local_ref_targets=host._values_local_ref_targets(entries),  # pyright: ignore[reportPrivateUsage]
        # Cross-responsibility host contract.
        contained_object_ids=host._values_contained_object_ids(entries),  # pyright: ignore[reportPrivateUsage]
        const_value=entries,
    )


@dataclass
class _MultiSourceDictState:
    """Type, ownership, and static entry state for multi-source dict constructors."""

    key_set: TypeSet
    value_set: TypeSet
    local_ref_targets: frozenset[str]
    contained_object_ids: frozenset[str]
    static_entries: tuple[tuple[object, AbstractValue], ...]
    static_known: bool


def _merge_multi_source_dict_source(
    host: _ContainerConstructorsHost,
    state: _MultiSourceDictState,
    source: AbstractValue,
) -> None:
    """Merge the type, ownership, and static updates of a dict source."""

    dict_update_source_key_value_types = (
        # Cross-responsibility host contract.
        host._dict_update_source_key_value_types  # pyright: ignore[reportPrivateUsage]
    )
    check_hashable_type = (
        # Cross-responsibility host contract.
        host._check_hashable_type  # pyright: ignore[reportPrivateUsage]
    )
    static_dict_entries = (
        # Cross-responsibility host contract.
        host._static_dict_entries  # pyright: ignore[reportPrivateUsage]
    )
    static_dict_constructor_entries = (
        # Cross-responsibility host contract.
        host._static_dict_constructor_entries  # pyright: ignore[reportPrivateUsage]
    )
    static_dict_prefix_update_entries = (
        # Cross-responsibility host contract.
        host._static_dict_prefix_update_entries  # pyright: ignore[reportPrivateUsage]
    )
    static_dict_dynamic_update_entry = (
        # Cross-responsibility host contract.
        host._static_dict_dynamic_update_entry  # pyright: ignore[reportPrivateUsage]
    )
    values_local_ref_targets = (
        # Cross-responsibility host contract.
        host._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
    )
    values_contained_object_ids = (
        # Cross-responsibility host contract.
        host._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
    )
    static_dict_dynamic_key_cannot_match = (
        # Cross-responsibility host contract.
        host._static_dict_dynamic_key_cannot_match  # pyright: ignore[reportPrivateUsage]
    )
    source_handled = False
    source_key_set = TypeSet.bottom()
    source_value_set = TypeSet.bottom()
    for typ in source.type_set.members:
        update_types = dict_update_source_key_value_types(source, typ)
        if update_types is None:
            continue
        source_handled = True
        key_type, value_type = update_types
        check_hashable_type(key_type, "dict key")
        source_key_set = source_key_set.join(
            TypeSet.of(key_type), max_members=host.max_variant_members
        )
        source_value_set = source_value_set.join(
            TypeSet.of(value_type), max_members=host.max_variant_members
        )
    if not source_handled:
        if source.type_set.is_top:
            source_key_set = TypeSet.of("unknown")
            source_value_set = TypeSet.of("unknown")
        else:
            raise TypeFlowError(
                "dict(...) expects a dict or iterable of key/value pairs"
            )
    state.key_set = state.key_set.join(
        source_key_set, max_members=host.max_variant_members
    )
    state.value_set = state.value_set.join(
        source_value_set, max_members=host.max_variant_members
    )
    state.local_ref_targets |= source.local_ref_targets
    state.contained_object_ids |= source.contained_object_ids

    entries = static_dict_entries(source)
    if entries is None:
        entries = static_dict_constructor_entries(source)
    if entries is None:
        prefix_entries = static_dict_prefix_update_entries(state.static_entries, source)
        if prefix_entries is not None:
            state.local_ref_targets |= values_local_ref_targets(
                value for _, value in prefix_entries
            )
            state.contained_object_ids |= values_contained_object_ids(
                value for _, value in prefix_entries
            )
            state.static_entries = prefix_entries
            return
    if entries is None:
        dynamic_entry = static_dict_dynamic_update_entry(state.static_entries, source)
        if dynamic_entry is None:
            state.static_known = False
            return
        entries = (dynamic_entry,)
    state.local_ref_targets |= values_local_ref_targets(value for _, value in entries)
    state.contained_object_ids |= values_contained_object_ids(
        value for _, value in entries
    )
    merged_entries = state.static_entries
    for key, value in entries:
        if is_dynamic_dict_key_marker(key):
            key_value = AbstractValue.from_type_set(
                dynamic_dict_key_type_set(key),
                origin="dict constructor dynamic key",
            )
            if not static_dict_dynamic_key_cannot_match(merged_entries, key_value):
                state.static_known = False
                return
            merged_entries = normalize_static_dict_entries(
                (*merged_entries, (key, value))
            )
            continue
        merged_entries = tuple(
            (existing_key, existing_value)
            for existing_key, existing_value in merged_entries
            if existing_key != key
        )
        merged_entries = (*merged_entries, (key, value))
    state.static_entries = merged_entries


class ContainerConstructors:
    """Infer list/set/tuple/dict constructors and iterable sources."""

    def _infer_container_constructor_call(
        self: _ContainerConstructorsHost,
        name: str,
        args: list[AbstractValue],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        infer_dict_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_dict_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        if name == "dict":
            return infer_dict_constructor_call(args, call_site=call_site)
        if len(args) > 1:
            raise TypeFlowError(f"{name}(...) expects 0 or 1 arguments")
        if name == "tuple":
            return _infer_tuple_constructor(self, args)
        return _infer_list_or_set_constructor(self, name, args, call_site)

    def _dynamic_tuple_entries_from_sized_iterable(
        self: _ContainerConstructorsHost,
        source: AbstractValue,
    ) -> tuple[AbstractValue, ...] | None:
        dynamic_entries_from_sized_iterable = (
            # Cross-responsibility host contract.
            self._dynamic_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
        return dynamic_entries_from_sized_iterable(source, "tuple constructor")

    def _dynamic_entries_from_sized_iterable(
        self: _ContainerConstructorsHost,
        source: AbstractValue,
        origin: str,
    ) -> tuple[AbstractValue, ...] | None:
        static_iterable_len = (
            # Cross-responsibility host contract.
            self._static_iterable_len  # pyright: ignore[reportPrivateUsage]
        )
        can_expand_dynamic_sized_iterable = (
            # Cross-responsibility host contract.
            self._can_expand_dynamic_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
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
        length = static_iterable_len(source)
        if length is None or length > self.max_static_iter_entries:
            return None
        if not can_expand_dynamic_sized_iterable(source):
            return None
        element_set = iter_element_type_set(source)
        element_storage_type = iter_element_storage_type(source, element_set)
        return tuple(
            iter_element_value_from_storage(
                source,
                f"{origin} item {index}",
                element_storage_type,
            )
            for index in range(length)
        )

    def _static_or_dynamic_sized_iterable_entries(
        self: _ContainerConstructorsHost,
        source: AbstractValue,
        origin: str,
    ) -> tuple[AbstractValue, ...] | None:
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_entries_from_sized_iterable = (
            # Cross-responsibility host contract.
            self._dynamic_entries_from_sized_iterable  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(source)
        if entries is not None:
            return entries
        return dynamic_entries_from_sized_iterable(source, origin)

    def _can_expand_dynamic_sized_iterable(
        self: _ContainerConstructorsHost, source: AbstractValue
    ) -> bool:
        static_len_value = (
            # Cross-responsibility host contract.
            self._static_len_value  # pyright: ignore[reportPrivateUsage]
        )
        static_iter_len_value = (
            # Cross-responsibility host contract.
            self._static_iter_len_value  # pyright: ignore[reportPrivateUsage]
        )
        if source.type_set.is_top or source.type_set.is_bottom:
            return False
        for member in source.type_set.members:
            if member.kind == TypeKind.TUPLE:
                continue
            if (
                member.kind == TypeKind.ARRAY
                and static_len_value(source, member) is not None
            ):
                continue
            if (
                member.kind == TypeKind.ITER
                and static_iter_len_value(source) is not None
            ):
                continue
            return False
        return True

    def _container_constructor_element_storage(
        self: _ContainerConstructorsHost,
        name: str,
        source: AbstractValue,
        fallback: TypeSet,
    ) -> str:
        if source.storage_type is None:
            return fallback.to_storage_type()
        storage = parse_type(source.storage_type)
        if (
            storage.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.SET,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_KEYS,
                TypeKind.DICT_VALUES,
            }
            and storage.args
        ):
            return str(storage.args[0])
        if storage.kind == TypeKind.DICT and len(storage.args) == 2:
            return str(storage.args[0])
        if storage.kind == TypeKind.DICT_ITEMS and len(storage.args) == 2:
            return str(TypeKey(TypeKind.TUPLE, args=(storage.args[0], storage.args[1])))
        if name == "list" and storage.kind == TypeKind.TUPLE:
            return TypeSet.from_iterable(storage.args).to_storage_type()
        return fallback.to_storage_type()

    def _infer_dict_constructor_call(
        self: _ContainerConstructorsHost,
        args: list[AbstractValue],
        *,
        call_site: str | None = None,
    ) -> AbstractValue:
        infer_multi_source_dict_constructor_call = (
            # Cross-responsibility host contract.
            self._infer_multi_source_dict_constructor_call  # pyright: ignore[reportPrivateUsage]
        )
        dict_constructor_storage_types = (
            # Cross-responsibility host contract.
            self._dict_constructor_storage_types  # pyright: ignore[reportPrivateUsage]
        )
        check_hashable_type = (
            # Cross-responsibility host contract.
            self._check_hashable_type  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        dict_constructor_pair_type = (
            # Cross-responsibility host contract.
            self._dict_constructor_pair_type  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_constructor_entries = (
            # Cross-responsibility host contract.
            self._static_dict_constructor_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_prefix_update_entries = (
            # Cross-responsibility host contract.
            self._static_dict_prefix_update_entries  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        object_ids = (call_site,) if call_site is not None else ()
        if not args:
            return AbstractValue.of_type(
                "dict[unknown, unknown]",
                object_ids=object_ids,
                const_value=(),
                origin="dict constructor",
            )
        if len(args) > 1:
            return infer_multi_source_dict_constructor_call(args, object_ids)
        source = args[0]
        result = AbstractValue.bottom()
        handled = False
        for typ in source.type_set.members:
            if typ.kind == TypeKind.DICT and len(typ.args) == 2:
                handled = True
                key_type, value_type = dict_constructor_storage_types(
                    source, typ.args[0], typ.args[1]
                )
                check_hashable_type(key_type, "dict key")
                entries = static_dict_entries(source)
                local_ref_targets = source.local_ref_targets
                const_value: object = UNKNOWN_CONST
                if entries is not None:
                    const_value = entries
                    local_ref_targets = local_ref_targets | values_local_ref_targets(
                        value for _, value in entries
                    )
                contained_object_ids = source.contained_object_ids
                if entries is not None:
                    contained_object_ids = (
                        contained_object_ids
                        | values_contained_object_ids(value for _, value in entries)
                    )
                result = result.join(
                    AbstractValue.of_type(
                        f"dict[{key_type}, {value_type}]",
                        object_ids=object_ids,
                        local_ref_targets=local_ref_targets,
                        contained_object_ids=contained_object_ids,
                        const_value=const_value,
                        origin="dict constructor",
                    ),
                    max_members=self.max_variant_members,
                )
                continue
            pair_type = dict_constructor_pair_type(typ)
            if pair_type is None:
                continue
            handled = True
            key_type, value_type = pair_type
            key_type, value_type = dict_constructor_storage_types(
                source, key_type, value_type
            )
            check_hashable_type(key_type, "dict key")
            value = AbstractValue.of_type(
                f"dict[{key_type}, {value_type}]",
                object_ids=object_ids,
                local_ref_targets=source.local_ref_targets,
                contained_object_ids=source.contained_object_ids,
                origin="dict constructor",
            )
            entries = static_dict_constructor_entries(source)
            if entries is None:
                entries = static_dict_prefix_update_entries((), source)
            if entries is not None:
                value = replace(
                    value,
                    const_value=entries,
                    local_ref_targets=source.local_ref_targets
                    | values_local_ref_targets(item for _, item in entries),
                    contained_object_ids=source.contained_object_ids
                    | values_contained_object_ids(item for _, item in entries),
                )
            result = result.join(value, max_members=self.max_variant_members)
        if handled:
            return result
        if source.type_set.is_top:
            return AbstractValue.of_type(
                "dict[unknown, unknown]",
                object_ids=object_ids,
                local_ref_targets=source.local_ref_targets,
                contained_object_ids=source.contained_object_ids,
                origin="dict constructor",
            )
        raise TypeFlowError("dict(...) expects a dict or iterable of key/value pairs")

    def _infer_multi_source_dict_constructor_call(
        self: _ContainerConstructorsHost,
        args: list[AbstractValue],
        object_ids: tuple[str, ...],
    ) -> AbstractValue:
        state = _MultiSourceDictState(
            key_set=TypeSet.bottom(),
            value_set=TypeSet.bottom(),
            local_ref_targets=frozenset(),
            contained_object_ids=frozenset(),
            static_entries=(),
            static_known=True,
        )
        for source in args:
            _merge_multi_source_dict_source(self, state, source)
        key_type = (
            state.key_set.to_storage_type()
            if not state.key_set.is_bottom
            else "unknown"
        )
        value_type = (
            state.value_set.to_storage_type()
            if not state.value_set.is_bottom
            else "unknown"
        )
        return AbstractValue.of_type(
            f"dict[{key_type}, {value_type}]",
            object_ids=object_ids,
            local_ref_targets=state.local_ref_targets,
            contained_object_ids=state.contained_object_ids,
            const_value=state.static_entries if state.static_known else UNKNOWN_CONST,
            origin="dict constructor",
        )
