"""TypeFlow callable and type-object value responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["CallableValues"]

from typeflow.domain import (
    UNKNOWN_CONST,
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import (
    EffectSet,
    FunctionDef,
    FunctionKey,
    FunctionSummary,
    SummaryStatus,
)
from typeflow.model import Expr
from typeflow.policy import TypeFlowPolicy
from typeflow.type_key_analysis import type_key_contains
from typeflow.types import (
    TypeKey,
    TypeKind,
    type_members_from_storage_type,
)


class _CallableValuesHost(Protocol):
    """声明 callable/type-object value 分析所需的最小宿主协作面。"""

    max_variant_members: int
    policy: TypeFlowPolicy
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]
    _summaries: dict[FunctionKey, FunctionSummary]
    _active_summaries: set[FunctionKey]
    _seeded_summary_keys: set[FunctionKey]
    _apply_type_object_call_effects_named: Callable[..., TypeEnv]
    _type_object_value_name: Callable[..., str]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr, ...] | None]
    _narrow_or_bind_args_for_params: Callable[..., list[AbstractValue] | None]
    _specialize_function: Callable[..., FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _function_may_raise_stop_iteration: Callable[..., bool]
    _function_key: Callable[..., FunctionKey]
    _apply_summary_effects: Callable[..., TypeEnv]
    _callable_signature_members: Callable[..., tuple[TypeKey, ...]]
    _infer_callable_candidate: Callable[..., AbstractValue]
    _materialize_summary_return_for_call: Callable[..., AbstractValue]
    _solve_function_summary: Callable[..., AbstractValue]
    _callable_generic_name: Callable[..., str | None]
    _annotation_members: Callable[..., tuple[TypeKey, ...]]
    _bind_callable_generic_annotation: Callable[..., bool]
    _substitute_callable_type_key: Callable[..., TypeKey]
    _callable_effects: Callable[..., EffectSet]
    _apply_effect_set: Callable[..., TypeEnv]
    _autobind_cref_type_arg: Callable[..., AbstractValue | None]
    _narrow_type_set_to_annotation: Callable[..., TypeSet]
    _coerce_numeric_value_to_declared_primitive: Callable[..., AbstractValue | None]

    _apply_invoke_effects: Callable[..., TypeEnv]
    _apply_mixed_type_object_invoke_effects: Callable[..., TypeEnv]
    _is_type_object_value: Callable[..., bool]
    _type_object_value_members: Callable[..., tuple[TypeKey, ...]]
    _infer_callable_storage: Callable[..., AbstractValue]
    _apply_callable_storage_effects: Callable[..., TypeEnv]
    _callable_signature_accepts: Callable[..., bool]
    _prepare_callable_storage_args: Callable[
        ..., tuple[list[AbstractValue], dict[str, TypeSet]] | None
    ]


class CallableValues:
    """推导 callable candidate、storage 和 type-object value。"""

    def _apply_invoke_effects(
        self: _CallableValuesHost,
        callable_value: AbstractValue,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        kwargs: tuple[tuple[str, AbstractValue], ...] = (),
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = env
        if self._is_type_object_value(callable_value):
            return self._apply_type_object_call_effects_named(
                self._type_object_value_name(callable_value),
                callable_value,
                arg_exprs,
                kwarg_exprs,
                args,
                kwargs,
                current,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        if callable_value.type_set.is_top and self.policy.unknown_external_calls == "allow":
            keyword_values = tuple(value for _, value in kwargs)
            keyword_expr_values = tuple(expr for _, expr in kwarg_exprs)
            return self._apply_unknown_external_call_effects(
                (*arg_exprs, *keyword_expr_values),
                [*args, *keyword_values],
                current,
            )
        type_object_effect_env = self._apply_mixed_type_object_invoke_effects(
            callable_value,
            arg_exprs,
            kwarg_exprs,
            args,
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
        missing_definition = False
        for callable_id in sorted(callable_value.callable_ids):
            lambda_def = self._lambda_defs.get(callable_id)
            if lambda_def is None:
                missing_definition = True
                continue
            function, captured_env = lambda_def
            ordered = self._complete_call_args(function.params, args, kwargs, env)
            ordered_exprs = self._complete_call_exprs(function.params, arg_exprs, kwarg_exprs)
            if ordered is None or ordered_exprs is None:
                continue
            narrowed_args = self._narrow_or_bind_args_for_params(
                function, ordered, ordered_exprs, env
            )
            if narrowed_args is None:
                continue
            specialized = self._specialize_function(function, narrowed_args)
            self._record_generic_specialization(function, specialized, narrowed_args)
            if stop_iteration_only and not self._function_may_raise_stop_iteration(specialized):
                continue
            key = self._function_key(specialized, narrowed_args)
            summary = self._summaries.get(key)
            if summary is None:
                self._infer_callable_candidate(function, captured_env, ordered, ordered_exprs, env)
                summary = self._summaries.get(key)
            if summary is not None:
                current = self._apply_summary_effects(
                    summary,
                    ordered_exprs,
                    narrowed_args,
                    current,
                    materialization_site=call_site,
                )
        if missing_definition and not kwargs:
            current = self._apply_callable_storage_effects(
                callable_value,
                arg_exprs,
                args,
                current,
                stop_iteration_only=stop_iteration_only,
            )
        if not callable_value.callable_ids:
            if kwargs:
                return current.join(type_object_effect_env, max_members=self.max_variant_members)
            current = self._apply_callable_storage_effects(
                callable_value,
                arg_exprs,
                args,
                current,
                stop_iteration_only=stop_iteration_only,
            )
        current = current.join(type_object_effect_env, max_members=self.max_variant_members)
        return current

    def _apply_mixed_type_object_invoke_effects(
        self: _CallableValuesHost,
        callable_value: AbstractValue,
        arg_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        current = TypeEnv.unreachable()
        for typ in self._callable_signature_members(callable_value):
            if typ.kind != TypeKind.TYPE_OBJECT:
                continue
            narrowed = callable_value.with_type_set(
                TypeSet.of(typ), origin=f"invoke type object effects {typ}"
            )
            branch = self._apply_type_object_call_effects_named(
                str(typ),
                narrowed,
                arg_exprs,
                kwarg_exprs,
                args,
                kwargs,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
            current = current.join(branch, max_members=self.max_variant_members)
        return current

    def _is_type_object_value(
        self: _CallableValuesHost, value: AbstractValue
    ) -> bool:
        if value.type_set.is_top or value.type_set.is_bottom:
            return False
        return bool(self._type_object_value_members(value))

    def _type_object_value_members(
        self: _CallableValuesHost, value: AbstractValue
    ) -> tuple[TypeKey, ...]:
        if value.type_set.is_top or value.type_set.is_bottom:
            return ()
        members: list[TypeKey] = []
        for member in value.type_set.members:
            if member.kind == TypeKind.TYPE_OBJECT:
                members.append(member)
                continue
            if (
                member.kind == TypeKind.VARIANT
                and member.args
                and all(arg.kind == TypeKind.TYPE_OBJECT for arg in member.args)
            ):
                members.extend(member.args)
                continue
            return ()
        return tuple(dict.fromkeys(members))

    def _type_object_value_name(self: _CallableValuesHost, value: AbstractValue) -> str:
        if value.const_value is not UNKNOWN_CONST:
            return str(value.const_value)
        return value.type_set.to_storage_type()

    def _infer_callable_candidate(
        self: _CallableValuesHost,
        function: FunctionDef,
        captured_env: TypeEnv,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        call_env: TypeEnv | None = None,
        *,
        materialization_site: str | None = None,
    ) -> AbstractValue:
        narrowed_args = self._narrow_or_bind_args_for_params(function, args, arg_exprs, call_env)
        if narrowed_args is None:
            raise TypeFlowError(
                f"callable '{function.name}' does not accept argument "
                f"type(s): {', '.join(arg.type_set.to_storage_type() for arg in args)}"
            )
        original = function
        function = self._specialize_function(function, narrowed_args)
        self._record_generic_specialization(original, function, narrowed_args)
        key = self._function_key(function, narrowed_args)
        summary = self._summaries.get(key)
        if summary is None:
            summary = FunctionSummary(key=key)
            self._summaries[key] = summary
        if key in self._active_summaries:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                narrowed_args,
                env=call_env,
                materialization_site=materialization_site,
            )
        if key in self._seeded_summary_keys and summary.status == SummaryStatus.SOLVED:
            return self._materialize_summary_return_for_call(
                summary,
                key,
                narrowed_args,
                env=call_env,
                materialization_site=materialization_site,
            )
        value = self._solve_function_summary(function, key, narrowed_args, base_env=captured_env)
        return self._materialize_summary_return_for_call(
            summary,
            key,
            narrowed_args,
            env=call_env,
            materialization_site=materialization_site,
            fallback_value=value,
        )

    def _infer_callable_storage(
        self: _CallableValuesHost,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None = None,
        env: TypeEnv | None = None,
        *,
        expected_return: str | None = None,
    ) -> AbstractValue:
        if callable_value.type_set.is_top:
            return AbstractValue.unknown(origin="invoke")
        result = TypeSet.bottom()
        invalid: list[TypeKey] = []
        for typ in self._callable_signature_members(callable_value):
            if typ.kind != TypeKind.CALLABLE or not typ.args:
                invalid.append(typ)
                continue
            params = typ.args[:-1]
            return_type = typ.args[-1]
            if len(params) != len(args):
                invalid.append(typ)
                continue
            prepared = self._prepare_callable_storage_args(typ, args, arg_exprs, env)
            if prepared is None:
                invalid.append(typ)
                continue
            _, generic_bindings = prepared
            if expected_return is not None and type_key_contains(
                return_type,
                lambda item: self._callable_generic_name(item) is not None,
            ):
                expected_members = TypeSet.from_iterable(self._annotation_members(expected_return))
                if not self._bind_callable_generic_annotation(
                    return_type, expected_members, generic_bindings
                ):
                    invalid.append(typ)
                    continue
            substituted = self._substitute_callable_type_key(
                return_type,
                {name: value.to_storage_type() for name, value in generic_bindings.items()},
            )
            result = result.join(
                TypeSet.from_iterable(type_members_from_storage_type(substituted)),
                max_members=self.max_variant_members,
            )
        if result.is_bottom and invalid:
            raise TypeFlowError(
                f"callable invoke is not valid for possible type(s): "
                f"{', '.join(str(item) for item in sorted(invalid))}"
            )
        return AbstractValue.from_type_set(result, origin="invoke")

    def _apply_callable_storage_effects(
        self: _CallableValuesHost,
        callable_value: AbstractValue,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
        *,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if callable_value.type_set.is_top:
            return env
        current = env
        for typ in self._callable_signature_members(callable_value):
            prepared = self._prepare_callable_storage_args(typ, args, arg_exprs, env)
            if prepared is None:
                continue
            prepared_args, _ = prepared
            effects = self._callable_effects(typ)
            if stop_iteration_only and not effects.raises_stop_iteration:
                continue
            current = self._apply_effect_set(effects, arg_exprs, prepared_args, current)
        return current

    def _callable_signature_accepts(
        self: _CallableValuesHost, typ: TypeKey, args: list[AbstractValue]
    ) -> bool:
        return self._prepare_callable_storage_args(typ, args, None, None) is not None

    def _prepare_callable_storage_args(
        self: _CallableValuesHost,
        typ: TypeKey,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...] | None,
        env: TypeEnv | None,
    ) -> tuple[list[AbstractValue], dict[str, TypeSet]] | None:
        if typ.kind != TypeKind.CALLABLE or not typ.args:
            return None
        params = typ.args[:-1]
        if len(params) != len(args):
            return None
        generic_bindings: dict[str, TypeSet] = {}
        invariant_generic_bindings: set[str] = set()
        prepared_args: list[AbstractValue] = []
        for index, (param_type, arg) in enumerate(zip(params, args, strict=True)):
            candidate = arg
            if type_key_contains(
                param_type, lambda item: self._callable_generic_name(item) is not None
            ):
                if not self._bind_callable_generic_annotation(
                    param_type,
                    candidate.type_set,
                    generic_bindings,
                    invariant_generic_bindings,
                ):
                    bound = self._autobind_cref_type_arg(
                        param_type,
                        candidate,
                        arg_exprs[index] if arg_exprs is not None else None,
                        env,
                    )
                    if bound is None:
                        return None
                    trial_bindings = dict(generic_bindings)
                    trial_invariant_bindings = set(invariant_generic_bindings)
                    if not self._bind_callable_generic_annotation(
                        param_type,
                        bound.type_set,
                        trial_bindings,
                        trial_invariant_bindings,
                    ):
                        return None
                    generic_bindings = trial_bindings
                    invariant_generic_bindings = trial_invariant_bindings
                    candidate = bound
                prepared_args.append(candidate)
                continue
            narrowed = self._narrow_type_set_to_annotation(candidate.type_set, str(param_type))
            if narrowed.is_bottom:
                numeric = self._coerce_numeric_value_to_declared_primitive((param_type,), candidate)
                if numeric is not None:
                    prepared_args.append(numeric)
                    continue
                bound = self._autobind_cref_type_arg(
                    param_type,
                    candidate,
                    arg_exprs[index] if arg_exprs is not None else None,
                    env,
                )
                if bound is None:
                    return None
                narrowed = self._narrow_type_set_to_annotation(bound.type_set, str(param_type))
                if narrowed.is_bottom:
                    return None
                candidate = bound
            prepared_args.append(
                candidate.with_type_set(narrowed, origin="callable invoke")
                if not narrowed.is_bottom
                else candidate
            )
        return prepared_args, generic_bindings
