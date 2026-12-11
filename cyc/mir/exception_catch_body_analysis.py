"""Responsibility slice 5 of try_fast_path for exception lowering."""

from __future__ import annotations

from cyc.hir.nodes import HirFor, HirFunction, HirIf, HirMatch, HirStatement, HirWhile
from cyc.mir.exception_catch_loop_targets import register_catch_loop_targets
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_finally_host import ExceptionFinallyHost

__all__: list[str] = ["ExceptionCatchBodyAnalysisMixin"]


def _catch_stmt_options(
    host: ExceptionFinallyHost,
    statement: HirStatement,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """Check a catch statement using a unified callable context."""

    return host._zero_cost_catch_stmt_supports_fast_path(
        statement,
        caught_name=caught_name,
        as_name=as_name,
        body=body,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        **context.as_mutable_support_kwargs(),
    )


def _catch_loop_supports(
    host: ExceptionFinallyHost,
    statement: HirStatement,
    *,
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """Verify a loop catch branch and isolate its callable proof state."""

    if isinstance(statement, HirFor):
        register_catch_loop_targets(host, statement, context)
    if isinstance(statement, (HirFor, HirWhile)):
        return _catch_branch_body_supports(
            host,
            statement.body,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=context.copy(),
        )
    return True


def _catch_branch_body_supports(
    host: ExceptionFinallyHost,
    body: list[HirStatement],
    *,
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """Reuse catch body analysis along a single branch path."""

    return host._zero_cost_catch_body_supports_fast_path(
        body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        **context.as_mutable_support_kwargs(),
    )


def _catch_conditional_supports(
    host: ExceptionFinallyHost,
    statement: HirIf,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """Analyze each path of an if statement and merge proofs that hold across all continuations."""

    if not _catch_stmt_options(
        host,
        statement,
        body=body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        context=context,
    ):
        return False
    branch_bodies = [statement.then_body]
    branch_bodies.extend(elif_body for _, elif_body in statement.elif_clauses)
    if statement.else_body:
        branch_bodies.append(statement.else_body)
    branch_contexts: list[TryCallableContext] = []
    for branch_body in branch_bodies:
        branch_context = context.copy()
        if not _catch_branch_body_supports(
            host,
            branch_body,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=branch_context,
        ):
            return False
        branch_contexts.append(branch_context)
    if not statement.else_body:
        branch_contexts.append(context.copy())
    context.retain_common_proofs(branch_contexts)
    return True


def _catch_match_supports(
    host: ExceptionFinallyHost,
    statement: HirMatch,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """Analyze each match case without leaking intra-case proofs past the match."""

    if not _catch_stmt_options(
        host,
        statement,
        body=body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        context=context,
    ):
        return False
    for case in statement.cases:
        if not _catch_branch_body_supports(
            host,
            case.body,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=context.copy(),
        ):
            return False
    return True


def _catch_statement_supports(
    host: ExceptionFinallyHost,
    statement: HirStatement,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """Process general statements in a catch body and advance named proofs."""

    if not _catch_stmt_options(
        host,
        statement,
        body=body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        context=context,
    ):
        return False
    host._update_clean_callable_context_from_stmt(
        statement,
        context.clean_callable_names,
        clean_callable_list_names=context.clean_callable_list_names,
        clean_callable_dict_names=context.clean_callable_dict_names,
        clean_callable_set_names=context.clean_callable_set_names,
        clean_callable_tuple_names=context.clean_callable_tuple_names,
        clean_callable_array_names=context.clean_callable_array_names,
        clean_callable_list_iterator_names=context.clean_callable_list_iterator_names,
        clean_callable_set_iterator_names=context.clean_callable_set_iterator_names,
        clean_callable_tuple_iterator_names=context.clean_callable_tuple_iterator_names,
        clean_callable_array_iterator_names=context.clean_callable_array_iterator_names,
        clean_callable_dict_view_iterator_names=(
            context.clean_callable_dict_view_iterator_names
        ),
    )
    host._update_legacy_callable_boundary_context_from_stmt(
        statement,
        context.legacy_callable_boundary_names,
    )
    return True


def _catch_nested_statement_supports(
    host: ExceptionFinallyHost,
    nested: HirStatement,
    *,
    body: list[HirStatement],
    caught_name: str | None,
    as_name: str | None,
    thrown_names: set[str] | None,
    record_view_aliases: set[str],
    current_func: HirFunction | None,
    visiting: set[int],
    context: TryCallableContext,
) -> bool:
    """Dispatch a nested statement in a catch body by syntactic construct."""

    if isinstance(nested, (HirFor, HirWhile)):
        return _catch_loop_supports(
            host,
            nested,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=context.copy(),
        )
    if isinstance(nested, HirIf):
        return _catch_conditional_supports(
            host,
            nested,
            body=body,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=context,
        )
    if isinstance(nested, HirMatch):
        return _catch_match_supports(
            host,
            nested,
            body=body,
            caught_name=caught_name,
            as_name=as_name,
            thrown_names=thrown_names,
            record_view_aliases=record_view_aliases,
            current_func=current_func,
            visiting=visiting,
            context=context,
        )
    return _catch_statement_supports(
        host,
        nested,
        body=body,
        caught_name=caught_name,
        as_name=as_name,
        thrown_names=thrown_names,
        record_view_aliases=record_view_aliases,
        current_func=current_func,
        visiting=visiting,
        context=context,
    )


class ExceptionCatchBodyAnalysisMixin:
    """Encapsulate zero-cost EH behavior related to try_fast_path."""

    @staticmethod
    def _new_catch_callable_context(
        *,
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None,
    ) -> TryCallableContext:
        """Build an independently advanceable callable proof context from catch entry parameters."""

        return TryCallableContext(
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
            legacy_callable_boundary_names=(
                legacy_callable_boundary_names
                if legacy_callable_boundary_names is not None
                else set()
            ),
        )

    def _zero_cost_catch_body_supports_fast_path(
        self: ExceptionFinallyHost,
        body: list[HirStatement],
        *,
        caught_name: str | None,
        as_name: str | None,
        thrown_names: set[str] | None,
        record_view_aliases: set[str],
        current_func: HirFunction | None,
        visiting: set[int],
        clean_callable_names: set[str],
        clean_callable_list_names: set[str],
        clean_callable_dict_names: set[str],
        clean_callable_set_names: set[str],
        clean_callable_tuple_names: set[str],
        clean_callable_array_names: set[str],
        clean_callable_list_iterator_names: set[str],
        clean_callable_set_iterator_names: set[str],
        clean_callable_tuple_iterator_names: set[str],
        clean_callable_array_iterator_names: set[str],
        clean_callable_dict_view_iterator_names: set[str],
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        context = self._new_catch_callable_context(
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
        for nested in body:
            if not _catch_nested_statement_supports(
                self,
                nested,
                body=body,
                caught_name=caught_name,
                as_name=as_name,
                thrown_names=thrown_names,
                record_view_aliases=record_view_aliases,
                current_func=current_func,
                visiting=visiting,
                context=context,
            ):
                return False
        return True
