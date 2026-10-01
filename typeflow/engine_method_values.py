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
    """method value 分派所需的最小宿主协作契约。"""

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
    _function_call_narrowed_candidates: Callable[
        ..., tuple[list[AbstractValue], ...]
    ]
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
    _infer_method_call_for_type: Callable[
        ..., tuple[AbstractValue, bool, bool]
    ]
    _infer_named_custom_method_for_type: Callable[
        ..., tuple[AbstractValue, bool, bool]
    ]


class MethodValues:
    """推导 method call receiver、arguments 和 named dispatch values。"""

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
        builtin = self._infer_builtin_method(expr.method_name, receiver_value, args, expr)
        if builtin is not None:
            if readonly_receiver and self._builtin_method_mutates_receiver(
                expr.method_name, receiver_value
            ):
                raise TypeFlowError(
                    f"cannot call mutating method '{expr.method_name}' through cref receiver"
                )
            return builtin
        if self._is_type_object_value(receiver_value):
            return self._infer_type_object_method_call(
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
        for typ in self._method_receiver_dispatch_types(receiver_value):
            member_result, member_invalid, member_readonly_blocked = (
                self._infer_method_call_for_type(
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
            raise TypeFlowError(
                f"method '{expr.method_name}' is not available "
                f"for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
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
        """推导单一 receiver type 的 method value、invalid 与 readonly 状态。"""
        result = AbstractValue.bottom()
        member_receiver = receiver_value.with_type_set(
            TypeSet.of(typ), origin=f"builtin method dispatch {typ}"
        )
        member_builtin = self._infer_builtin_method(
            expr.method_name, member_receiver, args, expr
        )
        if member_builtin is not None:
            if readonly_receiver and self._builtin_method_mutates_receiver(
                expr.method_name, member_receiver
            ):
                return result, False, True
            return member_builtin, False, False
        if self._is_interface_type(typ) and not self._interface_type_has_method(
            typ, expr.method_name
        ):
            return result, True, False
        dispatch_classes = self._dispatch_classes_for_type(typ)
        if not dispatch_classes:
            interface_slot = self._infer_interface_slot_method_call(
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
        dispatched = False
        readonly_blocked = False
        for class_def in dispatch_classes:
            for method_owner, methods in self._lookup_method_layers(
                class_def, expr.method_name
            ):
                layer_dispatched = False
                for method in methods:
                    method = self._substitute_method_for_receiver_type(
                        method, typ, method_owner
                    )
                    if not self._method_expects_receiver(method):
                        ordered = self._complete_call_args(method.params, args, (), env)
                        ordered_exprs = (
                            self._complete_call_exprs(method.params, arg_exprs, ())
                            if arg_exprs is not None
                            else None
                        )
                        if ordered is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(
                            method, ordered, ordered_exprs, env
                        ):
                            specialized = self._specialize_function(method, narrowed_args)
                            self._record_generic_specialization(
                                method,
                                specialized,
                                narrowed_args,
                                owner_name=self._method_specialization_owner(
                                    method_owner, method
                                ),
                            )
                            summary_value = self._solve_static_method_summary(
                                method_owner,
                                specialized,
                                narrowed_args,
                                env=None if readonly_receiver else env,
                                materialization_site=call_site,
                            )
                            dispatched = True
                            layer_dispatched = True
                            result = result.join(
                                summary_value, max_members=self.max_variant_members
                            )
                        continue
                    ordered = self._complete_call_args(method.params[1:], args, (), env)
                    ordered_exprs = (
                        self._complete_call_exprs(method.params[1:], arg_exprs, ())
                        if arg_exprs is not None
                        else None
                    )
                    if ordered is None:
                        continue
                    dispatch_receiver = receiver_value.with_type_set(
                        TypeSet.of(typ), origin=f"method dispatch {typ}"
                    )
                    if self._is_interface_type(typ):
                        dispatch_receiver = receiver_value.with_type_set(
                            TypeSet.of(class_def.name),
                            origin=f"interface dispatch {typ}",
                        )
                    prepared_candidates = self._prepare_method_call_candidates(
                        method,
                        dispatch_receiver,
                        ordered,
                        ordered_exprs,
                        env,
                        class_def=method_owner,
                    )
                    for specialized, narrowed_receiver, narrowed_args in prepared_candidates:
                        summary_value = self._solve_method_summary(
                            method_owner,
                            specialized,
                            narrowed_receiver,
                            narrowed_args,
                            env=None if readonly_receiver else env,
                            materialization_site=call_site,
                        )
                        if self._readonly_receiver_method_mutates(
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
                            summary_value, max_members=self.max_variant_members
                        )
                if layer_dispatched:
                    break
        if not dispatched:
            interface_slot = self._infer_interface_slot_method_call(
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
        builtin_args = self._normalize_builtin_method_kwargs(
            expr.method_name, receiver_value, args, kwargs
        )
        if builtin_args is not None:
            return self._infer_method_call_with_values(
                expr,
                receiver_value,
                builtin_args,
                env,
                positional_exprs,
                readonly_receiver=readonly_receiver,
                call_site=call_site,
            )
        if self._is_type_object_value(receiver_value):
            return self._infer_type_object_method_call(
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
        for typ in self._method_receiver_dispatch_types(receiver_value):
            member_result, member_invalid, member_readonly_blocked = (
                self._infer_named_method_for_type(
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
            raise TypeFlowError(
                f"method '{expr.method_name}' is not available "
                f"for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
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
        """为一个 receiver 类型完成 named method 分派。"""
        member_receiver = receiver_value.with_type_set(
            TypeSet.of(typ), origin=f"builtin method dispatch {typ}"
        )
        member_builtin_args = self._normalize_builtin_method_kwargs(
            expr.method_name, member_receiver, args, kwargs
        )
        if member_builtin_args is not None:
            member_builtin = self._infer_builtin_method(
                expr.method_name, member_receiver, member_builtin_args, expr
            )
            if member_builtin is not None:
                if readonly_receiver and self._builtin_method_mutates_receiver(
                    expr.method_name, member_receiver
                ):
                    return AbstractValue.bottom(), [], True
                return member_builtin, [], False
        if self._is_interface_type(typ) and not self._interface_type_has_method(
            typ, expr.method_name
        ):
            return AbstractValue.bottom(), [typ], False
        dispatch_classes = self._dispatch_classes_for_type(typ)
        if not dispatch_classes:
            interface_slot = self._infer_interface_slot_method_call(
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

        result, readonly_blocked, dispatched = self._infer_named_custom_method_for_type(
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
        interface_slot = self._infer_interface_slot_method_call(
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
        """推导 named method 的 class-layer summary value。"""
        result = AbstractValue.bottom()
        readonly_blocked = False
        dispatched = False
        for class_def in dispatch_classes:
            for method_owner, methods in self._lookup_method_layers(
                class_def, expr.method_name
            ):
                layer_dispatched = False
                for method in methods:
                    method = self._substitute_method_for_receiver_type(
                        method, typ, method_owner
                    )
                    if not self._method_expects_receiver(method):
                        ordered = self._complete_call_args(method.params, args, kwargs, env)
                        ordered_exprs = (
                            self._complete_call_exprs(
                                method.params, positional_exprs, kwarg_exprs
                            )
                            if positional_exprs is not None
                            else None
                        )
                        if ordered is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(
                            method, ordered, ordered_exprs, env
                        ):
                            specialized = self._specialize_function(method, narrowed_args)
                            self._record_generic_specialization(
                                method,
                                specialized,
                                narrowed_args,
                                owner_name=self._method_specialization_owner(
                                    method_owner, method
                                ),
                            )
                            summary_value = self._solve_static_method_summary(
                                method_owner,
                                specialized,
                                narrowed_args,
                                env=None if readonly_receiver else env,
                                materialization_site=call_site,
                            )
                            dispatched = True
                            layer_dispatched = True
                            result = result.join(
                                summary_value, max_members=self.max_variant_members
                            )
                        continue
                    ordered = self._complete_call_args(method.params[1:], args, kwargs, env)
                    ordered_exprs = (
                        self._complete_call_exprs(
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
                    if self._is_interface_type(typ):
                        dispatch_receiver = receiver_value.with_type_set(
                            TypeSet.of(class_def.name),
                            origin=f"interface dispatch {typ}",
                        )
                    prepared_candidates = self._prepare_method_call_candidates(
                        method,
                        dispatch_receiver,
                        ordered,
                        ordered_exprs,
                        env,
                        class_def=method_owner,
                    )
                    for specialized, narrowed_receiver, narrowed_args in prepared_candidates:
                        summary_value = self._solve_method_summary(
                            method_owner,
                            specialized,
                            narrowed_receiver,
                            narrowed_args,
                            env=None if readonly_receiver else env,
                            materialization_site=call_site,
                        )
                        if self._readonly_receiver_method_mutates(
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
                            summary_value, max_members=self.max_variant_members
                        )
                if layer_dispatched:
                    break
        return result, readonly_blocked, dispatched
