"""Responsibility slice 3 of finally_fast_path for exception lowering."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionFinallyUnwindAnalysisMixin"]

from cyc.hir.nodes import (
    HirBreak,
    HirClass,
    HirContinue,
    HirDel,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext
from cyc.mir.zero_cost_analysis_memo import remembered_analysis


def _statements_have_outer_loop_exit(
    statements: Sequence[HirStatement],
    *,
    loop_depth: int = 0,
) -> bool:
    for statement in statements:
        if isinstance(statement, (HirFunction, HirClass)):
            continue
        if isinstance(statement, (HirBreak, HirContinue)):
            if loop_depth == 0:
                return True
            continue
        if isinstance(statement, (HirFor, HirWhile)):
            if _statements_have_outer_loop_exit(
                statement.body, loop_depth=loop_depth + 1
            ):
                return True
            continue
        if isinstance(statement, HirIf):
            if _statements_have_outer_loop_exit(
                statement.then_body, loop_depth=loop_depth
            ):
                return True
            if any(
                _statements_have_outer_loop_exit(elif_body, loop_depth=loop_depth)
                for _, elif_body in statement.elif_clauses
            ):
                return True
            if statement.else_body and _statements_have_outer_loop_exit(
                statement.else_body, loop_depth=loop_depth
            ):
                return True
            continue
        if isinstance(statement, HirMatch):
            if any(
                _statements_have_outer_loop_exit(case.body, loop_depth=loop_depth)
                for case in statement.cases
            ):
                return True
            continue
        if isinstance(statement, HirTry):
            if _statements_have_outer_loop_exit(
                statement.body, loop_depth=loop_depth
            ):
                return True
            if any(
                _statements_have_outer_loop_exit(except_body, loop_depth=loop_depth)
                for _, _, except_body in statement.except_clauses
            ):
                return True
            if _statements_have_outer_loop_exit(
                statement.finally_body, loop_depth=loop_depth
            ):
                return True
    return False


def _walk_statements_stopping_at_try(
    statements: Sequence[HirStatement],
) -> Iterator[HirStatement]:
    for statement in statements:
        yield statement
        if isinstance(statement, HirIf):
            yield from _walk_statements_stopping_at_try(statement.then_body)
            for _, elif_body in statement.elif_clauses:
                yield from _walk_statements_stopping_at_try(elif_body)
            if statement.else_body:
                yield from _walk_statements_stopping_at_try(statement.else_body)
        elif isinstance(statement, HirMatch):
            for case in statement.cases:
                yield from _walk_statements_stopping_at_try(case.body)
        elif isinstance(statement, (HirWhile, HirFor)):
            yield from _walk_statements_stopping_at_try(statement.body)


class ExceptionFinallyUnwindAnalysisMixin:
    """Encapsulate zero-cost EH behavior for finally_fast_path."""

    def _try_finally_normal_only_try_body_supports_zero_cost(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        current_func: HirFunction | None,
        visiting: set[int] | None,
        clean_context: CleanCallableAnalysisContext | None = None,
    ) -> bool:
        if current_func is None:
            return False
        if clean_context is None:
            clean_context = self._clean_callable_context_for_function(current_func)
        for nested in self._walk_statements_skipping_supported_nested_try(
            body,
            current_func=current_func,
            visiting=visiting,
        ):
            if isinstance(nested, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested,
                    current_func,
                    visiting,
                ):
                    continue
                return False
            if isinstance(nested, HirFunction):
                continue
            if isinstance(
                nested,
                (
                    HirRaise,
                    HirReturn,
                    HirBreak,
                    HirContinue,
                    HirFor,
                    HirWhile,
                ),
            ):
                return False
            if isinstance(
                nested, HirVarDecl
            ) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context[
                    "clean_callable_list_iterator_names"
                ],
                clean_callable_set_iterator_names=clean_context[
                    "clean_callable_set_iterator_names"
                ],
                clean_callable_tuple_iterator_names=clean_context[
                    "clean_callable_tuple_iterator_names"
                ],
                clean_callable_dict_view_iterator_names=clean_context[
                    "clean_callable_dict_view_iterator_names"
                ],
                legacy_callable_boundary_names=clean_context[
                    "legacy_callable_boundary_names"
                ],
            ):
                return False
            if isinstance(
                nested, HirDel
            ) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False
            if self._stmt_calls_explicit_exception_abi_function(
                nested,
                current_func,
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context[
                    "clean_callable_list_iterator_names"
                ],
                clean_callable_set_iterator_names=clean_context[
                    "clean_callable_set_iterator_names"
                ],
                clean_callable_tuple_iterator_names=clean_context[
                    "clean_callable_tuple_iterator_names"
                ],
                clean_callable_dict_view_iterator_names=clean_context[
                    "clean_callable_dict_view_iterator_names"
                ],
                legacy_callable_boundary_names=clean_context[
                    "legacy_callable_boundary_names"
                ],
            ):
                return False
            if self._stmt_contains_call_expr(
                nested
            ) and not self._stmt_calls_only_zero_cost_no_unwind_functions(
                nested, visiting
            ):
                return False
        return True

    @remembered_analysis
    def _try_finally_supports_zero_cost_unwind_cleanup(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
    ) -> bool:
        current_func = current_func or self._current_hir_func
        if current_func is None:
            return False
        if not self._uses_zero_cost_exceptions(current_func):
            return False
        if stmt.except_clauses or not stmt.finally_body:
            return False
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        finally_body_raises = any(
            isinstance(nested, HirRaise)
            for nested in self._walk_statements(stmt.finally_body)
        )
        finally_body_returns = any(
            isinstance(nested, HirReturn)
            for nested in self._walk_statements(stmt.finally_body)
        )
        finally_body_loop_exits = _statements_have_outer_loop_exit(stmt.finally_body)
        if not self._finally_body_supports_zero_cost_cleanup(
            stmt.finally_body,
            allow_return=finally_body_returns,
            allow_raise=finally_body_raises,
            allow_loop_exit=finally_body_loop_exits,
            allow_calls=True,
            visiting=visiting,
            current_func=current_func,
            allow_nested_non_unwinding_try=True,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_list_iterator_names=clean_context[
                "clean_callable_list_iterator_names"
            ],
            clean_callable_set_iterator_names=clean_context[
                "clean_callable_set_iterator_names"
            ],
            clean_callable_tuple_iterator_names=clean_context[
                "clean_callable_tuple_iterator_names"
            ],
            clean_callable_array_iterator_names=clean_context[
                "clean_callable_array_iterator_names"
            ],
            clean_callable_dict_view_iterator_names=clean_context[
                "clean_callable_dict_view_iterator_names"
            ],
            legacy_callable_boundary_names=clean_context[
                "legacy_callable_boundary_names"
            ],
        ):
            return False
        # A bare raise inside a nested ``try`` lets the exception go on that a handler of
        # that ``try`` caught. The checks of the nested ``try`` cover it; the block itself
        # may not hold one.
        bare_raises_of_nested_tries = {
            id(inside)
            for nested_try in self._walk_statements(stmt.body)
            if isinstance(nested_try, HirTry)
            for inside in self._walk_statements([nested_try])
            if isinstance(inside, HirRaise) and inside.expr is None
        }
        saw_unwind_source = False
        for nested in _walk_statements_stopping_at_try(stmt.body):
            if isinstance(nested, HirRaise):
                if id(nested) in bare_raises_of_nested_tries:
                    continue
                if not self._raise_supports_zero_cost_fast_path(
                    nested, visiting=visiting
                ):
                    return False
                saw_unwind_source = True
                continue
            if isinstance(nested, HirReturn):
                return False
            if isinstance(nested, HirTry):
                if self._try_finally_supports_zero_cost_normal_only(
                    nested,
                    current_func=current_func,
                    visiting=visiting,
                ):
                    continue
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    nested,
                    current_func,
                    visiting,
                ):
                    continue
                if (
                    self._try_supports_zero_cost_fast_path(
                        nested,
                        current_func=current_func,
                        visiting=visiting,
                    )
                    and self._nested_try_can_unwind_through_zero_cost_finally_scan(
                        nested,
                        current_func,
                        visiting,
                    )
                ):
                    saw_unwind_source = True
                    continue
                return False
            if isinstance(nested, HirFunction):
                continue
            if isinstance(
                nested, (HirBreak, HirContinue, HirFor, HirWhile)
            ):
                return False
            if isinstance(
                nested, HirVarDecl
            ) and not self._var_decl_supports_zero_cost_fast_path(
                nested,
                current_func,
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context[
                    "clean_callable_list_iterator_names"
                ],
                clean_callable_set_iterator_names=clean_context[
                    "clean_callable_set_iterator_names"
                ],
                clean_callable_tuple_iterator_names=clean_context[
                    "clean_callable_tuple_iterator_names"
                ],
                clean_callable_dict_view_iterator_names=clean_context[
                    "clean_callable_dict_view_iterator_names"
                ],
                legacy_callable_boundary_names=clean_context[
                    "legacy_callable_boundary_names"
                ],
            ):
                return False
            if isinstance(
                nested, HirDel
            ) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                return False
            if self._stmt_calls_explicit_exception_abi_function(
                nested,
                current_func,
                clean_callable_names=clean_context["clean_callable_names"],
                clean_callable_list_names=clean_context["clean_callable_list_names"],
                clean_callable_dict_names=clean_context["clean_callable_dict_names"],
                clean_callable_set_names=clean_context["clean_callable_set_names"],
                clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
                clean_callable_list_iterator_names=clean_context[
                    "clean_callable_list_iterator_names"
                ],
                clean_callable_set_iterator_names=clean_context[
                    "clean_callable_set_iterator_names"
                ],
                clean_callable_tuple_iterator_names=clean_context[
                    "clean_callable_tuple_iterator_names"
                ],
                clean_callable_dict_view_iterator_names=clean_context[
                    "clean_callable_dict_view_iterator_names"
                ],
                legacy_callable_boundary_names=clean_context[
                    "legacy_callable_boundary_names"
                ],
            ):
                return False
            if self._stmt_contains_call_expr(nested):
                saw_unwind_source = True
        return saw_unwind_source
