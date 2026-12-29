"""Locate and index pre-try callable storage path state along HIR control flow."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.hir.nodes import (
    HirAssign,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirStatement,
    HirTry,
    HirVarDecl,
    HirWhile,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext, TryCallableContext
from cyc.mir.exception_flow_host import ExceptionFlowHost

__all__: list[str] = [
    "FunctionTryCallableContextIndex",
    "find_try_callable_context_in_body",
    "index_try_callable_contexts_in_body",
]


@dataclass(frozen=True, slots=True)
class FunctionTryCallableContextIndex:
    """Store immutable pre-try callable proof snapshots for one HIR function body.

    Attributes:
        function: Indexed HIR function retained so its object identity cannot be reused.
        function_shape: Counts of ``(params, captured_vars, captured_by_ref, body)``
            when the index was built.
        entries: Mapping from ``id(try_stmt)`` to ``(try_stmt, pre_try_snapshot)``.
        fallback_context: Post-body path state returned when a synthetic ``HirTry``
            (such as a desugared ``try/except/finally``) is not present in ``function.body``.
    """

    function: HirFunction
    function_shape: tuple[int, int, int, int]
    entries: dict[int, tuple[HirTry, TryCallableContext]]
    fallback_context: TryCallableContext

    def matches_function(self, candidate: HirFunction) -> bool:
        """Report whether this index matches ``candidate`` and its declaration counts."""

        return self.function is candidate and self.function_shape == (
            len(candidate.params),
            len(candidate.captured_vars),
            len(candidate.captured_by_ref),
            len(candidate.body),
        )

    def context_before(self, target: HirTry) -> CleanCallableAnalysisContext:
        """Return fresh mutable callable proof sets for ``target``."""

        entry = self.entries.get(id(target))
        if entry is not None and entry[0] is target:
            return entry[1].as_support_kwargs()
        return self.fallback_context.as_support_kwargs()


def find_try_callable_context_in_body(
    host: ExceptionFlowHost,
    body: list[HirStatement],
    target: HirTry,
    context: TryCallableContext,
    current_function: HirFunction | None,
) -> TryCallableContext | None:
    """Locate ``target`` along control flow and return the path state before entering it.

    Branches are explored with copy-on-write contexts so unmutated paths allocate no
    copies, while branch-local declarations or assignments never leak into sibling or
    enclosing paths when ``target`` is missed.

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

    return _find_in_body(
        host,
        body,
        target,
        context,
        current_function,
        shared=False,
    )


def index_try_callable_contexts_in_body(
    host: ExceptionFlowHost,
    function: HirFunction,
    initial_context: TryCallableContext,
) -> FunctionTryCallableContextIndex:
    """Index pre-try callable proof snapshots for every ``HirTry`` in ``function``.

    Args:
        host: Exception analysis host providing statement-level callable storage updates.
        function: HIR function whose body is indexed in a single preorder pass.
        initial_context: Entry callable proof state derived from ``function`` parameters.

    Returns:
        Index containing snapshots for all lexical ``HirTry`` nodes plus the post-body
        fallback state used for synthetic desugared ``HirTry`` wrappers.
    """

    entries: dict[int, tuple[HirTry, TryCallableContext]] = {}
    fallback_context = _index_in_body(
        host,
        function.body,
        initial_context,
        function,
        entries,
        shared=False,
    )
    return FunctionTryCallableContextIndex(
        function=function,
        function_shape=(
            len(function.params),
            len(function.captured_vars),
            len(function.captured_by_ref),
            len(function.body),
        ),
        entries=entries,
        fallback_context=fallback_context,
    )


def _find_in_body(
    host: ExceptionFlowHost,
    body: list[HirStatement],
    target: HirTry,
    context: TryCallableContext,
    current_function: HirFunction | None,
    *,
    shared: bool,
) -> TryCallableContext | None:
    """Search ``body`` for ``target`` using copy-on-write branch isolation."""

    for statement in body:
        if statement is target:
            return context
        if isinstance(statement, HirIf):
            if statement.then_body:
                found = _find_in_body(
                    host,
                    statement.then_body,
                    target,
                    context,
                    current_function,
                    shared=True,
                )
                if found is not None:
                    return found
            for _, elif_body in statement.elif_clauses:
                if not elif_body:
                    continue
                found = _find_in_body(
                    host,
                    elif_body,
                    target,
                    context,
                    current_function,
                    shared=True,
                )
                if found is not None:
                    return found
            if statement.else_body:
                found = _find_in_body(
                    host,
                    statement.else_body,
                    target,
                    context,
                    current_function,
                    shared=True,
                )
                if found is not None:
                    return found
            continue
        if isinstance(statement, HirMatch):
            for case in statement.cases:
                if not case.body:
                    continue
                found = _find_in_body(
                    host,
                    case.body,
                    target,
                    context,
                    current_function,
                    shared=True,
                )
                if found is not None:
                    return found
            continue
        if isinstance(statement, HirFor):
            if statement.body:
                loop_context = context.copy()
                host._update_try_callable_context_for_stmt(
                    statement, loop_context, current_function
                )
                found = _find_in_body(
                    host,
                    statement.body,
                    target,
                    loop_context,
                    current_function,
                    shared=False,
                )
                if found is not None:
                    return found
            if shared:
                context = context.copy()
                shared = False
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            continue
        if isinstance(statement, HirWhile):
            if statement.body:
                found = _find_in_body(
                    host,
                    statement.body,
                    target,
                    context,
                    current_function,
                    shared=True,
                )
                if found is not None:
                    return found
            continue
        if isinstance(statement, HirTry):
            if statement.body:
                found = _find_in_body(
                    host,
                    statement.body,
                    target,
                    context,
                    current_function,
                    shared=True,
                )
                if found is not None:
                    return found
            for _, _, except_body in statement.except_clauses:
                if not except_body:
                    continue
                found = _find_in_body(
                    host,
                    except_body,
                    target,
                    context,
                    current_function,
                    shared=True,
                )
                if found is not None:
                    return found
            if statement.finally_body:
                found = _find_in_body(
                    host,
                    statement.finally_body,
                    target,
                    context,
                    current_function,
                    shared=True,
                )
                if found is not None:
                    return found
            continue
        if isinstance(statement, (HirVarDecl, HirAssign)):
            if shared:
                context = context.copy()
                shared = False
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
    return None


def _index_in_body(
    host: ExceptionFlowHost,
    body: list[HirStatement],
    context: TryCallableContext,
    current_function: HirFunction,
    entries: dict[int, tuple[HirTry, TryCallableContext]],
    *,
    shared: bool,
) -> TryCallableContext:
    """Record pre-try snapshots across ``body`` and return the post-sequence context."""

    for statement in body:
        if isinstance(statement, HirIf):
            if statement.then_body:
                shared = True
                _ = _index_in_body(
                    host,
                    statement.then_body,
                    context,
                    current_function,
                    entries,
                    shared=True,
                )
            for _, elif_body in statement.elif_clauses:
                if elif_body:
                    shared = True
                    _ = _index_in_body(
                        host,
                        elif_body,
                        context,
                        current_function,
                        entries,
                        shared=True,
                    )
            if statement.else_body:
                shared = True
                _ = _index_in_body(
                    host,
                    statement.else_body,
                    context,
                    current_function,
                    entries,
                    shared=True,
                )
            continue
        if isinstance(statement, HirMatch):
            for case in statement.cases:
                if case.body:
                    shared = True
                    _ = _index_in_body(
                        host,
                        case.body,
                        context,
                        current_function,
                        entries,
                        shared=True,
                    )
            continue
        if isinstance(statement, HirFor):
            if shared:
                context = context.copy()
                shared = False
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
            if statement.body:
                shared = True
                _ = _index_in_body(
                    host,
                    statement.body,
                    context,
                    current_function,
                    entries,
                    shared=True,
                )
            continue
        if isinstance(statement, HirWhile):
            if statement.body:
                shared = True
                _ = _index_in_body(
                    host,
                    statement.body,
                    context,
                    current_function,
                    entries,
                    shared=True,
                )
            continue
        if isinstance(statement, HirTry):
            _ = entries.setdefault(id(statement), (statement, context))
            shared = True
            if statement.body:
                _ = _index_in_body(
                    host,
                    statement.body,
                    context,
                    current_function,
                    entries,
                    shared=True,
                )
            for _, _, except_body in statement.except_clauses:
                if except_body:
                    _ = _index_in_body(
                        host,
                        except_body,
                        context,
                        current_function,
                        entries,
                        shared=True,
                    )
            if statement.finally_body:
                _ = _index_in_body(
                    host,
                    statement.finally_body,
                    context,
                    current_function,
                    entries,
                    shared=True,
                )
            continue
        if isinstance(statement, (HirVarDecl, HirAssign)):
            if shared:
                context = context.copy()
                shared = False
            host._update_try_callable_context_for_stmt(
                statement, context, current_function
            )
    return context
