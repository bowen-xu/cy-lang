"""TypeFlow callable StopIteration responsibilities."""

from __future__ import annotations

__all__ = ["CallableStopIteration"]

from collections.abc import Callable
from typing import Protocol

from typeflow.classes import ClassDef
from typeflow.domain import (
    AbstractValue,
    TypeEnv,
    TypeSet,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import EffectSet, FunctionDef
from typeflow.model import (
    Expr,
    Invoke,
    MethodCall,
    Stmt,
)
from typeflow.types import TypeKey, TypeKind


class _CallableStopIterationHost(Protocol):
    """callable StopIteration 风险分析所需的最小宿主协作契约。"""

    _stop_iteration_effect_stack: set[int]
    _lambda_defs: dict[str, tuple[FunctionDef, TypeEnv]]
    _infer_expr_for_statement: Callable[..., tuple[AbstractValue, TypeEnv]]
    _infer_call_parts_for_statement: Callable[
        ...,
        tuple[
            list[AbstractValue],
            list[Expr],
            tuple[tuple[str, AbstractValue], ...],
            tuple[tuple[str, Expr], ...],
            TypeEnv,
        ],
    ]
    _is_type_object_value: Callable[[AbstractValue], bool]
    _normalize_builtin_method_kwargs: Callable[..., list[AbstractValue] | None]
    _infer_builtin_method: Callable[..., AbstractValue | None]
    _normalize_builtin_method_expr_kwargs: Callable[..., list[Expr] | None]
    _builtin_readonly_method_may_raise_stop_iteration: Callable[..., bool]
    _builtin_method_iterable_consumption_may_raise_stop_iteration: Callable[..., bool]
    _dispatch_classes_for_type: Callable[[TypeKey], tuple[ClassDef, ...]]
    _lookup_method_layers: Callable[..., tuple[tuple[ClassDef, tuple[FunctionDef, ...]], ...]]
    _substitute_method_for_receiver_type: Callable[..., FunctionDef]
    _method_expects_receiver: Callable[[FunctionDef], bool]
    _complete_call_args: Callable[..., list[AbstractValue] | None]
    _complete_call_exprs: Callable[..., tuple[Expr | None, ...] | None]
    _function_call_narrowed_candidates: Callable[..., tuple[list[AbstractValue], ...]]
    _specialize_function: Callable[..., FunctionDef]
    _is_interface_type: Callable[[TypeKey], bool]
    _prepare_method_call_candidates: Callable[
        ..., tuple[tuple[FunctionDef, AbstractValue, list[AbstractValue]], ...]
    ]
    _type_object_value_members: Callable[[AbstractValue], tuple[TypeKey, ...]]
    _type_object_dispatch_classes_for_target: Callable[[TypeKey], tuple[ClassDef, ...]]
    _narrow_or_bind_args_for_params: Callable[..., list[AbstractValue] | None]
    _callable_signature_members: Callable[[AbstractValue], tuple[TypeKey, ...]]
    _prepare_callable_storage_args: Callable[
        ..., tuple[list[AbstractValue], dict[str, TypeSet]] | None
    ]
    _callable_effects: Callable[[TypeKey], EffectSet]
    _type_object_constructible_class_names: Callable[..., tuple[str, ...]]
    _type_object_value_name: Callable[[AbstractValue], str]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _lookup_methods: Callable[[ClassDef, str], tuple[FunctionDef, ...]]
    _canonical_class_value_name: Callable[..., str]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _substitute_function_annotations: Callable[..., FunctionDef]
    _stmts_contain_stop_iteration_raise: Callable[[list[Stmt] | tuple[Stmt, ...]], bool]
    _method_call_may_raise_stop_iteration: Callable[..., bool]
    _type_object_method_call_may_raise_stop_iteration: Callable[..., bool]
    _invoke_may_raise_stop_iteration: Callable[..., bool]
    _callable_value_may_raise_stop_iteration: Callable[..., bool]
    _type_object_value_call_may_raise_stop_iteration: Callable[..., bool]
    _function_may_raise_stop_iteration: Callable[[FunctionDef], bool]


class CallableStopIteration:
    """判断 method/invoke/callable value 的 StopIteration 风险。"""

    def _method_call_may_raise_stop_iteration(
        self: _CallableStopIterationHost,
        expr: MethodCall,
        env: TypeEnv | None = None,
    ) -> bool:
        current = env or TypeEnv()
        try:
            receiver_value, current = self._infer_expr_for_statement(expr.receiver, current)
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
        except TypeFlowError:
            return env is None
        if receiver_value.type_set.is_top:
            return env is None
        if self._is_type_object_value(receiver_value):
            return self._type_object_method_call_may_raise_stop_iteration(
                receiver_value,
                expr.method_name,
                args,
                kwargs,
                tuple(arg_exprs),
                kwarg_exprs,
                current,
                env,
            )
        try:
            builtin_args = self._normalize_builtin_method_kwargs(
                expr.method_name, receiver_value, args, kwargs
            )
            if builtin_args is not None:
                builtin = self._infer_builtin_method(
                    expr.method_name, receiver_value, builtin_args, expr
                )
                if builtin is not None:
                    builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                        expr.method_name,
                        receiver_value,
                        tuple(arg_exprs),
                        kwarg_exprs,
                    )
                    if self._builtin_readonly_method_may_raise_stop_iteration(
                        expr.method_name,
                        receiver_value,
                        builtin_args,
                        current,
                    ):
                        return True
                    return self._builtin_method_iterable_consumption_may_raise_stop_iteration(
                        expr.method_name,
                        receiver_value,
                        builtin_args,
                        current,
                        tuple(builtin_arg_exprs)
                        if builtin_arg_exprs is not None
                        else tuple(arg_exprs),
                    )
        except TypeFlowError:
            return env is None
        saw_applicable = False
        for typ in receiver_value.type_set.members:
            member_receiver = receiver_value.with_type_set(
                TypeSet.of(typ), origin=f"builtin method dispatch {typ}"
            )
            try:
                member_builtin_args = self._normalize_builtin_method_kwargs(
                    expr.method_name, member_receiver, args, kwargs
                )
                if member_builtin_args is not None:
                    member_builtin = self._infer_builtin_method(
                        expr.method_name, member_receiver, member_builtin_args, expr
                    )
                    if member_builtin is not None:
                        saw_applicable = True
                        member_builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                            expr.method_name,
                            member_receiver,
                            tuple(arg_exprs),
                            kwarg_exprs,
                        )
                        if self._builtin_readonly_method_may_raise_stop_iteration(
                            expr.method_name,
                            member_receiver,
                            member_builtin_args,
                            current,
                        ):
                            return True
                        if self._builtin_method_iterable_consumption_may_raise_stop_iteration(
                            expr.method_name,
                            member_receiver,
                            member_builtin_args,
                            current,
                            tuple(member_builtin_arg_exprs)
                            if member_builtin_arg_exprs is not None
                            else tuple(arg_exprs),
                        ):
                            return True
                        continue
            except TypeFlowError:
                # builtin 形状不适用时继续尝试用户定义方法分派。
                member_builtin_arg_exprs = None
            for class_def in self._dispatch_classes_for_type(typ):
                for method_owner, methods in self._lookup_method_layers(
                    class_def, expr.method_name
                ):
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(
                            method, typ, method_owner
                        )
                        if not self._method_expects_receiver(method):
                            ordered = self._complete_call_args(method.params, args, kwargs, current)
                            ordered_exprs = self._complete_call_exprs(
                                method.params, tuple(arg_exprs), kwarg_exprs
                            )
                            if ordered is None or ordered_exprs is None:
                                continue
                            for narrowed_args in self._function_call_narrowed_candidates(
                                method, ordered, ordered_exprs, current
                            ):
                                saw_applicable = True
                                specialized = self._specialize_function(method, narrowed_args)
                                if self._function_may_raise_stop_iteration(specialized):
                                    return True
                            continue
                        ordered = self._complete_call_args(method.params[1:], args, kwargs, current)
                        ordered_exprs = self._complete_call_exprs(
                            method.params[1:], tuple(arg_exprs), kwarg_exprs
                        )
                        if ordered is None or ordered_exprs is None:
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
                            current,
                            class_def=method_owner,
                        )
                        for specialized, _, _ in prepared_candidates:
                            saw_applicable = True
                            if self._function_may_raise_stop_iteration(specialized):
                                return True
        return env is None and not saw_applicable

    def _type_object_method_call_may_raise_stop_iteration(
        self: _CallableStopIterationHost,
        receiver_value: AbstractValue,
        method_name: str,
        args: list[AbstractValue],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        positional_exprs: tuple[Expr, ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        current: TypeEnv,
        original_env: TypeEnv | None,
    ) -> bool:
        try:
            builtin_args = self._normalize_builtin_method_kwargs(
                method_name, receiver_value, args, kwargs
            )
            if builtin_args is not None:
                builtin = self._infer_builtin_method(method_name, receiver_value, builtin_args)
                if builtin is not None:
                    builtin_arg_exprs = self._normalize_builtin_method_expr_kwargs(
                        method_name,
                        receiver_value,
                        positional_exprs,
                        kwarg_exprs,
                    )
                    return self._builtin_method_iterable_consumption_may_raise_stop_iteration(
                        method_name,
                        receiver_value,
                        builtin_args,
                        current,
                        tuple(builtin_arg_exprs)
                        if builtin_arg_exprs is not None
                        else positional_exprs,
                    )
        except TypeFlowError:
            return original_env is None
        saw_applicable = False
        for typ in self._type_object_value_members(receiver_value):
            if typ.kind != TypeKind.TYPE_OBJECT or not typ.args:
                continue
            target = typ.args[0]
            for class_def in self._type_object_dispatch_classes_for_target(target):
                for method_owner, methods in self._lookup_method_layers(class_def, method_name):
                    for method in methods:
                        method = self._substitute_method_for_receiver_type(
                            method, target, method_owner
                        )
                        if self._method_expects_receiver(method):
                            continue
                        ordered = self._complete_call_args(method.params, args, kwargs, current)
                        ordered_exprs = self._complete_call_exprs(
                            method.params, positional_exprs, kwarg_exprs
                        )
                        if ordered is None or ordered_exprs is None:
                            continue
                        for narrowed_args in self._function_call_narrowed_candidates(
                            method, ordered, ordered_exprs, current
                        ):
                            saw_applicable = True
                            specialized = self._specialize_function(method, narrowed_args)
                            if self._function_may_raise_stop_iteration(specialized):
                                return True
        return original_env is None and not saw_applicable

    def _invoke_may_raise_stop_iteration(
        self: _CallableStopIterationHost, expr: Invoke, env: TypeEnv | None = None
    ) -> bool:
        current = env or TypeEnv()
        try:
            callable_value, current = self._infer_expr_for_statement(expr.callable_expr, current)
            args, arg_exprs, kwargs, kwarg_exprs, current = self._infer_call_parts_for_statement(
                expr.args,
                expr.kwargs,
                expr.kwarg_unpacks,
                current,
            )
        except TypeFlowError:
            return env is None
        if callable_value.type_set.is_top:
            return True
        return self._callable_value_may_raise_stop_iteration(
            callable_value,
            args,
            tuple(arg_exprs),
            current,
            kwargs=kwargs,
            kwarg_exprs=kwarg_exprs,
            original_env=env,
        )

    def _callable_value_may_raise_stop_iteration(
        self: _CallableStopIterationHost,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        env: TypeEnv | None,
        *,
        kwargs: tuple[tuple[str, AbstractValue], ...] = (),
        kwarg_exprs: tuple[tuple[str, Expr], ...] = (),
        original_env: TypeEnv | None = None,
    ) -> bool:
        current = env or TypeEnv()
        if callable_value.type_set.is_top:
            return True
        if self._is_type_object_value(callable_value):
            return self._type_object_value_call_may_raise_stop_iteration(
                callable_value,
                args,
                arg_exprs,
                kwargs,
                kwarg_exprs,
                current,
                original_env,
            )
        saw_applicable = False
        if callable_value.callable_ids:
            for callable_id in sorted(callable_value.callable_ids):
                lambda_def = self._lambda_defs.get(callable_id)
                if lambda_def is None:
                    return True
                function, _ = lambda_def
                ordered = self._complete_call_args(function.params, args, kwargs, current)
                ordered_exprs = self._complete_call_exprs(
                    function.params, tuple(arg_exprs), kwarg_exprs
                )
                if ordered is None or ordered_exprs is None:
                    continue
                narrowed_args = self._narrow_or_bind_args_for_params(
                    function, ordered, ordered_exprs, current
                )
                if narrowed_args is None:
                    continue
                saw_applicable = True
                specialized = self._specialize_function(function, narrowed_args)
                if self._function_may_raise_stop_iteration(specialized):
                    return True
        for typ in self._callable_signature_members(callable_value):
            if kwargs:
                continue
            prepared = self._prepare_callable_storage_args(typ, args, tuple(arg_exprs), current)
            if prepared is None:
                continue
            saw_applicable = True
            if self._callable_effects(typ).raises_stop_iteration:
                return True
        return original_env is None and not saw_applicable

    def _type_object_value_call_may_raise_stop_iteration(
        self: _CallableStopIterationHost,
        callable_value: AbstractValue,
        args: list[AbstractValue],
        arg_exprs: tuple[Expr, ...],
        kwargs: tuple[tuple[str, AbstractValue], ...],
        kwarg_exprs: tuple[tuple[str, Expr], ...],
        env: TypeEnv,
        original_env: TypeEnv | None,
    ) -> bool:
        try:
            class_names = self._type_object_constructible_class_names(
                self._type_object_value_name(callable_value),
                callable_value,
            )
        except TypeFlowError:
            return original_env is None
        saw_applicable = False
        for class_name in class_names:
            class_def = self._lookup_class_by_name(class_name)
            if class_def is None:
                continue
            methods = self._lookup_methods(class_def, "__init__")
            if not methods:
                saw_applicable = True
                continue
            canonical_name = self._canonical_class_value_name(class_name, class_def)
            receiver = AbstractValue.of_type(canonical_name, origin=f"new {canonical_name}")
            class_type_bindings = self._class_type_arg_bindings(canonical_name, class_def)
            for init in methods:
                candidate = (
                    self._substitute_function_annotations(init, class_type_bindings)
                    if class_type_bindings
                    else init
                )
                ordered = self._complete_call_args(candidate.params[1:], args, kwargs, env)
                ordered_exprs = self._complete_call_exprs(
                    candidate.params[1:], arg_exprs, kwarg_exprs
                )
                if ordered is None or ordered_exprs is None:
                    continue
                prepared_candidates = self._prepare_method_call_candidates(
                    candidate,
                    receiver,
                    ordered,
                    ordered_exprs,
                    env,
                    class_def=class_def,
                )
                for specialized, _, _ in prepared_candidates:
                    saw_applicable = True
                    if self._function_may_raise_stop_iteration(specialized):
                        return True
        return original_env is None and not saw_applicable

    def _function_may_raise_stop_iteration(
        self: _CallableStopIterationHost, function: FunctionDef
    ) -> bool:
        if (
            function.declared_effects is not None
            and function.declared_effects.raises_stop_iteration
        ):
            return True
        function_id = id(function)
        if function_id in self._stop_iteration_effect_stack:
            return False
        self._stop_iteration_effect_stack.add(function_id)
        try:
            return self._stmts_contain_stop_iteration_raise(function.body)
        finally:
            self._stop_iteration_effect_stack.remove(function_id)
