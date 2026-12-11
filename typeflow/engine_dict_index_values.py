"""TypeFlow dictionary index value responsibilities."""

from __future__ import annotations

__all__ = ["DictIndexValues"]

from collections.abc import Callable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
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
from typeflow.model import (
    IndexAccess,
    Literal,
    SliceExpr,
)
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
    type_members_from_storage_type,
)


class _DictIndexValuesHost(Protocol):
    """Declare the minimal host collaboration surface required for dict/index value inference."""

    max_variant_members: int
    _is_slice_value: Callable[..., bool]
    _slice_result_type: Callable[..., AbstractValue | None]
    _dynamic_slice_result_type: Callable[..., AbstractValue | None]
    _infer_sequence_getitem: Callable[..., AbstractValue | None]
    _slice_access_value: Callable[..., AbstractValue]
    _dynamic_slice_access_value: Callable[..., AbstractValue]
    _read_ref_like_value: Callable[..., AbstractValue]
    _is_ref_like_type: Callable[..., bool]
    _static_list_index_value: Callable[..., AbstractValue | None]
    _single_container_element_storage: Callable[..., str | None]
    _static_tuple_index_value: Callable[..., AbstractValue | None]
    _tuple_index_contained_object_ids: Callable[..., frozenset[str]]
    _tuple_index_local_ref_targets: Callable[..., frozenset[str]]
    _dict_receiver_key_value_types: Callable[..., tuple[TypeKey, TypeKey]]
    _type_set_assignable_to: Callable[..., bool]
    _check_hashable_value: Callable[..., None]
    _dict_possible_read_value: Callable[..., AbstractValue]
    _reject_deleted_slot_value: Callable[..., None]
    _lookup_method: Callable[..., object | None]
    _dispatch_classes_for_type: Callable[..., tuple[object, ...]]
    _static_dict_entries: Callable[..., tuple[tuple[object, AbstractValue], ...] | None]
    _type_sets_may_overlap: Callable[..., bool]
    _tuple_const_from_values: Callable[..., object]
    _values_local_ref_targets: Callable[..., frozenset[str]]
    _values_contained_object_ids: Callable[..., frozenset[str]]

    _index_access_with_values: Callable[..., AbstractValue]
    _index_access_for_type: Callable[..., tuple[AbstractValue, bool]]
    _index_access_ref_like: Callable[..., AbstractValue]
    _index_access_sequence: Callable[..., AbstractValue]
    _index_access_tuple: Callable[..., AbstractValue]
    _index_access_dict: Callable[..., AbstractValue]
    _index_access_fallback: Callable[..., tuple[AbstractValue, bool]]
    _value_may_support_index_access: Callable[..., bool]
    _type_may_support_index_access: Callable[..., bool]
    _index_slice_expr: Callable[..., SliceExpr | None]
    _static_slice_step_is_zero: Callable[..., bool]
    _static_dict_key_value: Callable[..., AbstractValue | None]
    _static_dict_key_present: Callable[..., bool | None]
    _static_dict_dynamic_key_cannot_match: Callable[..., bool]
    _static_dict_dynamic_value_cannot_match: Callable[..., bool]
    _static_dict_entry_key_may_match: Callable[..., bool]
    _static_dict_dynamic_remove_entries: Callable[
        ..., tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_dict_possible_values: Callable[..., AbstractValue | None]
    _static_dict_popitem_value: Callable[..., AbstractValue]


class DictIndexValues:
    """Infer dict key lookup, remove marker, and possible values."""

    def _index_access_with_values(
        self: _DictIndexValuesHost,
        expr: IndexAccess,
        receiver: AbstractValue,
        index: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue:
        index_slice_expr = (
            # Cross-responsibility host contract.
            self._index_slice_expr  # pyright: ignore[reportPrivateUsage]
        )
        static_slice_step_is_zero = (
            # Cross-responsibility host contract.
            self._static_slice_step_is_zero  # pyright: ignore[reportPrivateUsage]
        )
        is_slice_value = (
            # Cross-responsibility host contract.
            self._is_slice_value  # pyright: ignore[reportPrivateUsage]
        )
        index_access_for_type = (
            # Cross-responsibility host contract.
            self._index_access_for_type  # pyright: ignore[reportPrivateUsage]
        )
        reject_deleted_slot_value = (
            # Cross-responsibility host contract.
            self._reject_deleted_slot_value  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top:
            return AbstractValue.unknown(origin="index")
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        slice_expr = index_slice_expr(expr, index)
        if slice_expr is not None and static_slice_step_is_zero(slice_expr):
            raise TypeFlowError("slice step cannot be 0")
        index_has_slice = slice_expr is not None or is_slice_value(index)
        index_only_slice = (
            not index.type_set.is_top
            and not index.type_set.is_bottom
            and index.type_set.members == frozenset({parse_type("slice")})
        )
        for typ in receiver.type_set.members:
            type_result, type_invalid = index_access_for_type(
                expr,
                receiver,
                index,
                typ,
                env=env,
                slice_expr=slice_expr,
                index_has_slice=index_has_slice,
                index_only_slice=index_only_slice,
            )
            result = result.join(type_result, max_members=self.max_variant_members)
            if type_invalid:
                invalid.append(typ)
        if invalid:
            raise TypeFlowError(
                "index access is not valid for possible type(s): "
                + f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        reject_deleted_slot_value(result, "index slot")
        return result

    def _index_access_for_type(
        self: _DictIndexValuesHost,
        expr: IndexAccess,
        receiver: AbstractValue,
        index: AbstractValue,
        typ: TypeKey,
        *,
        env: TypeEnv | None,
        slice_expr: SliceExpr | None,
        index_has_slice: bool,
        index_only_slice: bool,
    ) -> tuple[AbstractValue, bool]:
        slice_result_type = (
            # Cross-responsibility host contract.
            self._slice_result_type  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_slice_result_type = (
            # Cross-responsibility host contract.
            self._dynamic_slice_result_type  # pyright: ignore[reportPrivateUsage]
        )
        infer_sequence_getitem = (
            # Cross-responsibility host contract.
            self._infer_sequence_getitem  # pyright: ignore[reportPrivateUsage]
        )
        slice_access_value = (
            # Cross-responsibility host contract.
            self._slice_access_value  # pyright: ignore[reportPrivateUsage]
        )
        dynamic_slice_access_value = (
            # Cross-responsibility host contract.
            self._dynamic_slice_access_value  # pyright: ignore[reportPrivateUsage]
        )
        index_access_ref_like = (
            # Cross-responsibility host contract.
            self._index_access_ref_like  # pyright: ignore[reportPrivateUsage]
        )
        index_access_sequence = (
            # Cross-responsibility host contract.
            self._index_access_sequence  # pyright: ignore[reportPrivateUsage]
        )
        index_access_tuple = (
            # Cross-responsibility host contract.
            self._index_access_tuple  # pyright: ignore[reportPrivateUsage]
        )
        index_access_dict = (
            # Cross-responsibility host contract.
            self._index_access_dict  # pyright: ignore[reportPrivateUsage]
        )
        index_access_fallback = (
            # Cross-responsibility host contract.
            self._index_access_fallback  # pyright: ignore[reportPrivateUsage]
        )
        result = AbstractValue.bottom()
        invalid = False
        if index_has_slice:
            sliced = (
                slice_result_type(receiver, typ, slice_expr)
                if slice_expr is not None
                else dynamic_slice_result_type(receiver, typ)
            )
            if sliced is None:
                sequence_value = infer_sequence_getitem(receiver, typ, index, env)
                if sequence_value is None:
                    invalid = True
                else:
                    result = result.join(
                        sequence_value, max_members=self.max_variant_members
                    )
            else:
                slice_value = (
                    slice_access_value(expr, typ, receiver, slice_expr, sliced)
                    if slice_expr is not None
                    else dynamic_slice_access_value(expr, typ, receiver, sliced)
                )
                result = result.join(slice_value, max_members=self.max_variant_members)
            if index_only_slice:
                return result, invalid
        if (
            typ.kind in {TypeKind.REF, TypeKind.CREF, TypeKind.VREF, TypeKind.UREF}
            and typ.args
        ):
            value = index_access_ref_like(receiver, index, typ, expr, env)
        elif (
            typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET, TypeKind.ARRAY}
            and typ.args
        ):
            value = index_access_sequence(receiver, index, typ)
        elif typ.kind == TypeKind.TUPLE:
            value = index_access_tuple(receiver, index, typ)
        elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
            value = index_access_dict(receiver, index, typ)
        else:
            value, invalid = index_access_fallback(receiver, index, typ, env)
        result = result.join(value, max_members=self.max_variant_members)
        return result, invalid

    def _index_access_ref_like(
        self: _DictIndexValuesHost,
        receiver: AbstractValue,
        index: AbstractValue,
        typ: TypeKey,
        expr: IndexAccess,
        env: TypeEnv | None,
    ) -> AbstractValue:
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        value_may_support_index_access = (
            # Cross-responsibility host contract.
            self._value_may_support_index_access  # pyright: ignore[reportPrivateUsage]
        )
        index_access_with_values = (
            # Cross-responsibility host contract.
            self._index_access_with_values  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        inner = read_ref_like_value(
            receiver.with_type_set(TypeSet.of(typ), origin="index ref-like receiver")
        )
        if value_may_support_index_access(inner):
            return index_access_with_values(expr, inner, index, env)
        storage_members = type_members_from_storage_type(typ.args[0])
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(storage_members),
            object_ids=receiver.contained_object_ids,
            local_ref_targets=(
                receiver.local_ref_targets
                if any(is_ref_like_type(member) for member in storage_members)
                else frozenset()
            ),
            origin="index",
        )

    def _index_access_sequence(
        self: _DictIndexValuesHost,
        receiver: AbstractValue,
        index: AbstractValue,
        typ: TypeKey,
    ) -> AbstractValue:
        static_list_index_value = (
            # Cross-responsibility host contract.
            self._static_list_index_value  # pyright: ignore[reportPrivateUsage]
        )
        single_container_element_storage = (
            # Cross-responsibility host contract.
            self._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
        )
        precise = (
            static_list_index_value(receiver, index)
            if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.ARRAY}
            else None
        )
        if precise is not None:
            return precise.with_type_set(precise.type_set, origin="index")
        element_type = single_container_element_storage(receiver, typ.kind) or str(
            typ.args[0]
        )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
            object_ids=receiver.contained_object_ids,
            local_ref_targets=receiver.local_ref_targets,
            origin="index",
        )

    def _index_access_tuple(
        self: _DictIndexValuesHost,
        receiver: AbstractValue,
        index: AbstractValue,
        typ: TypeKey,
    ) -> AbstractValue:
        static_tuple_index_value = (
            # Cross-responsibility host contract.
            self._static_tuple_index_value  # pyright: ignore[reportPrivateUsage]
        )
        tuple_index_contained_object_ids = (
            # Cross-responsibility host contract.
            self._tuple_index_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        tuple_index_local_ref_targets = (
            # Cross-responsibility host contract.
            self._tuple_index_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        if isinstance(index.const_value, int):
            position = index.const_value
            if position < 0:
                position += len(typ.args)
            if position < 0 or position >= len(typ.args):
                raise TypeFlowError(
                    f"tuple index {index.const_value} is out of range for {typ}"
                )
            precise = static_tuple_index_value(receiver, position)
            if precise is not None:
                return precise.with_type_set(
                    TypeSet.from_iterable(
                        type_members_from_storage_type(typ.args[position])
                    ),
                    origin="index",
                )
            return AbstractValue.from_type_set(
                TypeSet.from_iterable(
                    type_members_from_storage_type(typ.args[position])
                ),
                object_ids=tuple_index_contained_object_ids(
                    receiver, (typ.args[position],)
                ),
                local_ref_targets=tuple_index_local_ref_targets(
                    receiver, (typ.args[position],)
                ),
                origin="index",
            )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(typ.args),
            object_ids=receiver.contained_object_ids,
            local_ref_targets=tuple_index_local_ref_targets(receiver, typ.args),
            origin="index",
        )

    def _index_access_dict(
        self: _DictIndexValuesHost,
        receiver: AbstractValue,
        index: AbstractValue,
        typ: TypeKey,
    ) -> AbstractValue:
        dict_receiver_key_value_types = (
            # Cross-responsibility host contract.
            self._dict_receiver_key_value_types  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        check_hashable_value = (
            # Cross-responsibility host contract.
            self._check_hashable_value  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_key_value = (
            # Cross-responsibility host contract.
            self._static_dict_key_value  # pyright: ignore[reportPrivateUsage]
        )
        dict_possible_read_value = (
            # Cross-responsibility host contract.
            self._dict_possible_read_value  # pyright: ignore[reportPrivateUsage]
        )
        key_type_key, value_type_key = dict_receiver_key_value_types(receiver, typ)
        key_type = str(key_type_key)
        value_type = str(value_type_key)
        if not type_set_assignable_to(index.type_set, key_type):
            raise TypeFlowError(
                f"dict index expects key type {key_type_key}, got "
                + f"{index.type_set.to_storage_type()}"
            )
        check_hashable_value(index, "dict key")
        precise = static_dict_key_value(receiver, index)
        if precise is not None:
            return precise.with_type_set(precise.type_set, origin="index")
        return dict_possible_read_value(receiver, value_type, "index", index)

    def _index_access_fallback(
        self: _DictIndexValuesHost,
        receiver: AbstractValue,
        index: AbstractValue,
        typ: TypeKey,
        env: TypeEnv | None,
    ) -> tuple[AbstractValue, bool]:
        infer_sequence_getitem = (
            # Cross-responsibility host contract.
            self._infer_sequence_getitem  # pyright: ignore[reportPrivateUsage]
        )
        sequence_value = infer_sequence_getitem(receiver, typ, index, env)
        if sequence_value is None:
            return AbstractValue.bottom(), True
        return sequence_value, False

    def _value_may_support_index_access(
        self: _DictIndexValuesHost, value: AbstractValue
    ) -> bool:
        type_may_support_index_access = (
            # Cross-responsibility host contract.
            self._type_may_support_index_access  # pyright: ignore[reportPrivateUsage]
        )
        if value.type_set.is_top:
            return True
        if value.type_set.is_bottom:
            return False
        return any(
            type_may_support_index_access(member) for member in value.type_set.members
        )

    def _type_may_support_index_access(
        self: _DictIndexValuesHost, typ: TypeKey
    ) -> bool:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        type_may_support_index_access = (
            # Cross-responsibility host contract.
            self._type_may_support_index_access  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method = (
            # Cross-responsibility host contract.
            self._lookup_method  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        if is_ref_like_type(typ):
            return any(
                type_may_support_index_access(member)
                for member in type_members_from_storage_type(typ.args[0])
            )
        if typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.SET,
            TypeKind.ARRAY,
            TypeKind.TUPLE,
            TypeKind.DICT,
        }:
            return True
        return any(
            lookup_method(class_def, "__getitem__") is not None
            for class_def in dispatch_classes_for_type(typ)
        )

    def _index_slice_expr(
        self: _DictIndexValuesHost, expr: IndexAccess, index: AbstractValue
    ) -> SliceExpr | None:
        if isinstance(expr.index, SliceExpr):
            return expr.index
        if isinstance(index.const_value, SliceExpr):
            return index.const_value
        return None

    def _static_slice_step_is_zero(self: _DictIndexValuesHost, expr: SliceExpr) -> bool:
        return (
            isinstance(expr.step, Literal)
            and isinstance(expr.step.value, int)
            and expr.step.value == 0
        )

    def _static_dict_key_value(
        self: _DictIndexValuesHost, receiver: AbstractValue, index: AbstractValue
    ) -> AbstractValue | None:
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_dict_entries(receiver)
        if entries is None or index.const_value is UNKNOWN_CONST:
            return None
        if not is_static_dict_key(index.const_value):
            return None
        for key, value in reversed(entries):
            if is_dynamic_dict_key_marker(key):
                if type_sets_may_overlap(
                    dynamic_dict_key_type_set(key),
                    TypeSet.of(literal_type(index.const_value)),
                ):
                    return None
                continue
            if key == index.const_value:
                return value
        return None

    def _static_dict_key_present(
        self: _DictIndexValuesHost, receiver: AbstractValue, index: AbstractValue
    ) -> bool | None:
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_dict_entries(receiver)
        if entries is None or index.const_value is UNKNOWN_CONST:
            return None
        if not is_static_dict_key(index.const_value):
            return None
        state: bool | None = False
        index_type = TypeSet.of(literal_type(index.const_value))
        for key, _ in entries:
            if is_dynamic_dict_key_marker(key):
                marker_static_key = dynamic_dict_marker_static_key(key)
                if (
                    marker_static_key is not UNKNOWN_CONST
                    and marker_static_key != index.const_value
                ):
                    continue
                if not type_sets_may_overlap(
                    dynamic_dict_key_type_set(key), index_type
                ):
                    continue
                if is_dynamic_dict_remove_key_marker(key):
                    if state is True or state is None:
                        state = None
                else:
                    if state is False:
                        state = None
                continue
            if key == index.const_value:
                state = True
        return state

    def _static_dict_dynamic_key_cannot_match(
        self: _DictIndexValuesHost,
        entries: tuple[tuple[object, AbstractValue], ...],
        index: AbstractValue,
    ) -> bool:
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if index.const_value is not UNKNOWN_CONST:
            return False
        if index.type_set.is_top or index.type_set.is_bottom:
            return False
        for key, _ in entries:
            key_type = (
                dynamic_dict_key_type_set(key)
                if is_dynamic_dict_key_marker(key)
                else TypeSet.of(literal_type(key))
            )
            if type_sets_may_overlap(key_type, index.type_set):
                return False
        return True

    def _static_dict_dynamic_value_cannot_match(
        self: _DictIndexValuesHost,
        entries: tuple[tuple[object, AbstractValue], ...],
        value: AbstractValue,
    ) -> bool:
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if value.const_value is not UNKNOWN_CONST:
            return False
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        for _, entry in entries:
            if type_sets_may_overlap(entry.type_set, value.type_set):
                return False
        return True

    def _static_dict_entry_key_may_match(
        self: _DictIndexValuesHost, key: object, key_value: AbstractValue
    ) -> bool:
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if key_value.const_value is not UNKNOWN_CONST:
            if not is_static_dict_key(key_value.const_value):
                return False
            if is_dynamic_dict_key_marker(key):
                marker_static_key = dynamic_dict_marker_static_key(key)
                if marker_static_key is not UNKNOWN_CONST:
                    return marker_static_key == key_value.const_value
                return type_sets_may_overlap(
                    dynamic_dict_key_type_set(key),
                    TypeSet.of(literal_type(key_value.const_value)),
                )
            return key == key_value.const_value
        if key_value.type_set.is_top or key_value.type_set.is_bottom:
            return False
        key_type = (
            dynamic_dict_key_type_set(key)
            if is_dynamic_dict_key_marker(key)
            else TypeSet.of(literal_type(key))
        )
        return type_sets_may_overlap(key_type, key_value.type_set)

    def _static_dict_dynamic_remove_entries(
        self: _DictIndexValuesHost,
        entries: tuple[tuple[object, AbstractValue], ...],
        key_value: AbstractValue,
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        type_sets_may_overlap = (
            # Cross-responsibility host contract.
            self._type_sets_may_overlap  # pyright: ignore[reportPrivateUsage]
        )
        if (
            key_value.const_value is not UNKNOWN_CONST
            or key_value.type_set.is_top
            or key_value.type_set.is_bottom
        ):
            return None
        possible = AbstractValue.bottom()
        for key, value in entries:
            key_type = (
                dynamic_dict_key_type_set(key)
                if is_dynamic_dict_key_marker(key)
                else TypeSet.of(literal_type(key))
            )
            if type_sets_may_overlap(key_type, key_value.type_set):
                possible = possible.join(value, max_members=self.max_variant_members)
        if possible.type_set.is_bottom:
            return entries
        marker_value = possible.with_type_set(
            possible.type_set, origin="dict dynamic remove value"
        )
        return normalize_static_dict_entries(
            (*entries, (dynamic_dict_remove_key_marker(key_value), marker_value))
        )

    def _static_dict_possible_values(
        self: _DictIndexValuesHost,
        receiver: AbstractValue,
        key_value: AbstractValue | None = None,
    ) -> AbstractValue | None:
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_dict_entry_key_may_match = (
            # Cross-responsibility host contract.
            self._static_dict_entry_key_may_match  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_dict_entries(receiver)
        if entries is None:
            return None
        if key_value is not None:
            if (
                key_value.const_value is not UNKNOWN_CONST
                and not is_static_dict_key(key_value.const_value)
            ) or (
                key_value.const_value is UNKNOWN_CONST
                and (key_value.type_set.is_top or key_value.type_set.is_bottom)
            ):
                return None
            latest_by_key: dict[object, AbstractValue] = {}
            for key, value in entries:
                if not static_dict_entry_key_may_match(key, key_value):
                    continue
                if key_value.const_value is UNKNOWN_CONST or is_dynamic_dict_key_marker(
                    key
                ):
                    value = replace(value, const_value=UNKNOWN_CONST)
                latest_by_key[key] = value
        else:
            latest_by_key = {}
            for key, value in entries:
                latest_by_key[key] = value
        result = AbstractValue.bottom()
        for value in latest_by_key.values():
            result = result.join(value, max_members=self.max_variant_members)
        return result if not result.type_set.is_bottom else None

    def _static_dict_popitem_value(
        self: _DictIndexValuesHost,
        receiver: AbstractValue,
        key_storage_type: str,
        value_storage_type: str,
    ) -> AbstractValue:
        static_dict_entries = (
            # Cross-responsibility host contract.
            self._static_dict_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_const_from_values = (
            # Cross-responsibility host contract.
            self._tuple_const_from_values  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        result_type = f"tuple[{key_storage_type}, {value_storage_type}]"
        entries = static_dict_entries(receiver)
        if entries:
            key, value = entries[-1]
            if is_dynamic_dict_key_marker(key):
                return AbstractValue.from_type_set(
                    TypeSet.from_iterable(type_members_from_storage_type(result_type)),
                    local_ref_targets=receiver.local_ref_targets
                    | value.local_ref_targets,
                    contained_object_ids=receiver.contained_object_ids
                    | value.contained_object_ids,
                    origin="dict.popitem",
                )
            key_value = AbstractValue.of_type(
                key_storage_type, const_value=key, origin="dict.popitem key"
            )
            tuple_entries = (
                key_value,
                value.with_type_set(value.type_set, origin="dict.popitem value"),
            )
            return AbstractValue.of_type(
                result_type,
                const_value=tuple_const_from_values(tuple_entries),
                local_ref_targets=values_local_ref_targets(tuple_entries)
                | receiver.local_ref_targets,
                contained_object_ids=values_contained_object_ids(tuple_entries)
                | receiver.contained_object_ids,
                origin="dict.popitem",
            )
        if entries == ():
            raise TypeFlowError("dict.popitem on statically empty dict")
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(result_type)),
            object_ids=receiver.contained_object_ids,
            contained_object_ids=receiver.contained_object_ids,
            local_ref_targets=receiver.local_ref_targets,
            origin="dict.popitem",
        )
