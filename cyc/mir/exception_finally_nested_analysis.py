"""Responsibility slice 8 of finally_fast_path for exception lowering."""

from __future__ import annotations

from collections.abc import Iterator

from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionFinallyNestedAnalysisMixin"]

from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirWhile,
)


class ExceptionFinallyNestedAnalysisMixin:
    """Encapsulate zero-cost EH behavior for finally_fast_path."""

    def _walk_statements_skipping_supported_nested_try(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        *,
        current_func: HirFunction | None,
        visiting: set[int] | None,
        skip_zero_cost_try_except: bool = False,
    ) -> Iterator[HirStatement]:
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirTry):
                if self._nested_try_can_be_skipped_in_zero_cost_finally_scan(
                    stmt,
                    current_func,
                    visiting,
                ):
                    continue
                if self._nested_try_has_supported_return_control_flow(
                    stmt,
                    current_func,
                    visiting,
                ):
                    continue
                if self._nested_try_has_supported_loop_exit_control_flow(
                    stmt,
                    current_func,
                    visiting,
                ):
                    continue
                if (
                    skip_zero_cost_try_except
                    and not stmt.finally_body
                    and stmt.except_clauses
                    and self._try_supports_zero_cost_fast_path(
                        stmt,
                        current_func=current_func,
                        visiting=visiting,
                    )
                ):
                    continue
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)
            elif isinstance(stmt, HirIf):
                yield from self._walk_statements_skipping_supported_nested_try(
                    stmt.then_body,
                    current_func=current_func,
                    visiting=visiting,
                    skip_zero_cost_try_except=skip_zero_cost_try_except,
                )
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_statements_skipping_supported_nested_try(
                        elif_body,
                        current_func=current_func,
                        visiting=visiting,
                        skip_zero_cost_try_except=skip_zero_cost_try_except,
                    )
                if stmt.else_body:
                    yield from self._walk_statements_skipping_supported_nested_try(
                        stmt.else_body,
                        current_func=current_func,
                        visiting=visiting,
                        skip_zero_cost_try_except=skip_zero_cost_try_except,
                    )
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_statements_skipping_supported_nested_try(
                        case.body,
                        current_func=current_func,
                        visiting=visiting,
                        skip_zero_cost_try_except=skip_zero_cost_try_except,
                    )
            elif isinstance(stmt, (HirWhile, HirFor)):
                yield from self._walk_statements(stmt.body)

    def _nested_try_can_be_skipped_in_zero_cost_finally_scan(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return False
        if any(
            isinstance(nested, (HirReturn, HirBreak, HirContinue))
            for nested in self._walk_statements([stmt])
            if nested is not stmt
        ):
            return False
        return self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting or set(),
        )

    def _nested_try_can_unwind_through_zero_cost_finally_scan(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return False
        if any(
            isinstance(nested, (HirReturn, HirBreak, HirContinue))
            for nested in self._walk_statements([stmt])
            if nested is not stmt
        ):
            return False
        effect = self._try_exception_effect_summary(
            stmt,
            current_func,
            visiting or set(),
        )
        return effect.may_unwind

    def _nested_try_has_supported_return_control_flow(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return False
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if self._try_except_finally_supports_zero_cost_fast_path(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_array_iterator_names=clean_context[
                "clean_callable_array_iterator_names"
            ],
            legacy_callable_boundary_names=clean_context[
                "legacy_callable_boundary_names"
            ],
        ):
            return True
        if self._try_finally_supports_zero_cost_return_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_array_iterator_names=clean_context[
                "clean_callable_array_iterator_names"
            ],
            legacy_callable_boundary_names=clean_context[
                "legacy_callable_boundary_names"
            ],
        ):
            return True
        if not self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting or set(),
        ):
            return False
        saw_return = False
        clean_callable_names = clean_context["clean_callable_names"]
        for nested in self._walk_statements([stmt]):
            if nested is stmt:
                continue
            if isinstance(nested, HirReturn):
                if (
                    self._stmt_contains_call_expr(nested)
                    and not self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                        nested,
                        current_func=current_func,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_context[
                            "clean_callable_list_names"
                        ],
                        clean_callable_dict_names=clean_context[
                            "clean_callable_dict_names"
                        ],
                        clean_callable_set_names=clean_context[
                            "clean_callable_set_names"
                        ],
                        clean_callable_tuple_names=clean_context[
                            "clean_callable_tuple_names"
                        ],
                        clean_callable_array_names=clean_context[
                            "clean_callable_array_names"
                        ],
                        clean_callable_array_iterator_names=clean_context[
                            "clean_callable_array_iterator_names"
                        ],
                        legacy_callable_boundary_names=clean_context[
                            "legacy_callable_boundary_names"
                        ],
                    )
                ):
                    return False
                saw_return = True
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                return False
        return saw_return

    def _nested_try_has_supported_loop_exit_control_flow(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return False
        clean_context = self._clean_callable_context_before_try(stmt, current_func)
        if self._try_finally_supports_zero_cost_loop_exit_cleanup(
            stmt,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_context["clean_callable_names"],
            clean_callable_list_names=clean_context["clean_callable_list_names"],
            clean_callable_dict_names=clean_context["clean_callable_dict_names"],
            clean_callable_set_names=clean_context["clean_callable_set_names"],
            clean_callable_tuple_names=clean_context["clean_callable_tuple_names"],
            clean_callable_array_names=clean_context["clean_callable_array_names"],
            clean_callable_array_iterator_names=clean_context[
                "clean_callable_array_iterator_names"
            ],
            legacy_callable_boundary_names=clean_context[
                "legacy_callable_boundary_names"
            ],
        ):
            return True
        if not self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting or set(),
        ):
            return False
        saw_loop_exit = False
        for nested in self._walk_statements([stmt]):
            if nested is stmt:
                continue
            if isinstance(nested, (HirBreak, HirContinue)):
                saw_loop_exit = True
                continue
            if isinstance(nested, HirReturn):
                return False
        return saw_loop_exit

    def _finally_body_contains_call(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
    ) -> bool:
        return any(
            self._stmt_contains_call_expr(nested)
            for nested in self._walk_statements(body)
        )

    def _finally_body_calls_are_in_zero_cost_exit_statements(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        *,
        current_func: HirFunction | None = None,
    ) -> bool:
        saw_call = False
        clean_callable_names = self._clean_callable_param_names(current_func)
        clean_callable_list_names = self._clean_callable_list_param_names(current_func)
        clean_callable_dict_names = self._clean_callable_dict_param_names(current_func)
        clean_callable_set_names = self._clean_callable_set_param_names(current_func)
        clean_callable_tuple_names = self._clean_callable_tuple_param_names(
            current_func
        )
        for nested in self._walk_statements(body):
            contains_call = self._stmt_contains_call_expr(nested)
            if not contains_call:
                continue
            saw_call = True
            if not isinstance(nested, (HirReturn, HirRaise)):
                return False
            if not self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                nested,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
            ):
                return False
        return saw_call

    def _finally_body_calls_only_zero_cost_no_unwind_functions(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        visiting: set[int] | None = None,
    ) -> bool:
        saw_call = False
        for nested in self._walk_statements(body):
            if not self._stmt_contains_call_expr(nested):
                continue
            saw_call = True
            if not self._stmt_calls_only_zero_cost_no_unwind_functions(
                nested, visiting
            ):
                return False
        return saw_call
