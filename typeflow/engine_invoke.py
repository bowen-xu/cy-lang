"""TypeFlow invoke expression responsibilities."""

from __future__ import annotations

__all__ = ["InvokeAnalysis"]

from dataclasses import replace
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
    """Minimal host collaboration contract required for invoke analysis."""

    max_variant_members: int
    policy: TypeFlowPolicy
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]

    def infer_expr(self, expr: Expr, env: TypeEnv) -> AbstractValue:
        """Infer the abstract value of a call expression."""

        ...

    def _has_derefable_ref_type(self, value: AbstractValue) -> bool: ...

    def _deref_value(self, value: AbstractValue, env: TypeEnv) -> AbstractValue: ...

    def _ambiguous_invoke_ref_value(
        self, expr: Invoke, value: AbstractValue
    ) -> AbstractValue | None: ...

    def _infer_ambiguous_invoke_deref(
        self, expr: Invoke, value: AbstractValue, env: TypeEnv
    ) -> AbstractValue | None: ...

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

    def _infer_callable_candidate(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

    def _infer_callable_storage(
        self, *args: object, **kwargs: object
    ) -> AbstractValue: ...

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

    def _resolve_callable_signature_type(self, typ: TypeKey) -> TypeKey: ...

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

    def _infer_callable_id_invoke(
        self,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None,
        env: TypeEnv | None,
        kwargs: tuple[tuple[str, AbstractValue], ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        call_site: str | None,
        expected_return: str | None,
    ) -> AbstractValue: ...


class InvokeAnalysis:
    """Infer callable invoke, argument expectations, and non-callable diagnostics."""

    def _infer_callable_id_invoke(
        self: _InvokeAnalysisHost,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None,
        env: TypeEnv | None,
        kwargs: tuple[tuple[str, AbstractValue], ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        call_site: str | None,
        expected_return: str | None,
    ) -> AbstractValue:
        """Infer lambda/closure invoke with callable-id."""

        lambda_defs = (
            # Cross-responsibility host contract.
            self._lambda_defs  # pyright: ignore[reportPrivateUsage]
        )
        complete_call_args = (
            # Cross-responsibility host contract.
            self._complete_call_args  # pyright: ignore[reportPrivateUsage]
        )
        complete_call_exprs = (
            # Cross-responsibility host contract.
            self._complete_call_exprs  # pyright: ignore[reportPrivateUsage]
        )
        infer_callable_candidate = (
            # Cross-responsibility host contract.
            self._infer_callable_candidate  # pyright: ignore[reportPrivateUsage]
        )
        infer_callable_storage = (
            # Cross-responsibility host contract.
            self._infer_callable_storage  # pyright: ignore[reportPrivateUsage]
        )
        infer_mixed_type_object_invoke_members = (
            # Cross-responsibility host contract.
            self._infer_mixed_type_object_invoke_members  # pyright: ignore[reportPrivateUsage]
        )
        result = AbstractValue.bottom()
        invalid = False
        missing_definition = False
        for callable_id in sorted(callable_value.callable_ids):
            lambda_def = lambda_defs.get(callable_id)
            if lambda_def is None:
                missing_definition = True
                continue
            function, captured_env = lambda_def
            ordered = complete_call_args(
                function.params, args, kwargs, env or TypeEnv()
            )
            ordered_exprs = (
                complete_call_exprs(function.params, arg_exprs, kwarg_exprs)
                if arg_exprs is not None
                else None
            )
            if ordered is None or (arg_exprs is not None and ordered_exprs is None):
                invalid = True
                continue
            result = result.join(
                infer_callable_candidate(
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
                infer_callable_storage(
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
                + [f"{name}={arg.type_set.to_storage_type()}" for name, arg in kwargs]
            )
            raise TypeFlowError(
                f"callable invoke does not accept argument type(s): {arg_types}"
            )
        type_object_result = infer_mixed_type_object_invoke_members(
            callable_value,
            args,
            kwargs,
            env or TypeEnv(),
            arg_exprs,
            kwarg_exprs,
            call_site=call_site,
        )
        return result.join(type_object_result, max_members=self.max_variant_members)

    def _infer_invoke(
        self: _InvokeAnalysisHost, expr: Invoke, env: TypeEnv
    ) -> AbstractValue:
        infer_call_args_and_exprs = (
            # Cross-responsibility host contract.
            self._infer_call_args_and_exprs  # pyright: ignore[reportPrivateUsage]
        )
        infer_kwarg_unpacks = (
            # Cross-responsibility host contract.
            self._infer_kwarg_unpacks  # pyright: ignore[reportPrivateUsage]
        )
        kwarg_unpack_exprs = (
            # Cross-responsibility host contract.
            self._kwarg_unpack_exprs  # pyright: ignore[reportPrivateUsage]
        )
        infer_invoke_with_values = (
            # Cross-responsibility host contract.
            self._infer_invoke_with_values  # pyright: ignore[reportPrivateUsage]
        )
        callable_value = self.infer_expr(expr.callable_expr, env)
        dereferenced = self._infer_ambiguous_invoke_deref(expr, callable_value, env)  # pyright: ignore[reportPrivateUsage]  # Narrow type-flow host contract
        if dereferenced is not None:
            return dereferenced
        args, arg_exprs = infer_call_args_and_exprs(expr.args, env)
        kwargs = tuple(
            (name, self.infer_expr(value, env)) for name, value in expr.kwargs
        )
        kwarg_exprs = tuple(expr.kwargs)
        kwargs = (*kwargs, *infer_kwarg_unpacks(expr.kwarg_unpacks, env))
        kwarg_exprs = (*kwarg_exprs, *kwarg_unpack_exprs(expr.kwarg_unpacks, env))
        return infer_invoke_with_values(
            callable_value,
            args,
            tuple(arg_exprs),
            env,
            kwargs,
            kwarg_exprs,
            call_site=f"invoke:{id(expr)}",
        )

    def _ambiguous_invoke_ref_value(
        self: _InvokeAnalysisHost, expr: Invoke, value: AbstractValue
    ) -> AbstractValue | None:
        if (
            not expr.allow_ref_deref
            or expr.args
            or expr.kwargs
            or expr.kwarg_unpacks
            or value.type_set.is_top
            or value.type_set.is_bottom
        ):
            return None
        resolve_type = self._resolve_callable_signature_type  # pyright: ignore[reportPrivateUsage]  # Preserve outer variant to avoid misidentifying as direct reference
        resolved_types = TypeSet.from_iterable(
            resolve_type(member) for member in value.type_set.members
        )
        resolved_value = replace(
            value, type_set=resolved_types, current_type=resolved_types.singleton
        )
        if not self._has_derefable_ref_type(resolved_value):  # pyright: ignore[reportPrivateUsage]  # Narrow type-flow host contract
            return None
        return resolved_value

    def _infer_ambiguous_invoke_deref(
        self: _InvokeAnalysisHost, expr: Invoke, value: AbstractValue, env: TypeEnv
    ) -> AbstractValue | None:
        resolved_value = self._ambiguous_invoke_ref_value(expr, value)  # pyright: ignore[reportPrivateUsage]  # Narrow type-flow host contract
        if resolved_value is None:
            return None
        return self._deref_value(resolved_value, env)  # pyright: ignore[reportPrivateUsage]  # Preserve reference target and ownership metadata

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
        non_callable_invoke_members = (
            # Cross-responsibility host contract.
            self._non_callable_invoke_members  # pyright: ignore[reportPrivateUsage]
        )
        is_type_object_value = (
            # Cross-responsibility host contract.
            self._is_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_object_call_named = (
            # Cross-responsibility host contract.
            self._infer_type_object_call_named  # pyright: ignore[reportPrivateUsage]
        )
        type_object_value_name = (
            # Cross-responsibility host contract.
            self._type_object_value_name  # pyright: ignore[reportPrivateUsage]
        )
        infer_mixed_type_object_invoke_members = (
            # Cross-responsibility host contract.
            self._infer_mixed_type_object_invoke_members  # pyright: ignore[reportPrivateUsage]
        )
        infer_callable_storage = (
            # Cross-responsibility host contract.
            self._infer_callable_storage  # pyright: ignore[reportPrivateUsage]
        )
        infer_callable_id_invoke = (
            # Narrow-responsibility collaborator
            self._infer_callable_id_invoke  # pyright: ignore[reportPrivateUsage]
        )
        invalid_members = non_callable_invoke_members(callable_value)
        if invalid_members:
            raise TypeFlowError(
                "invoke is not valid for possible type(s): "
                + f"{', '.join(str(item) for item in sorted(invalid_members))}"
            )
        if is_type_object_value(callable_value):
            return infer_type_object_call_named(
                type_object_value_name(callable_value),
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
            return infer_callable_id_invoke(
                callable_value,
                args,
                arg_exprs,
                env,
                kwargs,
                kwarg_exprs,
                call_site=call_site,
                expected_return=expected_return,
            )
        type_object_result = infer_mixed_type_object_invoke_members(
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
        return infer_callable_storage(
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
        projected_positional_arg_count = (
            # Cross-responsibility host contract.
            self._projected_positional_arg_count  # pyright: ignore[reportPrivateUsage]
        )
        projected_call_kwargs = (
            # Cross-responsibility host contract.
            self._projected_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        is_type_object_value = (
            # Cross-responsibility host contract.
            self._is_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        type_object_constructor_expected_annotations_for_value = (
            # Cross-responsibility host contract.
            self._type_object_constructor_expected_annotations_for_value  # pyright: ignore[reportPrivateUsage]
        )
        type_object_value_name = (
            # Cross-responsibility host contract.
            self._type_object_value_name  # pyright: ignore[reportPrivateUsage]
        )
        lambda_defs = (
            # Cross-responsibility host contract.
            self._lambda_defs  # pyright: ignore[reportPrivateUsage]
        )
        call_layout_expected_annotations = (
            # Cross-responsibility host contract.
            self._call_layout_expected_annotations  # pyright: ignore[reportPrivateUsage]
        )
        callable_signature_members = (
            # Cross-responsibility host contract.
            self._callable_signature_members  # pyright: ignore[reportPrivateUsage]
        )
        callable_generic_name = (
            # Cross-responsibility host contract.
            self._callable_generic_name  # pyright: ignore[reportPrivateUsage]
        )
        annotation_members = (
            # Cross-responsibility host contract.
            self._annotation_members  # pyright: ignore[reportPrivateUsage]
        )
        bind_callable_generic_annotation = (
            # Cross-responsibility host contract.
            self._bind_callable_generic_annotation  # pyright: ignore[reportPrivateUsage]
        )
        substitute_callable_type_key = (
            # Cross-responsibility host contract.
            self._substitute_callable_type_key  # pyright: ignore[reportPrivateUsage]
        )
        positional_count = projected_positional_arg_count(expr.args)
        projected_kwargs = projected_call_kwargs(expr.kwargs, expr.kwarg_unpacks)
        if positional_count is None or projected_kwargs is None:
            return None, None
        if callable_value.type_set.is_top or callable_value.type_set.is_bottom:
            return None, None
        if is_type_object_value(callable_value):
            return type_object_constructor_expected_annotations_for_value(
                type_object_value_name(callable_value),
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
            lambda_def = lambda_defs.get(callable_ids[0])
            if lambda_def is None:
                return None, None
            function, _ = lambda_def
            expected = call_layout_expected_annotations(
                function,
                function.params,
                positional_count,
                projected_kwargs,
                args=expr.args,
                env=env,
                expected_return=expected_return,
            )
            return expected if expected is not None else (None, None)
        members = callable_signature_members(callable_value)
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
            lambda item: callable_generic_name(item) is not None,
        ):
            expected_members = TypeSet.from_iterable(
                annotation_members(expected_return)
            )
            if not bind_callable_generic_annotation(
                return_type, expected_members, bindings
            ):
                return None, None
        storage_bindings = {
            name: value.to_storage_type() for name, value in bindings.items()
        }
        positional: list[str | None] = []
        for param in params:
            expected_param = (
                substitute_callable_type_key(param, storage_bindings)
                if storage_bindings
                else param
            )
            if type_key_contains(
                expected_param,
                lambda item: callable_generic_name(item) is not None,
            ):
                positional.append(None)
                continue
            positional.append(str(expected_param))
        return tuple(positional), {}

    def _non_callable_invoke_members(
        self: _InvokeAnalysisHost, callable_value: AbstractValue
    ) -> tuple[TypeKey, ...]:
        callable_signature_members = (
            # Cross-responsibility host contract.
            self._callable_signature_members  # pyright: ignore[reportPrivateUsage]
        )
        if callable_value.type_set.is_top or callable_value.type_set.is_bottom:
            return ()
        invalid: list[TypeKey] = []
        for typ in callable_signature_members(callable_value):
            if typ.kind not in {TypeKind.CALLABLE, TypeKind.TYPE_OBJECT}:
                invalid.append(typ)
        return tuple(dict.fromkeys(invalid))
