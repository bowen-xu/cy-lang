"""TypeFlow builtin call keyword layout responsibilities."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, TypeVar

__all__ = ["CallKwargs"]

ValueT = TypeVar("ValueT")
AliasT = TypeVar("AliasT")

from typeflow.domain import AbstractValue
from typeflow.engine_constants import (
    DYNAMIC_KWARGS_NAME,
    MIN_MAX_DEFAULT_MARKER,
    MIN_MAX_KEY_MARKER,
    PRINT_END_MARKER,
    PRINT_SEP_MARKER,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    DictLiteral,
    Expr,
    Literal,
)


class _CallKwargsHost(Protocol):
    """Minimal host collaboration contract required for builtin call keyword layout."""

    def _normalize_builtin_call_keyword_aliases(
        self, name: str, kwargs: tuple[tuple[str, AliasT], ...]
    ) -> tuple[tuple[str, AliasT], ...]: ...

    def _dict_update_dynamic_kwargs_source(
        self, value: AbstractValue
    ) -> AbstractValue: ...

    def _dict_update_static_kwargs_source(
        self, items: Sequence[tuple[str, AbstractValue]]
    ) -> AbstractValue: ...

    def _zip_strict_marker(self, value: AbstractValue) -> AbstractValue: ...

    def _print_keyword_marker(
        self, marker: object, value: AbstractValue, origin: str
    ) -> AbstractValue: ...


class CallKwargs:
    """Normalize builtin call kwargs for dict/sorted/zip/print/min-max."""

    def _normalize_builtin_call_keyword_aliases(
        self, name: str, kwargs: tuple[tuple[str, ValueT], ...]
    ) -> tuple[tuple[str, ValueT], ...]:
        aliases = self._builtin_call_keyword_aliases(name)
        if not aliases:
            return kwargs
        return tuple(
            (aliases.get(keyword, keyword), value) for keyword, value in kwargs
        )

    def _builtin_call_keyword_aliases(self, name: str) -> dict[str, str]:
        if name in {"iter", "sorted", "reversed", "all", "any", "zip"}:
            return {"iterable": "obj"}
        return {}

    def _normalize_keyword_argument_layout(
        self,
        call_name: str,
        names: tuple[str, ...],
        required_count: int,
        positional: Sequence[ValueT],
        kwargs: tuple[tuple[str, ValueT], ...],
    ) -> list[ValueT]:
        if any(name == DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError(f"{call_name} does not accept dynamic **kwargs")
        if len(positional) > len(names):
            raise TypeFlowError(
                f"{call_name} does not accept keyword argument layout with {len(positional)} "
                + "positional arguments"
            )
        ordered: list[ValueT | None] = [None] * len(names)
        for index, value in enumerate(positional):
            ordered[index] = value
        name_to_index = {name: index for index, name in enumerate(names)}
        for name, value in kwargs:
            index = name_to_index.get(name)
            if index is None:
                raise TypeFlowError(
                    f"{call_name} does not accept keyword argument '{name}'"
                )
            if ordered[index] is not None:
                raise TypeFlowError(
                    f"{call_name} got multiple values for argument '{name}'"
                )
            ordered[index] = value
        for index, value in enumerate(ordered[:required_count]):
            if value is None:
                raise TypeFlowError(
                    f"{call_name} missing required argument '{names[index]}'"
                )
        last_value_index = -1
        for index, value in enumerate(ordered):
            if value is not None:
                last_value_index = index
        for index, value in enumerate(ordered[:last_value_index]):
            if value is None:
                raise TypeFlowError(
                    f"{call_name} missing argument '{names[index]}' before later keyword"
                )
        return [value for value in ordered[: last_value_index + 1] if value is not None]

    def _normalize_dict_constructor_call_kwargs(
        self: _CallKwargsHost,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if len(positional) > 1:
            return [*positional]
        if len(kwargs) == 1 and kwargs[0][0] == "source" and not positional:
            return [kwargs[0][1]]
        result = [*positional]
        static_items: list[tuple[str, AbstractValue]] = []
        for name, value in kwargs:
            if name == DYNAMIC_KWARGS_NAME:
                # Cross-responsibility host contract.
                update_dynamic = self._dict_update_dynamic_kwargs_source  # pyright: ignore[reportPrivateUsage]
                result.append(update_dynamic(value))
            else:
                static_items.append((name, value))
        if static_items:
            # Cross-responsibility host contract.
            update_static = self._dict_update_static_kwargs_source  # pyright: ignore[reportPrivateUsage]
            result.append(update_static(static_items))
        return result

    def _normalize_dict_constructor_call_expr_kwargs(
        self,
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

    def _normalize_start_stop_step_call_kwargs(
        self,
        call_name: str,
        positional: Sequence[ValueT],
        kwargs: tuple[tuple[str, ValueT], ...],
    ) -> list[ValueT]:
        if any(name == DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError(f"{call_name} does not accept dynamic **kwargs")
        if positional:
            raise TypeFlowError(
                f"{call_name} keyword arguments cannot be mixed with positional arguments"
            )
        values: dict[str, ValueT] = {}
        for name, value in kwargs:
            if name not in {"start", "stop", "step"}:
                raise TypeFlowError(
                    f"{call_name} does not accept keyword argument '{name}'"
                )
            if name in values:
                raise TypeFlowError(
                    f"{call_name} got multiple values for argument '{name}'"
                )
            values[name] = value
        if "stop" not in values:
            raise TypeFlowError(f"{call_name} missing required argument 'stop'")
        if "step" in values and "start" not in values:
            raise TypeFlowError(
                f"{call_name} missing argument 'start' before later keyword"
            )
        if "start" not in values:
            return [values["stop"]]
        if "step" not in values:
            return [values["start"], values["stop"]]
        return [values["start"], values["stop"], values["step"]]

    def _normalize_sorted_call_kwargs(
        self,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(name == DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError("sorted does not accept dynamic **kwargs")
        if len(positional) > 1:
            raise TypeFlowError(
                f"sorted does not accept keyword argument layout with {len(positional)} "
                + "positional arguments"
            )
        values: dict[str, AbstractValue] = {}
        normalize_aliases = self._normalize_builtin_call_keyword_aliases
        for name, value in normalize_aliases("sorted", kwargs):
            if name not in {"obj", "key", "reverse"}:
                raise TypeFlowError(f"sorted does not accept keyword argument '{name}'")
            if name in values:
                raise TypeFlowError(f"sorted got multiple values for argument '{name}'")
            values[name] = value
        if positional:
            if "obj" in values:
                raise TypeFlowError("sorted got multiple values for argument 'obj'")
            obj = positional[0]
        else:
            obj = values.get("obj")
            if obj is None:
                raise TypeFlowError("sorted missing required argument 'obj'")
        key = values.get("key")
        reverse = values.get("reverse")
        if reverse is None:
            return [obj] if key is None else [obj, key]
        if key is None:
            key = AbstractValue.of_type(
                "NoneType", const_value=None, origin="sorted default key"
            )
        return [obj, key, reverse]

    def _normalize_sorted_call_expr_kwargs(
        self: _CallKwargsHost,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(name == DYNAMIC_KWARGS_NAME for name, _ in kwargs):
            raise TypeFlowError("sorted does not accept dynamic **kwargs")
        if len(positional) > 1:
            raise TypeFlowError(
                f"sorted does not accept keyword argument layout with {len(positional)} "
                + "positional arguments"
            )
        values: dict[str, Expr] = {}
        # Cross-responsibility host contract.
        normalize_aliases = self._normalize_builtin_call_keyword_aliases  # pyright: ignore[reportPrivateUsage]
        for name, value in normalize_aliases("sorted", kwargs):
            if name not in {"obj", "key", "reverse"}:
                raise TypeFlowError(f"sorted does not accept keyword argument '{name}'")
            if name in values:
                raise TypeFlowError(f"sorted got multiple values for argument '{name}'")
            values[name] = value
        if positional:
            if "obj" in values:
                raise TypeFlowError("sorted got multiple values for argument 'obj'")
            obj = positional[0]
        else:
            obj = values.get("obj")
            if obj is None:
                raise TypeFlowError("sorted missing required argument 'obj'")
        key = values.get("key")
        reverse = values.get("reverse")
        if reverse is None:
            return [obj] if key is None else [obj, key]
        return [obj, key if key is not None else Literal(None), reverse]

    def _normalize_zip_call_kwargs(
        self: _CallKwargsHost,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(keyword == DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError("zip does not accept dynamic **kwargs")
        values: dict[str, AbstractValue] = {}
        # Cross-responsibility host contract.
        normalize_aliases = self._normalize_builtin_call_keyword_aliases  # pyright: ignore[reportPrivateUsage]
        for keyword, value in normalize_aliases("zip", kwargs):
            if keyword not in {"obj", "strict"}:
                raise TypeFlowError(f"zip does not accept keyword argument '{keyword}'")
            if keyword in values:
                raise TypeFlowError(f"zip got multiple values for argument '{keyword}'")
            values[keyword] = value
        result = [*positional]
        if "obj" in values:
            if positional:
                raise TypeFlowError("zip got multiple values for argument 'obj'")
            result.append(values["obj"])
        if "strict" in values:
            # Cross-responsibility host contract.
            zip_marker = self._zip_strict_marker  # pyright: ignore[reportPrivateUsage]
            result.append(zip_marker(values["strict"]))
        return result

    def _normalize_zip_call_expr_kwargs(
        self: _CallKwargsHost,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(keyword == DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError("zip does not accept dynamic **kwargs")
        values: dict[str, Expr] = {}
        # Cross-responsibility host contract.
        normalize_aliases = self._normalize_builtin_call_keyword_aliases  # pyright: ignore[reportPrivateUsage]
        for keyword, value in normalize_aliases("zip", kwargs):
            if keyword not in {"obj", "strict"}:
                raise TypeFlowError(f"zip does not accept keyword argument '{keyword}'")
            if keyword in values:
                raise TypeFlowError(f"zip got multiple values for argument '{keyword}'")
            values[keyword] = value
        result = [*positional]
        if "obj" in values:
            if positional:
                raise TypeFlowError("zip got multiple values for argument 'obj'")
            result.append(values["obj"])
        if "strict" in values:
            result.append(values["strict"])
        return result

    def _normalize_print_call_kwargs(
        self: _CallKwargsHost,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(keyword == DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError("print does not accept dynamic **kwargs")
        values: dict[str, AbstractValue] = {}
        for keyword, value in kwargs:
            if keyword not in {"sep", "end"}:
                raise TypeFlowError(
                    f"print does not accept keyword argument '{keyword}'"
                )
            if keyword in values:
                raise TypeFlowError(
                    f"print got multiple values for argument '{keyword}'"
                )
            values[keyword] = value
        result = [*positional]
        if "sep" in values:
            # Cross-responsibility host contract.
            print_marker = self._print_keyword_marker  # pyright: ignore[reportPrivateUsage]
            result.append(print_marker(PRINT_SEP_MARKER, values["sep"], "print sep"))
        if "end" in values:
            # Cross-responsibility host contract.
            print_marker = self._print_keyword_marker  # pyright: ignore[reportPrivateUsage]
            result.append(print_marker(PRINT_END_MARKER, values["end"], "print end"))
        return result

    def _normalize_print_call_expr_kwargs(
        self,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(keyword == DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError("print does not accept dynamic **kwargs")
        values: dict[str, Expr] = {}
        for keyword, value in kwargs:
            if keyword not in {"sep", "end"}:
                raise TypeFlowError(
                    f"print does not accept keyword argument '{keyword}'"
                )
            if keyword in values:
                raise TypeFlowError(
                    f"print got multiple values for argument '{keyword}'"
                )
            values[keyword] = value
        result = [*positional]
        if "sep" in values:
            result.append(values["sep"])
        if "end" in values:
            result.append(values["end"])
        return result

    def _normalize_min_max_call_kwargs(
        self,
        name: str,
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
    ) -> list[AbstractValue]:
        if any(keyword == DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError(f"{name} does not accept dynamic **kwargs")
        values: dict[str, AbstractValue] = {}
        for keyword, value in kwargs:
            if keyword not in {"iterable", "key", "default"}:
                raise TypeFlowError(
                    f"{name} does not accept keyword argument '{keyword}'"
                )
            if keyword in values:
                raise TypeFlowError(
                    f"{name} got multiple values for argument '{keyword}'"
                )
            values[keyword] = value
        result = [*positional]
        if "iterable" in values:
            if len(positional) > 1:
                raise TypeFlowError(
                    f"{name} does not accept keyword argument layout with {len(positional)} "
                    + "positional arguments"
                )
            if positional:
                raise TypeFlowError(
                    f"{name} got multiple values for argument 'iterable'"
                )
            result.append(values["iterable"])
        if not result:
            raise TypeFlowError(f"{name} missing required argument 'iterable'")
        if "key" in values:
            result.append(self._min_max_key_marker(values["key"]))
        if "default" in values:
            result.append(self._min_max_default_marker(values["default"]))
        return result

    def _normalize_min_max_call_expr_kwargs(
        self,
        name: str,
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> list[Expr]:
        if any(keyword == DYNAMIC_KWARGS_NAME for keyword, _ in kwargs):
            raise TypeFlowError(f"{name} does not accept dynamic **kwargs")
        values: dict[str, Expr] = {}
        for keyword, value in kwargs:
            if keyword not in {"iterable", "key", "default"}:
                raise TypeFlowError(
                    f"{name} does not accept keyword argument '{keyword}'"
                )
            if keyword in values:
                raise TypeFlowError(
                    f"{name} got multiple values for argument '{keyword}'"
                )
            values[keyword] = value
        result = [*positional]
        if "iterable" in values:
            if len(positional) > 1:
                raise TypeFlowError(
                    f"{name} does not accept keyword argument layout with {len(positional)} "
                    + "positional arguments"
                )
            if positional:
                raise TypeFlowError(
                    f"{name} got multiple values for argument 'iterable'"
                )
            result.append(values["iterable"])
        if not result:
            raise TypeFlowError(f"{name} missing required argument 'iterable'")
        if "key" in values:
            result.append(values["key"])
        if "default" in values:
            result.append(values["default"])
        return result

    def _min_max_key_marker(self, value: AbstractValue) -> AbstractValue:
        return AbstractValue.of_type(
            "NoneType",
            const_value=(MIN_MAX_KEY_MARKER, value),
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.contained_object_ids | value.object_ids,
            callable_ids=value.callable_ids,
            origin="min/max key",
        )

    def _min_max_default_marker(self, value: AbstractValue) -> AbstractValue:
        return AbstractValue.of_type(
            "NoneType",
            const_value=(MIN_MAX_DEFAULT_MARKER, value),
            local_ref_targets=value.local_ref_targets,
            contained_object_ids=value.contained_object_ids | value.object_ids,
            object_ids=value.object_ids,
            origin="min/max default",
        )
