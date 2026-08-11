"""Exception lowering 的 unwind_analysis 职责分片 10。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.nodes import HirVrefExpr
from cyc.mir.exceptions import (
    HirAssign,
    HirAttr,
    HirCall,
    HirClass,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirNameRef,
    HirVarDecl,
    HirVrefType,
)
from cyc.mir.variant_contract import resolved_type_object_constructor_cases


class _ExceptionLoweringUnwindAnalysis10:
    """封装 unwind_analysis 相关的 zero-cost EH 行为。"""

    def _call_target_body_unwind_exception_names_in_zero_cost_context(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        if not hasattr(self, "_clean_callable_param_names"):
            return self._function_unwind_exception_names_in_zero_cost_context(
                target, visiting
            )
        if id(target) in visiting:
            return set()
        bindings = self._call_target_clean_callable_static_arg_targets(
            call,
            target,
            current_func=current_func,
        )
        stack = getattr(self, "_clean_callable_static_target_stack", [])
        self._clean_callable_static_target_stack = [*stack, bindings]
        visiting.add(id(target))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(
                getattr(target, "body", []),
                target,
                visiting,
            )
        finally:
            visiting.remove(id(target))
            self._clean_callable_static_target_stack = stack

    def _call_target_clean_callable_static_arg_targets(
        self,
        call: HirCall | None,
        target: HirFunction,
        *,
        current_func: HirFunction | None,
    ) -> dict[str, HirFunction]:
        if call is None or self._call_has_runtime_kwargs_unpack(call):
            return {}
        raw_args = list(getattr(call, "args", []) or [])
        kwargs = getattr(call, "kwargs", None) or {}
        params = list(getattr(target, "params", []) or [])
        skip_self = (
            bool(params)
            and params[0].name == "self"
            and len(params) == len(raw_args) + 1
        )
        args = self._complete_call_args(target, raw_args, kwargs, skip_self=skip_self)
        param_offset = (
            1
            if params and params[0].name == "self" and len(params) == len(args) + 1
            else 0
        )
        bindings: dict[str, HirFunction] = {}
        for index, arg in enumerate(args):
            param_index = index + param_offset
            if param_index >= len(params):
                break
            param = params[param_index]
            param_type = getattr(param, "type_annotation", None) or getattr(
                param, "resolved_type", None
            )
            if not isinstance(self._canonical_type(param_type), HirFuncType):
                continue
            arg_target = self._clean_callable_static_target(arg)
            if arg_target is not None and self._callable_target_can_use_clean_abi(
                arg_target
            ):
                bindings[param.name] = arg_target
        return bindings

    def _clean_callable_call_unwind_exception_names(
        self,
        call: HirCall,
        *,
        current_func: HirFunction | None,
        visiting: set[int],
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
    ) -> set[str] | None:
        if current_func is None:
            return None
        callee = getattr(call, "callee", None)
        callee_type = self._canonical_type(getattr(callee, "resolved_type", None))
        if not isinstance(callee_type, HirFuncType):
            return None
        if not self._expr_is_clean_callable_value_or_storage_element(
            callee,
            clean_callable_names=clean_callable_names
            or self._clean_callable_param_names(current_func),
            clean_callable_list_names=clean_callable_list_names
            or self._clean_callable_list_param_names(current_func),
            clean_callable_dict_names=clean_callable_dict_names
            or self._clean_callable_dict_param_names(current_func),
            clean_callable_tuple_names=clean_callable_tuple_names
            or self._clean_callable_tuple_param_names(current_func),
            clean_callable_array_names=clean_callable_array_names
            or self._clean_callable_array_param_names(current_func),
        ):
            if not (
                self._expr_is_top_level_legacy_callable_boundary_value(
                    callee, legacy_callable_boundary_names
                )
                or self._expr_is_legacy_callable_storage_element(callee)
            ):
                return None
            return {"BaseException"}
        target = self._clean_callable_static_target(callee)
        if isinstance(target, HirFunction):
            thrown_names = self._function_unwind_exception_names_in_zero_cost_context(
                target, visiting
            )
            if thrown_names is None:
                thrown_names = (
                    self._legacy_clean_callable_target_unwind_exception_names(
                        target, visiting
                    )
                )
            return thrown_names
        # Callable values do not carry a throws set today. Treat a clean
        # callable dynamic call as potentially throwing any Cy exception; this
        # keeps BaseException/catch-all paths clean without pretending that a
        # narrower catch is statically proven.
        return {"BaseException"}

    def _legacy_clean_callable_target_unwind_exception_names(
        self,
        target: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if self._function_supports_zero_cost_fast_path(target):
            return None
        if id(target) in visiting:
            return None
        visiting.add(id(target))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(
                getattr(target, "body", []),
                target,
                visiting,
            )
        finally:
            visiting.remove(id(target))

    def _clean_callable_static_target(
        self, expr: HirExpression | None
    ) -> HirFunction | None:
        if expr is None:
            return None
        target = expr.function_value_target
        if isinstance(target, HirFunction):
            return target
        if not isinstance(expr, HirNameRef):
            return None
        stack = getattr(self, "_clean_callable_static_target_stack", [])
        if stack and isinstance(stack[-1].get(expr.name), HirFunction):
            return stack[-1][expr.name]
        if isinstance(expr.resolved_def, HirFunction):
            return expr.resolved_def
        if isinstance(expr.resolved_def, HirVarDecl):
            target = expr.resolved_def.function_alias_target
            if isinstance(target, HirFunction):
                return target
        return None

    def _update_clean_callable_names_from_stmt(
        self,
        stmt,
        clean_callable_names: set[str],
        *,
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
    ) -> None:
        target_name = None
        value = None
        if isinstance(stmt, HirVarDecl):
            target_name = stmt.name
            value = stmt.initializer
            target_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            target_name = stmt.target.name
            value = stmt.value
            target_type = getattr(stmt.target, "resolved_type", None)
        else:
            return
        if target_name is None:
            return
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            clean_callable_names.discard(target_name)
            return
        if isinstance(
            stmt, HirVarDecl
        ) and self._callable_decl_has_later_legacy_redefinition(stmt):
            clean_callable_names.discard(target_name)
            return
        if self._expr_is_clean_callable_value_or_storage_element(
            value,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
        ):
            clean_callable_names.add(target_name)
        else:
            clean_callable_names.discard(target_name)

    def _vref_call_unwind_exception_names(
        self, call: HirCall, visiting: set[int]
    ) -> set[str] | None:
        if not self._vref_dynamic_call_can_use_clean_abi(call):
            return None
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return None
        interface_method = getattr(call, "resolved_func", None)
        if not isinstance(interface_method, HirFunction):
            return None
        receiver_expr = self._effective_vref_receiver_expr(callee.obj)
        receiver_type = self._canonical_type(
            getattr(receiver_expr, "resolved_type", None)
        )
        if not isinstance(receiver_type, HirVrefType):
            return None
        actual_classes = self._vref_call_actual_classes_for_receiver(
            receiver_expr, receiver_type
        )
        if not actual_classes:
            return None
        names: set[str] = set()
        saw_actual = False
        for actual_cls in actual_classes:
            actual_method = self._find_vref_clean_actual_method(
                actual_cls, interface_method
            )
            if not isinstance(actual_method, HirFunction):
                return None
            saw_actual = True
            thrown_names = self._function_unwind_exception_names_in_zero_cost_context(
                actual_method,
                visiting,
            )
            if thrown_names is None:
                thrown_names = self._legacy_vref_actual_unwind_exception_names(
                    actual_method, visiting
                )
            if thrown_names is None:
                return None
            names.update(thrown_names)
        return names if saw_actual else None

    def _vref_call_actual_classes_for_receiver(
        self, receiver_expr: HirExpression, receiver_type: HirVrefType
    ) -> list[HirClass]:
        if self._vref_receiver_is_type_object_owned_result_view(receiver_expr):
            if not isinstance(receiver_expr, HirVrefExpr):
                return []
            target = receiver_expr.target
            if not isinstance(target, HirCall):
                return []
            classes: list[HirClass] = []
            seen: set[str] = set()
            cases = resolved_type_object_constructor_cases(
                target.runtime_dispatch.interface_type_object_constructor_cases
            )
            for case in cases:
                cls = case.class_definition
                if cls.name in seen:
                    continue
                seen.add(cls.name)
                classes.append(cls)
            return classes

        target_names: set[str] = set()
        self._collect_runtime_vref_target_names_from_type(receiver_type, target_names)
        classes: list[HirClass] = []
        seen: set[str] = set()
        for target_name in target_names:
            target_cls = self._vref_class_for_target_name(target_name)
            if target_cls is None:
                return []
            for actual_cls in self._vref_runtime_classes_for_target(target_cls.name):
                if actual_cls.name in seen:
                    continue
                seen.add(actual_cls.name)
                classes.append(actual_cls)
        return classes

    def _legacy_vref_actual_unwind_exception_names(
        self,
        actual_method: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if self._function_supports_zero_cost_fast_path(actual_method):
            return None
        if id(actual_method) in visiting:
            return None
        visiting.add(id(actual_method))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(
                getattr(actual_method, "body", []),
                actual_method,
                visiting,
            )
        finally:
            visiting.remove(id(actual_method))
