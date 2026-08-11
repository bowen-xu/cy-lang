"""分析 clean callable 与 vref 动态派发目标的 unwind 行为。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirNameRef,
    HirStatement,
    HirVarDecl,
    HirVrefExpr,
    HirVrefType,
)
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.variant_contract import resolved_type_object_constructor_cases

__all__: list[str] = ["ExceptionUnwindCallableDispatchMixin"]


class ExceptionUnwindCallableDispatchMixin:
    """沿 clean callable 参数绑定与 vref 实际目标传播异常集合。"""

    def _call_target_body_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        target: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        """在一次查询状态中递归分析 resolved 函数体。"""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        has_callable_parameter = any(
            isinstance(
                self._canonical_type(param.type_annotation or param.resolved_type),
                HirFuncType,
            )
            for param in target.params
        )
        if call is None or not has_callable_parameter:
            return self._function_unwind_exception_names_in_zero_cost_context(
                target,
                state,
            )
        if id(target) in state:
            return set()
        bindings = self._call_target_clean_callable_static_arg_targets(
            call,
            target,
            current_func=current_func,
            visiting=state,
        )
        state.add(id(target))
        try:
            with state.bind_clean_static_targets(bindings):
                return self._body_unwind_exception_names_in_zero_cost_context(
                    target.body,
                    target,
                    state,
                )
        finally:
            state.remove(id(target))

    def _call_target_clean_callable_static_arg_targets(
        self: ExceptionUnwindHost,
        call: HirCall | None,
        target: HirFunction,
        *,
        current_func: HirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int] | None = None,
    ) -> dict[str, HirFunction]:
        """建立 clean callable 形参到静态函数实参的绑定。"""

        del current_func
        state = (
            ExceptionUnwindAnalysisState()
            if visiting is None
            else ExceptionUnwindAnalysisState.for_query(visiting)
        )
        if call is None or self._call_has_runtime_kwargs_unpack(call):
            return {}
        raw_arguments = list(call.args)
        parameters = list(target.params)
        skip_self = (
            bool(parameters)
            and parameters[0].name == "self"
            and len(parameters) == len(raw_arguments) + 1
        )
        arguments = self._complete_call_args(
            target,
            raw_arguments,
            call.kwargs,
            skip_self=skip_self,
        )
        parameter_offset = (
            1
            if parameters
            and parameters[0].name == "self"
            and len(parameters) == len(arguments) + 1
            else 0
        )
        bindings: dict[str, HirFunction] = {}
        for index, argument in enumerate(arguments):
            parameter_index = index + parameter_offset
            if parameter_index >= len(parameters):
                break
            parameter = parameters[parameter_index]
            parameter_type = parameter.type_annotation or parameter.resolved_type
            if not isinstance(self._canonical_type(parameter_type), HirFuncType):
                continue
            argument_target = self._clean_callable_static_target(argument, state)
            if argument_target is not None and self._callable_target_can_use_clean_abi(
                argument_target
            ):
                bindings[parameter.name] = argument_target
        return bindings

    def _clean_callable_call_unwind_exception_names(
        self: ExceptionUnwindHost,
        call: HirCall,
        *,
        current_func: HirFunction | None,
        visiting: ExceptionUnwindAnalysisState | set[int],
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
        """返回 clean callable 动态调用可能传播的异常。"""

        del clean_callable_set_names
        del clean_callable_list_iterator_names
        del clean_callable_set_iterator_names
        del clean_callable_tuple_iterator_names
        del clean_callable_array_iterator_names
        del clean_callable_dict_view_iterator_names
        state = ExceptionUnwindAnalysisState.for_query(visiting)
        if current_func is None:
            return None
        callee = call.callee
        callee_type = self._canonical_type(callee.resolved_type)
        if not isinstance(callee_type, HirFuncType):
            return None
        if not self._expr_is_clean_callable_value_or_storage_element(
            callee,
            clean_callable_names=(
                clean_callable_names or self._clean_callable_param_names(current_func)
            ),
            clean_callable_list_names=(
                clean_callable_list_names
                or self._clean_callable_list_param_names(current_func)
            ),
            clean_callable_dict_names=(
                clean_callable_dict_names
                or self._clean_callable_dict_param_names(current_func)
            ),
            clean_callable_tuple_names=(
                clean_callable_tuple_names
                or self._clean_callable_tuple_param_names(current_func)
            ),
            clean_callable_array_names=(
                clean_callable_array_names
                or self._clean_callable_array_param_names(current_func)
            ),
        ):
            if not (
                self._expr_is_top_level_legacy_callable_boundary_value(
                    callee,
                    legacy_callable_boundary_names,
                )
                or self._expr_is_legacy_callable_storage_element(callee)
            ):
                return None
            return {"BaseException"}
        target = self._clean_callable_static_target(callee, state)
        if isinstance(target, HirFunction):
            thrown_names = self._function_unwind_exception_names_in_zero_cost_context(
                target,
                state,
            )
            if thrown_names is None:
                thrown_names = (
                    self._legacy_clean_callable_target_unwind_exception_names(
                        target,
                        state,
                    )
                )
            return thrown_names
        # Callable ABI 尚未携带 throws set；保守地保留任意 Cy 异常边界。
        return {"BaseException"}

    def _legacy_clean_callable_target_unwind_exception_names(
        self: ExceptionUnwindHost,
        target: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        """分析未采用 clean zero-cost 标记的静态 callable 目标。"""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        if self._function_supports_zero_cost_fast_path(target):
            return None
        if id(target) in state:
            return None
        state.add(id(target))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(
                target.body,
                target,
                state,
            )
        finally:
            state.remove(id(target))

    def _clean_callable_static_target(
        self: ExceptionUnwindHost,
        expression: HirExpression | None,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> HirFunction | None:
        """解析 callable 表达式在当前查询作用域中的静态函数目标。"""

        if expression is None:
            return None
        state = ExceptionUnwindAnalysisState.for_query(visiting)
        target = expression.function_value_target
        if isinstance(target, HirFunction):
            return target
        if not isinstance(expression, HirNameRef):
            return None
        scoped_target = state.clean_static_target(expression.name)
        if scoped_target is not None:
            return scoped_target
        if isinstance(expression.resolved_def, HirFunction):
            return expression.resolved_def
        if isinstance(expression.resolved_def, HirVarDecl):
            alias_target = expression.resolved_def.function_alias_target
            if isinstance(alias_target, HirFunction):
                return alias_target
        return None

    def _update_clean_callable_names_from_stmt(
        self: ExceptionUnwindHost,
        statement: HirStatement,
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
        """按声明或赋值更新当前路径的顶层 clean callable 名称。"""

        del clean_callable_set_names
        del clean_callable_list_iterator_names
        del clean_callable_set_iterator_names
        del clean_callable_tuple_iterator_names
        del clean_callable_array_iterator_names
        del clean_callable_dict_view_iterator_names
        if isinstance(statement, HirVarDecl):
            target_name = statement.name
            value = statement.initializer
            target_type = statement.type_annotation or statement.resolved_type
        elif isinstance(statement, HirAssign) and isinstance(
            statement.target,
            HirNameRef,
        ):
            target_name = statement.target.name
            value = statement.value
            target_type = statement.target.resolved_type
        else:
            return
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            clean_callable_names.discard(target_name)
            return
        if isinstance(
            statement, HirVarDecl
        ) and self._callable_decl_has_later_legacy_redefinition(statement):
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
        self: ExceptionUnwindHost,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        """返回 clean vref 动态派发的实际方法异常并集。"""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        if not self._vref_dynamic_call_can_use_clean_abi(call):
            return None
        callee = call.callee
        if not isinstance(callee, HirAttr):
            return None
        interface_method = call.resolved_func
        if not isinstance(interface_method, HirFunction):
            return None
        receiver_expression = self._effective_vref_receiver_expr(callee.obj)
        receiver_type = self._canonical_type(receiver_expression.resolved_type)
        if not isinstance(receiver_type, HirVrefType):
            return None
        actual_classes = self._vref_call_actual_classes_for_receiver(
            receiver_expression,
            receiver_type,
        )
        if not actual_classes:
            return None
        names: set[str] = set()
        saw_actual = False
        for actual_class in actual_classes:
            actual_method = self._find_vref_clean_actual_method(
                actual_class,
                interface_method,
            )
            if not isinstance(actual_method, HirFunction):
                return None
            saw_actual = True
            thrown_names = self._function_unwind_exception_names_in_zero_cost_context(
                actual_method,
                state,
            )
            if thrown_names is None:
                thrown_names = self._legacy_vref_actual_unwind_exception_names(
                    actual_method,
                    state,
                )
            if thrown_names is None:
                return None
            names.update(thrown_names)
        return names if saw_actual else None

    def _vref_call_actual_classes_for_receiver(
        self: ExceptionUnwindHost,
        receiver_expression: HirExpression,
        receiver_type: HirVrefType,
    ) -> list[HirClass]:
        """解析 vref receiver 在当前模块中可能对应的实际 class。"""

        if self._vref_receiver_is_type_object_owned_result_view(receiver_expression):
            if not isinstance(receiver_expression, HirVrefExpr):
                return []
            target = receiver_expression.target
            if not isinstance(target, HirCall):
                return []
            classes: list[HirClass] = []
            seen: set[str] = set()
            cases = resolved_type_object_constructor_cases(
                target.runtime_dispatch.interface_type_object_constructor_cases
            )
            for case in cases:
                class_definition = case.class_definition
                if class_definition.name in seen:
                    continue
                seen.add(class_definition.name)
                classes.append(class_definition)
            return classes

        target_names: set[str] = set()
        self._collect_runtime_vref_target_names_from_type(receiver_type, target_names)
        classes = []
        seen = set()
        for target_name in target_names:
            target_class = self._vref_class_for_target_name(target_name)
            if target_class is None:
                return []
            for actual_class in self._vref_runtime_classes_for_target(
                target_class.name
            ):
                if actual_class.name in seen:
                    continue
                seen.add(actual_class.name)
                classes.append(actual_class)
        return classes

    def _legacy_vref_actual_unwind_exception_names(
        self: ExceptionUnwindHost,
        actual_method: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        """分析未带 clean zero-cost 标记的 vref 实际方法。"""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        if self._function_supports_zero_cost_fast_path(actual_method):
            return None
        if id(actual_method) in state:
            return None
        state.add(id(actual_method))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(
                actual_method.body,
                actual_method,
                state,
            )
        finally:
            state.remove(id(actual_method))
