"""TypeFlow method call value responsibilities."""

from __future__ import annotations

__all__ = ["MethodValues"]

from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.model import (
    Expr,
    MethodCall,
)
from typeflow.types import TypeKey


class MethodValues:
    """推导 method call receiver、arguments 和 named dispatch values。"""

    def _infer_method_call_with_values(
        self,
        expr: MethodCall,
        receiver_value: AbstractValue,
        args: list[AbstractValue],
        env: TypeEnv,
        arg_exprs: tuple[Expr, ...] | None = None,
        *,
        readonly_receiver: bool = False,
        call_site: str | None = None,
    ) -> AbstractValue:
        builtin = self._infer_builtin_method(
            expr.method_name, receiver_value, args, expr
        )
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
                    readonly_blocked = True
                    continue
                result = result.join(
                    member_builtin, max_members=self.max_variant_members
                )
                continue
            if self._is_interface_type(typ) and not self._interface_type_has_method(
                typ, expr.method_name
            ):
                invalid.append(typ)
                continue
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
                    result = result.join(
                        interface_slot, max_members=self.max_variant_members
                    )
                    continue
                invalid.append(typ)
                continue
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
                            ordered = self._complete_call_args(
                                method.params, args, (), env
                            )
                            ordered_exprs = (
                                self._complete_call_exprs(method.params, arg_exprs, ())
                                if arg_exprs is not None
                                else None
                            )
                            if ordered is None:
                                continue
                            for (
                                narrowed_args
                            ) in self._function_call_narrowed_candidates(
                                method, ordered, ordered_exprs, env
                            ):
                                specialized = self._specialize_function(
                                    method, narrowed_args
                                )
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
                        ordered = self._complete_call_args(
                            method.params[1:], args, (), env
                        )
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
                        for (
                            specialized,
                            narrowed_receiver,
                            narrowed_args,
                        ) in prepared_candidates:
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
                    dispatched = True
                    result = result.join(
                        interface_slot, max_members=self.max_variant_members
                    )
                    continue
                invalid.append(typ)
        if result.type_set.is_bottom and readonly_blocked:
            raise TypeFlowError(
                f"cannot call mutating method '{expr.method_name}' through cref receiver"
            )
        if invalid:
            raise TypeFlowError(
                f"method '{expr.method_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
            )
        return result

    def _infer_method_call_named(
        self,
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
                        readonly_blocked = True
                        continue
                    result = result.join(
                        member_builtin, max_members=self.max_variant_members
                    )
                    continue
            if self._is_interface_type(typ) and not self._interface_type_has_method(
                typ, expr.method_name
            ):
                invalid.append(typ)
                continue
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
                    result = result.join(
                        interface_slot, max_members=self.max_variant_members
                    )
                    continue
                invalid.append(typ)
                continue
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
                            ordered = self._complete_call_args(
                                method.params, args, kwargs, env
                            )
                            ordered_exprs = (
                                self._complete_call_exprs(
                                    method.params, positional_exprs, kwarg_exprs
                                )
                                if positional_exprs is not None
                                else None
                            )
                            if ordered is None:
                                continue
                            for (
                                narrowed_args
                            ) in self._function_call_narrowed_candidates(
                                method, ordered, ordered_exprs, env
                            ):
                                specialized = self._specialize_function(
                                    method, narrowed_args
                                )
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
                        ordered = self._complete_call_args(
                            method.params[1:], args, kwargs, env
                        )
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
                        for (
                            specialized,
                            narrowed_receiver,
                            narrowed_args,
                        ) in prepared_candidates:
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
                    kwargs,
                    env,
                    positional_exprs,
                    kwarg_exprs,
                )
                if interface_slot is not None:
                    dispatched = True
                    result = result.join(
                        interface_slot, max_members=self.max_variant_members
                    )
                    continue
                invalid.append(typ)
        if invalid:
            if readonly_blocked:
                raise TypeFlowError(
                    f"cannot call mutating method '{expr.method_name}' through cref receiver"
                )
            raise TypeFlowError(
                f"method '{expr.method_name}' is not available for possible type(s): {', '.join(str(item) for item in sorted(invalid))}"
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
