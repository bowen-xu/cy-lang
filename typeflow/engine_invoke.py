"""TypeFlow invoke expression responsibilities."""

from __future__ import annotations

__all__ = ["InvokeAnalysis"]

from typing import Protocol

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Expr,
    Invoke,
)
from typeflow.policy import TypeFlowPolicy
from typeflow.type_key_analysis import type_key_contains
from typeflow.types import (
    TypeKey,
    TypeKind,
)


class _InvokeAnalysisHost(Protocol):
    """invoke 分析所需的最小宿主协作契约。"""

    max_variant_members: int
    policy: TypeFlowPolicy
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """推导调用表达式的抽象值。"""

        ...

    def _infer_call_args_and_exprs(
        self, args: tuple[Expr, ...], env: TypeEnv
    ) -> tuple[list[AbstractValue], list[Expr]]: ...

    def _infer_kwarg_unpacks(
        self, unpacks: tuple[Expr, ...], env: TypeEnv
    ) -> tuple[tuple[str, AbstractValue], ...]: ...

    def _kwarg_unpack_exprs(
        self, unpacks: tuple[Expr, ...], env: TypeEnv
    ) -> tuple[tuple[str, Expr], ...]: ...

    def _is_type_object_value(self, value: AbstractValue) -> bool: ...

    def _infer_type_object_call_named(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _type_object_value_name(self, value: AbstractValue) -> str: ...

    def _complete_call_args(
        self, *args: object, **kwargs: object
    ) -> list[AbstractValue] | None: ...

    def _complete_call_exprs(
        self, *args: object, **kwargs: object
    ) -> tuple[Expr, ...] | None: ...

    def _infer_callable_candidate(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_callable_storage(self, *args: object, **kwargs: object) -> AbstractValue: ...

    def _infer_mixed_type_object_invoke_members(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_invoke_with_values(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _projected_positional_arg_count(self, args: tuple[Expr, ...]) -> int | None: ...

    def _projected_call_kwargs(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[str, Expr], ...] | None: ...

    def _type_object_constructor_expected_annotations_for_value(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]: ...

    def _call_layout_expected_annotations(
        self, *args: object, **kwargs: object
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None] | None: ...

    def _callable_signature_members(
        self, value: AbstractValue
    ) -> tuple[TypeKey, ...]: ...

    def _callable_generic_name(self, typ: TypeKey) -> str | None: ...

    def _annotation_members(self, annotation: str) -> tuple[TypeKey, ...]: ...

    def _bind_callable_generic_annotation(
        self, *args: object, **kwargs: object
    ) -> bool: ...

    def _substitute_callable_type_key(
        self, typ: TypeKey, bindings: dict[str, str]
    ) -> TypeKey: ...

    def _non_callable_invoke_members(
        self, value: AbstractValue
    ) -> tuple[TypeKey, ...]: ...


class InvokeAnalysis:
    """推导 callable invoke、参数期望和非 callable 诊断。"""

    def _infer_invoke(
        self: _InvokeAnalysisHost, expr: Invoke, env: TypeEnv
    ) -> AbstractValue:
        callable_value = self.infer_expr(expr.callable_expr, env)
        args, arg_exprs = self._infer_call_args_and_exprs(expr.args, env)
        kwargs = tuple(
            (name, self.infer_expr(value, env)) for name, value in expr.kwargs
        )
        kwarg_exprs = tuple(expr.kwargs)
        kwargs = (*kwargs, *self._infer_kwarg_unpacks(expr.kwarg_unpacks, env))
        kwarg_exprs = (*kwarg_exprs, *self._kwarg_unpack_exprs(expr.kwarg_unpacks, env))
        return self._infer_invoke_with_values(
            callable_value,
            args,
            tuple(arg_exprs),
            env,
            kwargs,
            kwarg_exprs,
            call_site=f"invoke:{id(expr)}",
        )

    def _infer_invoke_with_values(
        self: _InvokeAnalysisHost,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        kwargs: tuple[tuple[str, AbstractValue], ...] = (),
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        *,
        call_site: str | None = None,
        expected_return: str | None = None,
    ) -> AbstractValue:
        invalid_members = self._non_callable_invoke_members(callable_value)
        if invalid_members:
            raise TypeFlowError(
                "invoke is not valid for possible type(s): "
                f"{', '.join(str(item) for item in sorted(invalid_members))}"
            )
        if self._is_type_object_value(callable_value):
            return self._infer_type_object_call_named(
                self._type_object_value_name(callable_value),
                callable_value,
                args,
                kwargs,
                env or TypeEnv(),
                arg_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        if (
            callable_value.type_set.is_top
            and self.policy.unknown_external_calls == "allow"
        ):
            return AbstractValue.unknown(origin="invoke")
        if callable_value.callable_ids:
            result = AbstractValue.bottom()
            invalid = False
            missing_definition = False
            for callable_id in sorted(callable_value.callable_ids):
                lambda_def = self._lambda_defs.get(callable_id)
                if lambda_def is None:
                    missing_definition = True
                    continue
                function, captured_env = lambda_def
                ordered = self._complete_call_args(
                    function.params, args, kwargs, env or TypeEnv()
                )
                ordered_exprs = (
                    self._complete_call_exprs(function.params, arg_exprs, kwarg_exprs)
                    if arg_exprs is not None
                    else None
                )
                if ordered is None or (arg_exprs is not None and ordered_exprs is None):
                    invalid = True
                    continue
                result = result.join(
                    self._infer_callable_candidate(
                        function,
                        captured_env,
                        ordered,
                        ordered_exprs,
                        env,
                        materialization_site=call_site,
                    ),
                    max_members=self.max_variant_members,
                )
            if missing_definition:
                if kwargs:
                    raise TypeFlowError(
                        "callable storage invoke does not accept keyword arguments"
                    )
                result = result.join(
                    self._infer_callable_storage(
                        callable_value,
                        args,
                        arg_exprs,
                        env,
                        expected_return=expected_return,
                    ),
                    max_members=self.max_variant_members,
                )
            if result.type_set.is_bottom and invalid:
                arg_types = ", ".join(
                    [arg.type_set.to_storage_type() for arg in args]
                    + [
                        f"{name}={arg.type_set.to_storage_type()}"
                        for name, arg in kwargs
                    ]
                )
                raise TypeFlowError(
                    f"callable invoke does not accept argument type(s): {arg_types}"
                )
            type_object_result = self._infer_mixed_type_object_invoke_members(
                callable_value,
                args,
                kwargs,
                env or TypeEnv(),
                arg_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
            return result.join(type_object_result, max_members=self.max_variant_members)
        type_object_result = self._infer_mixed_type_object_invoke_members(
            callable_value,
            args,
            kwargs,
            env or TypeEnv(),
            arg_exprs,
            kwarg_exprs,
            call_site=call_site,
        )
        if kwargs:
            raise TypeFlowError(
                "callable storage invoke does not accept keyword arguments"
            )
        return self._infer_callable_storage(
            callable_value,
            args,
            arg_exprs,
            env,
            expected_return=expected_return,
        ).join(
            type_object_result,
            max_members=self.max_variant_members,
        )

    def _invoke_expected_annotations(
        self: _InvokeAnalysisHost,
        callable_value: AbstractValue,
        expr: Invoke,
        env: TypeEnv,
        *,
        expected_return: str | None = None,
    ) -> tuple[tuple[str | None, ...] | None, dict[str, str | None] | None]:
        positional_count = self._projected_positional_arg_count(expr.args)
        projected_kwargs = self._projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        if callable_value.type_set.is_top or callable_value.type_set.is_bottom:
            return None, None
        if self._is_type_object_value(callable_value):
            return self._type_object_constructor_expected_annotations_for_value(
                self._type_object_value_name(callable_value),
                callable_value,
                expr.args,
                projected_kwargs,
                env,
                expected_return=expected_return,
            )
        callable_ids = tuple(sorted(callable_value.callable_ids))
        if callable_ids:
            if len(callable_ids) != 1:
                return None, None
            lambda_def = self._lambda_defs.get(callable_ids[0])
            if lambda_def is None:
                return None, None
            function, _ = lambda_def
            expected = self._call_layout_expected_annotations(
                function,
                function.params,
                positional_count,
                projected_kwargs,
                args=expr.args,
                env=env,
                expected_return=expected_return,
            )
            return expected if expected is not None else (None, None)
        members = self._callable_signature_members(callable_value)
        if projected_kwargs:
            return None, None
        if len(members) != 1:
            return None, None
        signature = members[0]
        if signature.kind != TypeKind.CALLABLE or not signature.args:
            return None, None
        params = signature.args[:-1]
        if len(params) != positional_count:
            return None, None
        bindings: dict[str, TypeSet] = {}
        return_type = signature.args[-1]
        if expected_return is not None and type_key_contains(
            return_type,
            lambda item: self._callable_generic_name(item) is not None,
        ):
            expected_members = TypeSet.from_iterable(
                self._annotation_members(expected_return)
            )
            if not self._bind_callable_generic_annotation(
                return_type, expected_members, bindings
            ):
                return None, None
        storage_bindings = {
            name: value.to_storage_type() for name, value in bindings.items()
        }
        positional: list[str | None] = []
        for param in params:
            expected_param = (
                self._substitute_callable_type_key(param, storage_bindings)
                if storage_bindings
                else param
            )
            if type_key_contains(
                expected_param,
                lambda item: self._callable_generic_name(item) is not None,
            ):
                positional.append(None)
                continue
            positional.append(str(expected_param))
        return tuple(positional), {}

    def _non_callable_invoke_members(
        self: _InvokeAnalysisHost, callable_value: AbstractValue
    ) -> tuple[TypeKey, ...]:
        if callable_value.type_set.is_top or callable_value.type_set.is_bottom:
            return ()
        invalid: list[TypeKey] = []
        for typ in self._callable_signature_members(callable_value):
            if typ.kind not in {TypeKind.CALLABLE, TypeKind.TYPE_OBJECT}:
                invalid.append(typ)
        return tuple(dict.fromkeys(invalid))
