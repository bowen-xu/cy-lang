"""TypeFlow named call and type-object effect responsibilities."""

from __future__ import annotations

__all__ = ["NamedCallEffects"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef, FunctionKey, FunctionSummary
from typeflow.lvalue_analysis import lvalue_expression_root_name
from typeflow.model import (
    Expr,
    Literal,
    Name,
    NewObject,
)
from typeflow.policy import TypeFlowPolicy
from typeflow.types import TypeKey, TypeKind


class _NamedCallEffectsHost(Protocol):
    """Minimal host collaboration contract for applying named and type-object call effects."""

    policy: TypeFlowPolicy
    functions: dict[str, list[FunctionDef]]
    _summaries: dict[FunctionKey, FunctionSummary]
    max_variant_members: int
    _static_iterable_entries: Callable[..., tuple[AbstractValue, ...] | None]
    _apply_invoke_effects: Callable[..., TypeEnv]
    _iter_element_storage_type: Callable[..., str]
    _iter_element_type_set: Callable[..., TypeSet]
    _iter_element_value_from_storage: Callable[..., AbstractValue]
    _apply_call_effects: Callable[..., TypeEnv]
    _normalize_builtin_call_kwargs: Callable[..., list[AbstractValue] | None]
    _normalize_builtin_call_expr_kwargs: Callable[..., list[Expr] | None]
    _resolve_function_lookup: Callable[[str], str | None]
    _type_object_call_target: Callable[..., AbstractValue | None]
    _apply_type_object_call_effects_named: Callable[..., TypeEnv]
    _apply_unknown_external_call_effects: Callable[..., TypeEnv]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr | None, ...] | None]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _specialize_function: Callable[..., FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]
    _function_key: Callable[..., FunctionKey]
    _infer_function_candidate: Callable[..., AbstractValue]
    _apply_summary_effects: Callable[..., TypeEnv]
    _record_param_escape: Callable[[str], None]
    _escape_value: Callable[..., TypeEnv]
    _record_effect_escape_site: Callable[..., None]
    _type_object_constructible_class_names: Callable[..., tuple[str, ...]]
    _infer_new_object_with_values: Callable[..., AbstractValue]
    _apply_constructor_effects: Callable[..., TypeEnv]
    _normalize_builtin_method_kwargs: Callable[..., list[AbstractValue] | None]
    _infer_builtin_method: Callable[..., AbstractValue | None]
    _normalize_builtin_method_expr_kwargs: Callable[..., list[Expr] | None]
    _apply_builtin_method_iterable_consumption_effects: Callable[..., TypeEnv]
    _type_object_value_members: Callable[[AbstractValue], tuple[TypeKey, ...]]
    _type_object_dispatch_classes_for_target: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_method_layers: Callable[
        ..., tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]
    ]
    _substitute_method_for_receiver_type: Callable[..., FunctionDef]
    _method_expects_receiver: Callable[[FunctionDef], bool]
    _method_specialization_owner: Callable[..., str]
    _method_key: Callable[..., FunctionKey]
    _solve_static_method_summary: Callable[..., AbstractValue]
    _apply_sort_key_callback_effects: Callable[..., TypeEnv]
    _apply_min_max_key_callback_effects: Callable[..., TypeEnv]
    _mark_region_deleted: Callable[..., TypeEnv]
    _reject_deallocated_region_value: Callable[..., AbstractValue]
    _apply_call_effects_named: Callable[..., TypeEnv]
    _apply_resolved_function_call_effects_named: Callable[..., TypeEnv]
    _apply_type_object_method_call_effects: Callable[..., TypeEnv]


def _apply_type_object_static_method_layers(
    host: _NamedCallEffectsHost,
    method_name: str,
    receiver: AbstractValue,
    positional_exprs: tuple[Expr, ...],
    kwarg_exprs: tuple[tuple[str, Expr], ...],
    args: list[AbstractValue],
    kwargs: tuple[tuple[str, AbstractValue], ...],
    env: TypeEnv,
    *,
    call_site: str | None,
    stop_iteration_only: bool,
) -> TypeEnv:
    """Traverse static method layers of a type-object and merge summary effects."""

    type_object_value_members = (
        # Cross-responsibility host contract.
        host._type_object_value_members  # pyright: ignore[reportPrivateUsage]
    )
    type_object_dispatch_classes_for_target = (
        # Cross-responsibility host contract.
        host._type_object_dispatch_classes_for_target  # pyright: ignore[reportPrivateUsage]
    )
    lookup_method_layers = (
        # Cross-responsibility host contract.
        host._lookup_method_layers  # pyright: ignore[reportPrivateUsage]
    )
    substitute_method_for_receiver_type = (
        # Cross-responsibility host contract.
        host._substitute_method_for_receiver_type  # pyright: ignore[reportPrivateUsage]
    )
    method_expects_receiver = (
        # Cross-responsibility host contract.
        host._method_expects_receiver  # pyright: ignore[reportPrivateUsage]
    )
    complete_call_args = (
        # Cross-responsibility host contract.
        host._complete_call_args  # pyright: ignore[reportPrivateUsage]
    )
    complete_call_exprs = (
        # Cross-responsibility host contract.
        host._complete_call_exprs  # pyright: ignore[reportPrivateUsage]
    )
    function_call_narrowed_candidates = (
        # Cross-responsibility host contract.
        host._function_call_narrowed_candidates  # pyright: ignore[reportPrivateUsage]
    )
    specialize_function = (
        # Cross-responsibility host contract.
        host._specialize_function  # pyright: ignore[reportPrivateUsage]
    )
    record_generic_specialization = (
        # Cross-responsibility host contract.
        host._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
    )
    method_specialization_owner = (
        # Cross-responsibility host contract.
        host._method_specialization_owner  # pyright: ignore[reportPrivateUsage]
    )
    method_key = (
        # Cross-responsibility host contract.
        host._method_key  # pyright: ignore[reportPrivateUsage]
    )
    function_may_raise_stop_iteration = (
        # Cross-responsibility host contract.
        host._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
    )
    solve_static_method_summary = (
        # Cross-responsibility host contract.
        host._solve_static_method_summary  # pyright: ignore[reportPrivateUsage]
    )
    apply_summary_effects = (
        # Cross-responsibility host contract.
        host._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
    )
    summaries = (
        # Cross-responsibility host contract.
        host._summaries  # pyright: ignore[reportPrivateUsage]
    )
    current = TypeEnv.unreachable()
    matched = False
    for typ in type_object_value_members(receiver):
        if typ.kind != TypeKind.TYPE_OBJECT or not typ.args:
            continue
        target = typ.args[0]
        for class_def in type_object_dispatch_classes_for_target(target):
            for method_owner, methods in lookup_method_layers(class_def, method_name):
                layer_matched = False
                for method in methods:
                    method = substitute_method_for_receiver_type(
                        method, target, method_owner
                    )
                    if method_expects_receiver(method):
                        continue
                    ordered = complete_call_args(method.params, args, kwargs, env)
                    ordered_exprs = complete_call_exprs(
                        method.params, positional_exprs, kwarg_exprs
                    )
                    if ordered is None or ordered_exprs is None:
                        continue
                    for narrowed_args in function_call_narrowed_candidates(
                        method, ordered, ordered_exprs, env
                    ):
                        specialized = specialize_function(method, narrowed_args)
                        record_generic_specialization(
                            method,
                            specialized,
                            narrowed_args,
                            owner_name=method_specialization_owner(
                                method_owner, method
                            ),
                        )
                        key = method_key(method_owner, specialized, narrowed_args)
                        summary = summaries.get(key)
                        if (
                            stop_iteration_only
                            and not function_may_raise_stop_iteration(specialized)
                        ):
                            continue
                        if summary is None:
                            _ = solve_static_method_summary(
                                method_owner, specialized, narrowed_args
                            )
                            summary = summaries.get(key)
                        if summary is None:
                            continue
                        branch = apply_summary_effects(
                            summary,
                            ordered_exprs,
                            narrowed_args,
                            env,
                            materialization_site=call_site,
                        )
                        current = current.join(
                            branch, max_members=host.max_variant_members
                        )
                        matched = True
                        layer_matched = True
                if layer_matched:
                    break
    return current if matched else env


class NamedCallEffects:
    """Apply named, external, and type-object call effects."""

    def _apply_sort_key_callback_effects(
        self: _NamedCallEffectsHost,
        name: str,
        key: AbstractValue | None,
        iterable: AbstractValue,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if key is None:
            return env
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        apply_invoke_effects = (
            # Cross-responsibility host contract.
            self._apply_invoke_effects  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_value_from_storage = (
            # Cross-responsibility host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        entries = static_iterable_entries(iterable)
        if entries is not None:
            current = env
            for index, entry in enumerate(entries):
                current = apply_invoke_effects(
                    key,
                    (Literal(index),),
                    [entry],
                    current,
                    call_site=f"{call_site or name}:item{index}",
                    stop_iteration_only=stop_iteration_only,
                )
            return current
        element_type = iter_element_storage_type(
            iterable, iter_element_type_set(iterable)
        )
        item = iter_element_value_from_storage(
            iterable, f"{name} key item", element_type
        )
        return apply_invoke_effects(
            key,
            (Literal(0),),
            [item],
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_min_max_key_callback_effects(
        self: _NamedCallEffectsHost,
        name: str,
        key: AbstractValue | None,
        candidates: list[AbstractValue],
        is_single_iterable: bool,
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        if key is None:
            return env
        static_iterable_entries = (
            # Cross-responsibility host contract.
            self._static_iterable_entries  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_storage_type = (
            # Cross-responsibility host contract.
            self._iter_element_storage_type  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_type_set = (
            # Cross-responsibility host contract.
            self._iter_element_type_set  # pyright: ignore[reportPrivateUsage]
        )
        iter_element_value_from_storage = (
            # Cross-responsibility host contract.
            self._iter_element_value_from_storage  # pyright: ignore[reportPrivateUsage]
        )
        apply_invoke_effects = (
            # Cross-responsibility host contract.
            self._apply_invoke_effects  # pyright: ignore[reportPrivateUsage]
        )
        if is_single_iterable:
            iterable = candidates[0]
            entries = static_iterable_entries(iterable)
            if entries is not None:
                callback_values = list(entries)
            else:
                element_type = iter_element_storage_type(
                    iterable, iter_element_type_set(iterable)
                )
                callback_values = [
                    iter_element_value_from_storage(
                        iterable, f"{name} key item", element_type
                    )
                ]
        else:
            callback_values = candidates
        current = env
        for index, candidate in enumerate(callback_values):
            current = apply_invoke_effects(
                key,
                (Literal(index),),
                [candidate],
                current,
                call_site=f"{call_site or name}:item{index}",
                stop_iteration_only=stop_iteration_only,
            )
        return current

    def _mark_region_deleted(
        self: _NamedCallEffectsHost, value: AbstractValue, env: TypeEnv
    ) -> TypeEnv:
        if not value.object_ids:
            return env
        current = env
        for binding_name, binding in sorted(env.bindings.items()):
            if binding.deleted or binding.moved:
                continue
            if binding.value.object_ids & value.object_ids:
                current = current.mark_deleted(binding_name)
        return current.mark_object_ids_deleted(value.object_ids)

    def _reject_deallocated_region_value(
        self: _NamedCallEffectsHost,
        value: AbstractValue,
        env: TypeEnv | None,
        context: str,
    ) -> AbstractValue:
        if env is None or not env.reachable or not value.object_ids:
            return value
        deleted_ids = value.object_ids & env.deleted_object_ids
        if deleted_ids:
            regions = ", ".join(sorted(deleted_ids))
            raise TypeFlowError(
                f"{context} references deallocated allocation region(s): {regions}"
            )
        return value

    def _apply_call_effects_named(
        self: _NamedCallEffectsHost,
        name: str,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        apply_call_effects = (
            # Cross-responsibility host contract.
            self._apply_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        normalize_builtin_call_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        normalize_builtin_call_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_call_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        resolve_function_lookup = (
            # Cross-responsibility host contract.
            self._resolve_function_lookup  # pyright: ignore[reportPrivateUsage]
        )
        type_object_call_target = (
            # Cross-responsibility host contract.
            self._type_object_call_target  # pyright: ignore[reportPrivateUsage]
        )
        apply_type_object_call_effects_named = (
            # Cross-responsibility host contract.
            self._apply_type_object_call_effects_named  # pyright: ignore[reportPrivateUsage]
        )
        apply_unknown_external_call_effects = (
            # Cross-responsibility host contract.
            self._apply_unknown_external_call_effects  # pyright: ignore[reportPrivateUsage]
        )
        apply_resolved_function_call_effects = (
            # Cross-responsibility host contract.
            self._apply_resolved_function_call_effects_named  # pyright: ignore[reportPrivateUsage]
        )
        if not kwargs:
            return apply_call_effects(
                name,
                positional_exprs,
                args,
                env,
                call_site=call_site,
                stop_iteration_only=stop_iteration_only,
            )
        builtin_args = normalize_builtin_call_kwargs(name, args, kwargs)
        if builtin_args is not None:
            builtin_exprs = normalize_builtin_call_expr_kwargs(
                name, positional_exprs, kwarg_exprs
            )
            if builtin_exprs is not None:
                return apply_call_effects(
                    name,
                    tuple(builtin_exprs),
                    builtin_args,
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
        lookup_name = resolve_function_lookup(name)
        if lookup_name is None:
            type_object = type_object_call_target(name, env)
            if type_object is not None:
                return apply_type_object_call_effects_named(
                    name,
                    type_object,
                    positional_exprs,
                    kwarg_exprs,
                    args,
                    kwargs,
                    env,
                    call_site=call_site,
                    stop_iteration_only=stop_iteration_only,
                )
            if self.policy.unknown_external_calls == "allow":
                keyword_values = tuple(value for _, value in kwargs)
                keyword_expr_values = tuple(expr for _, expr in kwarg_exprs)
                return apply_unknown_external_call_effects(
                    (*positional_exprs, *keyword_expr_values),
                    [*args, *keyword_values],
                    env,
                )
            return env
        return apply_resolved_function_call_effects(
            lookup_name,
            positional_exprs,
            kwarg_exprs,
            args,
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )

    def _apply_resolved_function_call_effects_named(
        self: _NamedCallEffectsHost,
        lookup_name: str,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        complete_call_args = (
            # Cross-responsibility host contract.
            self._complete_call_args  # pyright: ignore[reportPrivateUsage]
        )
        complete_call_exprs = (
            # Cross-responsibility host contract.
            self._complete_call_exprs  # pyright: ignore[reportPrivateUsage]
        )
        function_call_narrowed_candidates = (
            # Cross-responsibility host contract.
            self._function_call_narrowed_candidates  # pyright: ignore[reportPrivateUsage]
        )
        specialize_function = (
            # Cross-responsibility host contract.
            self._specialize_function  # pyright: ignore[reportPrivateUsage]
        )
        record_generic_specialization = (
            # Cross-responsibility host contract.
            self._record_generic_specialization  # pyright: ignore[reportPrivateUsage]
        )
        function_may_raise_stop_iteration = (
            # Cross-responsibility host contract.
            self._function_may_raise_stop_iteration  # pyright: ignore[reportPrivateUsage]
        )
        function_key = (
            # Cross-responsibility host contract.
            self._function_key  # pyright: ignore[reportPrivateUsage]
        )
        infer_function_candidate = (
            # Cross-responsibility host contract.
            self._infer_function_candidate  # pyright: ignore[reportPrivateUsage]
        )
        apply_summary_effects = (
            # Cross-responsibility host contract.
            self._apply_summary_effects  # pyright: ignore[reportPrivateUsage]
        )
        summaries = (
            # Cross-responsibility host contract.
            self._summaries  # pyright: ignore[reportPrivateUsage]
        )
        current = TypeEnv.unreachable()
        matched = False
        for function in self.functions[lookup_name]:
            ordered = complete_call_args(function.params, args, kwargs, env)
            ordered_exprs = complete_call_exprs(
                function.params, positional_exprs, kwarg_exprs
            )
            if ordered is None or ordered_exprs is None:
                continue
            for narrowed_args in function_call_narrowed_candidates(
                function, ordered, ordered_exprs, env
            ):
                specialized = specialize_function(function, narrowed_args)
                record_generic_specialization(function, specialized, narrowed_args)
                if stop_iteration_only and not function_may_raise_stop_iteration(
                    specialized
                ):
                    continue
                key = function_key(specialized, narrowed_args)
                summary = summaries.get(key)
                if summary is None:
                    _ = infer_function_candidate(function, narrowed_args)
                    summary = summaries.get(key)
                if summary is not None:
                    branch = apply_summary_effects(
                        summary,
                        ordered_exprs,
                        narrowed_args,
                        env,
                        materialization_site=call_site,
                    )
                    current = current.join(branch, max_members=self.max_variant_members)
                    matched = True
        return current if matched else env

    def _apply_unknown_external_call_effects(
        self: _NamedCallEffectsHost,
        arg_exprs: tuple[Expr, ...],
        args: list[AbstractValue],
        env: TypeEnv,
    ) -> TypeEnv:
        record_param_escape = (
            # Cross-responsibility host contract.
            self._record_param_escape  # pyright: ignore[reportPrivateUsage]
        )
        escape_value = (
            # Cross-responsibility host contract.
            self._escape_value  # pyright: ignore[reportPrivateUsage]
        )
        record_effect_escape_site = (
            # Cross-responsibility host contract.
            self._record_effect_escape_site  # pyright: ignore[reportPrivateUsage]
        )
        current = env
        for arg_expr, arg in zip(arg_exprs, args, strict=True):
            if isinstance(arg_expr, Name):
                record_param_escape(arg_expr.name)
                current = current.mark_value_escaped(arg_expr.name)
            else:
                root_name = lvalue_expression_root_name(arg_expr)
                if root_name is not None:
                    record_param_escape(root_name)
            current = escape_value(arg, current)
            record_effect_escape_site(arg_expr, arg, current)
        return current

    def _apply_type_object_call_effects_named(
        self: _NamedCallEffectsHost,
        name: str,
        type_object: AbstractValue,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        type_object_constructible_class_names = (
            # Cross-responsibility host contract.
            self._type_object_constructible_class_names  # pyright: ignore[reportPrivateUsage]
        )
        infer_new_object_with_values = (
            # Cross-responsibility host contract.
            self._infer_new_object_with_values  # pyright: ignore[reportPrivateUsage]
        )
        apply_constructor_effects = (
            # Cross-responsibility host contract.
            self._apply_constructor_effects  # pyright: ignore[reportPrivateUsage]
        )
        class_names = type_object_constructible_class_names(name, type_object)
        if not class_names:
            return env
        current = TypeEnv.unreachable()
        for class_name in class_names:
            expr = NewObject(class_name, (), (), ())
            receiver = infer_new_object_with_values(
                expr,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                allocation_site_key=("type-object-call", call_site, class_name),
            )
            branch = apply_constructor_effects(
                expr,
                receiver,
                positional_exprs,
                kwarg_exprs,
                args,
                kwargs,
                env,
                stop_iteration_only=stop_iteration_only,
            )
            current = current.join(branch, max_members=self.max_variant_members)
        return current

    def _apply_type_object_method_call_effects(
        self: _NamedCallEffectsHost,
        method_name: str,
        receiver: AbstractValue,
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        *,
        call_site: str | None = None,
        stop_iteration_only: bool = False,
    ) -> TypeEnv:
        normalize_builtin_method_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_method_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        infer_builtin_method = (
            # Cross-responsibility host contract.
            self._infer_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        normalize_builtin_method_expr_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_method_expr_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        apply_builtin_method_iterable_consumption_effects = (
            # Cross-responsibility host contract.
            self._apply_builtin_method_iterable_consumption_effects  # pyright: ignore[reportPrivateUsage]
        )
        try:
            builtin_args = normalize_builtin_method_kwargs(
                method_name, receiver, args, kwargs
            )
            if builtin_args is not None:
                builtin = infer_builtin_method(method_name, receiver, builtin_args)
                if builtin is not None:
                    builtin_arg_exprs = normalize_builtin_method_expr_kwargs(
                        method_name,
                        receiver,
                        positional_exprs,
                        kwarg_exprs,
                    )
                    return apply_builtin_method_iterable_consumption_effects(
                        method_name,
                        tuple(builtin_arg_exprs)
                        if builtin_arg_exprs is not None
                        else positional_exprs,
                        receiver,
                        builtin_args,
                        env,
                        stop_iteration_only=stop_iteration_only,
                    )
        except TypeFlowError:
            return env
        return _apply_type_object_static_method_layers(
            self,
            method_name,
            receiver,
            positional_exprs,
            kwarg_exprs,
            args,
            kwargs,
            env,
            call_site=call_site,
            stop_iteration_only=stop_iteration_only,
        )
