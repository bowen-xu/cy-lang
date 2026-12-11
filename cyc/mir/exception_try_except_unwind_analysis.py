"""Determine whether try/except may propagate exceptions outward in a zero-cost context."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirFor,
    HirFunction,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_flow_contract import ExceptionUnwindAnalysisState
from cyc.mir.exception_unwind_host import ExceptionUnwindHost

__all__: list[str] = ["ExceptionTryExceptUnwindAnalysisMixin"]


def _try_statement_call_may_unwind(
    host: ExceptionUnwindHost,
    statement: HirStatement,
    owner: HirTry,
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
    context: TryCallableContext,
) -> bool:
    """Determine whether calls in a single try body statement may unwind outward."""

    if host._statement_dynamic_call_effect_summary(
        statement,
        clean_callable_names=context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=(
            context.clean_callable_tuple_iterator_names
        ),
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
        legacy_callable_boundary_names=context.legacy_callable_boundary_names,
        allow_clean_vref_dispatch=True,
    ).dynamic_call_boundary:
        return True
    if host._stmt_calls_explicit_exception_abi_function(
        statement,
        current_func,
        clean_callable_names=context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=(
            context.clean_callable_tuple_iterator_names
        ),
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
        legacy_callable_boundary_names=context.legacy_callable_boundary_names,
    ) and not host._stmt_call_unwinds_are_caught_by_except_clauses(
        statement,
        owner.except_clauses,
        visiting,
        current_func=current_func,
        **context.as_mutable_support_kwargs(),
    ):
        return True
    return (
        host._stmt_contains_call_expr(statement)
        and not host._stmt_calls_only_zero_cost_no_unwind_functions(statement, visiting)
        and not host._stmt_call_unwinds_are_caught_by_except_clauses(
            statement,
            owner.except_clauses,
            visiting,
            current_func=current_func,
            clean_callable_names=context.clean_callable_names,
            clean_callable_list_names=context.clean_callable_list_names,
            clean_callable_dict_names=context.clean_callable_dict_names,
            clean_callable_set_names=context.clean_callable_set_names,
            clean_callable_tuple_names=context.clean_callable_tuple_names,
            clean_callable_array_names=context.clean_callable_array_names,
            clean_callable_list_iterator_names=(
                context.clean_callable_list_iterator_names
            ),
            clean_callable_set_iterator_names=(
                context.clean_callable_set_iterator_names
            ),
            clean_callable_tuple_iterator_names=(
                context.clean_callable_tuple_iterator_names
            ),
            clean_callable_array_iterator_names=(
                context.clean_callable_array_iterator_names
            ),
            clean_callable_dict_view_iterator_names=(
                context.clean_callable_dict_view_iterator_names
            ),
        )
    )


def _try_body_statement_may_unwind(
    host: ExceptionUnwindHost,
    statement: HirStatement,
    owner: HirTry,
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
    context: TryCallableContext,
) -> bool:
    """Determine whether a single statement in the try body may escape the current catch."""

    if statement is owner:
        return False
    if isinstance(statement, HirRaise):
        return not host._raise_supports_zero_cost_fast_path(
            statement,
            visiting=visiting,
            current_func=current_func,
            **context.as_mutable_support_kwargs(),
        ) or not host._raise_is_caught_by_except_clauses(
            statement,
            owner.except_clauses,
        )
    if isinstance(statement, HirReturn | HirBreak | HirContinue):
        return False
    if isinstance(statement, HirTry):
        return not host._nested_try_unwinds_are_caught_by_except_clauses(
            statement,
            owner.except_clauses,
            current_func,
            visiting,
        )
    if isinstance(statement, HirFor | HirWhile | HirFunction):
        return True
    if isinstance(
        statement,
        HirVarDecl,
    ) and not host._local_var_decl_supports_zero_cost_fast_path(
        statement,
        current_func,
        **context.as_mutable_support_kwargs(),
    ):
        return True
    if _try_statement_call_may_unwind(
        host,
        statement,
        owner,
        current_func,
        visiting,
        context,
    ):
        return True
    host._update_clean_callable_context_from_stmt(
        statement,
        context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=context.clean_callable_tuple_iterator_names,
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
    )
    return False


def _try_body_may_unwind(
    host: ExceptionUnwindHost,
    statement: HirTry,
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
    context: TryCallableContext,
) -> bool:
    """Scan the try body in source order and advance callable proofs."""

    return any(
        _try_body_statement_may_unwind(
            host,
            nested,
            statement,
            current_func,
            visiting,
            context,
        )
        for nested in host._walk_try_body_statements_skipping_caught_nested_try(
            statement.body,
            statement.except_clauses,
            current_func,
            visiting,
        )
    )


def _catch_statement_call_may_unwind(
    host: ExceptionUnwindHost,
    statement: HirStatement,
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
    context: TryCallableContext,
) -> bool:
    """Determine whether calls in a single catch body statement may unwind."""

    if host._statement_dynamic_call_effect_summary(
        statement,
        clean_callable_names=context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=(
            context.clean_callable_tuple_iterator_names
        ),
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
        legacy_callable_boundary_names=context.legacy_callable_boundary_names,
        allow_clean_vref_dispatch=True,
    ).dynamic_call_boundary:
        return True
    if host._stmt_calls_explicit_exception_abi_function(
        statement,
        current_func,
        clean_callable_names=context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=(
            context.clean_callable_tuple_iterator_names
        ),
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
        legacy_callable_boundary_names=context.legacy_callable_boundary_names,
    ):
        return True
    return host._stmt_contains_call_expr(
        statement
    ) and not host._stmt_calls_only_zero_cost_no_unwind_functions(statement, visiting)


def _catch_statement_may_unwind(
    host: ExceptionUnwindHost,
    statement: HirStatement,
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
    context: TryCallableContext,
) -> bool:
    """Determine whether a single statement in a catch body may unwind outward."""

    if isinstance(statement, HirReturn):
        return False
    if isinstance(statement, HirRaise):
        return True
    if isinstance(statement, HirTry):
        return not host._nested_try_does_not_unwind_in_zero_cost_context(
            statement,
            current_func,
            visiting,
        )
    if isinstance(statement, HirBreak | HirContinue | HirFor | HirWhile | HirFunction):
        return True
    if isinstance(
        statement,
        HirVarDecl,
    ) and not host._var_decl_supports_zero_cost_fast_path(
        statement,
        current_func,
        clean_callable_names=context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=(
            context.clean_callable_tuple_iterator_names
        ),
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
        legacy_callable_boundary_names=context.legacy_callable_boundary_names,
    ):
        return True
    if _catch_statement_call_may_unwind(
        host,
        statement,
        current_func,
        visiting,
        context,
    ):
        return True
    host._update_clean_callable_context_from_stmt(
        statement,
        context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=context.clean_callable_tuple_iterator_names,
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
    )
    return False


def _catch_body_may_unwind(
    host: ExceptionUnwindHost,
    body: list[HirStatement],
    current_func: HirFunction,
    visiting: ExceptionUnwindAnalysisState | set[int],
    context: TryCallableContext,
) -> bool:
    """Scan a catch body and advance callable proofs for that branch."""

    return any(
        _catch_statement_may_unwind(
            host,
            nested,
            current_func,
            visiting,
            context,
        )
        for nested in host._walk_statements_skipping_supported_nested_try(
            body,
            current_func=current_func,
            visiting=visiting,
        )
    )


class ExceptionTryExceptUnwindAnalysisMixin:
    """Determine whether the try/except body and catch bodies may unwind outward."""

    def _try_except_may_unwind_in_zero_cost_context(
        self: ExceptionUnwindHost,
        stmt: HirTry,
        current_func: HirFunction,
        visiting: ExceptionUnwindAnalysisState | set[int],
    ) -> bool:
        if stmt.finally_body:
            return True
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if not stmt.except_clauses or not self._try_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            **clean_context,
        ):
            return True
        base_context = TryCallableContext.from_normalized_context(clean_context, None)
        if _try_body_may_unwind(
            self,
            stmt,
            current_func,
            visiting,
            base_context.copy(),
        ):
            return True
        return any(
            _catch_body_may_unwind(
                self,
                except_body,
                current_func,
                visiting,
                base_context.copy(),
            )
            for _, _, except_body in stmt.except_clauses
        )
