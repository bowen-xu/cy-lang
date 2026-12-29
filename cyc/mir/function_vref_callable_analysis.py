"""Storage analysis for vref callables."""

from __future__ import annotations

from typing import cast

__all__: list[str] = ["FunctionVrefCallableAnalysisMixin"]

from cyc.hir.class_layout import class_linearization
from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
    HirConstType,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirRefType,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefExpr,
    HirVrefType,
)
from cyc.hir.type_identity import semantic_types_equal, std_container_type_args
from cyc.mir.function_host import FunctionLoweringHost


class FunctionVrefCallableAnalysisMixin:
    """Encapsulate MIR lowering behavior for iterator_storage_analysis."""

    def _vref_receiver_is_clean_function_call_result(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if not isinstance(expr, HirCall):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        if (expr).kw_unpack_args:
            return False
        canonical_type = self._canonical_type
        type_needs_cleanup = self._type_needs_cleanup
        result_type = canonical_type((expr).resolved_type)
        if self._expr_creates_cleanup_temporary(expr):
            if type_needs_cleanup(result_type):
                return False
            callee = (expr).callee
            if isinstance(callee, HirAttr):
                receiver = callee.obj
                if (
                    self._expr_creates_cleanup_temporary(receiver)
                    and not self._vref_receiver_expr_can_use_clean_abi(receiver)
                    and not self._vref_receiver_is_direct_ref_deref(receiver)
                    and not self._vref_receiver_is_clean_function_call_result(receiver)
                ):
                    return False
            elif self._expr_creates_cleanup_temporary(callee):
                return False
        if any(
            not self._vref_receiver_call_arg_can_use_clean_abi(arg)
            for arg in list(expr.args) + list((expr.kwargs or {}).values())
        ):
            return False
        return all(
            self._function_supports_zero_cost_fast_path(resolved)
            for resolved in targets
        )

    def _vref_receiver_call_arg_can_use_clean_abi(
        self: FunctionLoweringHost, arg: HirExpression
    ) -> bool:
        if not self._expr_creates_cleanup_temporary(arg):
            return True
        return self._vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(arg)

    def _vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(
        self: FunctionLoweringHost,
        arg: HirExpression,
        *,
        allow_vref_storage_value: bool = False,
    ) -> bool:
        if self._type_needs_cleanup((arg).resolved_type):
            return False
        if not isinstance(arg, HirSubscript):
            return False
        source_expr: HirExpression = arg.obj
        if isinstance(source_expr, HirNameRef):
            resolved_def = source_expr.resolved_def
            if not isinstance(resolved_def, HirVarDecl) or not isinstance(
                resolved_def.initializer, HirCall
            ):
                return False
            source_expr = resolved_def.initializer
        if not isinstance(source_expr, HirCall):
            return False
        if self._expr_creates_cleanup_temporary(arg.index):
            return False
        dict_type = self._canonical_type(source_expr.resolved_type)
        std_dict_args = std_container_type_args(dict_type, self._classes, "dict")
        if std_dict_args is None or len(std_dict_args) != 2:
            return False
        dict_key_type, dict_val_type = std_dict_args
        if self._type_contains_explicit_dynamic_exception_abi(dict_key_type):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_val_type):
            if not allow_vref_storage_value:
                return False
            if not self._type_contains_clean_vref_receiver_storage(dict_val_type):
                return False
        targets = self._call_target_functions(source_expr)
        return bool(targets) and all(
            self._function_supports_zero_cost_fast_path(resolved)
            for resolved in targets
        )

    def _vref_receiver_is_direct_ref_deref_path(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if self._vref_receiver_is_direct_ref_deref(expr):
            return True
        if isinstance(expr, HirAttr):
            return self._vref_receiver_is_direct_ref_deref_path(expr.obj)
        return False

    def _vref_receiver_is_direct_ref_deref(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if (
            not isinstance(expr, HirCall)
            or expr.args
            or expr.kwargs
            or (expr).kw_unpack_args
        ):
            return False
        callee_type = self._canonical_type((expr.callee).resolved_type)
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        if isinstance(expr.callee, HirNameRef):
            return True
        if self._vref_receiver_is_clean_new_ref(expr.callee):
            return True
        if self._expr_creates_cleanup_temporary(expr.callee):
            return False
        return self._vref_receiver_is_clean_function_call_result(expr.callee)

    def _vref_receiver_is_clean_new_ref(
        self: FunctionLoweringHost, expr: HirExpression
    ) -> bool:
        if not isinstance(expr, HirNewExpr):
            return False
        if expr.placement is not None:
            return False
        if (expr).kw_unpack_args:
            return False
        target_type = self._canonical_type(expr.target_type)
        if isinstance(target_type, HirArrayType):
            return False
        ctor = (expr).resolved_ctor
        if isinstance(
            ctor, HirFunction
        ) and not self._function_supports_zero_cost_fast_path(ctor):
            return False
        args = list(expr.args) + list((expr.kwargs or {}).values())
        for arg in args:
            if self._vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(
                arg,
                allow_vref_storage_value=True,
            ):
                continue
            if self._expr_creates_cleanup_temporary(arg):
                return False
            if self._expr_may_unwind_before_assignment_completes(arg, set()):
                return False
        return True

    def _new_receiver_class_value_requires_cleanup(
        self: FunctionLoweringHost, target_type: HirType
    ) -> bool:
        target_type = cast(HirType, self._canonical_type(target_type))
        if not isinstance(target_type, HirUnresolvedType):
            return self._type_needs_cleanup(target_type)
        cls = (self)._classes.get(target_type.name)
        if cls is None:
            return self._type_needs_cleanup(target_type)
        if cls.method_definitions.get("__del__") is not None:
            return True
        fields = cls.field_types or cls.direct_field_types
        return any(
            self._type_needs_cleanup(field_type) for field_type in fields.values()
        )

    def _vref_expr_actual_class(
        self: FunctionLoweringHost, expr: HirVrefExpr
    ) -> HirClass | None:
        typ = (expr.target).resolved_type
        typ = self._canonical_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType)):
            typ = self._canonical_type(typ.inner)
        if isinstance(typ, HirConstType):
            typ = self._canonical_type(typ.inner)
        if isinstance(typ, HirUnresolvedType):
            return (self)._classes.get(typ.name)
        return None

    def _find_vref_clean_actual_method(
        self: FunctionLoweringHost,
        actual_cls: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        if actual_cls is None:
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in class_linearization(actual_cls, self._classes):
            if current.scope is None:
                continue
            overloads = current.scope.overloads.get(source)
            if overloads is not None:
                candidates.extend(overloads.funcs)
        for candidate in reversed(candidates):
            if (candidate).is_ellipsis_body:
                continue
            if self._vref_method_accepts_interface_call(candidate, interface_method):
                return candidate
        return None

    def _vref_method_accepts_interface_call(
        self: FunctionLoweringHost,
        candidate: HirFunction,
        interface_method: HirFunction,
    ) -> bool:
        if (candidate.source_name or candidate.name) != (
            interface_method.source_name or interface_method.name
        ):
            return False
        actual_params = self._vref_method_value_params(candidate)
        interface_params = self._vref_method_value_params(interface_method)
        if len(interface_params) > len(actual_params):
            return False
        for actual, expected in zip(actual_params, interface_params):
            if not self._vref_param_type_matches(
                self._vref_param_declared_type(actual),
                self._vref_param_declared_type(expected),
            ):
                return False
        for actual in actual_params[len(interface_params) :]:
            if actual.default is None:
                return False
        return True

    def _vref_method_value_params(
        self: FunctionLoweringHost,
        method: HirFunction,
    ) -> list[HirParam]:
        if method.params and method.params[0].name == "self":
            return method.params[1:]
        return method.params

    def _vref_param_declared_type(
        self: FunctionLoweringHost,
        param: HirParam,
    ) -> HirType | None:
        return param.type_annotation or (param).resolved_type

    def _vref_param_type_matches(
        self: FunctionLoweringHost,
        actual: HirType | None,
        expected: HirType | None,
    ) -> bool:
        if actual is None or expected is None:
            return actual is expected
        return semantic_types_equal(
            self._normalize_vref_type_for_key(actual),
            self._normalize_vref_type_for_key(expected),
        )

    def _normalize_vref_type_for_key(
        self: FunctionLoweringHost,
        typ: HirType,
    ) -> HirType:
        if isinstance(typ, HirRefType):
            return HirRefType(self._normalize_vref_type_for_key(typ.inner))
        if isinstance(typ, HirCrefType):
            return HirCrefType(self._normalize_vref_type_for_key(typ.inner))
        if isinstance(typ, HirVrefType):
            return HirVrefType(self._normalize_vref_type_for_key(typ.inner))
        return typ

    def _expr_uses_runtime_callable_call(
        self: FunctionLoweringHost,
        expr: HirExpression,
        *,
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
        _ = (
            clean_callable_set_names,
            clean_callable_list_iterator_names,
            clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names,
        )
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            if self._call_target_functions(node):
                continue
            callee = (node).callee
            # vref method dispatch has its own clean/legacy decision above this
            # runtime-call scanner. Even when an interface slot has no static actual target,
            # do not re-treat a resolved vref callee as a regular indirect callable.
            if isinstance(callee, HirAttr):
                receiver = self._effective_vref_receiver_expr(callee.obj)
                receiver_type = self._canonical_type((receiver).resolved_type)
                if isinstance(receiver_type, HirVrefType) and isinstance(
                    (node).resolved_func, HirFunction
                ):
                    continue
            callee_type = self._canonical_type((callee).resolved_type)
            if isinstance(callee_type, HirFuncType):
                names = set(
                    self._clean_callable_param_names(current_func)
                    if clean_callable_names is None
                    else clean_callable_names
                )
                if (
                    self._expr_is_clean_callable_value(callee, names)
                    or self._expr_is_clean_callable_list_element(
                        callee,
                        clean_callable_list_names,
                        clean_dict_names=clean_callable_dict_names,
                        clean_tuple_names=clean_callable_tuple_names,
                    )
                    or self._expr_is_clean_callable_dict_element(
                        callee,
                        clean_callable_dict_names,
                        clean_list_names=clean_callable_list_names,
                        clean_tuple_names=clean_callable_tuple_names,
                    )
                    or self._expr_is_clean_callable_tuple_element(
                        callee,
                        clean_callable_tuple_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                    )
                    or self._expr_is_clean_callable_array_element(
                        callee, clean_callable_array_names
                    )
                ):
                    continue
                if self._expr_is_top_level_legacy_callable_boundary_value(
                    callee, legacy_callable_boundary_names
                ):
                    continue
                if self._expr_is_legacy_callable_storage_element(callee):
                    continue
                return True
        return False
