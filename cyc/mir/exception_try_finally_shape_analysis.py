"""Analyze combined try/except/finally structures and cleanup temporaries."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCall,
    HirExpression,
    HirFunction,
    HirNewExpr,
    HirStatement,
    HirTry,
)
from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ExceptionTryFinallyShapeAnalysisMixin"]


class ExceptionTryFinallyShapeAnalysisMixin:
    """Provide structural normalization and cleanup checks for combined try/finally."""

    @remembered_analysis
    def _try_except_finally_supports_zero_cost_fast_path(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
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
        if not stmt.except_clauses or not stmt.finally_body:
            return False
        current_func = current_func or self._current_hir_func
        if current_func is not None and not self._uses_zero_cost_exceptions(
            current_func
        ):
            return False
        return self._try_supports_zero_cost_fast_path(
            self._desugar_try_except_finally(stmt),
            current_func=current_func,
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
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )

    def _desugar_try_except_finally(self: ExceptionFinallyHost, stmt: HirTry) -> HirTry:
        inner = HirTry(
            body=stmt.body,
            except_clauses=stmt.except_clauses,
            finally_body=[],
        )
        inner.except_decls = stmt.except_decls
        return HirTry(
            body=[inner],
            except_clauses=[],
            finally_body=stmt.finally_body,
        )

    def _stmt_has_unwind_call_with_cleanup_temporary(
        self: ExceptionFinallyHost,
        stmt: HirStatement,
        current_func: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                if not isinstance(node, HirCall):
                    continue
                targets = self._call_target_functions(node)
                if not targets:
                    continue
                for resolved in targets:
                    if current_func is not None and resolved is current_func:
                        return True
                    if not self._function_exception_effect_summary(
                        resolved,
                        visiting,
                    ).may_unwind:
                        continue
                    args = list(node.args)
                    kwargs = node.kwargs or {}
                    args.extend(kwargs.values())
                    if any(
                        self._expr_creates_cleanup_temporary(arg) for arg in args
                    ) and not self._unwind_call_with_cleanup_temporary_is_supported(
                        node, resolved, current_func
                    ):
                        return True
        return False

    def _unwind_call_with_cleanup_temporary_is_supported(
        self: ExceptionFinallyHost,
        _call: HirCall,
        resolved: HirFunction,
        current_func: HirFunction | None,
    ) -> bool:
        if current_func is not None and resolved is current_func:
            return False
        supports_zero_cost = self._function_supports_zero_cost_fast_path
        is_unsupported_boundary = self._function_is_unsupported_exception_abi_boundary
        if is_unsupported_boundary(resolved):
            return False
        return supports_zero_cost(resolved)

    def _expr_creates_cleanup_temporary(
        self: ExceptionFinallyHost,
        expr: HirExpression,
    ) -> bool:
        for node in self._walk_expressions(expr):
            if isinstance(node, HirNewExpr):
                return True
            if isinstance(node, HirCall) and self._type_needs_cleanup(
                node.resolved_type
            ):
                return True
        return False
