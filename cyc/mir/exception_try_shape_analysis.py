"""Determine whether a try/except structure qualifies for the zero-cost EH fast path."""

from __future__ import annotations

from cyc.hir.nodes import HirFunction, HirTry
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost
from cyc.mir.exception_flow_contract import ZeroCostPersistentMemoOwner
from cyc.mir.exception_try_body_catch_analysis import ExceptionTryBodyCatchAnalysisMixin
from cyc.mir.zero_cost_analysis_memo import remembered_analysis

__all__: list[str] = ["ExceptionTryShapeAnalysisMixin"]


class ExceptionTryShapeAnalysisMixin(
    ExceptionTryBodyCatchAnalysisMixin,
    ZeroCostPersistentMemoOwner,
):
    """Orchestrate shape and effect checks for the try/except fast path."""

    @remembered_analysis
    def _try_supports_zero_cost_fast_path(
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
        current_func = current_func or self._current_hir_func
        if visiting is None:
            visiting = set()
        requested_clean_context = {
            "clean_callable_names": clean_callable_names,
            "clean_callable_list_names": clean_callable_list_names,
            "clean_callable_dict_names": clean_callable_dict_names,
            "clean_callable_set_names": clean_callable_set_names,
            "clean_callable_tuple_names": clean_callable_tuple_names,
            "clean_callable_array_names": clean_callable_array_names,
            "clean_callable_list_iterator_names": clean_callable_list_iterator_names,
            "clean_callable_set_iterator_names": clean_callable_set_iterator_names,
            "clean_callable_tuple_iterator_names": clean_callable_tuple_iterator_names,
            "clean_callable_array_iterator_names": clean_callable_array_iterator_names,
            "clean_callable_dict_view_iterator_names": clean_callable_dict_view_iterator_names,
        }
        requested_context = {
            **requested_clean_context,
            "legacy_callable_boundary_names": legacy_callable_boundary_names,
        }

        # Step 1: Prefer recognizing the dedicated lowering form with finally/return.
        if self._try_supports_zero_cost_special_form(
            stmt,
            current_func=current_func,
            visiting=visiting,
            requested_context=requested_context,
        ):
            return True
        if not stmt.except_clauses or stmt.finally_body:
            return False
        if current_func is None:
            return False
        context = self._new_try_callable_context(
            current_func,
            requested_clean_context,
            legacy_callable_boundary_names,
        )
        base_context = context.copy()
        thrown_names = self._try_body_thrown_names(
            stmt,
            current_func=current_func,
            visiting=visiting,
            context=context,
        )
        if not self._try_body_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            context=context,
        ):
            return False
        return self._catch_clauses_support_zero_cost_fast_path(
            stmt,
            base_context=base_context,
            thrown_names=thrown_names,
            current_func=current_func,
            visiting=visiting,
        )

    def _try_supports_zero_cost_special_form(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        *,
        current_func: HirFunction | None,
        visiting: set[int],
        requested_context: dict[str, set[str] | None],
    ) -> bool:
        """Determine whether the dedicated finally/return lowering already covers the current try."""

        if stmt.finally_body:
            if (
                stmt.except_clauses
                and self._try_except_finally_supports_zero_cost_fast_path(
                    stmt,
                    current_func=current_func,
                    visiting=visiting,
                    **requested_context,
                )
            ):
                return True
            if not stmt.except_clauses:
                if self._try_finally_supports_zero_cost_normal_only(
                    stmt, current_func=current_func, visiting=visiting
                ):
                    return True
                if self._try_finally_supports_zero_cost_return_cleanup(
                    stmt,
                    current_func=current_func,
                    visiting=visiting,
                    **requested_context,
                ):
                    return True
                if self._try_finally_supports_zero_cost_loop_exit_cleanup(
                    stmt,
                    current_func=current_func,
                    visiting=visiting,
                    **requested_context,
                ):
                    return True
                if self._try_finally_supports_zero_cost_unwind_cleanup(
                    stmt,
                    current_func=current_func,
                    visiting=visiting,
                ):
                    return True
        if current_func is not None and not self._uses_zero_cost_exceptions(
            current_func
        ):
            return False
        return self._try_except_return_control_flow_supports_zero_cost(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **requested_context,
        )

    def _new_try_callable_context(
        self: ExceptionFinallyHost,
        current_func: HirFunction,
        requested_clean_context: dict[str, set[str] | None],
        legacy_callable_boundary_names: set[str] | None,
    ) -> TryCallableContext:
        """Initialize an isolated try-path callable proof state from the current function."""

        clean_context = self._normalized_clean_callable_context(
            current_func,
            **requested_clean_context,
        )
        return TryCallableContext.from_normalized_context(
            clean_context,
            legacy_callable_boundary_names,
        )
