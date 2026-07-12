"""Exception lowering 的 unwind_analysis 职责分片 5。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirCall,
    HirFunction,
    HirTry,
)

class _ExceptionLoweringUnwindAnalysis05:
    """封装 unwind_analysis 相关的 zero-cost EH 行为。"""

    def _nested_try_unwinds_are_caught_by_except_clauses(
        self,
        stmt: HirTry,
        except_clauses,
        current_func: HirFunction,
        visiting: set[int],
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
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        return thrown_names == set()

    def _nested_try_unwind_can_leave_zero_cost_catch_body(
        self,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: set[int],
    ) -> bool:
        # Payload cleanup is deferred to the active catch-cleanup layout when
        # the nested try's unmatched exception leaves the catch body.
        if getattr(stmt, "finally_body", None):
            return False
        if not getattr(stmt, "except_clauses", None):
            return False
        thrown_names = self._try_unwind_exception_names_in_zero_cost_context(
            stmt,
            current_func,
            visiting,
        )
        return thrown_names is not None and bool(thrown_names)

    def _stmt_call_unwinds_are_caught_by_except_clauses(
        self,
        stmt,
        except_clauses,
        visiting: set[int],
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
                    self._exception_type_name_matches_any_catch(exact_name, except_clauses)
                    for exact_name in thrown_names
                ):
                    return False
        return saw_call

    def _except_clauses_have_catch_all(self, except_clauses) -> bool:
        return any(caught_name == "BaseException" for caught_name, _, _ in except_clauses)

    def _function_unwind_exception_names_in_zero_cost_context(
        self,
        func: HirFunction,
        visiting: set[int],
    ) -> set[str] | None:
        if id(func) in visiting:
            # 递归边本身不新增异常；函数体其余路径继续累积 thrown types。
            return set()
        if self._function_is_unsupported_exception_abi_boundary(func):
            return None
        visiting.add(id(func))
        try:
            return self._body_unwind_exception_names_in_zero_cost_context(getattr(func, "body", []), func, visiting)
        finally:
            visiting.remove(id(func))
