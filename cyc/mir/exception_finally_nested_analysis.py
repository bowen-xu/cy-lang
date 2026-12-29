"""Responsibility slice 8 of finally_fast_path for exception lowering."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from cyc.hir.nodes import (
    HirBreak,
    HirContinue,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirReturn,
    HirStatement,
    HirTry,
    HirWhile,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionFinallyNestedAnalysisMixin"]


@dataclass(frozen=True, slots=True)
class _TrySubtreeExitSummary:
    """Summarize nonlocal control-flow exits inside one ``HirTry`` subtree.

    Attributes:
        statement: Retained ``HirTry`` node so its object identity cannot be reused.
        return_statements: All ``HirReturn`` nodes inside ``statement`` outside nested functions.
        has_loop_exit: Whether any ``HirBreak`` or ``HirContinue`` exists inside ``statement``.
    """

    statement: HirTry
    return_statements: tuple[HirReturn, ...]
    has_loop_exit: bool


def _iter_statements_linear(body: Sequence[HirStatement]) -> Iterator[HirStatement]:
    """Traverse statements in preorder with an explicit stack instead of nested generators."""

    stack: list[HirStatement] = list(reversed(body))
    while stack:
        stmt = stack.pop()
        yield stmt
        if isinstance(stmt, HirIf):
            if stmt.else_body:
                stack.extend(reversed(stmt.else_body))
            for _, elif_body in reversed(stmt.elif_clauses):
                stack.extend(reversed(elif_body))
            stack.extend(reversed(stmt.then_body))
        elif isinstance(stmt, HirMatch):
            for case in reversed(stmt.cases):
                stack.extend(reversed(case.body))
        elif isinstance(stmt, (HirWhile, HirFor)):
            stack.extend(reversed(stmt.body))
        elif isinstance(stmt, HirTry):
            stack.extend(reversed(stmt.finally_body))
            for _, _, except_body in reversed(stmt.except_clauses):
                stack.extend(reversed(except_body))
            stack.extend(reversed(stmt.body))


def _collect_direct_sub_bodies(stmt: HirTry) -> list[Sequence[HirStatement]]:
    """Return immediate statement sequences belonging to ``stmt``."""

    sub_bodies: list[Sequence[HirStatement]] = [stmt.body]
    for _, _, except_body in stmt.except_clauses:
        sub_bodies.append(except_body)
    if stmt.finally_body:
        sub_bodies.append(stmt.finally_body)
    return sub_bodies


def _try_subtree_exit_summary(
    host: ExceptionFinallyHost,
    stmt: HirTry,
) -> _TrySubtreeExitSummary:
    """Compute and memoize return/loop-exit facts for ``stmt`` bottom-up in O(subtree) once."""

    owner: object = host
    summaries: dict[int, _TrySubtreeExitSummary] | None = None
    if isinstance(owner, ExceptionFinallyNestedAnalysisMixin):
        summaries = owner.ensure_try_exit_summaries()
        cached = summaries.get(id(stmt))
        if cached is not None and cached.statement is stmt:
            return cached

    returns: list[HirReturn] = []
    has_loop_exit = False
    # Explore compound statements with an explicit stack while delegating nested
    # ``HirTry`` children to their own memoized summaries so nested tries are O(d) total.
    stack: list[HirStatement] = []
    for sub_body in reversed(_collect_direct_sub_bodies(stmt)):
        stack.extend(reversed(sub_body))
    while stack:
        nested = stack.pop()
        if isinstance(nested, HirTry):
            child_summary = _try_subtree_exit_summary(host, nested)
            if child_summary.return_statements:
                returns.extend(child_summary.return_statements)
            if child_summary.has_loop_exit:
                has_loop_exit = True
            continue
        if isinstance(nested, HirReturn):
            returns.append(nested)
            continue
        if isinstance(nested, (HirBreak, HirContinue)):
            has_loop_exit = True
            continue
        if isinstance(nested, HirIf):
            if nested.else_body:
                stack.extend(reversed(nested.else_body))
            for _, elif_body in reversed(nested.elif_clauses):
                stack.extend(reversed(elif_body))
            stack.extend(reversed(nested.then_body))
        elif isinstance(nested, HirMatch):
            for case in reversed(nested.cases):
                stack.extend(reversed(case.body))
        elif isinstance(nested, (HirWhile, HirFor)):
            stack.extend(reversed(nested.body))

    summary = _TrySubtreeExitSummary(
        statement=stmt,
        return_statements=tuple(returns),
        has_loop_exit=has_loop_exit,
    )
    if summaries is not None:
        summaries[id(stmt)] = summary
    return summary


class ExceptionFinallyNestedAnalysisMixin:
    """Encapsulate zero-cost EH behavior for finally_fast_path."""

    _try_exit_summaries: dict[int, _TrySubtreeExitSummary] | None = None

    def ensure_try_exit_summaries(self) -> dict[int, _TrySubtreeExitSummary]:
        """Return the instance-owned ``HirTry`` control-flow exit summary table."""

        summaries = self._try_exit_summaries
        if summaries is None:
            summaries = {}
            self._try_exit_summaries = summaries
        return summaries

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
                yield from _iter_statements_linear(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from _iter_statements_linear(except_body)
                yield from _iter_statements_linear(stmt.finally_body)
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
                yield from _iter_statements_linear(stmt.body)

    def _nested_try_can_be_skipped_in_zero_cost_finally_scan(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return False
        summary = _try_subtree_exit_summary(self, stmt)
        if summary.return_statements or summary.has_loop_exit:
            return False
        return self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting if visiting is not None else set(),
        )

    def _nested_try_can_unwind_through_zero_cost_finally_scan(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return False
        summary = _try_subtree_exit_summary(self, stmt)
        if summary.return_statements or summary.has_loop_exit:
            return False
        effect = self._try_exception_effect_summary(
            stmt,
            current_func,
            visiting if visiting is not None else set(),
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
        clean_context: CleanCallableAnalysisContext | None = None
        if stmt.finally_body:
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
        summary = _try_subtree_exit_summary(self, stmt)
        if summary.has_loop_exit or not summary.return_statements:
            return False
        if not self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting if visiting is not None else set(),
        ):
            return False
        for return_stmt in summary.return_statements:
            if self._stmt_contains_call_expr(return_stmt):
                if clean_context is None:
                    clean_context = self._clean_callable_context_before_try(
                        stmt, current_func
                    )
                if not self._stmt_calls_only_zero_cost_direct_or_clean_callable_functions(
                    return_stmt,
                    current_func=current_func,
                    clean_callable_names=clean_context["clean_callable_names"],
                    clean_callable_list_names=clean_context[
                        "clean_callable_list_names"
                    ],
                    clean_callable_dict_names=clean_context[
                        "clean_callable_dict_names"
                    ],
                    clean_callable_set_names=clean_context["clean_callable_set_names"],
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
                ):
                    return False
        return True

    def _nested_try_has_supported_loop_exit_control_flow(
        self: ExceptionFinallyHost,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None,
    ) -> bool:
        if current_func is None:
            return False
        if stmt.finally_body and not stmt.except_clauses:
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
        summary = _try_subtree_exit_summary(self, stmt)
        if summary.return_statements or not summary.has_loop_exit:
            return False
        return self._nested_try_does_not_unwind_in_zero_cost_context(
            stmt,
            current_func,
            visiting if visiting is not None else set(),
        )

    def _finally_body_contains_call(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
    ) -> bool:
        return any(
            self._stmt_contains_call_expr(nested)
            for nested in _iter_statements_linear(body)
        )

    def _finally_body_calls_only_zero_cost_no_unwind_functions(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        visiting: set[int] | None = None,
    ) -> bool:
        saw_call = False
        for nested in _iter_statements_linear(body):
            if not self._stmt_contains_call_expr(nested):
                continue
            saw_call = True
            if not self._stmt_calls_only_zero_cost_no_unwind_functions(
                nested, visiting
            ):
                return False
        return saw_call
