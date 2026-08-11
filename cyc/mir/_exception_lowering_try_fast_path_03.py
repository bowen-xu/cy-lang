"""Exception lowering 的 try_fast_path 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirStatement,
    HirTry,
    HirWhile,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext, TryCallableContext

class _ExceptionLoweringTryFastPath03:
    """封装 try_fast_path 相关的 zero-cost EH 行为。"""

    def _find_try_callable_context_in_body(
        self,
        body: list[HirStatement],
        target: HirTry,
        context: TryCallableContext,
        current_func: HirFunction | None,
    ) -> CleanCallableAnalysisContext | None:
        """沿控制流结构查找目标 try，并返回进入目标前的路径状态。"""

        for stmt in body:
            if stmt is target:
                return context.as_support_kwargs()
            if isinstance(stmt, HirIf):
                found = self._find_try_callable_context_in_body(
                    stmt.then_body,
                    target,
                    context.copy(),
                    current_func,
                )
                if found is not None:
                    return found
                for _, elif_body in stmt.elif_clauses:
                    found = self._find_try_callable_context_in_body(
                        elif_body,
                        target,
                        context.copy(),
                        current_func,
                    )
                    if found is not None:
                        return found
                if stmt.else_body:
                    found = self._find_try_callable_context_in_body(
                        stmt.else_body,
                        target,
                        context.copy(),
                        current_func,
                    )
                    if found is not None:
                        return found
                self._update_try_callable_context_for_stmt(stmt, context, current_func)
                continue
            if isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    found = self._find_try_callable_context_in_body(
                        case.body,
                        target,
                        context.copy(),
                        current_func,
                    )
                    if found is not None:
                        return found
                self._update_try_callable_context_for_stmt(stmt, context, current_func)
                continue
            if isinstance(stmt, HirFor):
                loop_context = context.copy()
                self._update_try_callable_context_for_stmt(
                    stmt,
                    loop_context,
                    current_func,
                )
                found = self._find_try_callable_context_in_body(
                    stmt.body,
                    target,
                    loop_context,
                    current_func,
                )
                if found is not None:
                    return found
                self._update_try_callable_context_for_stmt(stmt, context, current_func)
                continue
            if isinstance(stmt, HirWhile):
                found = self._find_try_callable_context_in_body(
                    stmt.body,
                    target,
                    context.copy(),
                    current_func,
                )
                if found is not None:
                    return found
                self._update_try_callable_context_for_stmt(stmt, context, current_func)
                continue
            if isinstance(stmt, HirTry):
                found = self._find_try_callable_context_in_body(
                    stmt.body,
                    target,
                    context.copy(),
                    current_func,
                )
                if found is not None:
                    return found
                for _, _, except_body in stmt.except_clauses:
                    found = self._find_try_callable_context_in_body(
                        except_body,
                        target,
                        context.copy(),
                        current_func,
                    )
                    if found is not None:
                        return found
                found = self._find_try_callable_context_in_body(
                    stmt.finally_body,
                    target,
                    context.copy(),
                    current_func,
                )
                if found is not None:
                    return found
                self._update_try_callable_context_for_stmt(stmt, context, current_func)
                continue
            self._update_try_callable_context_for_stmt(stmt, context, current_func)
        return None

    def _clean_callable_context_before_try(
        self,
        target: HirTry,
        current_func: HirFunction | None,
    ) -> CleanCallableAnalysisContext:
        context = TryCallableContext(
            clean_callable_names=self._clean_callable_param_names(current_func),
            clean_callable_list_names=self._clean_callable_list_param_names(current_func),
            clean_callable_dict_names=self._clean_callable_dict_param_names(current_func),
            clean_callable_set_names=self._clean_callable_set_param_names(current_func),
            clean_callable_tuple_names=self._clean_callable_tuple_param_names(current_func),
            clean_callable_array_names=self._clean_callable_array_param_names(current_func),
            clean_callable_list_iterator_names=set(),
            clean_callable_set_iterator_names=set(),
            clean_callable_tuple_iterator_names=set(),
            clean_callable_array_iterator_names=set(),
            clean_callable_dict_view_iterator_names=set(),
            legacy_callable_boundary_names=(
                self._legacy_callable_boundary_param_names(current_func)
            ),
        )
        if current_func is None:
            return context.as_support_kwargs()
        return (
            self._find_try_callable_context_in_body(
                getattr(current_func, "body", []),
                target,
                context,
                current_func,
            )
            or context.as_support_kwargs()
        )
