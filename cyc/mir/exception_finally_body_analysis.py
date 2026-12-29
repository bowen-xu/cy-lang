"""Exception lowering finally_fast_path responsibility slice 7."""

from __future__ import annotations

from collections.abc import Sequence

from cyc.mir.exception_contract import CleanCallableAnalysisContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionFinallyBodyAnalysisMixin"]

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


class ExceptionFinallyBodyAnalysisMixin:
    """Encapsulate zero-cost EH behavior related to finally_fast_path."""

    def _finally_return_statement_supports_zero_cost(
        self: ExceptionFinallyHost,
        statement: HirReturn,
        *,
        allow_calls: bool,
        current_func: HirFunction | None,
        context: CleanCallableAnalysisContext,
    ) -> bool:
        """Check whether calls in a finally return preserve zero-cost boundaries."""

        if not self._stmt_contains_call_expr(statement):
            return True
        if not allow_calls:
            return False
        return self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
            statement,
            current_func=current_func,
            **context,
        )

    def _update_finally_loop_clean_callable_context(
        self: ExceptionFinallyHost,
        stmt: HirFor,
        context: CleanCallableAnalysisContext,
    ) -> None:
        """Merge loop target clean callable proofs into the finally scan context."""

        context["clean_callable_names"].update(
            self._clean_callable_targets_from_list_loop(
                stmt,
                context["clean_callable_list_names"],
                context["clean_callable_tuple_names"],
                context["clean_callable_dict_names"],
            )
        )
        context["clean_callable_names"].update(
            self._clean_callable_targets_from_tuple_loop(
                stmt, context["clean_callable_tuple_names"]
            )
        )
        context["clean_callable_names"].update(
            self._clean_callable_targets_from_dict_view_loop(
                stmt, context["clean_callable_dict_names"]
            )
        )
        context["clean_callable_names"].update(
            self._clean_callable_targets_from_array_loop(
                stmt, context["clean_callable_array_names"]
            )
        )
        context["clean_callable_names"].update(
            self._clean_callable_targets_from_list_iterator_loop(
                stmt, context["clean_callable_list_iterator_names"]
            )
        )
        context["clean_callable_names"].update(
            self._clean_callable_targets_from_set_iterator_loop(
                stmt, context["clean_callable_set_iterator_names"]
            )
        )
        context["clean_callable_names"].update(
            self._clean_callable_targets_from_tuple_iterator_loop(
                stmt,
                context["clean_callable_tuple_names"],
                context["clean_callable_tuple_iterator_names"],
            )
        )
        context["clean_callable_names"].update(
            self._clean_callable_targets_from_array_iterator_loop(
                stmt,
                context["clean_callable_array_names"],
                context["clean_callable_array_iterator_names"],
            )
        )
        context["clean_callable_names"].update(
            self._clean_callable_targets_from_dict_view_iterator_loop(
                stmt,
                context["clean_callable_dict_names"],
                context["clean_callable_dict_view_iterator_names"],
            )
        )

    def _finally_body_supports_zero_cost_cleanup(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        *,
        allow_return: bool = False,
        allow_raise: bool = False,
        allow_loop_exit: bool = False,
        allow_calls: bool = False,
        visiting: set[int] | None = None,
        current_func: HirFunction | None = None,
        allow_nested_non_unwinding_try: bool = False,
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
        if visiting is None:
            visiting = set()
        current_func = current_func or self._current_hir_func
        clean_context = self._normalized_clean_callable_context(
            current_func,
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
        clean_callable_names = clean_context["clean_callable_names"]
        clean_callable_list_names = clean_context["clean_callable_list_names"]
        clean_callable_dict_names = clean_context["clean_callable_dict_names"]
        clean_callable_set_names = clean_context["clean_callable_set_names"]
        clean_callable_tuple_names = clean_context["clean_callable_tuple_names"]
        clean_callable_array_names = clean_context["clean_callable_array_names"]
        clean_callable_list_iterator_names = clean_context[
            "clean_callable_list_iterator_names"
        ]
        clean_callable_set_iterator_names = clean_context[
            "clean_callable_set_iterator_names"
        ]
        clean_callable_tuple_iterator_names = clean_context[
            "clean_callable_tuple_iterator_names"
        ]
        clean_callable_array_iterator_names = clean_context[
            "clean_callable_array_iterator_names"
        ]
        clean_callable_dict_view_iterator_names = clean_context[
            "clean_callable_dict_view_iterator_names"
        ]
        legacy_callable_boundary_names = (
            self._legacy_callable_boundary_param_names(current_func)
            if legacy_callable_boundary_names is None
            else set(legacy_callable_boundary_names)
        )
        def check_statement_calls(statement: HirStatement) -> bool:
            if not self._stmt_contains_call_expr(statement):
                return True
            return (
                allow_calls
                and self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    statement,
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
                )
            )

        def scan_statements(
            statements: Sequence[HirStatement],
            *,
            loop_depth: int,
        ) -> bool:
            for nested in statements:
                if isinstance(nested, (HirFunction, HirClass)):
                    continue
                if isinstance(nested, HirReturn):
                    if not allow_return:
                        return False
                    clean_context["legacy_callable_boundary_names"] = (
                        legacy_callable_boundary_names
                    )
                    if not self._finally_return_statement_supports_zero_cost(
                        nested,
                        allow_calls=allow_calls,
                        current_func=current_func,
                        context=clean_context,
                    ):
                        return False
                    continue
                if isinstance(nested, (HirBreak, HirContinue)):
                    if loop_depth == 0 and not allow_loop_exit:
                        return False
                    continue
                if isinstance(nested, HirRaise):
                    if (
                        not allow_raise
                        or not self._raise_supports_zero_cost_fast_path(
                            nested, visiting=visiting
                        )
                    ):
                        return False
                    continue
                if isinstance(nested, HirTry):
                    if (
                        allow_nested_non_unwinding_try
                        and self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                            nested,
                            current_func,
                            visiting,
                        )
                    ):
                        continue
                    return False
                if isinstance(nested, HirFor):
                    clean_context["legacy_callable_boundary_names"] = (
                        legacy_callable_boundary_names
                    )
                    self._update_finally_loop_clean_callable_context(
                        nested, clean_context
                    )
                    if not scan_statements(nested.body, loop_depth=loop_depth + 1):
                        return False
                    continue
                if isinstance(nested, HirWhile):
                    if not check_statement_calls(nested):
                        return False
                    if not scan_statements(nested.body, loop_depth=loop_depth + 1):
                        return False
                    continue
                if isinstance(nested, HirIf):
                    if not check_statement_calls(nested):
                        return False
                    if not scan_statements(nested.then_body, loop_depth=loop_depth):
                        return False
                    for _, elif_body in nested.elif_clauses:
                        if not scan_statements(elif_body, loop_depth=loop_depth):
                            return False
                    if nested.else_body and not scan_statements(
                        nested.else_body, loop_depth=loop_depth
                    ):
                        return False
                    continue
                if isinstance(nested, HirMatch):
                    if not check_statement_calls(nested):
                        return False
                    for case in nested.cases:
                        if not scan_statements(case.body, loop_depth=loop_depth):
                            return False
                    continue
                if isinstance(
                    nested, HirVarDecl
                ) and not self._var_decl_supports_zero_cost_fast_path(
                    nested,
                    current_func,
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
                ):
                    return False
                if isinstance(
                    nested, HirDel
                ) and not self._del_stmt_supports_zero_cost_fast_path(nested):
                    return False
                if self._stmt_contains_call_expr(nested):
                    if check_statement_calls(nested):
                        continue
                    return False
                self._update_clean_callable_context_from_stmt(
                    nested,
                    clean_callable_names,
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
                )
            return True

        return scan_statements(body, loop_depth=0)
