"""TypeFlow call argument completion responsibilities."""

from __future__ import annotations

__all__ = ["CallCompletion"]

from collections.abc import Iterable
from dataclasses import replace
from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_constants import DYNAMIC_KWARGS_NAME
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionParam
from typeflow.model import (
    DictLiteral,
    Expr,
    Literal,
    TupleLiteral,
)


class _CallCompletionHost(Protocol):
    """Minimal host collaboration contract required for call argument completion."""

    max_variant_members: int
    diagnostics: list[str]

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer expression value for parameter completion."""

        ...

    def _narrow_type_set_to_annotation(
        self, actual: TypeSet, expected: str
    ) -> TypeSet: ...

    def _tuple_const_from_values(self, values: Iterable[AbstractValue]) -> object: ...

    def _values_local_ref_targets(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _values_contained_object_ids(
        self, values: Iterable[AbstractValue], env: TypeEnv | None = None
    ) -> frozenset[str]: ...

    def _complete_variadic_call_args(
        self,
        params: tuple[FunctionParam, ...],
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> list[AbstractValue] | None: ...

    def _variadic_args_value(
        self, param: FunctionParam, values: tuple[AbstractValue, ...]
    ) -> AbstractValue: ...

    def _variadic_args_annotation(self, values: tuple[AbstractValue, ...]) -> str: ...

    def _variadic_kwargs_value(
        self, param: FunctionParam, entries: tuple[tuple[str, AbstractValue], ...]
    ) -> AbstractValue: ...

    def _variadic_kwargs_annotation(
        self, entries: tuple[tuple[str, AbstractValue], ...]
    ) -> str: ...

    def _join_dynamic_kwargs(
        self, dynamic_kwargs: tuple[AbstractValue, ...]
    ) -> AbstractValue: ...

    def _record_dynamic_kwargs_overlap(self, explicit_names: list[str]) -> None: ...

    def _record_multiple_dynamic_kwargs(self, count: int) -> None: ...

    def _default_param_value(
        self, param: FunctionParam, env: TypeEnv
    ) -> AbstractValue: ...


class CallCompletion:
    """Complete default parameters, variadic parameters, and dynamic kwargs."""

    def _complete_call_args(
        self: _CallCompletionHost,
        params: tuple[FunctionParam, ...],
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> list[AbstractValue] | None:
        complete_variadic_call_args = (
            # Cross-responsibility host contract.
            self._complete_variadic_call_args  # pyright: ignore[reportPrivateUsage]
        )
        record_dynamic_kwargs_overlap = (
            # Cross-responsibility host contract.
            self._record_dynamic_kwargs_overlap  # pyright: ignore[reportPrivateUsage]
        )
        record_multiple_dynamic_kwargs = (
            # Cross-responsibility host contract.
            self._record_multiple_dynamic_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        join_dynamic_kwargs = (
            # Cross-responsibility host contract.
            self._join_dynamic_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        default_param_value = (
            # Cross-responsibility host contract.
            self._default_param_value  # pyright: ignore[reportPrivateUsage]
        )
        if any(param.is_args or param.is_kwargs for param in params):
            return complete_variadic_call_args(params, positional, kwargs, env)
        if len(positional) > len(params):
            return None
        dynamic_kwargs = tuple(
            arg for name, arg in kwargs if name == DYNAMIC_KWARGS_NAME
        )
        named_kwargs = tuple(
            (name, arg) for name, arg in kwargs if name != DYNAMIC_KWARGS_NAME
        )
        if dynamic_kwargs and not params:
            return None
        if dynamic_kwargs:
            explicit_names = [params[index].name for index in range(len(positional))]
            explicit_names.extend(name for name, _ in named_kwargs)
            record_dynamic_kwargs_overlap(explicit_names)
            record_multiple_dynamic_kwargs(len(dynamic_kwargs))
        ordered: list[AbstractValue | None] = [None] * len(params)
        for index, arg in enumerate(positional):
            ordered[index] = arg
        name_to_index = {param.name: index for index, param in enumerate(params)}
        for name, arg in named_kwargs:
            index = name_to_index.get(name)
            if index is None or ordered[index] is not None:
                return None
            ordered[index] = arg
        if dynamic_kwargs:
            dynamic_value = join_dynamic_kwargs(dynamic_kwargs)
            for index, param in enumerate(params):
                if ordered[index] is not None:
                    continue
                if param.default is None:
                    ordered[index] = dynamic_value
                    continue
                default_value = default_param_value(param, env)
                ordered[index] = default_value.join(
                    dynamic_value, max_members=self.max_variant_members
                )
            return [arg for arg in ordered if arg is not None]
        for index, param in enumerate(params):
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = default_param_value(param, env)
        return [arg for arg in ordered if arg is not None]

    def _complete_variadic_call_args(
        self: _CallCompletionHost,
        params: tuple[FunctionParam, ...],
        positional: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
    ) -> list[AbstractValue] | None:
        variadic_args_value = (
            # Cross-responsibility host contract.
            self._variadic_args_value  # pyright: ignore[reportPrivateUsage]
        )
        variadic_kwargs_value = (
            # Cross-responsibility host contract.
            self._variadic_kwargs_value  # pyright: ignore[reportPrivateUsage]
        )
        record_dynamic_kwargs_overlap = (
            # Cross-responsibility host contract.
            self._record_dynamic_kwargs_overlap  # pyright: ignore[reportPrivateUsage]
        )
        record_multiple_dynamic_kwargs = (
            # Cross-responsibility host contract.
            self._record_multiple_dynamic_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        join_dynamic_kwargs = (
            # Cross-responsibility host contract.
            self._join_dynamic_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        default_param_value = (
            # Cross-responsibility host contract.
            self._default_param_value  # pyright: ignore[reportPrivateUsage]
        )
        args_index = next(
            (index for index, param in enumerate(params) if param.is_args), None
        )
        kwargs_index = next(
            (index for index, param in enumerate(params) if param.is_kwargs), None
        )
        if any(param.is_args for param in params[(args_index or 0) + 1 :]) or any(
            param.is_kwargs for param in params[(kwargs_index or 0) + 1 :]
        ):
            return None
        if (
            args_index is not None
            and kwargs_index is not None
            and args_index > kwargs_index
        ):
            return None

        dynamic_kwargs = tuple(
            arg for name, arg in kwargs if name == DYNAMIC_KWARGS_NAME
        )
        named_kwargs = tuple(
            (name, arg) for name, arg in kwargs if name != DYNAMIC_KWARGS_NAME
        )
        fixed_params = tuple(
            param for param in params if not param.is_args and not param.is_kwargs
        )
        ordered: list[AbstractValue | None] = [None] * len(params)

        positional_limit = args_index if args_index is not None else len(fixed_params)
        if args_index is None and len(positional) > positional_limit:
            return None
        for index, arg in enumerate(positional[:positional_limit]):
            if index >= len(params) or params[index].is_kwargs:
                return None
            ordered[index] = arg

        if args_index is not None:
            rest = tuple(positional[positional_limit:])
            vararg_param = params[args_index]
            ordered[args_index] = variadic_args_value(vararg_param, rest)

        name_to_index = {
            param.name: index
            for index, param in enumerate(params)
            if not param.is_args and not param.is_kwargs
        }
        kwarg_entries: list[tuple[str, AbstractValue]] = []
        for name, arg in named_kwargs:
            index = name_to_index.get(name)
            if index is None:
                if kwargs_index is None:
                    return None
                kwarg_entries.append((name, arg))
                continue
            if ordered[index] is not None:
                return None
            ordered[index] = arg

        if dynamic_kwargs:
            if kwargs_index is None:
                explicit_names = [
                    params[index].name
                    for index, value in enumerate(ordered)
                    if value is not None and not params[index].is_args
                ]
                explicit_names.extend(name for name, _ in named_kwargs)
                record_dynamic_kwargs_overlap(explicit_names)
                record_multiple_dynamic_kwargs(len(dynamic_kwargs))
                dynamic_value = join_dynamic_kwargs(dynamic_kwargs)
                for index, param in enumerate(params):
                    if param.is_args or param.is_kwargs or ordered[index] is not None:
                        continue
                    if param.default is None:
                        ordered[index] = dynamic_value
                        continue
                    default_value = default_param_value(param, env)
                    ordered[index] = default_value.join(
                        dynamic_value, max_members=self.max_variant_members
                    )
            else:
                kwarg_entries.append(
                    (DYNAMIC_KWARGS_NAME, join_dynamic_kwargs(dynamic_kwargs))
                )
                record_multiple_dynamic_kwargs(len(dynamic_kwargs))

        if kwargs_index is not None:
            ordered[kwargs_index] = variadic_kwargs_value(
                params[kwargs_index], tuple(kwarg_entries)
            )
        elif kwarg_entries:
            return None

        for index, param in enumerate(params):
            if param.is_args or param.is_kwargs:
                continue
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = default_param_value(param, env)
        return [arg for arg in ordered if arg is not None]

    def _variadic_args_value(
        self: _CallCompletionHost,
        param: FunctionParam,
        values: tuple[AbstractValue, ...],
    ) -> AbstractValue:
        variadic_args_annotation = (
            # Cross-responsibility host contract.
            self._variadic_args_annotation  # pyright: ignore[reportPrivateUsage]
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
        annotation = param.annotation or variadic_args_annotation(values)
        if not annotation.startswith("tuple["):
            annotation = variadic_args_annotation(values)
        if not values:
            return AbstractValue.of_type(
                annotation, const_value=(), origin=f"*{param.name}"
            )
        return AbstractValue.of_type(
            annotation,
            const_value=tuple_const_from_values(values),
            local_ref_targets=values_local_ref_targets(values),
            contained_object_ids=values_contained_object_ids(values),
            origin=f"*{param.name}",
        )

    def _variadic_args_annotation(
        self: _CallCompletionHost, values: tuple[AbstractValue, ...]
    ) -> str:
        if not values:
            return "tuple[]"
        return (
            "tuple["
            + ", ".join(value.type_set.to_storage_type() for value in values)
            + "]"
        )

    def _variadic_kwargs_value(
        self: _CallCompletionHost,
        param: FunctionParam,
        entries: tuple[tuple[str, AbstractValue], ...],
    ) -> AbstractValue:
        variadic_kwargs_annotation = (
            # Cross-responsibility host contract.
            self._variadic_kwargs_annotation  # pyright: ignore[reportPrivateUsage]
        )
        values_local_ref_targets = (
            # Cross-responsibility host contract.
            self._values_local_ref_targets  # pyright: ignore[reportPrivateUsage]
        )
        values_contained_object_ids = (
            # Cross-responsibility host contract.
            self._values_contained_object_ids  # pyright: ignore[reportPrivateUsage]
        )
        if not entries and param.annotation is not None:
            annotation = (
                param.annotation
                if param.annotation.startswith("dict[")
                else f"dict[str, {param.annotation}]"
            )
        else:
            annotation = (
                param.annotation
                if param.annotation is not None and param.annotation.startswith("dict[")
                else variadic_kwargs_annotation(entries)
            )
        static_entries = tuple(
            (name, value) for name, value in entries if name != DYNAMIC_KWARGS_NAME
        )
        dynamic_entries = tuple(
            value for name, value in entries if name == DYNAMIC_KWARGS_NAME
        )
        if dynamic_entries:
            value = AbstractValue.of_type(annotation, origin=f"**{param.name}")
            return replace(
                value,
                local_ref_targets=values_local_ref_targets(
                    tuple(value for _, value in static_entries)
                )
                | values_local_ref_targets(dynamic_entries),
                contained_object_ids=values_contained_object_ids(
                    tuple(value for _, value in static_entries)
                )
                | values_contained_object_ids(dynamic_entries),
            )
        return AbstractValue.of_type(
            annotation,
            const_value=static_entries,
            local_ref_targets=values_local_ref_targets(
                tuple(value for _, value in static_entries)
            ),
            contained_object_ids=values_contained_object_ids(
                tuple(value for _, value in static_entries)
            ),
            origin=f"**{param.name}",
        )

    def _variadic_kwargs_annotation(
        self: _CallCompletionHost, entries: tuple[tuple[str, AbstractValue], ...]
    ) -> str:
        values = tuple(value for _, value in entries)
        if not values:
            return "dict[str, NoneType]"
        value_set = TypeSet.bottom()
        for value in values:
            value_set = value_set.join(
                value.type_set, max_members=self.max_variant_members
            )
        return f"dict[str, {value_set.to_storage_type()}]"

    def _join_dynamic_kwargs(
        self: _CallCompletionHost, dynamic_kwargs: tuple[AbstractValue, ...]
    ) -> AbstractValue:
        result = AbstractValue.bottom()
        for value in dynamic_kwargs:
            result = result.join(value, max_members=self.max_variant_members)
        return result

    def _record_dynamic_kwargs_overlap(
        self: _CallCompletionHost, explicit_names: list[str]
    ) -> None:
        if not explicit_names:
            return
        names = ", ".join(sorted(set(explicit_names)))
        message = f"dynamic **kwargs may overlap explicit argument(s): {names}"
        if message not in self.diagnostics:
            self.diagnostics.append(message)

    def _record_multiple_dynamic_kwargs(self: _CallCompletionHost, count: int) -> None:
        if count <= 1:
            return
        message = "multiple dynamic **kwargs may overlap; value types were joined conservatively"
        if message not in self.diagnostics:
            self.diagnostics.append(message)

    def _default_param_value(
        self: _CallCompletionHost, param: FunctionParam, env: TypeEnv
    ) -> AbstractValue:
        narrow_type_set_to_annotation = (
            # Cross-responsibility host contract.
            self._narrow_type_set_to_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if param.default is None:
            raise TypeFlowError(f"parameter '{param.name}' has no default value")
        default_value = self.infer_expr(param.default, env)
        if param.annotation is not None:
            narrowed = narrow_type_set_to_annotation(
                default_value.type_set, param.annotation
            )
            if narrowed.is_bottom:
                raise TypeFlowError(
                    f"default argument for parameter '{param.name}' cannot assign "
                    + f"{default_value.type_set.to_storage_type()} to {param.annotation}"
                )
            default_value = default_value.with_type_set(
                narrowed, origin=f"default {param.name}"
            )
        return default_value

    def _complete_call_exprs(
        self,
        params: tuple[FunctionParam, ...],
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> tuple[Expr, ...] | None:
        if any(param.is_args or param.is_kwargs for param in params):
            return self._complete_variadic_call_exprs(params, positional, kwargs)
        if len(positional) > len(params):
            return None
        dynamic_kwargs = tuple(
            expr for name, expr in kwargs if name == DYNAMIC_KWARGS_NAME
        )
        named_kwargs = tuple(
            (name, expr) for name, expr in kwargs if name != DYNAMIC_KWARGS_NAME
        )
        if dynamic_kwargs and not params:
            return None
        ordered: list[Expr | None] = [None] * len(params)
        for index, expr in enumerate(positional):
            ordered[index] = expr
        name_to_index = {param.name: index for index, param in enumerate(params)}
        for name, expr in named_kwargs:
            index = name_to_index.get(name)
            if index is None or ordered[index] is not None:
                return None
            ordered[index] = expr
        if dynamic_kwargs:
            dynamic_expr = dynamic_kwargs[0]
            for index, expr in enumerate(ordered):
                if expr is None:
                    ordered[index] = dynamic_expr
            return tuple(expr for expr in ordered if expr is not None)
        for index, param in enumerate(params):
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = param.default
        return tuple(expr for expr in ordered if expr is not None)

    def _complete_variadic_call_exprs(
        self,
        params: tuple[FunctionParam, ...],
        positional: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
    ) -> tuple[Expr, ...] | None:
        args_index = next(
            (index for index, param in enumerate(params) if param.is_args), None
        )
        kwargs_index = next(
            (index for index, param in enumerate(params) if param.is_kwargs), None
        )
        fixed_params = tuple(
            param for param in params if not param.is_args and not param.is_kwargs
        )
        positional_limit = args_index if args_index is not None else len(fixed_params)
        if args_index is None and len(positional) > positional_limit:
            return None
        ordered: list[Expr | None] = [None] * len(params)
        for index, expr in enumerate(positional[:positional_limit]):
            if index >= len(params) or params[index].is_kwargs:
                return None
            ordered[index] = expr
        if args_index is not None:
            ordered[args_index] = TupleLiteral(tuple(positional[positional_limit:]))
        dynamic_kwargs = tuple(
            expr for name, expr in kwargs if name == DYNAMIC_KWARGS_NAME
        )
        named_kwargs = tuple(
            (name, expr) for name, expr in kwargs if name != DYNAMIC_KWARGS_NAME
        )
        name_to_index = {
            param.name: index
            for index, param in enumerate(params)
            if not param.is_args and not param.is_kwargs
        }
        kwarg_entries: list[tuple[Expr, Expr]] = []
        for name, expr in named_kwargs:
            index = name_to_index.get(name)
            if index is None:
                if kwargs_index is None:
                    return None
                kwarg_entries.append((Literal(name), expr))
                continue
            if ordered[index] is not None:
                return None
            ordered[index] = expr
        if dynamic_kwargs and kwargs_index is None:
            dynamic_expr = dynamic_kwargs[0]
            for index, expr in enumerate(ordered):
                if (
                    expr is None
                    and not params[index].is_args
                    and not params[index].is_kwargs
                ):
                    ordered[index] = dynamic_expr
        elif dynamic_kwargs:
            kwarg_entries.extend(
                (Literal(DYNAMIC_KWARGS_NAME), expr) for expr in dynamic_kwargs
            )
        if kwargs_index is not None:
            ordered[kwargs_index] = DictLiteral(tuple(kwarg_entries))
        elif kwarg_entries:
            return None
        for index, param in enumerate(params):
            if param.is_args or param.is_kwargs:
                continue
            if ordered[index] is not None:
                continue
            if param.default is None:
                return None
            ordered[index] = param.default
        return tuple(expr for expr in ordered if expr is not None)
