"""TypeFlow builtin method keyword normalization responsibilities."""

from __future__ import annotations

from typing import Protocol

__all__ = ["BuiltinMethodKwargs"]

from typeflow.builtin_method_signatures import (
    builtin_method_keyword_signature_for_type,
)
from typeflow.domain import AbstractValue
from typeflow.engine_constants import (
    DYNAMIC_KWARGS_NAME,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import Expr
from typeflow.types import (
    TypeKey,
    TypeKind,
    parse_type,
)


class _BuiltinMethodKwargsHost(Protocol):
    """Minimal host collaboration contract required for builtin method keyword normalization."""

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
    """Normalize the keyword signature and expression arguments of a builtin method."""

    def _builtin_method_keyword_signature_for_type(
        self: _BuiltinMethodKwargsHost, typ: TypeKey, name: str
    ) -> tuple[tuple[str, ...], int] | None:
        return builtin_method_keyword_signature_for_type(self, typ, name)

    def _normalize_builtin_method_kwargs(
        self: _BuiltinMethodKwargsHost,
        method_name: str,
        receiver: AbstractValue,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue] | None:
        receiver_has_only_dict_types = (
            # Private receiver collaborator exposed via Protocol.
            self._receiver_has_only_dict_types  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_only_list_types = (
            # Private receiver collaborator exposed via Protocol.
            self._receiver_has_only_list_types  # pyright: ignore[reportPrivateUsage]
        )
        normalize_dict_update_method_kwargs = (
            # Private kwargs collaborator exposed via Protocol.
            self._normalize_dict_update_method_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_list_sort_method_kwargs = (
            # Private kwargs collaborator exposed via Protocol.
            self._normalize_list_sort_method_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_keyword_signature = (
            # Private signature collaborator exposed via Protocol.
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
            # Private receiver collaborator exposed via Protocol.
            self._receiver_has_only_dict_types  # pyright: ignore[reportPrivateUsage]
        )
        receiver_has_only_list_types = (
            # Private receiver collaborator exposed via Protocol.
            self._receiver_has_only_list_types  # pyright: ignore[reportPrivateUsage]
        )
        normalize_dict_update_method_expr_kwargs = (
            # Private kwargs collaborator exposed via Protocol.
            self._normalize_dict_update_method_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_list_sort_method_expr_kwargs = (
            # Private kwargs collaborator exposed via Protocol.
            self._normalize_list_sort_method_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_keyword_signature = (
            # Private signature collaborator exposed via Protocol.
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
