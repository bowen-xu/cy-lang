"""TypeFlow builtin keyword normalization responsibilities."""

from __future__ import annotations

from typing import Protocol

__all__ = ["BuiltinKwargs"]

from collections.abc import Sequence

from typeflow.domain import (
    AbstractValue,
    TypeSet,
)
from typeflow.engine_constants import DYNAMIC_KWARGS_NAME
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    DictLiteral,
    Expr,
    Literal,
)


class _BuiltinKwargsHost(Protocol):
    """Minimal host collaboration contract required for builtin keyword normalization."""

    max_variant_members: int

    def _values_local_ref_targets(
        self, values: Sequence[AbstractValue]
    ) -> frozenset[str]: ...

    def _values_contained_object_ids(
        self, values: Sequence[AbstractValue]
    ) -> frozenset[str]: ...

    def _dict_update_dynamic_kwargs_source(
        self, value: AbstractValue
    ) -> AbstractValue: ...

    def _dict_update_static_kwargs_source(
        self, items: Sequence[tuple[str, AbstractValue]]
    ) -> AbstractValue: ...


class BuiltinKwargs:
    """Normalize keyword arguments for list.sort and dict.update."""

    def _normalize_list_sort_method_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(name == DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError("sort does not accept dynamic **kwargs")
        if len(positional) > 1:
            raise TypeFlowError(
                "sort does not accept keyword argument layout with "
                + f"{len(positional)} positional arguments"
            )
        values: dict[str, Expr] = {}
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
        return [key if key is not None else Literal(None), reverse]

    def _normalize_dict_update_method_kwargs(
        self: _BuiltinKwargsHost,
        _receiver: AbstractValue,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        dict_update_dynamic_kwargs_source = (
            # Private kwargs collaborator exposed via Protocol.
            self._dict_update_dynamic_kwargs_source  # pyright: ignore[reportPrivateUsage]
        )
        dict_update_static_kwargs_source = (
            # Private kwargs collaborator exposed via Protocol.
            self._dict_update_static_kwargs_source  # pyright: ignore[reportPrivateUsage]
        )
        if len(positional) > 1:
            return [*positional]
        if len(kwargs) == 1 and kwargs[0][0] == "source" and not positional:
            return [kwargs[0][1]]
        result = [*positional]
        static_items: list[tuple[str, AbstractValue]] = []
        for name, value in kwargs:
            if name == DYNAMIC_KWARGS_NAME:
                result.append(dict_update_dynamic_kwargs_source(value))
            else:
                static_items.append((name, value))
        if static_items:
            result.append(dict_update_static_kwargs_source(static_items))
        return result

    def _normalize_dict_update_method_expr_kwargs(
        self,
        _receiver: AbstractValue,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if len(positional) > 1:
            return [*positional]
        if len(kwargs) == 1 and kwargs[0][0] == "source" and not positional:
            return [kwargs[0][1]]
        result = [*positional]
        static_items: list[tuple[str, Expr]] = []
        for name, value in kwargs:
            if name == DYNAMIC_KWARGS_NAME:
                result.append(value)
            else:
                static_items.append((name, value))
        if static_items:
            result.append(
                DictLiteral(
                    tuple((Literal(name), value) for name, value in static_items)
                )
            )
        return result

    def _dict_update_static_kwargs_source(
        self: _BuiltinKwargsHost, items: Sequence[tuple[str, AbstractValue]]
    ) -> AbstractValue:
        values_local_ref_targets = (
            # Private ownership collaborator exposed via Protocol.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Private ownership collaborators exposed via Protocol.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        value_set = TypeSet.bottom()
        values: list[AbstractValue] = []
        for _, value in items:
            value_set = value_set.join(
                value.type_set, max_members=self.max_variant_members
            )
            values.append(value)
        value_type = value_set.to_storage_type() if values else "NoneType"
        return AbstractValue.of_type(
            f"dict[str, {value_type}]",
            const_value=tuple(items),
            local_ref_targets=values_local_ref_targets(values),
            contained_object_ids=values_contained_object_ids(values),
            origin="dict.update keyword arguments",
        )

    def _dict_update_dynamic_kwargs_source(self, value: AbstractValue) -> AbstractValue:
        value_type = value.storage_type or value.type_set.to_storage_type()
        return AbstractValue.of_type(
            f"dict[str, {value_type}]",
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.object_ids | value.contained_object_ids,
            origin="dict.update dynamic keyword arguments",
        )
