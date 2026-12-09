"""分析 nested try 与外层 catch 之间的异常传播关系。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCall,
    HirFunction,
    HirStatement,
    HirTry,
)
from cyc.mir.exception_flow_contract import (
    ExceptionClause,
    ExceptionUnwindAnalysisState,
)
from cyc.mir.exception_unwind_host import ExceptionUnwindHost

__all__: list[str] = ["ExceptionNestedTryUnwindAnalysisMixin"]


def _is_destructor_method(func: HirFunction) -> bool:
    """报告 HIR 函数是否为类的 ``__del__`` 析构方法。"""

    name = func.symbol_identity.source_name or func.source_name or func.name
    if name != "__del__":
        return False
    if func.symbol_identity.owner_name:
        return True
    return bool(func.params and func.params[0].name == "self")


class ExceptionNestedTryUnwindAnalysisMixin:
    """证明 nested try 的异常是否被指定 catch 集合完整覆盖。"""

    def _nested_try_unwinds_are_caught_by_except_clauses(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        except_clauses: list[ExceptionClause],
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        if thrown_names is None:
            return False
        return all(
            self._exception_type_name_matches_any_catch(exact_name, except_clauses)
            for exact_name in thrown_names
        )

    def _nested_try_does_not_unwind_in_zero_cost_context(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        return thrown_names == set()

    def _nested_try_unwind_can_leave_zero_cost_catch_body(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        # Payload cleanup is deferred to the active catch-cleanup layout when
        # the nested try's unmatched exception leaves the catch body.
        if stmt.finally_body:
            return False
        if not stmt.except_clauses:
            return False
        effect = self._try_exception_effect_summary(
            stmt,
            current_func,
            visiting,
        )
        return effect.may_unwind

    def _stmt_call_unwinds_are_caught_by_except_clauses(
        self: ExceptionUnwindHost,
        stmt: HirStatement,
        except_clauses: list[ExceptionClause],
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
    ) -> bool:
        saw_call = False
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                saw_call = True
                thrown_names = self._call_unwind_exception_names_in_zero_cost_context(
                    node,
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
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                )
                if thrown_names is None:
                    if self._except_clauses_have_catch_all(except_clauses):
                        continue
                    return False
                if not all(
                    self._exception_type_name_matches_any_catch(
                        exact_name, except_clauses
                    )
                    for exact_name in thrown_names
                ):
                    return False
        return saw_call

    def _except_clauses_have_catch_all(
        self: ExceptionUnwindHost,
        except_clauses: list[ExceptionClause],
    ) -> bool:
        return any(
            caught_name == "BaseException" for caught_name, _, _ in except_clauses
        )

    def _function_unwind_exception_names_in_zero_cost_context(
        self: ExceptionUnwindHost,
        func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        if _is_destructor_method(func):
            # __del__ 在自身出口吞掉并向 stderr 报告未捕获异常，调用方不观察其异常传播。
            return set()
        if id(func) in visiting:
            # 递归边本身不新增异常；函数体其余路径继续累积 thrown types。
            return set()
        if func.is_ellipsis_body:
            return None
        if self._function_is_unsupported_exception_abi_boundary(func):
            return None
        visiting.add(id(func))
        try:
            return self._function_body_and_parameter_unwind_exception_names(
                func, visiting
            )
        finally:
            visiting.remove(id(func))

    def _function_body_and_parameter_unwind_exception_names(
        self: ExceptionUnwindHost,
        func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> set[str] | None:
        """组合函数体与进入函数体前的已解析参数复制效果。"""
        names = self._body_unwind_exception_names_in_zero_cost_context(
            func.body, func, visiting
        )
        if names is None:
            return None
        # 值参数复制发生在函数体之前，函数体内的 catch 不能吞掉其异常。
        for param in func.params:
            if param.class_assign_function is None:
                continue
            targets = self._metadata_targets_unwind_exception_names(
                [param.class_assign_function], visiting, current_func=func
            )
            if targets is None:
                return None
            names.update(targets)
            # 默认实参在函数体前求值，不能遗漏其异常或误交给函数体 catch。
            for argument in param.class_assign_arguments:
                argument_names = self._expr_call_unwind_exception_names(
                    argument,
                    visiting,
                    current_func=func,
                    allow_clean_callable_calls=True,
                )
                if argument_names is None:
                    return None
                names.update(argument_names)
        return names
