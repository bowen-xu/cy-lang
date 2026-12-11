"""TypeFlow method call value responsibilities."""

from __future__ import annotations

__all__ = ["MethodValues"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.model import (
    Expr,
    MethodCall,
)
from typeflow.types import TypeKey


class _MethodValuesHost(Protocol):
    """Minimal host contract required for method value dispatch."""

    max_variant_members: int
    _infer_builtin_method: Callable[..., AbstractValue | None]
    _builtin_method_mutates_receiver: Callable[..., bool]
    _is_type_object_value: Callable[[AbstractValue], bool]
    _infer_type_object_method_call: Callable[..., AbstractValue]
    _method_receiver_dispatch_types: Callable[[AbstractValue], tuple[TypeKey, ...]]
    _is_interface_type: Callable[[TypeKey], bool]
    _interface_type_has_method: Callable[[TypeKey, str], bool]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _infer_interface_slot_method_call: Callable[..., AbstractValue | None]
    _lookup_method_layers: Callable[
        [ClassDef, str], tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]
    ]
    _substitute_method_for_receiver_type: Callable[
        [FunctionDef, TypeKey, ClassDef], FunctionDef
    ]
    _method_expects_receiver: Callable[[FunctionDef], bool]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr | None, ...] | None]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _specialize_function: Callable[[FunctionDef, list[AbstractValue]], FunctionDef]
    _record_generic_specialization: Callable[..., None]
    _method_specialization_owner: Callable[[ClassDef, FunctionDef], str]
    _solve_static_method_summary: Callable[..., AbstractValue]
    _prepare_method_call_candidates: Callable[
        ..., tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]
    ]
    _solve_method_summary: Callable[..., AbstractValue]
    _readonly_receiver_method_mutates: Callable[..., bool]
    _normalize_builtin_method_kwargs: Callable[
        ..., tuple[list[AbstractValue], tuple[tuple[str, AbstractValue], ...]] | None
    ]
    _infer_method_call_with_values: Callable[..., AbstractValue]
    _infer_method_call_named: Callable[..., AbstractValue]
    _infer_named_method_for_type: Callable[
        ..., tuple[AbstractValue, list[TypeKey], bool]
    ]
    _infer_method_call_for_type: Callable[..., tuple[AbstractValue, bool, bool]]
    _infer_named_custom_method_for_type: Callable[..., tuple[AbstractValue, bool, bool]]


def _infer_positional_method_layers(
    host: _MethodValuesHost,
    typ: TypeKey,
    expr: MethodCall,
    receiver_value: AbstractValue,
    args: list[AbstractValue],
    env: TypeEnv,
    arg_exprs: tuple[Expr, ...] | None,
    dispatch_classes: tuple[ClassDef, ...],
    *,
    readonly_receiver: bool,
    call_site: str | None,
) -> tuple[AbstractValue, bool, bool]:
    """Infer class-layer positional method summary and readonly state."""

    is_interface_type = (
        # Cross-responsibility host contract.
        host._is_interface_type  # pyright: ignore[reportPrivateUsage]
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
    solve_static_method_summary = (
        # Cross-responsibility host contract.
        host._solve_static_method_summary  # pyright: ignore[reportPrivateUsage]
    )
    prepare_method_call_candidates = (
        # Cross-responsibility host contract.
        host._prepare_method_call_candidates  # pyright: ignore[reportPrivateUsage]
    )
    solve_method_summary = (
        # Cross-responsibility host contract.
        host._solve_method_summary  # pyright: ignore[reportPrivateUsage]
    )
    readonly_receiver_method_mutates = (
        # Cross-responsibility host contract.
        host._readonly_receiver_method_mutates  # pyright: ignore[reportPrivateUsage]
    )
    result = AbstractValue.bottom()
    dispatched = False
    readonly_blocked = False
    for class_def in dispatch_classes:
        for method_owner, methods in lookup_method_layers(class_def, expr.method_name):
            layer_dispatched = False
            for method in methods:
                method = substitute_method_for_receiver_type(method, typ, method_owner)
                if not method_expects_receiver(method):
                    ordered = complete_call_args(method.params, args, (), env)
                    ordered_exprs = (
                        complete_call_exprs(method.params, arg_exprs, ())
                        if arg_exprs is not None
                        else None
                    )
                    if ordered is None:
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
                        summary_value = solve_static_method_summary(
                            method_owner,
                            specialized,
                            narrowed_args,
                            env=None if readonly_receiver else env,
                            materialization_site=call_site,
                        )
                        dispatched = True
                        layer_dispatched = True
                        result = result.join(
                            summary_value, max_members=host.max_variant_members
                        )
                    continue
                ordered = complete_call_args(method.params[1:], args, (), env)
                ordered_exprs = (
                    complete_call_exprs(method.params[1:], arg_exprs, ())
                    if arg_exprs is not None
                    else None
                )
                if ordered is None:
                    continue
                dispatch_receiver = receiver_value.with_type_set(
                    TypeSet.of(typ), origin=f"method dispatch {typ}"
                )
                if is_interface_type(typ):
                    dispatch_receiver = receiver_value.with_type_set(
                        TypeSet.of(class_def.name), origin=f"interface dispatch {typ}"
                    )
                prepared_candidates = prepare_method_call_candidates(
                    method,
                    dispatch_receiver,
                    ordered,
                    ordered_exprs,
                    env,
                    class_def=method_owner,
                )
                for (
                    specialized,
                    narrowed_receiver,
                    narrowed_args,
                ) in prepared_candidates:
                    summary_value = solve_method_summary(
                        method_owner,
                        specialized,
                        narrowed_receiver,
                        narrowed_args,
                        env=None if readonly_receiver else env,
                        materialization_site=call_site,
                    )
                    if readonly_receiver_method_mutates(
                        readonly_receiver,
                        method_owner,
                        specialized,
                        [narrowed_receiver, *narrowed_args],
                    ):
                        readonly_blocked = True
                        continue
                    dispatched = True
                    layer_dispatched = True
                    result = result.join(
                        summary_value, max_members=host.max_variant_members
                    )
            if layer_dispatched:
                break
    return result, dispatched, readonly_blocked


def _infer_named_method_layers(
    host: _MethodValuesHost,
    expr: MethodCall,
    receiver_value: AbstractValue,
    typ: TypeKey,
    args: list[AbstractValue],
    kwargs: tuple[tuple[str, AbstractValue], ...],
    env: TypeEnv,
    positional_exprs: tuple[Expr, ...] | None,
    kwarg_exprs: tuple[tuple[str, Expr], ...],
    dispatch_classes: tuple[ClassDef, ...],
    *,
    readonly_receiver: bool,
    call_site: str | None,
) -> tuple[AbstractValue, bool, bool]:
    """Infer named class-layer method summary and readonly state."""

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
    solve_static_method_summary = (
        # Cross-responsibility host contract.
        host._solve_static_method_summary  # pyright: ignore[reportPrivateUsage]
    )
    prepare_method_call_candidates = (
        # Cross-responsibility host contract.
        host._prepare_method_call_candidates  # pyright: ignore[reportPrivateUsage]
    )
    solve_method_summary = (
        # Cross-responsibility host contract.
        host._solve_method_summary  # pyright: ignore[reportPrivateUsage]
    )
    readonly_receiver_method_mutates = (
        # Cross-responsibility host contract.
        host._readonly_receiver_method_mutates  # pyright: ignore[reportPrivateUsage]
    )
    is_interface_type = (
        # Cross-responsibility host contract.
        host._is_interface_type  # pyright: ignore[reportPrivateUsage]
    )
    result = AbstractValue.bottom()
    readonly_blocked = False
    dispatched = False
    for class_def in dispatch_classes:
        for method_owner, methods in lookup_method_layers(class_def, expr.method_name):
            layer_dispatched = False
            for method in methods:
                method = substitute_method_for_receiver_type(method, typ, method_owner)
                if not method_expects_receiver(method):
                    ordered = complete_call_args(method.params, args, kwargs, env)
                    ordered_exprs = (
                        complete_call_exprs(
                            method.params, positional_exprs, kwarg_exprs
                        )
                        if positional_exprs is not None
                        else None
                    )
                    if ordered is None:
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
                        summary_value = solve_static_method_summary(
                            method_owner,
                            specialized,
                            narrowed_args,
                            env=None if readonly_receiver else env,
                            materialization_site=call_site,
                        )
                        dispatched = True
                        layer_dispatched = True
                        result = result.join(
                            summary_value, max_members=host.max_variant_members
                        )
                    continue
                ordered = complete_call_args(method.params[1:], args, kwargs, env)
                ordered_exprs = (
                    complete_call_exprs(
                        method.params[1:], positional_exprs, kwarg_exprs
                    )
                    if positional_exprs is not None
                    else None
                )
                if ordered is None:
                    continue
                dispatch_receiver = receiver_value.with_type_set(
                    TypeSet.of(typ), origin=f"method dispatch {typ}"
                )
                if is_interface_type(typ):
                    dispatch_receiver = receiver_value.with_type_set(
                        TypeSet.of(class_def.name), origin=f"interface dispatch {typ}"
                    )
                prepared_candidates = prepare_method_call_candidates(
                    method,
                    dispatch_receiver,
                    ordered,
                    ordered_exprs,
                    env,
                    class_def=method_owner,
                )
                for (
                    specialized,
                    narrowed_receiver,
                    narrowed_args,
                ) in prepared_candidates:
                    summary_value = solve_method_summary(
                        method_owner,
                        specialized,
                        narrowed_receiver,
                        narrowed_args,
                        env=None if readonly_receiver else env,
                        materialization_site=call_site,
                    )
                    if readonly_receiver_method_mutates(
                        readonly_receiver,
                        method_owner,
                        specialized,
                        [narrowed_receiver, *narrowed_args],
                    ):
                        readonly_blocked = True
                        continue
                    dispatched = True
                    layer_dispatched = True
                    result = result.join(
                        summary_value, max_members=host.max_variant_members
                    )
            if layer_dispatched:
                break
    return result, readonly_blocked, dispatched


class MethodValues:
    """Infer method call receiver, arguments, and named dispatch values."""

    def _infer_method_call_with_values(
        self: _MethodValuesHost,
        expr: MethodCall,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        arg_exprs: tuple[Expr, ...] | None = None,
        *,
        readonly_receiver: bool = False,
        call_site: str | None = None,
    ) -> AbstractValue:
        infer_builtin_method = (
            # Cross-responsibility host contract.
            self._infer_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_mutates_receiver = (
            # Cross-responsibility host contract.
            self._builtin_method_mutates_receiver  # pyright: ignore[reportPrivateUsage]
        )
        is_type_object_value = (
            # Cross-responsibility host contract.
            self._is_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_object_method_call = (
            # Cross-responsibility host contract.
            self._infer_type_object_method_call  # pyright: ignore[reportPrivateUsage]
        )
        method_receiver_dispatch_types = (
            # Cross-responsibility host contract.
            self._method_receiver_dispatch_types  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call_for_type = (
            # Cross-responsibility host contract.
            self._infer_method_call_for_type  # pyright: ignore[reportPrivateUsage]
        )
        builtin = infer_builtin_method(expr.method_name, receiver_value, args, expr)
        if builtin is not None:
            if readonly_receiver and builtin_method_mutates_receiver(
                expr.method_name, receiver_value
            ):
                raise TypeFlowError(
                    f"cannot call mutating method '{expr.method_name}' through cref receiver"
                )
            return builtin
        if is_type_object_value(receiver_value):
            return infer_type_object_method_call(
                expr.method_name,
                receiver_value,
                args,
                (),
                env,
                arg_exprs,
                (),
                call_site=call_site,
            )
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        readonly_blocked = False
        for typ in method_receiver_dispatch_types(receiver_value):
            member_result, member_invalid, member_readonly_blocked = (
                infer_method_call_for_type(
                    typ,
                    expr,
                    receiver_value,
                    args,
                    env,
                    arg_exprs,
                    readonly_receiver=readonly_receiver,
                    call_site=call_site,
                )
            )
            if member_readonly_blocked:
                readonly_blocked = True
            result = result.join(member_result, max_members=self.max_variant_members)
            if member_invalid:
                invalid.append(typ)
        if result.type_set.is_bottom and readonly_blocked:
            raise TypeFlowError(
                f"cannot call mutating method '{expr.method_name}' through cref receiver"
            )
        if invalid:
            invalid_types = ", ".join(str(item) for item in sorted(invalid))
            raise TypeFlowError(
                f"method '{expr.method_name}' is not available for "
                +
                f"possible type(s): {invalid_types}"
            )
        return result

    def _infer_method_call_for_type(
        self: _MethodValuesHost,
        typ: TypeKey,
        expr: MethodCall,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        arg_exprs: tuple[Expr, ...] | None,
        *,
        readonly_receiver: bool,
        call_site: str | None,
    ) -> tuple[AbstractValue, bool, bool]:
        """Infer method value, invalid, and readonly state for a single receiver type."""
        infer_builtin_method = (
            # Cross-responsibility host contract.
            self._infer_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_mutates_receiver = (
            # Cross-responsibility host contract.
            self._builtin_method_mutates_receiver  # pyright: ignore[reportPrivateUsage]
        )
        is_interface_type = (
            # Cross-responsibility host contract.
            self._is_interface_type  # pyright: ignore[reportPrivateUsage]
        )
        interface_type_has_method = (
            # Cross-responsibility host contract.
            self._interface_type_has_method  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        infer_interface_slot_method_call = (
            # Cross-responsibility host contract.
            self._infer_interface_slot_method_call  # pyright: ignore[reportPrivateUsage]
        )
        result = AbstractValue.bottom()
        member_receiver = receiver_value.with_type_set(
            TypeSet.of(typ), origin=f"builtin method dispatch {typ}"
        )
        member_builtin = infer_builtin_method(
            expr.method_name, member_receiver, args, expr
        )
        if member_builtin is not None:
            if readonly_receiver and builtin_method_mutates_receiver(
                expr.method_name, member_receiver
            ):
                return result, False, True
            return member_builtin, False, False
        if is_interface_type(typ) and not interface_type_has_method(
            typ, expr.method_name
        ):
            return result, True, False
        dispatch_classes = dispatch_classes_for_type(typ)
        if not dispatch_classes:
            interface_slot = infer_interface_slot_method_call(
                typ,
                expr.method_name,
                args,
                (),
                env,
                arg_exprs,
                (),
            )
            if interface_slot is not None:
                return interface_slot, False, False
            return result, True, False
        result, dispatched, readonly_blocked = _infer_positional_method_layers(
            self,
            typ,
            expr,
            receiver_value,
            args,
            env,
            arg_exprs,
            dispatch_classes,
            readonly_receiver=readonly_receiver,
            call_site=call_site,
        )
        if not dispatched:
            interface_slot = infer_interface_slot_method_call(
                typ,
                expr.method_name,
                args,
                (),
                env,
                arg_exprs,
                (),
            )
            if interface_slot is not None:
                return interface_slot, False, readonly_blocked
            return result, True, readonly_blocked
        return result, False, readonly_blocked

    def _infer_method_call_named(
        self: _MethodValuesHost,
        expr: MethodCall,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None = None,
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        *,
        readonly_receiver: bool = False,
        call_site: str | None = None,
    ) -> AbstractValue:
        normalize_builtin_method_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_method_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        infer_method_call_with_values = (
            # Cross-responsibility host contract.
            self._infer_method_call_with_values  # pyright: ignore[reportPrivateUsage]
        )
        is_type_object_value = (
            # Cross-responsibility host contract.
            self._is_type_object_value  # pyright: ignore[reportPrivateUsage]
        )
        infer_type_object_method_call = (
            # Cross-responsibility host contract.
            self._infer_type_object_method_call  # pyright: ignore[reportPrivateUsage]
        )
        method_receiver_dispatch_types = (
            # Cross-responsibility host contract.
            self._method_receiver_dispatch_types  # pyright: ignore[reportPrivateUsage]
        )
        infer_named_method_for_type = (
            # Cross-responsibility host contract.
            self._infer_named_method_for_type  # pyright: ignore[reportPrivateUsage]
        )
        builtin_args = normalize_builtin_method_kwargs(
            expr.method_name, receiver_value, args, kwargs
        )
        if builtin_args is not None:
            return infer_method_call_with_values(
                expr,
                receiver_value,
                builtin_args,
                env,
                positional_exprs,
                readonly_receiver=readonly_receiver,
                call_site=call_site,
            )
        if is_type_object_value(receiver_value):
            return infer_type_object_method_call(
                expr.method_name,
                receiver_value,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
                call_site=call_site,
            )
        result = AbstractValue.bottom()
        invalid: list[TypeKey] = []
        readonly_blocked = False
        for typ in method_receiver_dispatch_types(receiver_value):
            member_result, member_invalid, member_readonly_blocked = (
                infer_named_method_for_type(
                    expr,
                    receiver_value,
                    typ,
                    args,
                    kwargs,
                    env,
                    positional_exprs,
                    kwarg_exprs,
                    readonly_receiver=readonly_receiver,
                    call_site=call_site,
                )
            )
            result = result.join(member_result, max_members=self.max_variant_members)
            invalid.extend(member_invalid)
            readonly_blocked = readonly_blocked or member_readonly_blocked
        if invalid:
            if readonly_blocked:
                raise TypeFlowError(
                    f"cannot call mutating method '{expr.method_name}' through cref receiver"
                )
            invalid_types = ", ".join(str(item) for item in sorted(invalid))
            raise TypeFlowError(
                f"method '{expr.method_name}' is not available for "
                +
                f"possible type(s): {invalid_types}"
            )
        if result.type_set.is_bottom:
            if readonly_blocked:
                raise TypeFlowError(
                    f"cannot call mutating method '{expr.method_name}' through cref receiver"
                )
            raise TypeFlowError(
                f"method '{expr.method_name}' does not accept keyword argument layout"
            )
        return result

    def _infer_named_method_for_type(
        self: _MethodValuesHost,
        expr: MethodCall,
        receiver_value: AbstractValue,
        typ: TypeKey,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        readonly_receiver: bool,
        call_site: str | None,
    ) -> tuple[AbstractValue, list[TypeKey], bool]:
        """Dispatch a named method for a single receiver type."""
        normalize_builtin_method_kwargs = (
            # Cross-responsibility host contract.
            self._normalize_builtin_method_kwargs  # pyright: ignore[reportPrivateUsage]
        )
        infer_builtin_method = (
            # Cross-responsibility host contract.
            self._infer_builtin_method  # pyright: ignore[reportPrivateUsage]
        )
        builtin_method_mutates_receiver = (
            # Cross-responsibility host contract.
            self._builtin_method_mutates_receiver  # pyright: ignore[reportPrivateUsage]
        )
        is_interface_type = (
            # Cross-responsibility host contract.
            self._is_interface_type  # pyright: ignore[reportPrivateUsage]
        )
        interface_type_has_method = (
            # Cross-responsibility host contract.
            self._interface_type_has_method  # pyright: ignore[reportPrivateUsage]
        )
        dispatch_classes_for_type = (
            # Cross-responsibility host contract.
            self._dispatch_classes_for_type  # pyright: ignore[reportPrivateUsage]
        )
        infer_interface_slot_method_call = (
            # Cross-responsibility host contract.
            self._infer_interface_slot_method_call  # pyright: ignore[reportPrivateUsage]
        )
        infer_named_custom_method_for_type = (
            # Cross-responsibility host contract.
            self._infer_named_custom_method_for_type  # pyright: ignore[reportPrivateUsage]
        )
        member_receiver = receiver_value.with_type_set(
            TypeSet.of(typ), origin=f"builtin method dispatch {typ}"
        )
        member_builtin_args = normalize_builtin_method_kwargs(
            expr.method_name, member_receiver, args, kwargs
        )
        if member_builtin_args is not None:
            member_builtin = infer_builtin_method(
                expr.method_name, member_receiver, member_builtin_args, expr
            )
            if member_builtin is not None:
                if readonly_receiver and builtin_method_mutates_receiver(
                    expr.method_name, member_receiver
                ):
                    return AbstractValue.bottom(), [], True
                return member_builtin, [], False
        if is_interface_type(typ) and not interface_type_has_method(
            typ, expr.method_name
        ):
            return AbstractValue.bottom(), [typ], False
        dispatch_classes = dispatch_classes_for_type(typ)
        if not dispatch_classes:
            interface_slot = infer_interface_slot_method_call(
                typ,
                expr.method_name,
                args,
                kwargs,
                env,
                positional_exprs,
                kwarg_exprs,
            )
            if interface_slot is not None:
                return interface_slot, [], False
            return AbstractValue.bottom(), [typ], False

        result, readonly_blocked, dispatched = infer_named_custom_method_for_type(
            expr,
            receiver_value,
            typ,
            args,
            kwargs,
            env,
            positional_exprs,
            kwarg_exprs,
            readonly_receiver=readonly_receiver,
            call_site=call_site,
            dispatch_classes=dispatch_classes,
        )
        if dispatched:
            return result, [], readonly_blocked
        interface_slot = infer_interface_slot_method_call(
            typ,
            expr.method_name,
            args,
            kwargs,
            env,
            positional_exprs,
            kwarg_exprs,
        )
        if interface_slot is not None:
            return interface_slot, [], readonly_blocked
        return result, [typ], readonly_blocked

    def _infer_named_custom_method_for_type(
        self: _MethodValuesHost,
        expr: MethodCall,
        receiver_value: AbstractValue,
        typ: TypeKey,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        env: TypeEnv,
        positional_exprs: tuple[Expr, ...] | None,
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        *,
        readonly_receiver: bool,
        call_site: str | None,
        dispatch_classes: tuple[ClassDef, ...],
    ) -> tuple[AbstractValue, bool, bool]:
        """Infer the class-layer summary value for a named method."""
        return _infer_named_method_layers(
            self,
            expr,
            receiver_value,
            typ,
            args,
            kwargs,
            env,
            positional_exprs,
            kwarg_exprs,
            dispatch_classes,
            readonly_receiver=readonly_receiver,
            call_site=call_site,
        )
