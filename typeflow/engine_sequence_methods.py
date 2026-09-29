"""TypeFlow sequence builtin method responsibilities."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import replace
from typing import Protocol

__all__ = ["SequenceMethods"]

from typeflow.builtin_sequence_method_phase import (
    BUILTIN_METHOD_UNHANDLED,
    BuiltinSequenceMethodPhase,
)
from typeflow.domain import AbstractValue, TypeEnv, TypeSet
from typeflow.engine_constants import STATIC_SEARCH_MISSING
from typeflow.engine_helpers import (
    is_static_dict_key,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import MethodCall
from typeflow.types import TypeKey, TypeKind, parse_type, type_members_from_storage_type


class _SequenceMethodsHost(Protocol):
    """sequence builtin 分派所需的最小宿主协作契约。"""

    max_variant_members: int

    _infer_builtin_type_object_method: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_dunder_str_method: Callable[
        [AbstractValue, list[AbstractValue]], AbstractValue | None
    ]
    _infer_str_method: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None], AbstractValue
    ]
    _infer_primitive_operator_method: Callable[
        [str, AbstractValue, list[AbstractValue]], AbstractValue | None
    ]
    _infer_builtin_sequence_method: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None | object,
    ]
    _infer_membership_op: Callable[[str, AbstractValue, AbstractValue], AbstractValue]
    _infer_invoke_with_values: Callable[..., AbstractValue]

    _type_assignable_to: Callable[..., bool]
    _type_set_assignable_to: Callable[..., bool]
    _type_sets_may_overlap: Callable[[TypeSet, TypeSet], bool]
    _value_assignable_to_storage: Callable[[AbstractValue, str], bool]
    _iterable_value_assignable_to_storage: Callable[[AbstractValue, str], bool]
    _iter_element_type_set: Callable[[AbstractValue], TypeSet]
    _iter_element_storage_type: Callable[[AbstractValue, TypeSet | None], str]
    _iter_element_value_from_storage: Callable[
        [AbstractValue, str, str | None], AbstractValue
    ]
    _single_container_element_storage: Callable[[AbstractValue, TypeKind], str | None]
    _container_site_id: Callable[[MethodCall | None, str], str]

    _check_bool_like: Callable[[AbstractValue, str], None]
    _check_hashable_value: Callable[[AbstractValue, str], None]
    _check_hashable_type: Callable[[TypeKey, str], None]
    _check_hashable_type_set: Callable[[TypeSet, str], None]
    _check_optional_str_bounds: Callable[[Sequence[AbstractValue], str], None]
    _check_higher_order_callable_accepts_all: Callable[
        [str, AbstractValue, list[AbstractValue], TypeEnv], None
    ]
    _check_orderable_candidates: Callable[[str, tuple[AbstractValue, ...]], None]

    _static_list_entries: Callable[[AbstractValue], tuple[AbstractValue, ...] | None]
    _static_tuple_search_entries: Callable[
        [AbstractValue, TypeKey], tuple[AbstractValue, ...] | None
    ]
    _static_list_search_result: Callable[
        [str, AbstractValue, AbstractValue, tuple[int, ...]], int | object | None
    ]
    _static_range_search_result: Callable[
        [str, AbstractValue, AbstractValue], int | object | None
    ]
    _static_sequence_search_result: Callable[
        [str, tuple[AbstractValue, ...] | None, AbstractValue, tuple[int, ...]],
        int | object | None,
    ]
    _static_sequence_missing_search_message: Callable[[str, AbstractValue], str]
    _static_str_bounds: Callable[[Sequence[AbstractValue]], tuple[int, ...] | None]
    _static_list_pop_value: Callable[
        [AbstractValue, list[AbstractValue], str], AbstractValue
    ]
    _static_set_pop_value: Callable[[AbstractValue, str], AbstractValue]

    _dict_receiver_key_value_types: Callable[
        [AbstractValue, TypeKey], tuple[TypeKey, TypeKey]
    ]
    _dict_update_has_keyword_source: Callable[[Sequence[AbstractValue]], bool]
    _dict_update_source_key_value_types: Callable[
        [AbstractValue, TypeKey], tuple[TypeKey, TypeKey] | None
    ]
    _dict_possible_read_value: Callable[
        [AbstractValue, str, str, AbstractValue | None], AbstractValue
    ]
    _static_dict_entries: Callable[
        [AbstractValue], tuple[tuple[object, AbstractValue], ...] | None
    ]
    _static_dict_key_value: Callable[
        [AbstractValue, AbstractValue], AbstractValue | None
    ]
    _static_dict_key_present: Callable[[AbstractValue, AbstractValue], bool | None]
    _static_dict_popitem_value: Callable[[AbstractValue, str, str], AbstractValue]
    _static_dict_dynamic_key_cannot_match: Callable[
        [tuple[tuple[object, AbstractValue], ...], AbstractValue], bool
    ]
    _dict_view_local_ref_targets: Callable[
        [str, Iterable[tuple[object, AbstractValue]]], frozenset[str]
    ]
    _dict_view_contained_object_ids: Callable[
        [str, Iterable[tuple[object, AbstractValue]]],
        frozenset[str],
    ]

    _static_set_value_present: Callable[[AbstractValue, AbstractValue], bool | None]
    _static_set_relation_result: Callable[
        [str, AbstractValue, AbstractValue], bool | None
    ]
    _static_set_multi_entries: Callable[
        [str, AbstractValue, Sequence[AbstractValue]], tuple[AbstractValue, ...] | None
    ]
    _set_binary_result_local_ref_targets: Callable[
        [str, AbstractValue, Sequence[AbstractValue]], frozenset[str]
    ]
    _set_binary_result_contained_object_ids: Callable[
        [str, AbstractValue, Sequence[AbstractValue]], frozenset[str]
    ]
    _values_local_ref_targets: Callable[
        [Iterable[AbstractValue], TypeEnv | None], frozenset[str]
    ]
    _values_contained_object_ids: Callable[
        [Iterable[AbstractValue], TypeEnv | None], frozenset[str]
    ]
    _list_sort_key_reverse_args: Callable[
        [list[AbstractValue]], tuple[AbstractValue | None, AbstractValue | None]
    ]

    _infer_builtin_method: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_search: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_pop: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_dict_methods: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_views: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_contains: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_set_methods: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_mutators: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_sort: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]
    _infer_sequence_clear: Callable[
        [str, AbstractValue, list[AbstractValue], MethodCall | None],
        AbstractValue | None,
    ]


class SequenceMethods(BuiltinSequenceMethodPhase):
    """推导 sequence builtin method 的返回值和 effects。"""

    def _infer_builtin_method(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        if not receiver.type_set.members:
            return None

        type_object_builtin = self._infer_builtin_type_object_method(
            name, receiver, args, call_expr
        )

        if type_object_builtin is not None:
            return type_object_builtin

        if name == "__str__":
            return self._infer_dunder_str_method(receiver, args)

        primitive_operator_method = self._infer_primitive_operator_method(
            name, receiver, args
        )
        if primitive_operator_method is not None:
            return primitive_operator_method
        # Step 1：复制、字符串和可变序列方法先由独立阶段处理。
        sequence_result = self._infer_builtin_sequence_method(
            name, receiver, args, call_expr
        )
        if sequence_result is not BUILTIN_METHOD_UNHANDLED:
            if isinstance(sequence_result, AbstractValue) or sequence_result is None:
                return sequence_result
            return None
        result = self._infer_sequence_search(name, receiver, args, call_expr)
        if result is not None:
            return result
        result = self._infer_sequence_pop(name, receiver, args, call_expr)
        if result is not None:
            return result
        result = self._infer_sequence_dict_methods(name, receiver, args, call_expr)
        if result is not None:
            return result
        result = self._infer_sequence_views(name, receiver, args, call_expr)
        if result is not None:
            return result
        result = self._infer_sequence_contains(name, receiver, args, call_expr)
        if result is not None:
            return result
        result = self._infer_sequence_set_methods(name, receiver, args, call_expr)
        if result is not None:
            return result
        result = self._infer_sequence_mutators(name, receiver, args, call_expr)
        if result is not None:
            return result
        result = self._infer_sequence_sort(name, receiver, args, call_expr)
        if result is not None:
            return result
        return self._infer_sequence_clear(name, receiver, args, call_expr)

    def _infer_sequence_search(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 search 分支。"""
        if name in {"index", "count"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ == parse_type("str"):
                    result = result.join(
                        self._infer_str_method(name, receiver, args, call_expr),
                        max_members=self.max_variant_members,
                    )
                    continue
                if typ == parse_type("range"):
                    if len(args) != 1:
                        raise TypeFlowError(f"range.{name} expects 1 argument")
                    if not self._type_set_assignable_to(args[0].type_set, "int64"):
                        raise TypeFlowError(
                            f"range.{name} cannot accept "
                            f"{args[0].type_set.to_storage_type()} for range value"
                        )
                    const_result = self._static_range_search_result(
                        name, receiver, args[0]
                    )
                    if const_result is STATIC_SEARCH_MISSING:
                        raise TypeFlowError(
                            self._static_sequence_missing_search_message(
                                "range", args[0]
                            )
                        )
                    if const_result is not None:
                        result = result.join(
                            AbstractValue.of_type(
                                "int64",
                                const_value=const_result,
                                origin=f"range.{name}",
                            ),
                            max_members=self.max_variant_members,
                        )
                    else:
                        result = result.join(
                            AbstractValue.of_type("int64", origin=f"range.{name}"),
                            max_members=self.max_variant_members,
                        )
                    continue
                if typ.kind == TypeKind.TUPLE:
                    if name == "count" and len(args) != 1:
                        raise TypeFlowError("tuple.count expects 1 argument")
                    if name == "index" and len(args) not in {1, 2, 3}:
                        raise TypeFlowError("tuple.index expects 1 to 3 arguments")
                    element_set = (
                        TypeSet.from_iterable(typ.args)
                        if typ.args
                        else TypeSet.bottom()
                    )
                    if typ.args and not self._type_sets_may_overlap(
                        args[0].type_set, element_set
                    ):
                        raise TypeFlowError(
                            f"tuple.{name} cannot accept "
                            f"{args[0].type_set.to_storage_type()} for tuple element "
                            f"type {element_set.to_storage_type()}"
                        )
                    bounds: tuple[int, ...] | None = ()
                    if name == "index" and len(args) > 1:
                        self._check_optional_str_bounds(args[1:], "tuple.index")
                        bounds = self._static_str_bounds(args[1:])
                    const_result = (
                        self._static_sequence_search_result(
                            name,
                            self._static_tuple_search_entries(receiver, typ),
                            args[0],
                            bounds or (),
                        )
                        if bounds is not None
                        else None
                    )
                    if const_result is STATIC_SEARCH_MISSING:
                        raise TypeFlowError(
                            self._static_sequence_missing_search_message(
                                "tuple", args[0]
                            )
                        )
                    if const_result is not None:
                        result = result.join(
                            AbstractValue.of_type(
                                "int64",
                                const_value=const_result,
                                origin=f"tuple.{name}",
                            ),
                            max_members=self.max_variant_members,
                        )
                    else:
                        result = result.join(
                            AbstractValue.of_type("int64", origin=f"tuple.{name}"),
                            max_members=self.max_variant_members,
                        )
                    continue
                if typ.kind == TypeKind.ARRAY and typ.args:
                    if name == "count" and len(args) != 1:
                        raise TypeFlowError("array.count expects 1 argument")
                    if name == "index" and len(args) not in {1, 2, 3}:
                        raise TypeFlowError("array.index expects 1 to 3 arguments")
                    element_type = str(typ.args[0])
                    if not self._type_set_assignable_to(args[0].type_set, element_type):
                        raise TypeFlowError(
                            f"array.{name} cannot accept "
                            f"{args[0].type_set.to_storage_type()} for array element "
                            f"type {element_type}"
                        )
                    bounds: tuple[int, ...] | None = ()
                    if name == "index" and len(args) > 1:
                        self._check_optional_str_bounds(args[1:], "array.index")
                        bounds = self._static_str_bounds(args[1:])
                    const_result = (
                        self._static_sequence_search_result(
                            name,
                            self._static_list_entries(receiver),
                            args[0],
                            bounds or (),
                        )
                        if bounds is not None
                        else None
                    )
                    if const_result is STATIC_SEARCH_MISSING:
                        raise TypeFlowError(
                            self._static_sequence_missing_search_message(
                                "array", args[0]
                            )
                        )
                    if const_result is not None:
                        result = result.join(
                            AbstractValue.of_type(
                                "int64",
                                const_value=const_result,
                                origin=f"array.{name}",
                            ),
                            max_members=self.max_variant_members,
                        )
                    else:
                        result = result.join(
                            AbstractValue.of_type("int64", origin=f"array.{name}"),
                            max_members=self.max_variant_members,
                        )
                    continue
                if typ.kind not in {TypeKind.LIST, TypeKind.ILIST} or not typ.args:
                    return None
                if name == "count" and len(args) != 1:
                    raise TypeFlowError("list.count expects 1 argument")
                if name == "index" and len(args) not in {1, 2, 3}:
                    raise TypeFlowError("list.index expects 1 to 3 arguments")
                element_type = self._single_container_element_storage(
                    receiver, typ.kind
                ) or str(typ.args[0])
                if not self._type_set_assignable_to(args[0].type_set, element_type):
                    raise TypeFlowError(
                        f"list.{name} cannot accept "
                        f"{args[0].type_set.to_storage_type()} for list element "
                        f"type {element_type}"
                    )
                bounds: tuple[int, ...] | None = ()
                if name == "index" and len(args) > 1:
                    self._check_optional_str_bounds(args[1:], "list.index")
                    bounds = self._static_str_bounds(args[1:])
                const_result = (
                    self._static_list_search_result(
                        name, receiver, args[0], bounds or ()
                    )
                    if bounds is not None
                    else None
                )
                if const_result is STATIC_SEARCH_MISSING:
                    raise TypeFlowError(
                        self._static_sequence_missing_search_message("list", args[0])
                    )
                if const_result is not None:
                    result = result.join(
                        AbstractValue.of_type(
                            "int64", const_value=const_result, origin=f"list.{name}"
                        ),
                        max_members=self.max_variant_members,
                    )
                else:
                    result = result.join(
                        AbstractValue.of_type("int64", origin=f"list.{name}"),
                        max_members=self.max_variant_members,
                    )
            return result

    def _infer_sequence_pop(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 pop 分支。"""
        if name == "pop":
            result = AbstractValue.bottom()
            handled = False
            for typ in receiver.type_set.members:
                if typ.kind == TypeKind.LIST and typ.args:
                    handled = True
                    if len(args) > 1:
                        raise TypeFlowError("list.pop expects 0 or 1 argument")
                    element_type = self._single_container_element_storage(
                        receiver, TypeKind.LIST
                    ) or str(typ.args[0])
                    value = self._static_list_pop_value(receiver, args, element_type)
                    result = result.join(value, max_members=self.max_variant_members)
                elif typ.kind == TypeKind.SET and typ.args:
                    handled = True
                    if args:
                        raise TypeFlowError("set.pop expects 0 arguments")
                    element_type = self._single_container_element_storage(
                        receiver, TypeKind.SET
                    ) or str(typ.args[0])
                    value = self._static_set_pop_value(receiver, element_type)
                    result = result.join(value, max_members=self.max_variant_members)
                elif typ.kind == TypeKind.DICT and len(typ.args) == 2:
                    continue
                else:
                    return None
            if handled:
                return result.with_type_set(result.type_set, origin="pop")

    def _infer_sequence_dict_methods(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 dict_methods 分支。"""
        if name in {"get", "update", "pop", "popitem", "setdefault"} and any(
            typ.kind == TypeKind.DICT for typ in receiver.type_set.members
        ):
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                    return None
                key_type_key, value_type_key = self._dict_receiver_key_value_types(
                    receiver, typ
                )
                key_type = str(key_type_key)
                value_type = str(value_type_key)
                if name == "get":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.get expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(
                            "dict.get cannot accept key type "
                            f"{args[0].type_set.to_storage_type()} for dict key type "
                            f"{key_type_key}"
                        )
                    self._check_hashable_value(args[0], "dict key")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(
                            precise.with_type_set(precise.type_set, origin="dict.get"),
                            max_members=self.max_variant_members,
                        )
                    else:
                        dict_entries = self._static_dict_entries(receiver)
                        present = (
                            self._static_dict_key_present(receiver, args[0])
                            if dict_entries is not None
                            else None
                        )
                        if dict_entries is not None and (
                            present is False
                            or self._static_dict_dynamic_key_cannot_match(
                                dict_entries, args[0]
                            )
                        ):
                            fallback = (
                                args[1]
                                if len(args) == 2
                                else AbstractValue.of_type(
                                    "NoneType", origin="dict.get"
                                )
                            )
                            result = result.join(
                                fallback.with_type_set(
                                    fallback.type_set, origin="dict.get"
                                ),
                                max_members=self.max_variant_members,
                            )
                        else:
                            possible = self._dict_possible_read_value(
                                receiver, value_type, "dict.get", args[0]
                            )
                            result = result.join(
                                possible, max_members=self.max_variant_members
                            )
                            if present is not True:
                                if len(args) == 2:
                                    result = result.join(
                                        args[1].with_type_set(
                                            args[1].type_set, origin="dict.get"
                                        ),
                                        max_members=self.max_variant_members,
                                    )
                                else:
                                    result = result.join(
                                        AbstractValue.of_type(
                                            "NoneType", origin="dict.get"
                                        ),
                                        max_members=self.max_variant_members,
                                    )
                elif name == "pop":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.pop expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(
                            "dict.pop cannot accept key type "
                            f"{args[0].type_set.to_storage_type()} for dict key type "
                            f"{key_type_key}"
                        )
                    self._check_hashable_value(args[0], "dict key")
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(
                            precise.with_type_set(precise.type_set, origin="dict.pop"),
                            max_members=self.max_variant_members,
                        )
                    else:
                        dict_entries = self._static_dict_entries(receiver)
                        present = (
                            self._static_dict_key_present(receiver, args[0])
                            if dict_entries is not None
                            else None
                        )
                        if dict_entries is not None and (
                            present is False
                            or self._static_dict_dynamic_key_cannot_match(
                                dict_entries, args[0]
                            )
                        ):
                            if len(args) == 2:
                                result = result.join(
                                    args[1].with_type_set(
                                        args[1].type_set, origin="dict.pop"
                                    ),
                                    max_members=self.max_variant_members,
                                )
                            else:
                                if is_static_dict_key(args[0].const_value):
                                    raise TypeFlowError(
                                        f"dict.pop missing static key {args[0].const_value!r}"
                                    )
                                raise TypeFlowError(
                                    "dict.pop missing key type "
                                    f"{args[0].type_set.to_storage_type()} in static dict"
                                )
                        else:
                            possible = self._dict_possible_read_value(
                                receiver, value_type, "dict.pop", args[0]
                            )
                            result = result.join(
                                possible, max_members=self.max_variant_members
                            )
                            if len(args) == 2 and present is not True:
                                result = result.join(
                                    args[1].with_type_set(
                                        args[1].type_set, origin="dict.pop"
                                    ),
                                    max_members=self.max_variant_members,
                                )
                elif name == "popitem":
                    if args:
                        raise TypeFlowError("dict.popitem expects 0 arguments")
                    result = result.join(
                        self._static_dict_popitem_value(receiver, key_type, value_type),
                        max_members=self.max_variant_members,
                    )
                elif name == "setdefault":
                    if len(args) not in {1, 2}:
                        raise TypeFlowError("dict.setdefault expects 1 or 2 arguments")
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(
                            "dict.setdefault cannot accept key type "
                            f"{args[0].type_set.to_storage_type()} for dict key type "
                            f"{key_type_key}"
                        )
                    self._check_hashable_value(args[0], "dict key")
                    default = (
                        args[1]
                        if len(args) == 2
                        else AbstractValue.of_type(
                            "NoneType",
                            const_value=None,
                            origin="dict.setdefault default",
                        )
                    )
                    if not self._type_set_assignable_to(default.type_set, value_type):
                        raise TypeFlowError(
                            "dict.setdefault cannot accept default type "
                            f"{default.type_set.to_storage_type()} for dict value type "
                            f"{value_type_key}"
                        )
                    precise = self._static_dict_key_value(receiver, args[0])
                    if precise is not None:
                        result = result.join(
                            precise.with_type_set(
                                precise.type_set, origin="dict.setdefault"
                            ),
                            max_members=self.max_variant_members,
                        )
                    else:
                        dict_entries = self._static_dict_entries(receiver)
                        present = (
                            self._static_dict_key_present(receiver, args[0])
                            if dict_entries is not None
                            else None
                        )
                        if dict_entries is not None and (
                            present is False
                            or self._static_dict_dynamic_key_cannot_match(
                                dict_entries, args[0]
                            )
                        ):
                            result = result.join(
                                default.with_type_set(
                                    default.type_set, origin="dict.setdefault"
                                ),
                                max_members=self.max_variant_members,
                            )
                        else:
                            possible = self._dict_possible_read_value(
                                receiver, value_type, "dict.setdefault", args[0]
                            )
                            result = result.join(
                                possible, max_members=self.max_variant_members
                            )
                            if present is not True:
                                result = result.join(
                                    default.with_type_set(
                                        default.type_set, origin="dict.setdefault"
                                    ),
                                    max_members=self.max_variant_members,
                                )
                elif name == "update":
                    if len(args) > 1 and not self._dict_update_has_keyword_source(
                        args[1:]
                    ):
                        raise TypeFlowError("dict.update expects 0 or 1 arguments")
                    for source in args:
                        for member in source.type_set.members:
                            update_types = self._dict_update_source_key_value_types(
                                source, member
                            )
                            if update_types is None:
                                raise TypeFlowError(
                                    "dict.update expects dict or iterable of key/value pairs, "
                                    f"got {member}"
                                )
                            update_key_type, update_value_type = update_types
                            if not self._type_assignable_to(
                                update_key_type, key_type_key
                            ):
                                raise TypeFlowError(
                                    "dict.update cannot accept key type "
                                    f"{update_key_type} for dict key type {key_type_key}"
                                )
                            self._check_hashable_type(update_key_type, "dict key")
                            if not self._type_assignable_to(
                                update_value_type, value_type_key
                            ):
                                raise TypeFlowError(
                                    "dict.update cannot accept value type "
                                    f"{update_value_type} for dict value type {value_type_key}"
                                )
            if name in {"get", "pop", "popitem", "setdefault"}:
                return result
            return AbstractValue.of_type("NoneType", origin="dict.update")

    def _infer_sequence_views(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 views 分支。"""
        if name in {"keys", "values", "items"}:
            result = TypeSet.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.DICT or len(typ.args) != 2:
                    return None
                if args:
                    raise TypeFlowError(f"dict.{name} expects 0 arguments")
                key_type, value_type = self._dict_receiver_key_value_types(
                    receiver, typ
                )
                if name == "keys":
                    view_type = TypeKey(TypeKind.DICT_KEYS, args=(key_type,))
                elif name == "values":
                    view_type = TypeKey(TypeKind.DICT_VALUES, args=(value_type,))
                else:
                    view_type = TypeKey(
                        TypeKind.DICT_ITEMS, args=(key_type, value_type)
                    )
                result = result.join(
                    TypeSet.of(view_type), max_members=self.max_variant_members
                )
            view = AbstractValue.from_type_set(
                result,
                local_ref_targets=receiver.local_ref_targets
                if name in {"values", "items"}
                else (),
                contained_object_ids=receiver.contained_object_ids
                if name in {"values", "items"}
                else (),
                origin=f"dict.{name}",
            )
            entries = self._static_dict_entries(receiver)
            if entries is not None:
                view = replace(
                    view,
                    const_value=("dict_view", name, entries),
                    local_ref_targets=(
                        self._dict_view_local_ref_targets(name, entries)
                        | (
                            receiver.local_ref_targets
                            if name in {"values", "items"}
                            else frozenset()
                        )
                    ),
                    contained_object_ids=(
                        self._dict_view_contained_object_ids(name, entries)
                        | (
                            receiver.contained_object_ids
                            if name in {"values", "items"}
                            else frozenset()
                        )
                    ),
                )
            return view

    def _infer_sequence_contains(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 contains 分支。"""
        if name == "contains":
            if len(args) != 1:
                raise TypeFlowError("contains expects 1 argument")
            return self._infer_membership_op("in", args[0], receiver)

    def _infer_sequence_set_methods(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 set_methods 分支。"""
        if name in {
            "update",
            "intersection_update",
            "difference_update",
            "symmetric_difference_update",
            "union",
            "intersection",
            "difference",
            "symmetric_difference",
            "issubset",
            "issuperset",
            "isdisjoint",
        }:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.SET or not typ.args:
                    return None
                single_arg_methods = {
                    "symmetric_difference_update",
                    "symmetric_difference",
                    "issubset",
                    "issuperset",
                    "isdisjoint",
                }
                if name in single_arg_methods and len(args) != 1:
                    raise TypeFlowError(f"set.{name} expects 1 argument")
                if (
                    name not in single_arg_methods
                    and not args
                    and name in {"update", "intersection_update", "difference_update"}
                ):
                    result = result.join(
                        AbstractValue.of_type("NoneType", origin=f"set.{name}"),
                        max_members=self.max_variant_members,
                    )
                    continue
                element_type = self._single_container_element_storage(
                    receiver, TypeKind.SET
                ) or str(typ.args[0])
                for arg in args:
                    arg_element_set = self._iter_element_type_set(arg)
                    if not self._iterable_value_assignable_to_storage(
                        arg, element_type
                    ):
                        raise TypeFlowError(
                            f"set.{name} cannot accept element type "
                            f"{arg_element_set.to_storage_type()} for set element "
                            f"type {typ.args[0]}"
                        )
                    arg_element_storage = self._iter_element_storage_type(
                        arg, arg_element_set
                    )
                    self._check_hashable_type_set(
                        TypeSet.from_iterable(
                            type_members_from_storage_type(arg_element_storage)
                        ),
                        "set element",
                    )
                if name in {
                    "update",
                    "intersection_update",
                    "difference_update",
                    "symmetric_difference_update",
                }:
                    result = result.join(
                        AbstractValue.of_type("NoneType", origin=f"set.{name}"),
                        max_members=self.max_variant_members,
                    )
                    continue
                if name in {"issubset", "issuperset", "isdisjoint"}:
                    const_result = self._static_set_relation_result(
                        name, receiver, args[0]
                    )
                    if const_result is not None:
                        result = result.join(
                            AbstractValue.of_type(
                                "bool", const_value=const_result, origin=f"set.{name}"
                            ),
                            max_members=self.max_variant_members,
                        )
                    else:
                        result = result.join(
                            AbstractValue.of_type("bool", origin=f"set.{name}"),
                            max_members=self.max_variant_members,
                        )
                    continue
                const_entries = self._static_set_multi_entries(name, receiver, args)
                object_ids = (
                    (self._container_site_id(call_expr, "set"),)
                    if call_expr is not None
                    else ()
                )
                local_ref_targets = self._set_binary_result_local_ref_targets(
                    name, receiver, args
                )
                contained_object_ids = self._set_binary_result_contained_object_ids(
                    name, receiver, args
                )
                value = AbstractValue.of_type(
                    f"set[{element_type}]",
                    object_ids=object_ids,
                    local_ref_targets=local_ref_targets,
                    contained_object_ids=contained_object_ids,
                    origin=f"set.{name}",
                )
                if const_entries is not None:
                    value = replace(
                        value,
                        const_value=const_entries,
                        local_ref_targets=self._values_local_ref_targets(
                            const_entries, None
                        ),
                        contained_object_ids=self._values_contained_object_ids(
                            const_entries, None
                        ),
                    )
                result = result.join(value, max_members=self.max_variant_members)
            return result

    def _infer_sequence_mutators(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 mutators 分支。"""
        if name in {"add", "remove", "discard"}:
            result = AbstractValue.bottom()
            for typ in receiver.type_set.members:
                if typ.kind == TypeKind.LIST and typ.args and name == "remove":
                    if len(args) != 1:
                        raise TypeFlowError("list.remove expects 1 argument")
                    element_type = self._single_container_element_storage(
                        receiver, TypeKind.LIST
                    ) or str(typ.args[0])
                    if not self._value_assignable_to_storage(args[0], element_type):
                        raise TypeFlowError(
                            "list.remove cannot accept "
                            f"{args[0].type_set.to_storage_type()} for list element "
                            f"type {element_type}"
                        )
                    result = result.join(
                        AbstractValue.of_type("NoneType", origin="list.remove"),
                        max_members=self.max_variant_members,
                    )
                    continue
                if (
                    typ.kind == TypeKind.DICT
                    and len(typ.args) == 2
                    and name == "remove"
                ):
                    if len(args) != 1:
                        raise TypeFlowError("dict.remove expects 1 argument")
                    key_type_key, _ = self._dict_receiver_key_value_types(receiver, typ)
                    key_type = str(key_type_key)
                    if not self._type_set_assignable_to(args[0].type_set, key_type):
                        raise TypeFlowError(
                            "dict.remove cannot accept key type "
                            f"{args[0].type_set.to_storage_type()} for dict key type "
                            f"{key_type_key}"
                        )
                    self._check_hashable_value(args[0], "dict key")
                    const_result = self._static_dict_key_present(receiver, args[0])
                    dict_entries = self._static_dict_entries(receiver)
                    if (
                        const_result is None
                        and dict_entries is not None
                        and self._static_dict_dynamic_key_cannot_match(
                            dict_entries, args[0]
                        )
                    ):
                        const_result = False
                    value = (
                        AbstractValue.of_type(
                            "bool", const_value=const_result, origin="dict.remove"
                        )
                        if const_result is not None
                        else AbstractValue.of_type("bool", origin="dict.remove")
                    )
                    result = result.join(value, max_members=self.max_variant_members)
                    continue
                if typ.kind != TypeKind.SET or not typ.args:
                    return None
                element_type = self._single_container_element_storage(
                    receiver, TypeKind.SET
                ) or str(typ.args[0])
                if len(args) != 1:
                    raise TypeFlowError(f"set.{name} expects 1 argument")
                if not self._value_assignable_to_storage(args[0], element_type):
                    raise TypeFlowError(
                        f"set.{name} cannot accept "
                        f"{args[0].type_set.to_storage_type()} for set element "
                        f"type {typ.args[0]}"
                    )
                self._check_hashable_value(args[0], "set element")
                if name in {"remove", "discard"}:
                    const_result = self._static_set_value_present(receiver, args[0])
                    value = (
                        AbstractValue.of_type(
                            "bool", const_value=const_result, origin=f"set.{name}"
                        )
                        if const_result is not None
                        else AbstractValue.of_type("bool", origin=f"set.{name}")
                    )
                    result = result.join(value, max_members=self.max_variant_members)
                else:
                    result = result.join(
                        AbstractValue.of_type("NoneType", origin=f"set.{name}"),
                        max_members=self.max_variant_members,
                    )
            return result

    def _infer_sequence_sort(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 sort 分支。"""
        if name in {"reverse", "sort"}:
            for typ in receiver.type_set.members:
                if typ.kind != TypeKind.LIST or not typ.args:
                    return None
                if name == "reverse" and args:
                    raise TypeFlowError("list.reverse expects 0 arguments")
                if name == "sort":
                    key, reverse = self._list_sort_key_reverse_args(args)
                    if reverse is not None:
                        self._check_bool_like(reverse, "list.sort reverse")
                    if key is not None:
                        element_type = self._single_container_element_storage(
                            receiver, TypeKind.LIST
                        ) or str(typ.args[0])
                        item = self._iter_element_value_from_storage(
                            receiver, "list.sort key item", element_type
                        )
                        self._check_higher_order_callable_accepts_all(
                            "list.sort key", key, [item], TypeEnv()
                        )
                        key_value = self._infer_invoke_with_values(
                            key,
                            [item],
                            None,
                            TypeEnv(),
                            call_site="list.sort:key",
                        )
                        self._check_orderable_candidates("list.sort key", (key_value,))
            return AbstractValue.of_type("NoneType", origin=f"list.{name}")

    def _infer_sequence_clear(
        self: _SequenceMethodsHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None = None,
    ) -> AbstractValue | None:
        """处理 sequence builtin 的 clear 分支。"""
        if name == "clear":
            for typ in receiver.type_set.members:
                if typ.kind not in {TypeKind.LIST, TypeKind.DICT, TypeKind.SET}:
                    return None
                if args:
                    raise TypeFlowError(f"{typ.kind.value}.clear expects 0 arguments")
            return AbstractValue.of_type("NoneType", origin="clear")
