"""Responsibility slice 3 of finally_fast_path for exception lowering."""

from __future__ import annotations

from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionFinallyUnwindAnalysisMixin"]

from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirDel,
    HirFor,
    HirFunction,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext
from cyc.mir.zero_cost_analysis_memo import remembered_analysis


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
            if isinstance(
                nested,
                (
                    HirRaise,
                    HirReturn,
                    HirBreak,
                    HirContinue,
                    HirFor,
                    HirWhile,
                    HirFunction,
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
        finally_body_loop_exits = any(
            isinstance(nested, (HirBreak, HirContinue))
            for nested in self._walk_statements(stmt.finally_body)
        )
        if not self._finally_body_supports_zero_cost_cleanup(
            stmt.finally_body,
            allow_return=finally_body_returns,
            allow_raise=finally_body_raises,
            allow_loop_exit=finally_body_loop_exits,
            allow_calls=True,
            visiting=visiting,
            current_func=current_func,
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
        if (
            self._finally_body_contains_call(stmt.finally_body)
            and not self._finally_body_calls_are_in_zero_cost_exit_statements(
                stmt.finally_body,
                current_func=current_func,
            )
            and self._try_finally_body_can_throw_user_exception(
                stmt, current_func, visiting
            )
            and self._finally_body_always_exits(stmt.finally_body)
            and not self._finally_body_calls_only_zero_cost_no_unwind_functions(
                stmt.finally_body, visiting
            )
        ):
            return False
        saw_unwind_source = False
        for nested in self._walk_statements(stmt.body):
            if nested is stmt:
                continue
            if isinstance(nested, HirRaise):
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
                if self._nested_try_can_unwind_through_zero_cost_finally_scan(
                    nested,
                    current_func,
                    visiting,
                ):
                    saw_unwind_source = True
                    continue
                return False
            if isinstance(
                nested, (HirBreak, HirContinue, HirFor, HirWhile, HirFunction)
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

    def _try_finally_body_can_throw_user_exception(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return True
        if visiting is None:
            visiting = set()
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        thrown_names = self._body_unwind_exception_names_in_zero_cost_context(
            stmt.body,
            current_func,
            visiting,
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
        )
        if thrown_names is None:
            return True
        if any(exact_name in self._class_fields for exact_name in thrown_names):
            return True
        for nested in self._walk_statements(stmt.body):
            if isinstance(nested, HirRaise):
                exact_name = self._zero_cost_raise_exact_exception_name(nested)
                if exact_name in self._class_fields:
                    return True
        return False
