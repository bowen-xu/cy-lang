"""Analyze zero-cost EH fast-path eligibility for raise statements."""

from __future__ import annotations

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirBreak,
    HirCall,
    HirContinue,
    HirFunction,
    HirNameRef,
    HirRaise,
    HirReturn,
    HirTry,
)
from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionRaiseFastPathPrimitivesMixin"]


class ExceptionRaiseFastPathPrimitivesMixin:
    """Provide fast-path eligibility checks for builtin and user exception raises."""

    def _raise_supports_zero_cost_fast_path(
        self: ExceptionFinallyHost,
        stmt: HirRaise,
        visiting: set[int] | None = None,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if self._is_exception_record_raise(stmt):
            return True
        if self._is_except_binding_reraise(stmt):
            return True
        if visiting is None:
            visiting = set()
        if stmt.expr is None:
            return False
        if self._is_user_exception_object_raise(stmt):
            if current_func is None:
                return True
            if self._expr_uses_dynamic_exception_abi_call(
                stmt.expr,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return False
            return not self._expr_calls_explicit_exception_abi_function(
                stmt.expr,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return (
                expr.name in BUILTIN_EXCEPTIONS
                or self._is_zero_cost_user_exception_name_raise(
                    expr,
                    visiting,
                )
            )
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return (
                expr.callee.name in BUILTIN_EXCEPTIONS
                or self._is_zero_cost_user_exception_constructor_raise(expr, visiting)
            )
        return False

    def _is_zero_cost_user_exception_name_raise(
        self: ExceptionFinallyHost,
        expr: HirNameRef,
        visiting: set[int],
    ) -> bool:
        if expr.name not in self._class_fields:
            return False
        ctor = expr.resolved_exception_constructor
        if ctor is not None and not isinstance(ctor, HirFunction):
            raise TypeError("resolved exception constructor must be a function")
        return self._zero_cost_user_exception_ctor_is_trivial(ctor, visiting)

    def _is_zero_cost_user_exception_constructor_raise(
        self: ExceptionFinallyHost,
        expr: HirCall,
        visiting: set[int],
    ) -> bool:
        if not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in self._class_fields:
            return False
        ctor = expr.resolved_ctor
        if ctor is not None and not isinstance(ctor, HirFunction):
            raise TypeError("resolved exception constructor must be a function")
        return self._zero_cost_user_exception_ctor_is_trivial(ctor, visiting)

    def _zero_cost_user_exception_ctor_is_trivial(
        self: ExceptionFinallyHost,
        ctor: HirFunction | None,
        visiting: set[int] | None = None,
    ) -> bool:
        if ctor is None:
            return True
        if visiting is None:
            visiting = set()
        if id(ctor) in visiting:
            return False
        visiting.add(id(ctor))
        clean_context = self._clean_callable_context_for_function(ctor)
        try:
            for stmt in self._walk_statements(ctor.body):
                if isinstance(stmt, HirTry):
                    if self._try_finally_supports_zero_cost_normal_only(
                        stmt,
                        current_func=ctor,
                        visiting=visiting,
                    ):
                        continue
                    return False
                if isinstance(stmt, HirRaise):
                    if self._zero_cost_raise_supported_in_user_exception_ctor(
                        stmt,
                        ctor,
                        visiting,
                        **clean_context,
                    ):
                        continue
                    return False
                if isinstance(stmt, (HirReturn, HirBreak, HirContinue)):
                    return False
                if self._stmt_calls_explicit_exception_abi_function(
                    stmt, ctor, **clean_context
                ):
                    return False
            return True
        finally:
            visiting.remove(id(ctor))

    def _zero_cost_builtin_raise_has_cleanup_safe_message(
        self: ExceptionFinallyHost,
        stmt: HirRaise,
    ) -> bool:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in BUILTIN_EXCEPTIONS or expr.kwargs:
            return False
        if not expr.args:
            return True
        if len(expr.args) != 1:
            return False
        message_expr = expr.args[0]
        for node in self._walk_expressions(message_expr):
            if isinstance(node, HirCall):
                return False
        return True

    def _zero_cost_builtin_raise_supported_in_user_exception_ctor(
        self: ExceptionFinallyHost,
        stmt: HirRaise,
        ctor: HirFunction | None,
        visiting: set[int],
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        dict_view_iterator_names = clean_callable_dict_view_iterator_names
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name in BUILTIN_EXCEPTIONS
        if not isinstance(expr, HirCall) or not isinstance(expr.callee, HirNameRef):
            return False
        if expr.callee.name not in BUILTIN_EXCEPTIONS or expr.kwargs:
            return False
        if not expr.args:
            return True
        if len(expr.args) != 1:
            return False
        message_expr = expr.args[0]
        if self._expr_uses_dynamic_exception_abi_call(
            message_expr,
            current_func=ctor,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        ):
            return False
        for node in self._walk_expressions(message_expr):
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if (
                    self._clean_callable_call_unwind_exception_names(
                        node,
                        current_func=ctor,
                        visiting=visiting,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_set_names=clean_callable_set_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                        clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                        clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                        clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                        clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                        clean_callable_dict_view_iterator_names=dict_view_iterator_names,
                        legacy_callable_boundary_names=legacy_callable_boundary_names,
                    )
                    is not None
                ):
                    continue
                return False
            for target in targets:
                if self._function_supports_zero_cost_fast_path(target):
                    continue
                if (
                    ctor is not None
                    and not self._call_target_uses_unbridgeable_explicit_exception_abi(
                        node, target
                    )
                ):
                    continue
                return False
        return True
