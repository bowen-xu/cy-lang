"""Collect exception names that statements, expressions, and resolved call targets may propagate."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirNameRef,
    HirStatement,
    HirVarDecl,
)
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost
from cyc.mir.lowering_session_facade import MirLoweringSessionFacade
from cyc.mir.variant_contract import resolved_type_object_constructor_cases
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ExceptionUnwindCallAnalysisMixin"]


def _compute_stmt_call_unwind_exception_names(
    host: ExceptionUnwindHost,
    statement: HirStatement,
    visiting: ExceptionUnwindAnalysisState | set[int],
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
) -> frozenset[str] | None:
    """Compute exception names propagated by calls within ``statement``."""

    state = ExceptionUnwindAnalysisState.for_query(visiting)
    names: set[str] = set()
    metadata_names = host._metadata_stmt_unwind_exception_names(
        statement,
        state,
        current_func=current_func,
    )
    if metadata_names is None:
        return None
    names.update(metadata_names)
    for expression in host._stmt_expressions(statement):
        for node in host._walk_expressions(expression):
            metadata_expr_names = host._metadata_expr_unwind_exception_names(
                node,
                state,
                current_func=current_func,
            )
            if metadata_expr_names is None:
                return None
            names.update(metadata_expr_names)
            if not isinstance(node, HirCall):
                continue
            if host._call_is_known_no_unwind_builtin_name(node):
                continue
            if host._call_is_known_no_unwind_runtime_method(node):
                continue
            if host._call_is_known_no_unwind_ref_deref(node):
                continue
            if host._call_is_known_no_unwind_clean_callable_iter(
                node,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_list_iterator_names=(
                    clean_callable_list_iterator_names
                ),
                clean_callable_set_iterator_names=(
                    clean_callable_set_iterator_names
                ),
                clean_callable_tuple_iterator_names=(
                    clean_callable_tuple_iterator_names
                ),
                clean_callable_dict_view_iterator_names=(
                    clean_callable_dict_view_iterator_names
                ),
            ):
                continue
            if host._vref_dynamic_call_can_use_clean_abi(node):
                vref_names = host._vref_call_unwind_exception_names(node, state)
                if vref_names is None:
                    callee = node.callee
                    receiver = (
                        host._effective_vref_receiver_expr(callee.obj)
                        if isinstance(callee, HirAttr)
                        else None
                    )
                    if not (
                        receiver is not None
                        and host._vref_receiver_is_type_object_owned_result_view(
                            receiver
                        )
                    ):
                        return None
                else:
                    names.update(vref_names)
                    continue
            thrown_names = host._call_unwind_exception_names_in_zero_cost_context(
                node,
                state,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=(
                    clean_callable_list_iterator_names
                ),
                clean_callable_set_iterator_names=(
                    clean_callable_set_iterator_names
                ),
                clean_callable_tuple_iterator_names=(
                    clean_callable_tuple_iterator_names
                ),
                clean_callable_array_iterator_names=(
                    clean_callable_array_iterator_names
                ),
                clean_callable_dict_view_iterator_names=(
                    clean_callable_dict_view_iterator_names
                ),
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
            if thrown_names is None:
                return None
            names.update(thrown_names)
    return frozenset(names)


@remembered_analysis
def _cached_stmt_call_unwind_exception_names(
    host: ExceptionUnwindHost,
    statement: HirStatement,
    visiting: ExceptionUnwindAnalysisState | set[int],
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
) -> frozenset[str] | None:
    """Memoize exception names propagated by calls within ``statement``."""

    return _compute_stmt_call_unwind_exception_names(
        host,
        statement,
        visiting,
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
        clean_callable_dict_view_iterator_names=(
            clean_callable_dict_view_iterator_names
        ),
        legacy_callable_boundary_names=legacy_callable_boundary_names,
    )


class ExceptionUnwindCallAnalysisMixin:
    """Collect exception sets in a zero-cost context along the resolved call graph."""

    def _stmt_call_unwind_exception_names(
        self: ExceptionUnwindHost,
        statement: HirStatement,
        visiting: ExceptionUnwindAnalysisState | set[int],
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
    ) -> set[str] | None:
        """Return exception names that all calls within a statement may propagate."""

        owner: object = self
        runner = (
            _cached_stmt_call_unwind_exception_names
            if isinstance(owner, MirLoweringSessionFacade)
            else _compute_stmt_call_unwind_exception_names
        )
        cached = runner(
            self,
            statement,
            visiting,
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
            clean_callable_dict_view_iterator_names=(
                clean_callable_dict_view_iterator_names
            ),
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )
        return None if cached is None else set(cached)

    def _metadata_stmt_unwind_exception_names(
        self: ExceptionUnwindHost,
        statement: HirStatement,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        """Collect exceptions that resolved metadata targets of a statement may propagate."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        return self._metadata_targets_unwind_exception_names(
            self._metadata_stmt_target_functions(statement),
            state,
            current_func=current_func,
        )

    def _metadata_expr_unwind_exception_names(
        self: ExceptionUnwindHost,
        expression: HirExpression,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        """Collect exceptions that resolved metadata targets of an expression may propagate."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        return self._metadata_targets_unwind_exception_names(
            self._metadata_expr_target_functions(expression),
            state,
            current_func=current_func,
        )

    def _metadata_targets_unwind_exception_names(
        self: ExceptionUnwindHost,
        targets: list[HirFunction],
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        """Collect exceptions that a deduplicated set of static targets may propagate."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        names: set[str] = set()
        for target in targets:
            thrown_names = (
                self._call_target_unwind_exception_names_in_zero_cost_context(
                    target,
                    state,
                    call=None,
                    current_func=current_func,
                )
            )
            if thrown_names is None:
                return None
            names.update(thrown_names)
        return names

    def _call_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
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
    ) -> set[str] | None:
        """Return exceptions that a call may propagate in a zero-cost context."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        type_object_names = self._type_object_constructor_call_unwind_exception_names(
            call,
            state,
            current_func=current_func,
        )
        if type_object_names is not None:
            return type_object_names
        class_constructor_names = (
            self._class_value_constructor_call_unwind_exception_names(
                call,
                state,
                current_func=current_func,
            )
        )
        if class_constructor_names is not None:
            return class_constructor_names
        targets = self._call_target_functions(call)
        if targets:
            names: set[str] = set()
            for target in targets:
                thrown_names = (
                    self._call_target_unwind_exception_names_in_zero_cost_context(
                        target,
                        state,
                        call=call,
                        current_func=current_func,
                    )
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
            return names
        return self._clean_callable_call_unwind_exception_names(
            call,
            current_func=current_func,
            visiting=state,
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
            clean_callable_dict_view_iterator_names=(
                clean_callable_dict_view_iterator_names
            ),
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )

    def _class_value_constructor_call_unwind_exception_names(
        self: ExceptionUnwindHost,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        """Return exceptions that a class value constructor call may propagate."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        callee_definition = (
            call.callee.resolved_def if isinstance(call.callee, HirNameRef) else None
        )
        has_constructor_metadata = (
            isinstance(call.resolved_ctor, HirFunction)
            or isinstance(call.type_alias_constructor_class, HirClass)
            or isinstance(call.type_object_constructor_class, HirClass)
            or isinstance(callee_definition, (HirClass, HirVarDecl))
        )
        if not has_constructor_metadata:
            return None
        class_definition = self._constructor_class_for_call(call)
        if not isinstance(class_definition, HirClass):
            return None
        constructor = self._resolved_constructor_for_call(call)
        if isinstance(constructor, HirFunction):
            return self._call_target_body_unwind_exception_names_in_zero_cost_context(
                constructor,
                state,
                call=call,
                current_func=current_func,
            )
        if call.args or call.kwargs or call.kw_unpack_args:
            return None
        return set()

    def _type_object_constructor_call_unwind_exception_names(
        self: ExceptionUnwindHost,
        call: HirCall,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        """Return exceptions that a type-object constructor dispatch may propagate."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        cases = resolved_type_object_constructor_cases(
            call.runtime_dispatch.interface_type_object_constructor_cases
        )
        if not cases:
            return None
        names: set[str] = set()
        table_arguments = self._interface_type_object_constructor_table_args(
            call,
            cases,
        )
        if table_arguments is None:
            return None
        argument_expressions, _ = table_arguments
        for argument in argument_expressions:
            argument_names = self._expr_call_unwind_exception_names(
                argument,
                state,
                current_func=current_func,
            )
            if argument_names is None:
                return None
            names.update(argument_names)
        for case in cases:
            constructor = case.constructor
            if constructor is None:
                continue
            if not self._function_supports_zero_cost_fast_path(constructor):
                return None
            constructor_names = (
                self._call_target_body_unwind_exception_names_in_zero_cost_context(
                    constructor,
                    state,
                    call=call,
                    current_func=current_func,
                )
            )
            if constructor_names is None:
                return None
            names.update(constructor_names)
        return names

    def _call_target_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        target: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        """Return exceptions that a resolved call target may propagate."""

        state = ExceptionUnwindAnalysisState.for_query(visiting)
        if self._function_is_unsupported_exception_abi_boundary(target) and (
            call is None
            or current_func is None
            or self._call_target_uses_unbridgeable_explicit_exception_abi(
                call,
                target,
            )
        ):
            return None
        return self._call_target_body_unwind_exception_names_in_zero_cost_context(
            target,
            state,
            call=call,
            current_func=current_func,
        )
