"""TypeFlow sequence static-value responsibilities."""

from __future__ import annotations

__all__ = ["SequenceValues"]

from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Protocol, cast

from typeflow.classes import ClassDef
from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
    literal_type,
)
from typeflow.engine_helpers import (
    is_dynamic_dict_key_marker,
    is_static_dict_key,
    normalize_static_dict_entries,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.model import Expr
from typeflow.policy import TypeFlowPolicy
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _SequenceValuesHost(Protocol):
    """Minimal host collaboration contract required for inferring static sequence values and getitem effects."""

    max_variant_members: int
    policy: TypeFlowPolicy
    _summaries: dict[FunctionKey, FunctionSummary]
    _static_dict_possible_values: Callable[..., AbstractValue | None]
    _type_set_assignable_to: Callable[[TypeSet, str], bool]
    _read_sequence_item_value: Callable[..., AbstractValue]
    _is_ref_like_type: Callable[[TypeKey], bool]
    _read_ref_like_value: Callable[..., AbstractValue]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_method: Callable[..., object | None]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _narrow_args_for_params: Callable[..., list[AbstractValue] | None]
    _solve_method_summary: Callable[..., AbstractValue]
    _is_builtin_indexable_type: Callable[[TypeKey], bool]
    _value_may_support_index_access: Callable[..., bool]
    _prepare_method_call: Callable[
        ...,
        tuple[FunctionDef, AbstractValue, list[AbstractValue]] | None,
    ]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _arg_storage_signature: Callable[[list[AbstractValue]], tuple[str, ...]]
    _apply_summary_effects: Callable[..., TypeEnv]

    _dict_possible_read_value: Callable[..., AbstractValue]
    _static_tuple_index_value: Callable[..., AbstractValue | None]
    _static_tuple_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_tuple_search_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _tuple_runtime_const: Callable[..., object]
    _static_list_index_value: Callable[..., AbstractValue | None]
    _static_list_pop_value: Callable[..., AbstractValue]
    _static_set_pop_value: Callable[..., AbstractValue]
    _static_list_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _list_prefix_const: Callable[
        ...,
        tuple[str, tuple[AbstractValue, ...]]
        | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]],
    ]
    _static_list_prefix_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _static_list_prefix_tail_child_facts: Callable[
        ..., tuple[frozenset[str], frozenset[str]] | None
    ]
    _list_prefix_const_preserving_tail: Callable[
        ...,
        tuple[str, tuple[AbstractValue, ...]]
        | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]],
    ]
    _receiver_has_kind: Callable[..., bool]
    _static_dict_entries: Callable[..., tuple[tuple[object, AbstractValue], ...] | None]
    _infer_sequence_getitem: Callable[..., AbstractValue | None]
    _infer_sequence_getitem_raw: Callable[..., AbstractValue | None]
    _sequence_getitem_may_raise_stop_iteration: Callable[..., bool]
    _apply_sequence_getitem_effects: Callable[..., TypeEnv]


class SequenceValues:
    """Infer static index, pop, and entries values for tuple/list/set."""

    def _dict_possible_read_value(
        self: _SequenceValuesHost,
        receiver: AbstractValue,
        value_storage_type: str,
        origin: str,
        key_value: AbstractValue | None = None,
    ) -> AbstractValue:
        static_dict_possible_values = (
            # Cross-responsibility host contract.
            self._static_dict_possible_values  # pyright: ignore[reportPrivateUsage]
        )
        possible = static_dict_possible_values(receiver, key_value)
        if possible is None:
            return AbstractValue.from_type_set(
                TypeSet.from_iterable(
                    type_members_from_storage_type(value_storage_type)
                ),
                object_ids=receiver.contained_object_ids,
                local_ref_targets=receiver.local_ref_targets,
                origin=origin,
            )
        if receiver.local_ref_targets:
            possible = replace(
                possible,
                local_ref_targets=possible.local_ref_targets
                | receiver.local_ref_targets,
            )
        if receiver.contained_object_ids:
            possible = replace(
                possible,
                object_ids=possible.object_ids | receiver.contained_object_ids,
            )
        return possible.with_type_set(possible.type_set, origin=origin)

    def _static_tuple_index_value(
        self: _SequenceValuesHost, receiver: AbstractValue, position: int
    ) -> AbstractValue | None:
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_tuple_entries(receiver)
        if entries is not None:
            if position < 0 or position >= len(entries):
                return None
            return entries[position]
        const_tuple = tuple_runtime_const(receiver)
        if isinstance(const_tuple, tuple):
            tuple_items = cast(tuple[object, ...], const_tuple)
        else:
            tuple_items = ()
        if 0 <= position < len(tuple_items):
            return AbstractValue.of_type(
                literal_type(tuple_items[position]),
                const_value=tuple_items[position],
                origin="tuple index",
            )
        if position < 0:
            return None
        return None

    def _static_tuple_entries(
        self: _SequenceValuesHost, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        if not isinstance(receiver.const_value, tuple):
            return None
        raw_const = cast(tuple[object, ...], receiver.const_value)
        if len(raw_const) != 3:
            return None
        marker, _, raw_entries = raw_const
        entries = raw_entries
        if marker != "tuple_static" or not isinstance(entries, tuple):
            return None
        entry_items = cast(tuple[object, ...], entries)
        if not all(isinstance(entry, AbstractValue) for entry in entry_items):
            return None
        return cast(tuple[AbstractValue, ...], entry_items)

    def _static_tuple_search_entries(
        self: _SequenceValuesHost, receiver: AbstractValue, typ: TypeKey
    ) -> tuple[AbstractValue, ...] | None:
        static_tuple_entries = (
            # Cross-responsibility host contract.
            self._static_tuple_entries  # pyright: ignore[reportPrivateUsage]
        )
        tuple_runtime_const = (
            # Cross-responsibility host contract.
            self._tuple_runtime_const  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_tuple_entries(receiver)
        if entries is not None:
            return entries
        const_tuple = tuple_runtime_const(receiver)
        if not isinstance(const_tuple, tuple):
            return None
        tuple_items = cast(tuple[object, ...], const_tuple)
        if len(tuple_items) != len(typ.args):
            return None
        return tuple(
            AbstractValue.of_type(
                str(element_type), const_value=item, origin="tuple search item"
            )
            for element_type, item in zip(typ.args, tuple_items, strict=True)
        )

    def _tuple_runtime_const(
        self: _SequenceValuesHost, receiver: AbstractValue
    ) -> object:
        if not isinstance(receiver.const_value, tuple):
            return receiver.const_value
        raw_const = cast(tuple[object, ...], receiver.const_value)
        if len(raw_const) == 3 and raw_const[0] == "tuple_static":
            return raw_const[1]
        return raw_const

    def _static_list_index_value(
        self: _SequenceValuesHost, receiver: AbstractValue, index: AbstractValue
    ) -> AbstractValue | None:
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_list_entries(receiver)
        if not isinstance(index.const_value, int):
            return None
        if entries is not None:
            position = index.const_value
            if position < 0:
                position += len(entries)
            if position < 0 or position >= len(entries):
                raise TypeFlowError(f"list index {index.const_value} is out of range")
            return entries[position]
        prefix = static_list_prefix_entries(receiver)
        if (
            prefix is not None
            and index.const_value >= 0
            and index.const_value < len(prefix)
        ):
            return prefix[index.const_value]
        return None

    def _static_list_pop_value(
        self: _SequenceValuesHost,
        receiver: AbstractValue,
        args: list[AbstractValue],
        element_type: str,
    ) -> AbstractValue:
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        static_list_prefix_entries = (
            # Cross-responsibility host contract.
            self._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
        )
        type_set_assignable_to = (
            # Cross-responsibility host contract.
            self._type_set_assignable_to  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_list_entries(receiver)
        if entries:
            if not args:
                return entries[-1].with_type_set(
                    entries[-1].type_set, origin="list.pop"
                )
            if len(args) == 1 and isinstance(args[0].const_value, int):
                position = args[0].const_value
                if position < 0:
                    position += len(entries)
                if position < 0 or position >= len(entries):
                    raise TypeFlowError(
                        f"list index {args[0].const_value} is out of range"
                    )
                return entries[position].with_type_set(
                    entries[position].type_set, origin="list.pop"
                )
            if len(args) == 1 and type_set_assignable_to(args[0].type_set, "int64"):
                value = AbstractValue.bottom()
                for entry in entries:
                    value = value.join(entry, max_members=self.max_variant_members)
                return value.with_type_set(value.type_set, origin="list.pop")
        if entries == ():
            raise TypeFlowError("list.pop on statically empty list")
        prefix = static_list_prefix_entries(receiver)
        if (
            prefix is not None
            and len(args) == 1
            and isinstance(args[0].const_value, int)
        ):
            position = args[0].const_value
            if position >= 0 and position < len(prefix):
                return prefix[position].with_type_set(
                    prefix[position].type_set, origin="list.pop"
                )
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
            object_ids=receiver.contained_object_ids,
            local_ref_targets=receiver.local_ref_targets,
            origin="list.pop",
        )

    def _static_set_pop_value(
        self: _SequenceValuesHost, receiver: AbstractValue, element_type: str
    ) -> AbstractValue:
        static_list_entries = (
            # Cross-responsibility host contract.
            self._static_list_entries  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_list_entries(receiver)
        if entries:
            value = AbstractValue.bottom()
            for entry in entries:
                value = value.join(entry, max_members=self.max_variant_members)
            return value.with_type_set(value.type_set, origin="set.pop")
        if entries == ():
            raise TypeFlowError("set.pop on statically empty set")
        return AbstractValue.from_type_set(
            TypeSet.from_iterable(type_members_from_storage_type(element_type)),
            object_ids=receiver.contained_object_ids,
            local_ref_targets=receiver.local_ref_targets,
            origin="set.pop",
        )

    def _static_list_entries(
        self: _SequenceValuesHost, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        if receiver.const_value is UNKNOWN_CONST or not isinstance(
            receiver.const_value, tuple
        ):
            return None
        raw_entries = cast(tuple[object, ...], receiver.const_value)
        entries: list[AbstractValue] = []
        for item in raw_entries:
            if not isinstance(item, AbstractValue):
                return None
            entries.append(item)
        return tuple(entries)

    def _list_prefix_const(
        self: _SequenceValuesHost,
        entries: Iterable[AbstractValue],
        *,
        tail_local_ref_targets: frozenset[str] | None = None,
        tail_contained_object_ids: frozenset[str] | None = None,
        tail_child_facts_known: bool = False,
    ) -> (
        tuple[str, tuple[AbstractValue, ...]]
        | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]
    ):
        prefix = tuple(entries)
        tail_local_ref_targets = tail_local_ref_targets or frozenset()
        tail_contained_object_ids = tail_contained_object_ids or frozenset()
        if (
            tail_child_facts_known
            or tail_local_ref_targets
            or tail_contained_object_ids
        ):
            return (
                "list_prefix",
                prefix,
                tail_local_ref_targets,
                tail_contained_object_ids,
            )
        return ("list_prefix", prefix)

    def _static_list_prefix_entries(
        self: _SequenceValuesHost, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None:
        if not isinstance(receiver.const_value, tuple):
            return None
        raw_const = cast(tuple[object, ...], receiver.const_value)
        if len(raw_const) not in {2, 4}:
            return None
        marker, raw_entries = raw_const[:2]
        entries = raw_entries
        if marker != "list_prefix" or not isinstance(entries, tuple):
            return None
        for item in cast(tuple[object, ...], entries):
            if not isinstance(item, AbstractValue):
                return None
        return cast(tuple[AbstractValue, ...], entries)

    def _static_list_prefix_tail_child_facts(
        self: _SequenceValuesHost,
        receiver: AbstractValue,
    ) -> tuple[frozenset[str], frozenset[str]] | None:
        if not isinstance(receiver.const_value, tuple):
            return None
        raw_const = cast(tuple[object, ...], receiver.const_value)
        if len(raw_const) != 4:
            return None
        marker, entries, local_ref_targets, contained_object_ids = raw_const
        if marker != "list_prefix" or not isinstance(entries, tuple):
            return None
        if not isinstance(local_ref_targets, frozenset) or not isinstance(
            contained_object_ids, frozenset
        ):
            return None
        if not all(
            isinstance(item, str)
            for item in (*local_ref_targets, *contained_object_ids)
        ):
            return None
        return (
            frozenset(item for item in local_ref_targets if isinstance(item, str)),
            frozenset(item for item in contained_object_ids if isinstance(item, str)),
        )

    def _list_prefix_const_preserving_tail(
        self: _SequenceValuesHost,
        receiver: AbstractValue,
        entries: Iterable[AbstractValue],
    ) -> (
        tuple[str, tuple[AbstractValue, ...]]
        | tuple[str, tuple[AbstractValue, ...], frozenset[str], frozenset[str]]
    ):
        static_list_prefix_tail_child_facts = (
            # Cross-responsibility host contract.
            self._static_list_prefix_tail_child_facts  # pyright: ignore[reportPrivateUsage]
        )
        list_prefix_const = (
            # Cross-responsibility host contract.
            self._list_prefix_const  # pyright: ignore[reportPrivateUsage]
        )
        tail_facts = static_list_prefix_tail_child_facts(receiver)
        if tail_facts is None:
            return list_prefix_const(entries)
        tail_local_ref_targets, tail_contained_object_ids = tail_facts
        return list_prefix_const(
            entries,
            tail_local_ref_targets=tail_local_ref_targets,
            tail_contained_object_ids=tail_contained_object_ids,
            tail_child_facts_known=True,
        )

    def _receiver_has_kind(
        self: _SequenceValuesHost, receiver: AbstractValue, kind: TypeKind
    ) -> bool:
        return any(member.kind == kind for member in receiver.type_set.members)

    def _static_dict_entries(
        self: _SequenceValuesHost, receiver: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None:
        if receiver.const_value is UNKNOWN_CONST or not isinstance(
            receiver.const_value, tuple
        ):
            return None
        raw_entries = cast(tuple[object, ...], receiver.const_value)
        entries: list[tuple[object, AbstractValue]] = []
        for item in raw_entries:
            if not isinstance(item, tuple):
                return None
            item_tuple = cast(tuple[object, ...], item)
            if len(item_tuple) != 2:
                return None
            key, value = item_tuple
            if not (
                is_static_dict_key(key) or is_dynamic_dict_key_marker(key)
            ) or not isinstance(value, AbstractValue):
                return None
            entries.append((key, value))
        return normalize_static_dict_entries(tuple(entries))

    def _infer_sequence_getitem(
        self: _SequenceValuesHost,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        index: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue | None:
        infer_sequence_getitem_raw = (
            # Cross-responsibility host contract.
            self._infer_sequence_getitem_raw  # pyright: ignore[reportPrivateUsage]
        )
        read_sequence_item_value = (
            # Cross-responsibility host contract.
            self._read_sequence_item_value  # pyright: ignore[reportPrivateUsage]
        )
        raw = infer_sequence_getitem_raw(receiver, receiver_type, index, env)
        return read_sequence_item_value(raw) if raw is not None else None

    def _infer_sequence_getitem_raw(
        self: _SequenceValuesHost,
        receiver: AbstractValue,
        receiver_type: TypeKey,
        index: AbstractValue,
        env: TypeEnv | None = None,
    ) -> AbstractValue | None:
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_sequence_getitem_raw = (
            # Cross-responsibility host contract.
            self._infer_sequence_getitem_raw  # pyright: ignore[reportPrivateUsage]
        )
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
        if is_ref_like_type(receiver_type):
            inner = read_ref_like_value(
                receiver.with_type_set(
                    TypeSet.of(receiver_type),
                    origin="sequence __getitem__ ref receiver",
                )
            )
            result = AbstractValue.bottom()
            matched = False
            for inner_type in inner.type_set.members:
                item = infer_sequence_getitem_raw(inner, inner_type, index, env)
                if item is None:
                    continue
                matched = True
                result = result.join(item, max_members=self.max_variant_members)
            return result if matched else None
        result = AbstractValue.bottom()
        matched = False
        narrowed_receiver = receiver.with_type_set(
            TypeSet.of(receiver_type), origin="sequence __getitem__ receiver"
        )
        for class_def in dispatch_classes_for_type(receiver_type):
            method = lookup_method(class_def, "__getitem__")
            if method is None:
                continue
            narrowed = narrow_args_for_params(method, [narrowed_receiver, index])
            if narrowed is None:
                continue
            matched = True
            item = solve_method_summary(
                class_def, method, narrowed[0], narrowed[1:], env=env
            )
            result = result.join(item, max_members=self.max_variant_members)
        return result if matched else None

    def _sequence_getitem_may_raise_stop_iteration(
        self: _SequenceValuesHost,
        receiver: AbstractValue,
        index: AbstractValue,
        env: TypeEnv | None,
    ) -> bool:
        is_builtin_indexable_type = (
            # Cross-responsibility host contract.
            self._is_builtin_indexable_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        sequence_getitem_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._sequence_getitem_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        value_may_support_index_access = (
            # Cross-responsibility host contract.
            self._value_may_support_index_access  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method_call = (
            # Cross-responsibility host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top:
            return True
        current = env or TypeEnv()
        saw_applicable = False
        for receiver_type in receiver.type_set.members:
            if is_builtin_indexable_type(receiver_type):
                saw_applicable = True
                continue
            if is_ref_like_type(receiver_type):
                inner = read_ref_like_value(
                    receiver.with_type_set(
                        TypeSet.of(receiver_type),
                        origin="sequence __getitem__ ref receiver",
                    )
                )
                inner_result = sequence_getitem_may_raise_stop_iteration(
                    inner, index, env
                )
                saw_applicable = (
                    saw_applicable
                    or inner_result
                    or value_may_support_index_access(inner)
                )
                if inner_result:
                    return True
                continue
            receiver_value = receiver.with_type_set(
                TypeSet.of(receiver_type), origin="sequence __getitem__ receiver"
            )
            for class_def in dispatch_classes_for_type(receiver_type):
                for method in lookup_methods(class_def, "__getitem__"):
                    prepared = prepare_method_call(
                        method,
                        receiver_value,
                        [index],
                        (None,),
                        current,
                        class_def=class_def,
                    )
                    if prepared is None:
                        continue
                    specialized, _, _ = prepared
                    saw_applicable = True
                    if function_may_raise_stop_iteration(specialized):
                        return True
        return env is None and not saw_applicable

    def _apply_sequence_getitem_effects(
        self: _SequenceValuesHost,
        receiver_expr: Expr,
        receiver: AbstractValue,
        index_expr: Expr,
        index: AbstractValue,
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        apply_unknown_external_call_effects = (
            # Cross-responsibility host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        is_builtin_indexable_type = (
            # Cross-responsibility host contract.
            self._is_builtin_indexable_type  # pyright: ignore[reportPrivateUsage]
        )
        is_ref_like_type = (
            # Cross-responsibility host contract.
            self._is_ref_like_type  # pyright: ignore[reportPrivateUsage]
        )
        read_ref_like_value = (
            # Cross-responsibility host contract.
            self._read_ref_like_value  # pyright: ignore[reportPrivateUsage]
        )
        apply_sequence_getitem_effects = (
            # Cross-responsibility host contract.
            self._apply_sequence_getitem_effects  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        lookup_methods = (
            # Cross-responsibility host contract.
            self._lookup_methods  # pyright: ignore[reportPrivateUsage]
        )
        prepare_method_call = (
            # Cross-responsibility host contract.
            self._prepare_method_call  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        arg_storage_signature = (
            # Cross-responsibility host contract.
            self._arg_storage_signature  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        solve_method_summary = (
            # Cross-responsibility host contract.
            self._solve_method_summary  # pyright: ignore[reportPrivateUsage]
        )
        apply_summary_effects = (
            # Cross-responsibility host contract.
            self._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
        )
        if receiver.type_set.is_top:
            current = env.invalidate_value_fields(receiver, preserve_possible=True)
            if self.policy.unknown_external_calls == "allow":
                current = apply_unknown_external_call_effects(
                    (index_expr,), [index], current
                )
            return current
        current = env
        for receiver_type in receiver.type_set.members:
            if is_builtin_indexable_type(receiver_type):
                continue
            if is_ref_like_type(receiver_type):
                inner = read_ref_like_value(
                    receiver.with_type_set(
                        TypeSet.of(receiver_type),
                        origin="sequence __getitem__ ref receiver",
                    )
                )
                current = apply_sequence_getitem_effects(
                    receiver_expr,
                    inner,
                    index_expr,
                    index,
                    current,
                    stop_iteration_only=stop_iteration_only,
                )
                continue
            receiver_value = receiver.with_type_set(
                TypeSet.of(receiver_type), origin="sequence __getitem__ receiver"
            )
            for class_def in dispatch_classes_for_type(receiver_type):
                for method in lookup_methods(class_def, "__getitem__"):
                    prepared = prepare_method_call(
                        method,
                        receiver_value,
                        [index],
                        (index_expr,),
                        current,
                        class_def=class_def,
                    )
                    if prepared is None:
                        continue
                    specialized, narrowed_receiver, narrowed_tail = prepared
                    if stop_iteration_only and not function_may_raise_stop_iteration(
                        specialized
                    ):
                        continue
                    call_args = [narrowed_receiver, *narrowed_tail]
                    key = FunctionKey(
                        name=f"{class_def.name}.{specialized.name}",
                        arg_storage_types=arg_storage_signature(call_args),
                        module=specialized.module,
                        param_signature=tuple(
                            param.annotation for param in specialized.params
                        ),
                    )
                    summary = summaries.get(key)
                    if summary is None:
                        _ = solve_method_summary(
                            class_def, specialized, narrowed_receiver, narrowed_tail
                        )
                        summary = summaries.get(key)
                    if summary is not None:
                        current = apply_summary_effects(
                            summary,
                            (receiver_expr, index_expr),
                            call_args,
                            current,
                            materialization_site=f"getitem:{id(receiver_expr)}:{id(index_expr)}",
                        )
        return current
