"""Responsibility slice 1 of zero_cost_lowering for exception lowering."""

from __future__ import annotations

from contextlib import AbstractContextManager, nullcontext
from typing import cast

from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.exception_lowering_state import (
    FinallyProtectedScopeHost,
    PendingFinallyBody,
)

__all__: list[str] = ["ExceptionFinallyCleanupLoweringMixin"]

from cyc.hir.nodes import (
    HirTry,
)
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.eh import (
    MirCatchLandingSequence,
    MirEHRegion,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
)
from cyc.mir.ir import (
    MirBasicBlock,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)
from cyc.mir.lower_contract import FinallyFrame


def _block_is_open(block: MirBasicBlock) -> bool:
    """Return whether the basic block still allows appending a terminator."""

    return block.terminator is None


def _cleanup_list_of_the_body_run_for_an_exception(
    protected_cleanup_vars: list[CleanupEntry],
    current_cleanup_vars: list[CleanupEntry],
) -> list[CleanupEntry]:
    """Return the cleanup list the copy of a ``finally`` body starts with.

    The protected block still owns what it owned when the exception was raised, so its
    longest list is the base. A variable of the body that owns a resource is registered
    where the body is lowered first, on the normal path: a ``for`` target and a variable a
    ``match`` case binds are registered only where they are first bound. That registration
    is what makes a store into the variable put it back on the cleanup stack, so the
    variables of the body follow the entries of the protected block.
    """

    protected = {(entry.kind, entry.variable_name) for entry in protected_cleanup_vars}
    return [
        *protected_cleanup_vars,
        *(
            entry
            for entry in current_cleanup_vars
            if not entry.variable_name.startswith("%")
            and (entry.kind, entry.variable_name) not in protected
        ),
    ]


def _while_the_protected_block_is_lowered(
    host: ExceptionLoweringHost,
) -> AbstractContextManager[None]:
    """Return the context the protected block of a ``try`` is lowered in.

    Inside a catch body every call unwinds to the cleanup pad of the catch body by
    default, which would skip the ``finally`` of the ``try`` being lowered. While the
    protected block is lowered the region of the ``finally`` has to be the innermost
    one, as it is for a ``try`` with ``except`` clauses. An exception that leaves the
    ``try`` still goes to that pad: it is the parent of the region, which is found
    before this context is entered.
    """

    if host._zero_cost_catch_cleanup_stack:
        return host._without_zero_cost_catch_body_consumption()
    return nullcontext()


class ExceptionFinallyCleanupLoweringMixin:
    """Encapsulate zero-cost EH behavior for zero_cost_lowering."""

    def _lower_zero_cost_finally_normal_only(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> None:
        self._enter_scope()
        try:
            for s in stmt.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(s)
        finally:
            self._leave_scope()
        if _block_is_open(self._current_block):
            self._emit_finally_body(stmt.finally_body)

    def _lower_zero_cost_finally_return_cleanup(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> None:
        if not self._try_body_may_unwind_in_current_zero_cost_context(stmt):
            self._lower_zero_cost_finally_control_flow_cleanup(stmt)
            return
        self._lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
            stmt,
            region_name="zero_finally_return",
        )

    def _try_body_may_unwind_in_current_zero_cost_context(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> bool:
        current_func = self._current_hir_func
        if current_func is None:
            return True
        return self._body_exception_effect_summary(
            stmt.body,
            current_func,
            set(),
        ).may_unwind

    def _try_body_contains_call(self: ExceptionLoweringHost, stmt: HirTry) -> bool:
        for nested in self._walk_statements(stmt.body):
            if nested is stmt:
                continue
            if self._stmt_contains_call_expr(nested):
                return True
        return False

    def _lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
        self: ExceptionLoweringHost,
        stmt: HirTry,
        *,
        region_name: str,
    ) -> None:
        (
            after_block,
            cleanup_block,
            landing_pad,
            region,
            handles_override,
            parent_unwind_label,
        ) = self._build_zero_cost_finally_cleanup_region(
            stmt.finally_body, region_name=region_name
        )
        initial_cleanup_vars = list(self._cleanup_vars)
        outgoing_cleanup_vars = initial_cleanup_vars

        frame = FinallyFrame(body=stmt.finally_body, eh_region=region)
        self._finally_stack.append(frame)
        scope_host = cast(FinallyProtectedScopeHost, cast(object, self))
        with (
            self._zero_cost_eh_region(region),
            _while_the_protected_block_is_lowered(self),
        ):
            self._enter_scope()
            scope_host.push_finally_protected_scope_depth(
                region, len(self._scope_stack)
            )
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
                    self._lower_stmt(s)
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
            finally:
                current_cleanup_vars = list(self._cleanup_vars)
                outgoing_cleanup_vars = (
                    current_cleanup_vars
                    if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                    else outgoing_cleanup_vars
                )
                scope_host.pop_finally_protected_scope_depth(region)
                self._leave_scope()
                popped = self._finally_stack.pop()
                if popped is not frame:
                    raise RuntimeError(
                        "finally stack was unbalanced while lowering zero-cost return cleanup"
                    )

        if _block_is_open(self._current_block):
            self._emit_finally_body(stmt.finally_body)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_block.label),
                )

        self.activate_mir_block(cleanup_block)
        pending_exception = (
            self._emit_zero_cost_finally_pending_exception_sequence(landing_pad)
            if handles_override or parent_unwind_label is not None
            else None
        )
        self._emit_zero_cost_finally_body_for_pending_exception(
            stmt,
            region=region,
            pending_exception=pending_exception,
            parent_unwind_label=parent_unwind_label,
            outgoing_cleanup_vars=outgoing_cleanup_vars,
            cleanup_start=len(initial_cleanup_vars),
        )
        self._emit_zero_cost_finally_pending_exception_exit(
            landing_pad,
            pending_exception=pending_exception,
            parent_unwind_label=parent_unwind_label,
            outgoing_cleanup_vars=outgoing_cleanup_vars,
            cleanup_start=len(initial_cleanup_vars),
        )
        self.activate_mir_block(after_block)

    def _lower_zero_cost_finally_control_flow_cleanup(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> None:
        frame = FinallyFrame(body=stmt.finally_body)
        self._finally_stack.append(frame)
        self._enter_scope()
        try:
            for s in stmt.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(s)
        finally:
            self._leave_scope()
            popped = self._finally_stack.pop()
            if popped is not frame:
                raise RuntimeError(
                    "finally stack was unbalanced while lowering zero-cost return cleanup"
                )
        if _block_is_open(self._current_block):
            self._emit_finally_body(stmt.finally_body)

    def _lower_zero_cost_finally_unwind_cleanup(
        self: ExceptionLoweringHost, stmt: HirTry
    ) -> None:
        (
            after_block,
            cleanup_block,
            landing_pad,
            region,
            handles_override,
            parent_unwind_label,
        ) = self._build_zero_cost_finally_cleanup_region(
            stmt.finally_body, region_name="zero_finally"
        )
        initial_cleanup_vars = list(self._cleanup_vars)
        outgoing_cleanup_vars = initial_cleanup_vars

        scope_host = cast(FinallyProtectedScopeHost, cast(object, self))
        with (
            self._zero_cost_eh_region(region),
            _while_the_protected_block_is_lowered(self),
        ):
            self._enter_scope()
            scope_host.push_finally_protected_scope_depth(
                region, len(self._scope_stack)
            )
            try:
                for s in stmt.body:
                    if self._current_block.terminator is not None:
                        break
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
                    self._lower_stmt(s)
                    current_cleanup_vars = list(self._cleanup_vars)
                    outgoing_cleanup_vars = (
                        current_cleanup_vars
                        if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                        else outgoing_cleanup_vars
                    )
            finally:
                current_cleanup_vars = list(self._cleanup_vars)
                outgoing_cleanup_vars = (
                    current_cleanup_vars
                    if len(current_cleanup_vars) > len(outgoing_cleanup_vars)
                    else outgoing_cleanup_vars
                )
                scope_host.pop_finally_protected_scope_depth(region)
                self._leave_scope()

        if self._current_block.terminator is None:
            self._emit_finally_body(stmt.finally_body)
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_block.label),
                )

        self.activate_mir_block(cleanup_block)
        pending_exception = (
            self._emit_zero_cost_finally_pending_exception_sequence(landing_pad)
            if handles_override or parent_unwind_label is not None
            else None
        )
        self._emit_zero_cost_finally_body_for_pending_exception(
            stmt,
            region=region,
            pending_exception=pending_exception,
            parent_unwind_label=parent_unwind_label,
            outgoing_cleanup_vars=outgoing_cleanup_vars,
            cleanup_start=len(initial_cleanup_vars),
        )
        self._emit_zero_cost_finally_pending_exception_exit(
            landing_pad,
            pending_exception=pending_exception,
            parent_unwind_label=parent_unwind_label,
            outgoing_cleanup_vars=outgoing_cleanup_vars,
            cleanup_start=len(initial_cleanup_vars),
        )
        self.activate_mir_block(after_block)

    def _emit_zero_cost_finally_body_for_pending_exception(
        self: ExceptionLoweringHost,
        stmt: HirTry,
        *,
        region: MirEHRegion,
        pending_exception: MirCatchLandingSequence | None,
        parent_unwind_label: str | None,
        outgoing_cleanup_vars: list[CleanupEntry],
        cleanup_start: int,
    ) -> None:
        """Lower the ``finally`` body for an exception that reached the clause.

        The protected block still owns the temporaries it owned when the exception was
        raised, so the cleanup list is the longest one seen in that block and the values from
        ``cleanup_start`` on are cleaned up as the body leaves them: by a ``raise``, a
        ``return``, ``break``, ``continue`` or a call that raises. The list also keeps the
        variables of the body that were registered when it was lowered for the normal path,
        because only a registered variable is put back on the cleanup stack when it is
        stored into.

        A call of the body that raises unwinds to a pad of its own, which destroys those
        values before the exception reaches the landing pad of ``region``. That pad is
        emitted before the body and ends the pending exception, so it must not be the
        destination of a call: raised into again, it would run the body a second time.

        Args:
            stmt: The ``try`` statement whose ``finally`` body is lowered.
            region: Region of the ``try`` statement; its landing pad starts the body.
            pending_exception: The exception the body runs for, or ``None`` when the
                function exit receives it and nothing in the body can override it.
            parent_unwind_label: Landing pad the pending exception was going to.
            outgoing_cleanup_vars: Cleanup list the protected block ended with.
            cleanup_start: Index of the first value the protected block made.
        """

        body = stmt.finally_body
        body_region = (
            self._build_zero_cost_finally_body_unwind_region(
                pending_landing_pad=region.landing_pad,
                parent_unwind_label=parent_unwind_label,
                pending_exception=pending_exception,
            )
            if self._finally_body_contains_call(body)
            and not self._finally_body_calls_only_zero_cost_no_unwind_functions(body)
            else None
        )
        # Without a region of its own the body runs in the region of the ``try`` statement
        # while a statement of it can raise, so that its calls still reach a landing pad.
        runs_in_the_try_region = (
            body_region is None
            and isinstance(pending_exception, MirCatchLandingSequence)
            and self._finally_body_needs_active_eh_region_after_pending_exception(body)
        )
        if body_region is not None:
            region_of_the_body: MirEHRegion | None = body_region
        elif runs_in_the_try_region:
            region_of_the_body = region
        else:
            region_of_the_body = None
        self._zero_cost_finally_pending_exception_stack.append(pending_exception)
        # The landing pad of the region the body runs in ends the pending exception, so
        # that region is the one a statement of the body leaves once it ended the exception.
        self._zero_cost_finally_body_stack.append(
            PendingFinallyBody(
                region=region_of_the_body, loop_count=len(self._loop_stack)
            )
        )
        saved_cleanup_vars = self._cleanup_vars
        self.replace_cleanup_entries(
            _cleanup_list_of_the_body_run_for_an_exception(
                outgoing_cleanup_vars, saved_cleanup_vars
            )
        )
        try:
            if body_region is not None:
                with self._zero_cost_eh_region(body_region):
                    body_region.cleanup_start = cleanup_start
                    self._emit_finally_body(body)
            elif runs_in_the_try_region:
                with self._zero_cost_eh_region(region):
                    region.cleanup_start = cleanup_start
                    self._emit_finally_body(body)
            else:
                self._emit_finally_body(body)
        finally:
            self.replace_cleanup_entries(saved_cleanup_vars)
        popped_pending = self._zero_cost_finally_pending_exception_stack.pop()
        if popped_pending is not pending_exception:
            raise RuntimeError(
                "zero-cost finally pending exception stack was unbalanced"
            )
        _ = self._zero_cost_finally_body_stack.pop()

    def _emit_zero_cost_finally_pending_exception_exit(
        self: ExceptionLoweringHost,
        landing_pad: MirLandingPad,
        *,
        pending_exception: MirCatchLandingSequence | None,
        parent_unwind_label: str | None,
        outgoing_cleanup_vars: list[CleanupEntry],
        cleanup_start: int,
    ) -> None:
        """Let the pending exception continue once the body has run to its end.

        Args:
            landing_pad: Landing pad the pending exception was caught by.
            pending_exception: The exception the body ran for, or ``None`` when the function
                exit receives it.
            parent_unwind_label: Landing pad the pending exception was going to.
            outgoing_cleanup_vars: Cleanup list the protected block ended with.
            cleanup_start: Index of the first value the protected block made.
        """

        if not _block_is_open(self._current_block):
            return
        self._emit_zero_cost_finally_outgoing_function_cleanup(
            parent_unwind_label,
            outgoing_cleanup_vars,
            cleanup_start=cleanup_start,
            dynamic_mark=None,
        )
        if isinstance(pending_exception, MirCatchLandingSequence):
            self._current_block.terminator = MirRethrowTerminator(
                caught_exception=pending_exception.caught_exception,
                unwind_label=parent_unwind_label,
            )
            return
        landing_result = landing_pad.result
        if landing_result is None:
            raise RuntimeError("zero-cost finally landing pad missing result")
        self._current_block.terminator = MirResumeTerminator(landing_pad=landing_result)

    def _emit_zero_cost_finally_outgoing_function_cleanup(
        self: ExceptionLoweringHost,
        parent_unwind_label: str | None,
        cleanup_vars: list[CleanupEntry],
        *,
        cleanup_start: int = 0,
        dynamic_mark: MirVar | None = None,
    ) -> None:
        _ = dynamic_mark
        is_function_exit = self._is_function_exit_unwind_label(parent_unwind_label)
        # Pending exception still propagates after the finally body; destructor rethrow here must terminate.
        previous_cleanup_landing = self.set_zero_cost_cleanup_landing(True)
        try:
            if is_function_exit:
                if self._dynamic_cleanup_stack is not None:
                    self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
                elif cleanup_vars:
                    saved_cleanup_vars = self._cleanup_vars
                    self.replace_cleanup_entries(cleanup_vars)
                    try:
                        self._emit_cleanup_range(0, len(self._cleanup_vars))
                    finally:
                        self.replace_cleanup_entries(saved_cleanup_vars)
                # Constructor-initialized fields are outside the cleanup list and must be cleaned up even without a local owner.
                self._emit_constructor_initialized_fields_cleanup()
            elif cleanup_start < len(cleanup_vars):
                # Exception propagates to an outer try/except/finally in the same function: clean up only inner compiler temporaries; user variables stay alive.
                self._emit_temp_cleanup_entries(
                    cleanup_vars[cleanup_start:], active_unwind=False
                )
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing)
