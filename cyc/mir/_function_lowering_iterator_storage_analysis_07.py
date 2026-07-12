"""Function lowering 的 iterator_storage_analysis 职责分片 7。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_types_equal

from cyc.mir.functions import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirRefType,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVrefExpr,
    HirVrefType,
    class_linearization,
)

class _FunctionLoweringIteratorStorageAnalysis07:
    """封装 iterator_storage_analysis 相关的 MIR lowering 行为。"""

    def _vref_receiver_is_clean_function_call_result(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirCall):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        if getattr(expr, "kw_unpack_args", None):
            return False
        canonical_type = self._canonical_type
        type_needs_cleanup = self._type_needs_cleanup
        result_type = canonical_type(getattr(expr, "resolved_type", None))
        if self._expr_creates_cleanup_temporary(expr):
            if type_needs_cleanup(result_type):
                return False
            callee = getattr(expr, "callee", None)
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
        return all(self._function_supports_zero_cost_fast_path(resolved) for resolved in targets)

    def _vref_receiver_call_arg_can_use_clean_abi(self, arg: HirExpression) -> bool:
        if not self._expr_creates_cleanup_temporary(arg):
            return True
        return self._vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(arg)

    def _vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(
        self,
        arg: HirExpression,
        *,
        allow_vref_storage_value: bool = False,
    ) -> bool:
        if self._type_needs_cleanup(getattr(arg, "resolved_type", None)):
            return False
        if not isinstance(arg, HirSubscript) or not isinstance(arg.obj, HirCall):
            return False
        if self._expr_creates_cleanup_temporary(arg.index):
            return False
        dict_type = self._canonical_type(getattr(arg.obj, "resolved_type", None))
        if not isinstance(dict_type, HirDictType):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_type.key):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_type.value):
            if not allow_vref_storage_value:
                return False
            if not self._type_contains_clean_vref_receiver_storage(dict_type.value):
                return False
        targets = self._call_target_functions(arg.obj)
        return bool(targets) and all(self._function_supports_zero_cost_fast_path(resolved) for resolved in targets)

    def _vref_receiver_is_direct_ref_deref_path(self, expr: HirExpression) -> bool:
        if self._vref_receiver_is_direct_ref_deref(expr):
            return True
        if isinstance(expr, HirAttr):
            return self._vref_receiver_is_direct_ref_deref_path(expr.obj)
        return False

    def _vref_receiver_is_direct_ref_deref(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirCall) or expr.args or expr.kwargs or getattr(expr, "kw_unpack_args", None):
            return False
        callee_type = self._canonical_type(getattr(expr.callee, "resolved_type", None))
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        if isinstance(expr.callee, HirNameRef):
            return True
        if self._vref_receiver_is_clean_new_ref(expr.callee):
            return True
        if self._expr_creates_cleanup_temporary(expr.callee):
            return False
        return self._vref_receiver_is_clean_function_call_result(expr.callee)

    def _vref_receiver_is_clean_new_ref(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirNewExpr):
            return False
        if expr.placement is not None:
            return False
        if getattr(expr, "kw_unpack_args", None):
            return False
        target_type = self._canonical_type(expr.target_type)
        if isinstance(target_type, HirArrayType):
            return False
        ctor = getattr(expr, "resolved_ctor", None)
        if isinstance(ctor, HirFunction):
            if not self._function_supports_zero_cost_fast_path(ctor):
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

    def _new_receiver_class_value_requires_cleanup(self, target_type: HirType) -> bool:
        target_type = self._canonical_type(target_type)
        if not isinstance(target_type, HirUnresolvedType):
            return self._type_needs_cleanup(target_type)
        cls = getattr(self, "_classes", {}).get(target_type.name)
        if cls is None:
            return self._type_needs_cleanup(target_type)
        if getattr(cls, "_method_defs", {}).get("__del__") is not None:
            return True
        fields = getattr(cls, "_field_types", {}) or getattr(cls, "_direct_field_types", {}) or {}
        return any(self._type_needs_cleanup(field_type) for field_type in fields.values())

    def _vref_expr_actual_class(self, expr: HirVrefExpr) -> HirClass | None:
        typ = getattr(expr.target, "resolved_type", None)
        typ = self._canonical_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType)):
            typ = self._canonical_type(typ.inner)
        if isinstance(typ, HirConstType):
            typ = self._canonical_type(typ.inner)
        if isinstance(typ, HirUnresolvedType):
            return getattr(self, "_classes", {}).get(typ.name)
        return None

    def _find_vref_clean_actual_method(
        self,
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
            if getattr(candidate, "is_ellipsis_body", False):
                continue
            if self._vref_method_accepts_interface_call(candidate, interface_method):
                return candidate
        return None

    def _vref_method_accepts_interface_call(
        self,
        candidate: HirFunction,
        interface_method: HirFunction,
    ) -> bool:
        if (candidate.source_name or candidate.name) != (interface_method.source_name or interface_method.name):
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
        for actual in actual_params[len(interface_params):]:
            if actual.default is None:
                return False
        return True

    def _vref_method_value_params(self, method: HirFunction):
        if method.params and method.params[0].name == "self":
            return method.params[1:]
        return method.params

    def _vref_param_declared_type(self, param: HirParam):
        return param.type_annotation or getattr(param, "resolved_type", None)

    def _vref_param_type_matches(self, actual, expected) -> bool:
        if actual is None or expected is None:
            return actual is expected
        return semantic_types_equal(
            self._normalize_vref_type_for_key(actual),
            self._normalize_vref_type_for_key(expected),
        )

    def _normalize_vref_type_for_key(self, typ):
        if isinstance(typ, HirRefType):
            return HirRefType(self._normalize_vref_type_for_key(typ.inner))
        if isinstance(typ, HirCrefType):
            return HirCrefType(self._normalize_vref_type_for_key(typ.inner))
        if isinstance(typ, HirVrefType):
            return HirVrefType(self._normalize_vref_type_for_key(typ.inner))
        return typ

    def _expr_uses_runtime_callable_call(
        self,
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
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            if self._call_target_functions(node):
                continue
            callee = getattr(node, "callee", None)
            # vref method dispatch has its own clean/legacy decision above this
            # runtime-call scanner。即使 interface slot 没有静态 actual target，
            # 也不能再次把已解析 vref callee 当作普通 indirect callable。
            if isinstance(callee, HirAttr):
                receiver = self._effective_vref_receiver_expr(callee.obj)
                receiver_type = self._canonical_type(
                    getattr(receiver, "resolved_type", None)
                )
                if (
                    isinstance(receiver_type, HirVrefType)
                    and isinstance(getattr(node, "resolved_func", None), HirFunction)
                ):
                    continue
            callee_type = self._canonical_type(getattr(callee, "resolved_type", None))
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
                    or self._expr_is_clean_callable_array_element(callee, clean_callable_array_names)
                ):
                    continue
                if self._expr_is_top_level_legacy_callable_boundary_value(callee, legacy_callable_boundary_names):
                    continue
                if self._expr_is_legacy_callable_storage_element(callee):
                    continue
                return True
        return False
