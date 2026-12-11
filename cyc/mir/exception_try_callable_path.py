"""Locate pre-try callable storage path state along HIR control flow."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirStatement,
    HirTry,
    HirWhile,
)
from cyc.mir.exception_contract import TryCallableContext
from cyc.mir.exception_flow_host import ExceptionFlowHost

__all__: list[str] = ["find_try_callable_context_in_body"]


def find_try_callable_context_in_body(
    host: ExceptionFlowHost,
    body: list[HirStatement],
    target: HirTry,
    context: TryCallableContext,
    current_function: HirFunction | None,
) -> TryCallableContext | None:
    """Locate the target try along control-flow constructs and return the path state before entering it.

    Branches and loops are explored using context copies; only when the target path
    is missed are the current statement's storage facts merged back into the outer
    path. This avoids erroneously propagating proofs from other branches to the
    target try.

    Args:
        host: Exception analysis host providing statement-level callable storage updates.
        body: HIR statement sequence to scan.
        target: Target try statement to locate.
        context: Path facts upon entering the current statement sequence.
        current_function: Current HIR function used to resolve assignment target types.

    Returns:
        Entry state for the target try, or ``None`` if the target is not found in
        the current sequence.
    """
    for statement in body:
        if statement is target:
            return context
        if isinstance(statement, HirIf):
            found = find_try_callable_context_in_body(
                host, statement.then_body, target, context.copy(), current_function
            )
            if found is not None:
                return found
            for _, elif_body in statement.elif_clauses:
                found = find_try_callable_context_in_body(
                    host, elif_body, target, context.copy(), current_function
                )
                if found is not None:
                    return found
            if statement.else_body:
                found = find_try_callable_context_in_body(
                    host, statement.else_body, target, context.copy(), current_function
                )
                if found is not None:
                    return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirMatch):
            for case in statement.cases:
                found = find_try_callable_context_in_body(
                    host, case.body, target, context.copy(), current_function
                )
                if found is not None:
                    return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirFor):
            loop_context = context.copy()
            host._update_try_callable_context_for_stmt(
                statement, loop_context, current_function
            )
            found = find_try_callable_context_in_body(
                host, statement.body, target, loop_context, current_function
            )
            if found is not None:
                return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirWhile):
            found = find_try_callable_context_in_body(
                host, statement.body, target, context.copy(), current_function
            )
            if found is not None:
                return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirTry):
            found = find_try_callable_context_in_body(
                host, statement.body, target, context.copy(), current_function
            )
            if found is not None:
                return found
            for _, _, except_body in statement.except_clauses:
                found = find_try_callable_context_in_body(
                    host, except_body, target, context.copy(), current_function
                )
                if found is not None:
                    return found
            found = find_try_callable_context_in_body(
                host, statement.finally_body, target, context.copy(), current_function
            )
            if found is not None:
                return found
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        host._update_try_callable_context_for_stmt(statement, context, current_function)
    return None
