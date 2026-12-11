"""Copy, string, and mutable sequence stages in builtin method dispatch."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeSet,
)
from typeflow.engine_constants import STR_PREDICATE_METHODS
from typeflow.engine_model import TypeFlowError
from typeflow.model import MethodCall
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)

__all__: list[str] = [
    "BUILTIN_METHOD_UNHANDLED",
    "BuiltinSequenceMethodPhase",
]
BUILTIN_METHOD_UNHANDLED = object()


class _BuiltinSequenceMethodHost(Protocol):
    """Minimal host collaboration contract required by early builtin sequence dispatch."""

    max_variant_members: int

    def _container_copy_result_type(
        self, receiver: AbstractValue, typ: TypeKey
    ) -> TypeKey: ...

    def _container_site_id(self, expr: object, prefix: str) -> str: ...

    def _static_list_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _static_list_prefix_entries(
        self, receiver: AbstractValue
    ) -> tuple[AbstractValue, ...] | None: ...

    def _list_prefix_const_preserving_tail(
        self, receiver: AbstractValue, entries: Iterable[AbstractValue]
    ) -> object: ...

    def _static_dict_entries(
        self, receiver: AbstractValue
    ) -> tuple[tuple[object, AbstractValue], ...] | None: ...

    def _infer_str_method(
        self,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue: ...

    def _single_container_element_storage(
        self, receiver: AbstractValue, kind: TypeKind
    ) -> str | None: ...

    def _value_assignable_to_storage(
        self, actual: AbstractValue, expected: str
    ) -> bool: ...

    def _iterable_value_assignable_to_storage(
        self, actual: AbstractValue, expected_element: str
    ) -> bool: ...

    def _iter_element_type_set(self, value: AbstractValue) -> TypeSet: ...

    def _iter_element_storage_type(
        self, value: AbstractValue, fallback: TypeSet | None = None
    ) -> str: ...

    def _check_int_index(self, index: AbstractValue, context: str) -> None: ...


def _infer_copy_method(
    host: _BuiltinSequenceMethodHost,
    receiver: AbstractValue,
    args: list[AbstractValue],
    call_expr: MethodCall | None,
) -> AbstractValue | None:
    """Analyze list/dict/set copy while preserving static constants and object provenance."""
    # Cross-module contract
    container_copy_result_type = host._container_copy_result_type  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    container_site_id = host._container_site_id  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    static_list_entries = host._static_list_entries  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    static_list_prefix_entries = host._static_list_prefix_entries  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    list_prefix_const_preserving_tail = host._list_prefix_const_preserving_tail  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    static_dict_entries = host._static_dict_entries  # pyright: ignore[reportPrivateUsage]

    if args:
        raise TypeFlowError("copy expects 0 arguments")
    result = AbstractValue.bottom()
    for typ in receiver.type_set.members:
        if typ.kind not in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.DICT,
            TypeKind.SET,
        }:
            return None
        result_type = container_copy_result_type(receiver, typ)
        result_kind = TypeKind.LIST if typ.kind == TypeKind.ILIST else typ.kind
        object_ids = (
            (container_site_id(call_expr, result_kind.value),)
            if call_expr is not None
            else ()
        )
        const_value = UNKNOWN_CONST
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST, TypeKind.SET}:
            entries = static_list_entries(receiver)
            prefix = (
                static_list_prefix_entries(receiver)
                if typ.kind == TypeKind.LIST
                else None
            )
            if entries is not None:
                const_value = entries
            elif prefix is not None:
                const_value = list_prefix_const_preserving_tail(receiver, prefix)
        elif typ.kind == TypeKind.DICT:
            entries = static_dict_entries(receiver)
            if entries is not None:
                const_value = entries
        result = result.join(
            AbstractValue.of_type(
                str(result_type),
                object_ids=object_ids,
                local_ref_targets=receiver.local_ref_targets,
                contained_object_ids=receiver.contained_object_ids,
                const_value=const_value,
                origin=f"{typ.kind.value}.copy",
            ),
            max_members=host.max_variant_members,
        )
    return result


def _infer_string_method(
    host: _BuiltinSequenceMethodHost,
    name: str,
    receiver: AbstractValue,
    args: list[AbstractValue],
    call_expr: MethodCall | None,
) -> AbstractValue | None | object:
    """Analyze string builtins; return an unhandled sentinel for non-string methods."""
    # Cross-module contract
    infer_str_method = host._infer_str_method  # pyright: ignore[reportPrivateUsage]

    string_names = {
        "startswith",
        "__str__",
        "endswith",
        "find",
        "rfind",
        "index",
        "rindex",
        "count",
        "replace",
        "lower",
        "upper",
        "casefold",
        "capitalize",
        "title",
        "swapcase",
        "center",
        "ljust",
        "rjust",
        "zfill",
        "expandtabs",
        "strip",
        "lstrip",
        "rstrip",
        "removeprefix",
        "removesuffix",
        "split",
        "rsplit",
        "splitlines",
        "partition",
        "rpartition",
        "join",
        *STR_PREDICATE_METHODS,
        "byte_at",
        "byte_slice",
        "codepoint_at",
        "codepoint_len",
        "grapheme_len",
    }
    if name not in string_names:
        return BUILTIN_METHOD_UNHANDLED
    if not all(typ == parse_type("str") for typ in receiver.type_set.members):
        return BUILTIN_METHOD_UNHANDLED
    result = AbstractValue.bottom()
    for typ in receiver.type_set.members:
        if typ != parse_type("str"):
            return None
        result = result.join(
            infer_str_method(name, receiver, args, call_expr),
            max_members=host.max_variant_members,
        )
    return result


def _infer_list_mutation_method(
    host: _BuiltinSequenceMethodHost,
    name: str,
    receiver: AbstractValue,
    args: list[AbstractValue],
) -> AbstractValue | None | object:
    """Analyze arguments and return values for list append/extend/insert."""
    # Cross-module contract
    single_container_element_storage = host._single_container_element_storage  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    value_assignable_to_storage = host._value_assignable_to_storage  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    iterable_value_assignable_to_storage = host._iterable_value_assignable_to_storage  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    iter_element_type_set = host._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    iter_element_storage_type = host._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
    # Cross-module contract
    check_int_index = host._check_int_index  # pyright: ignore[reportPrivateUsage]

    if name not in {"append", "extend", "insert"}:
        return BUILTIN_METHOD_UNHANDLED
    for typ in receiver.type_set.members:
        if typ.kind != TypeKind.LIST or not typ.args:
            return None
        element_type = single_container_element_storage(receiver, TypeKind.LIST) or str(
            typ.args[0]
        )
        if name == "append":
            if len(args) != 1:
                raise TypeFlowError("list.append expects 1 argument")
            if not value_assignable_to_storage(args[0], element_type):
                raise TypeFlowError(
                    "list.append cannot accept "
                    + f"{args[0].type_set.to_storage_type()} for list element "
                    + f"type {typ.args[0]}"
                )
        elif name == "extend":
            if len(args) != 1:
                raise TypeFlowError("list.extend expects 1 argument")
            if not iterable_value_assignable_to_storage(args[0], element_type):
                element_set = iter_element_type_set(args[0])
                element_storage = iter_element_storage_type(args[0], element_set)
                raise TypeFlowError(
                    f"list.extend cannot accept element type {element_storage} "
                    + f"for list element type {typ.args[0]}"
                )
        elif name == "insert":
            if len(args) != 2:
                raise TypeFlowError("list.insert expects 2 arguments")
            check_int_index(args[0], "list.insert")
            if not value_assignable_to_storage(args[1], element_type):
                raise TypeFlowError(
                    "list.insert cannot accept "
                    + f"{args[1].type_set.to_storage_type()} for list element "
                    + f"type {typ.args[0]}"
                )
    return AbstractValue.of_type("NoneType", origin=f"list.{name}")


class BuiltinSequenceMethodPhase:
    """Handle early builtin methods that do not enter collection or dict dispatch."""

    def _infer_builtin_sequence_method(
        self: _BuiltinSequenceMethodHost,
        name: str,
        receiver: AbstractValue,
        args: list[AbstractValue],
        call_expr: MethodCall | None,
    ) -> AbstractValue | None | object:
        if name == "copy":
            return _infer_copy_method(self, receiver, args, call_expr)
        string_result = _infer_string_method(self, name, receiver, args, call_expr)
        if string_result is not BUILTIN_METHOD_UNHANDLED:
            return string_result
        list_result = _infer_list_mutation_method(self, name, receiver, args)
        if list_result is not BUILTIN_METHOD_UNHANDLED:
            return list_result
        return BUILTIN_METHOD_UNHANDLED
