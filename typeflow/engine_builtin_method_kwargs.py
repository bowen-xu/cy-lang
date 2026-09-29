"""TypeFlow builtin method keyword normalization responsibilities."""

from __future__ import annotations

from typing import Protocol

__all__ = ["BuiltinMethodKwargs"]

from typeflow.domain import AbstractValue
from typeflow.engine_constants import (
    DYNAMIC_KWARGS_NAME,
    STR_PREDICATE_METHODS,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import Expr
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _BuiltinMethodKwargsHost(Protocol):
    """builtin method keyword normalization 所需的最小宿主协作契约。"""

    def _dict_type_object_has_builtin_method(
        self, target: TypeKey, name: str
    ) -> bool: ...

    def _builtin_method_keyword_signature(
        self, receiver: AbstractValue, name: str
    ) -> tuple[tuple[str, ...], int] | None: ...

    def _normalize_dict_update_method_kwargs(
        self,
        receiver: AbstractValue,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]: ...

    def _normalize_list_sort_method_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]: ...

    def _normalize_dict_update_method_expr_kwargs(
        self,
        receiver: AbstractValue,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]: ...

    def _normalize_list_sort_method_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]: ...

    def _receiver_has_only_dict_types(self, receiver: AbstractValue) -> bool: ...

    def _receiver_has_only_list_types(self, receiver: AbstractValue) -> bool: ...


class BuiltinMethodKwargs:
    """规范化 builtin method 的 keyword signature 与表达式参数。"""

    def _builtin_method_keyword_signature_for_type(
        self: _BuiltinMethodKwargsHost, typ: TypeKey, name: str
    ) -> tuple[tuple[str, ...], int] | None:
        dict_type_object_has_builtin_method = (
            # 私有 type-object 协作者通过 Protocol 暴露。
            self._dict_type_object_has_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        if (
            typ.kind == TypeKind.TYPE_OBJECT
            and typ.args
            and dict_type_object_has_builtin_method(typ.args[0], name)
        ):
            return ("iterable", "value"), 1
        if name == "contains" and (
            typ == parse_type("range")
            or typ == parse_type("str")
            or typ.kind
            in {
                TypeKind.LIST,
                TypeKind.ILIST,
                TypeKind.DICT,
                TypeKind.SET,
                TypeKind.TUPLE,
                TypeKind.ARRAY,
                TypeKind.ITER,
                TypeKind.DICT_KEYS,
                TypeKind.DICT_VALUES,
                TypeKind.DICT_ITEMS,
            }
        ):
            return ("value",), 1
        if name == "copy" and typ.kind in {
            TypeKind.LIST,
            TypeKind.ILIST,
            TypeKind.DICT,
            TypeKind.SET,
        }:
            return (), 0
        if typ == parse_type("str"):
            if name in {
                "__str__",
                "codepoint_len",
                "grapheme_len",
                "lower",
                "upper",
                "casefold",
                "capitalize",
                "title",
                "swapcase",
                *STR_PREDICATE_METHODS,
            }:
                return (), 0
            if name in {"startswith", "endswith"}:
                return (
                    ("prefix" if name == "startswith" else "suffix", "start", "end"),
                    1,
                )
            if name in {"find", "rfind", "index", "rindex", "count"}:
                return ("sub", "start", "end"), 1
            if name == "replace":
                return ("old", "new", "count"), 2
            if name in {"center", "ljust", "rjust"}:
                return ("width", "fillchar"), 1
            if name == "zfill":
                return ("width",), 1
            if name == "expandtabs":
                return ("tabsize",), 0
            if name in {"strip", "lstrip", "rstrip"}:
                return ("chars",), 0
            if name in {"removeprefix", "removesuffix"}:
                return ("prefix" if name == "removeprefix" else "suffix",), 1
            if name in {"split", "rsplit"}:
                return ("sep", "maxsplit"), 0
            if name == "splitlines":
                return ("keepends",), 0
            if name in {"partition", "rpartition"}:
                return ("sep",), 1
            if name == "join":
                return ("iterable",), 1
            if name in {"byte_at", "codepoint_at"}:
                return ("index",), 1
            if name == "byte_slice":
                return ("start", "stop"), 2
        if typ.kind in {TypeKind.LIST, TypeKind.ILIST} and typ.args:
            if name == "append":
                return ("value",), 1
            if name == "extend":
                return ("iterable",), 1
            if name == "insert":
                return ("index", "value"), 2
            if name == "remove":
                return ("value",), 1
            if name == "pop":
                return ("index",), 0
            if name == "index":
                return ("value", "start", "end"), 1
            if name == "count":
                return ("value",), 1
            if name == "sort":
                return ("key", "reverse"), 0
            if name in {"reverse", "clear"}:
                return (), 0
        if typ.kind == TypeKind.TUPLE and name == "index":
            return ("value", "start", "end"), 1
        if typ.kind == TypeKind.TUPLE and name == "count":
            return ("value",), 1
        if typ.kind == TypeKind.ARRAY and name == "index":
            return ("value", "start", "end"), 1
        if typ.kind == TypeKind.ARRAY and name == "count":
            return ("value",), 1
        if typ == parse_type("range") and name in {"index", "count"}:
            return ("value",), 1
        if typ.kind == TypeKind.DICT and len(typ.args) == 2:
            if name == "get":
                return ("key", "default"), 1
            if name == "update":
                return ("source",), 0
            if name == "pop":
                return ("key", "default"), 1
            if name == "setdefault":
                return ("key", "default"), 1
            if name == "remove":
                return ("key",), 1
            if name in {"popitem", "keys", "values", "items", "clear"}:
                return (), 0
        if typ.kind == TypeKind.SET and typ.args:
            if name in {"add", "remove", "discard"}:
                return ("value",), 1
            if name in {
                "update",
                "intersection_update",
                "difference_update",
                "union",
                "intersection",
                "difference",
            }:
                return ("iterable",), 0
            if name in {
                "symmetric_difference_update",
                "symmetric_difference",
                "issubset",
                "issuperset",
                "isdisjoint",
            }:
                return ("iterable",), 1
            if name in {"pop", "clear"}:
                return (), 0
        return None

    def _normalize_builtin_method_kwargs(
        self: _BuiltinMethodKwargsHost,
        method_name: str,
        receiver: AbstractValue,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue] | None:
        receiver_has_only_dict_types = (
            # 私有 receiver 协作者通过 Protocol 暴露。
            self._receiver_has_only_dict_types  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_only_list_types = (
            # 私有 receiver 协作者通过 Protocol 暴露。
            self._receiver_has_only_list_types  # pyright: ignore[reportPrivateUsage]
        )
        normalize_dict_update_method_kwargs = (
            # 私有 kwargs 协作者通过 Protocol 暴露。
            self._normalize_dict_update_method_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_list_sort_method_kwargs = (
            # 私有 kwargs 协作者通过 Protocol 暴露。
            self._normalize_list_sort_method_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_keyword_signature = (
            # 私有签名协作者通过 Protocol 暴露。
            self._builtin_method_keyword_signature  # pyright: ignore[reportPrivateUsage]
        )
        if not kwargs:
            return positional
        if method_name == "update" and receiver_has_only_dict_types(receiver):
            return normalize_dict_update_method_kwargs(receiver, positional, kwargs)
        if method_name == "sort" and receiver_has_only_list_types(receiver):
            return normalize_list_sort_method_kwargs(positional, kwargs)
        signature = builtin_method_keyword_signature(receiver, method_name)
        if signature is None:
            return None
        names, required_count = signature
        if any(name == DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError(f"{method_name} does not accept dynamic **kwargs")
        if len(positional) > len(names):
            return [*positional]
        ordered: list[AbstractValue | None] = [None] * len(names)
        for index, value in enumerate(positional):
            ordered[index] = value
        name_to_index = {name: index for index, name in enumerate(names)}
        for name, value in kwargs:
            index = name_to_index.get(name)
            if index is None:
                raise TypeFlowError(
                    f"{method_name} does not accept keyword argument '{name}'"
                )
            if ordered[index] is not None:
                raise TypeFlowError(
                    f"{method_name} got multiple values for argument '{name}'"
                )
            ordered[index] = value
        for index, value in enumerate(ordered[:required_count]):
            if value is None:
                raise TypeFlowError(
                    f"{method_name} missing required argument '{names[index]}'"
                )
        last_value_index = -1
        for index, value in enumerate(ordered):
            if value is not None:
                last_value_index = index
        for index, value in enumerate(ordered[:last_value_index]):
            if value is None:
                raise TypeFlowError(
                    f"{method_name} missing argument '{names[index]}' before later keyword"
                )
        return [value for value in ordered[: last_value_index + 1] if value is not None]

    def _normalize_builtin_method_expr_kwargs(
        self: _BuiltinMethodKwargsHost,
        method_name: str,
        receiver: AbstractValue,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr] | None:
        receiver_has_only_dict_types = (
            # 私有 receiver 协作者通过 Protocol 暴露。
            self._receiver_has_only_dict_types  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_only_list_types = (
            # 私有 receiver 协作者通过 Protocol 暴露。
            self._receiver_has_only_list_types  # pyright: ignore[reportPrivateUsage]
        )
        normalize_dict_update_method_expr_kwargs = (
            # 私有 kwargs 协作者通过 Protocol 暴露。
            self._normalize_dict_update_method_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_list_sort_method_expr_kwargs = (
            # 私有 kwargs 协作者通过 Protocol 暴露。
            self._normalize_list_sort_method_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_keyword_signature = (
            # 私有签名协作者通过 Protocol 暴露。
            self._builtin_method_keyword_signature  # pyright: ignore[reportPrivateUsage]
        )
        if not kwargs:
            return list(positional)
        if method_name == "update" and receiver_has_only_dict_types(receiver):
            return normalize_dict_update_method_expr_kwargs(
                receiver, positional, kwargs
            )
        if method_name == "sort" and receiver_has_only_list_types(receiver):
            return normalize_list_sort_method_expr_kwargs(positional, kwargs)
        signature = builtin_method_keyword_signature(receiver, method_name)
        if signature is None:
            return None
        names, required_count = signature
        if any(name == DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError(f"{method_name} does not accept dynamic **kwargs")
        if len(positional) > len(names):
            return [*positional]
        ordered: list[Expr | None] = [None] * len(names)
        for index, value in enumerate(positional):
            ordered[index] = value
        name_to_index = {name: index for index, name in enumerate(names)}
        for name, value in kwargs:
            index = name_to_index.get(name)
            if index is None:
                raise TypeFlowError(
                    f"{method_name} does not accept keyword argument '{name}'"
                )
            if ordered[index] is not None:
                raise TypeFlowError(
                    f"{method_name} got multiple values for argument '{name}'"
                )
            ordered[index] = value
        for index, value in enumerate(ordered[:required_count]):
            if value is None:
                raise TypeFlowError(
                    f"{method_name} missing required argument '{names[index]}'"
                )
        last_value_index = -1
        for index, value in enumerate(ordered):
            if value is not None:
                last_value_index = index
        for index, value in enumerate(ordered[:last_value_index]):
            if value is None:
                raise TypeFlowError(
                    f"{method_name} missing argument '{names[index]}' before later keyword"
                )
        return [value for value in ordered[: last_value_index + 1] if value is not None]

    def _receiver_has_only_dict_types(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return all(
            member.kind == TypeKind.DICT and len(member.args) == 2
            for member in receiver.type_set.members
        )

    def _receiver_has_only_str_types(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return all(member == parse_type("str") for member in receiver.type_set.members)

    def _receiver_has_only_list_types(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return all(
            member.kind == TypeKind.LIST and member.args
            for member in receiver.type_set.members
        )

    def _receiver_has_only_set_types(self, receiver: AbstractValue) -> bool:
        if receiver.type_set.is_top or receiver.type_set.is_bottom:
            return False
        return all(
            member.kind == TypeKind.SET and member.args
            for member in receiver.type_set.members
        )

    def _normalize_list_sort_method_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(name == DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError("sort does not accept dynamic **kwargs")
        if len(positional) > 1:
            raise TypeFlowError(
                "sort does not accept keyword argument layout with "
                + f"{len(positional)} positional arguments"
            )
        values: dict[str, AbstractValue] = {}
        for name, value in kwargs:
            if name not in {"key", "reverse"}:
                raise TypeFlowError(f"sort does not accept keyword argument '{name}'")
            if name in values:
                raise TypeFlowError(f"sort got multiple values for argument '{name}'")
            values[name] = value
        if positional and "key" in values:
            raise TypeFlowError("sort got multiple values for argument 'key'")
        key = positional[0] if positional else values.get("key")
        reverse = values.get("reverse")
        if reverse is None:
            return [] if key is None else [key]
        if key is None:
            key = AbstractValue.of_type(
                "NoneType", const_value=None, origin="list.sort default key"
            )
        return [key, reverse]
