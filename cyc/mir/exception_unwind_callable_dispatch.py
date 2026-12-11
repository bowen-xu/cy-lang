"""Analyze unwind behavior of clean callable and vref dynamic dispatch targets."""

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
    """Propagate exception sets across clean callable parameter bindings and concrete vref targets."""

    def _call_target_body_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        target: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        """Recursively analyze resolved function bodies within a single query state."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        if id(target) in state:
            return set()
        if target.is_ellipsis_body:
            return None
        bindings = self._call_target_clean_callable_static_arg_targets(
            call,
            target,
            current_func=current_func,
            visiting=state,
        )
        state.add(id(target))
        try:
            with state.bind_clean_static_targets(bindings):
                return self._function_body_and_parameter_unwind_exception_names(
                    target, state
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
        """Bind clean callable parameters to static function arguments."""

        del current_func
        state = (
            ExceptionUnwindAnalysisState()
            if visiting is None
            else ExceptionUnwindAnalysisState.for_query(visiting)
        )
        if call is None or call.kw_unpack_args:
            return {}
        raw_arguments = list(call.args)
        parameters = list(target.params)
        if not parameters:
            return {}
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
        """Return exceptions that a dynamic clean callable invocation may propagate."""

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
        # Callable ABI does not carry a throws set yet; conservatively keep arbitrary Cy exception boundary.
        return {"BaseException"}

    def _legacy_clean_callable_target_unwind_exception_names(
        self: ExceptionUnwindHost,
        target: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        """Analyze static callable targets without a clean zero-cost marker."""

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
        """Resolve static function targets of a callable expression in the current query scope."""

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
        stmt: HirStatement,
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
        """Update top-level clean callable names on the current path from declarations or assignments."""

        del clean_callable_set_names
        del clean_callable_list_iterator_names
        del clean_callable_set_iterator_names
        del clean_callable_tuple_iterator_names
        del clean_callable_array_iterator_names
        del clean_callable_dict_view_iterator_names
        if isinstance(stmt, HirVarDecl):
            target_name = stmt.name
            value = stmt.initializer
            target_type = stmt.type_annotation or stmt.resolved_type
        elif isinstance(stmt, HirAssign) and isinstance(
            stmt.target,
            HirNameRef,
        ):
            target_name = stmt.target.name
            value = stmt.value
            target_type = stmt.target.resolved_type
        else:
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
        self: ExceptionUnwindHost,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        """Return the union of exceptions from concrete methods dynamically dispatched via clean vref."""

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
        """Resolve concrete classes that a vref receiver may correspond to in the current module."""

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
        """Analyze concrete vref methods without a clean zero-cost marker."""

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
