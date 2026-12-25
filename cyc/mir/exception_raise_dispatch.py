"""Dispatch raise lowering and maintain exception control-flow state."""

from __future__ import annotations

from cyc.mir.exception_lowering_host import ExceptionLoweringHost

__all__: list[str] = ["ExceptionRaiseDispatchMixin"]

from cyc.hir.nodes import (
    HirCall,
    HirFunction,
    HirNameRef,
    HirRaise,
    HirUrefType,
)
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirCatchClause,
    MirEHRegion,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
)
from cyc.mir.ir import (
    MirFunction,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


class ExceptionRaiseDispatchMixin:
    """Select the raise lowering path from authoritative exception metadata."""

    _dynamic_cleanup_stack: MirVar | None = None

    def _lower_raise(self: ExceptionLoweringHost, stmt: HirRaise) -> None:
        self._emit_finally_override_exception_cleanup()
        self._emit_zero_cost_finally_override_exception_cleanup()
        if stmt.expr is None:
            self._lower_bare_raise()
            return
        if self._is_except_binding_reraise(stmt):
            self._lower_except_binding_reraise(stmt)
            return
        if self._is_current_except_record_view_alias_reraise(stmt):
            self._emit_zero_cost_current_exception_rethrow()
            return
        if self._is_exception_record_raise(stmt) and self._uses_zero_cost_exceptions():
            self._lower_zero_cost_exception_record_raise(stmt)
            return
        if (
            self._is_user_exception_object_raise(stmt)
            and self._uses_zero_cost_exceptions()
            and self._zero_cost_catch_sequence_stack
        ):
            self._lower_zero_cost_user_exception_object_reraise(stmt)
            return
        if (
            self._uses_zero_cost_exceptions()
            and self._zero_cost_catch_sequence_stack
            and not self._suppress_zero_cost_catch_body_consumption
            and self._zero_cost_catch_new_exception_raise_supported(
                stmt,
                current_func=self._current_hir_func,
                **self._clean_callable_context_from_var_map(),
            )
        ):
            self._lower_zero_cost_catch_new_exception_raise(stmt)
            return
        if not self._exc_state:
            active_unwind_label = self._active_zero_cost_unwind_label()
            can_use_cold_helper = (
                active_unwind_label is None
                and self._should_use_zero_cost_builtin_cold_throw_helper(stmt)
                and not self._cleanup_vars
                and self._dynamic_cleanup_stack is None
                and not self._constructor_cleanup_has_initialized_fields()
            )
            if can_use_cold_helper:
                helper = self._zero_cost_builtin_cold_throw_helper(stmt)
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.CALL_NORETURN,
                    lhs=MirOperand(kind="const", value=helper),
                    rhs=MirOperand(kind="const", value=[]),
                )
                return
            thrown_object = (
                self._build_zero_cost_raise_object(stmt)
                if self._uses_zero_cost_exceptions()
                else None
            )
            if active_unwind_label is None:
                previous_propagating = self.set_propagating_exception_cleanup(True)
                try:
                    self._emit_pending_destructors()
                    self._emit_constructor_initialized_fields_cleanup()
                finally:
                    _ = self.set_propagating_exception_cleanup(previous_propagating)
            else:
                self._emit_current_scope_cleanups_for_exception()
            if thrown_object is not None and active_unwind_label is not None:
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=thrown_object.object,
                    unwind_label=active_unwind_label,
                )
                return
            self._current_block.terminator = MirInstr(
                opcode=Opcode.THROW if thrown_object is not None else Opcode.TRAP,
                lhs=MirOperand(kind="var", value=thrown_object.object)
                if thrown_object is not None
                else None,
            )
            return

        is_exception_record_raise = self._is_exception_record_raise(stmt)
        if self._explicit_catch_new_exception_can_store_before_cleanup(stmt):
            if self._is_user_exception_raise(stmt):
                self._lower_user_exception_raise(stmt)
            else:
                self._store_exception_payload(self._exc_state, stmt)
            self._emit_active_caught_exception_payload_cleanup()
            self._emit_exception_transfer(
                self._exc_state, emit_pending_destructors=True
            )
            return
        if is_exception_record_raise:
            self._lower_exception_record_raise(stmt)
        elif self._is_user_exception_object_raise(stmt):
            self._emit_active_caught_exception_payload_cleanup()
            self._lower_user_exception_object_raise(stmt)
        elif self._is_user_exception_raise(stmt):
            self._emit_active_caught_exception_payload_cleanup()
            self._lower_user_exception_raise(stmt)
        else:
            self._emit_active_caught_exception_payload_cleanup()
            self._store_exception_payload(self._exc_state, stmt)
        self._emit_exception_transfer(self._exc_state, emit_pending_destructors=True)

    def _is_stop_iteration_raise(self: ExceptionLoweringHost, stmt: HirRaise) -> bool:
        if stmt.expr is None:
            return False
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name == "StopIteration"
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name == "StopIteration"
        return False

    def _raise_exception_name(self: ExceptionLoweringHost, stmt: HirRaise) -> str:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name
        raise NotImplementedError(
            "raise currently supports only built-in exception names"
        )

    def _uses_zero_cost_exceptions(
        self: ExceptionLoweringHost,
        func: HirFunction | MirFunction | None = None,
    ) -> bool:
        current_func = func or self._current_hir_func
        if isinstance(current_func, HirFunction):
            return True
        mir_function = (
            current_func
            if isinstance(current_func, MirFunction)
            else self._current_func
        )
        return self._mir_function_uses_zero_cost_exception_abi(mir_function)

    def _is_function_exit_unwind_label(
        self: ExceptionLoweringHost, unwind_label: str | None
    ) -> bool:
        """Determine whether an unwind target represents an exception leaving the current function (including main_uncaught)."""

        if unwind_label is None:
            return True
        return any(
            region.name == "main_uncaught" and region.landing_label == unwind_label
            for region in self._zero_cost_eh_region_stack
        )

    def _active_zero_cost_unwind_label(self: ExceptionLoweringHost) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        stack = self._zero_cost_eh_region_stack
        if not stack:
            return None
        if self._current_block.zero_cost_finally_exception_consumed:
            if len(stack) < 2:
                return None
            return self._zero_cost_region_unwind_label(stack[-2])
        return self._zero_cost_region_unwind_label(stack[-1])

    def _cleanup_landing_pads_are_emitted_at_the_call(
        self: ExceptionLoweringHost,
    ) -> bool:
        """Report whether a call lowered here gets a landing pad emitted with the call itself.

        Outside every exception region each call unwinds to a pad that is created and filled while
        the call is lowered, so cleanup emitted for a later call cannot run before lowering has
        reached that later point. Inside a region, or a catch body, calls share a pad that was
        created before them: its cleanup may be filled in after a release and still serve the
        calls before that release, so values released by a call in the region have to stay in it.
        ``main`` keeps only its uncaught-exception region on the stack, and that pad just rethrows.
        """

        return (
            self._uses_zero_cost_exceptions()
            and not self._zero_cost_catch_cleanup_stack
            and all(region.name == "main_uncaught" for region in self._zero_cost_eh_region_stack)
        )

    def _zero_cost_function_cleanup_unwind_label(
        self: ExceptionLoweringHost, *, force: bool = False
    ) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        if not self._current_func or not self._current_block:
            return None
        if (
            not force
            and not self._cleanup_vars
            and self._dynamic_cleanup_stack is None
            and not self._constructor_cleanup_has_initialized_fields()
        ):
            return None
        cleanup_block = self._current_func.new_block("function_cleanup_landing")
        landing_pad = MirLandingPad(label=cleanup_block.label, cleanup=True)
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self.activate_mir_block(cleanup_block)
        previous_cleanup_landing_state = self.set_zero_cost_cleanup_landing(True)
        try:
            if self._dynamic_cleanup_stack is not None:
                self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
            else:
                self._emit_cleanup_range(0, len(self._cleanup_vars))
            self._emit_constructor_initialized_fields_cleanup()
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing_state)
        self._current_block.terminator = MirResumeTerminator(
            landing_pad=landing_pad.result
        )
        self.activate_mir_block(saved_block)
        return cleanup_block.label

    def _zero_cost_function_needs_cleanup(self: ExceptionLoweringHost) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        if self._dynamic_cleanup_stack is not None:
            return True
        cleanup_vars = self._cleanup_vars
        has_cleanup = self._cleanup_range_has_effect(0, len(cleanup_vars))
        return has_cleanup or self._constructor_cleanup_has_initialized_fields()

    def _zero_cost_remaining_cleanup_unwind_label(
        self: ExceptionLoweringHost, start: int, end: int
    ) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        if not self._current_func or not self._current_block:
            return None
        parent_unwind_label, start = self._zero_cost_cleanup_target(end, start)
        has_cleanup = end > start and self._cleanup_range_has_effect(start, end)
        if not has_cleanup and parent_unwind_label is not None:
            return parent_unwind_label

        cleanup_block = self._current_func.new_block("remaining_cleanup_landing")
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[]
            if parent_unwind_label is None
            else [
                MirCatchClause(
                    type_name=None,
                    type_id=None,
                    target_label=cleanup_block.label,
                )
            ],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self.activate_mir_block(cleanup_block)
        caught_exception = None
        if parent_unwind_label is not None:
            caught_exception = self._current_func.new_var(
                f"{cleanup_block.label}_exception"
            )
            caught_exception.type = HirUrefType()
            cleanup_block.instructions.append(
                MirBeginCatchInstr(
                    landing_pad=landing_pad.result,
                    dest=caught_exception,
                )
            )
        previous_cleanup_landing_state = self.set_zero_cost_cleanup_landing(True)
        try:
            if has_cleanup:
                self._emit_cleanup_range(start, end)
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing_state)
        if parent_unwind_label is not None and caught_exception is not None:
            self._current_block.terminator = MirRethrowTerminator(
                caught_exception=caught_exception,
                unwind_label=parent_unwind_label,
            )
        else:
            self._current_block.terminator = MirResumeTerminator(
                landing_pad=landing_pad.result
            )
        self.activate_mir_block(saved_block)
        return cleanup_block.label

    def _zero_cost_cleanup_target(
        self: ExceptionLoweringHost, current_index: int, fallback: int
    ) -> tuple[str | None, int]:
        """Select the exception region that still encloses the value currently being destroyed."""

        catch_label = self._active_zero_cost_catch_cleanup_label()
        if catch_label is not None:
            region = self._zero_cost_catch_cleanup_stack[-1].region
            if region.cleanup_start is None or region.cleanup_start <= current_index:
                return catch_label, (
                    fallback if region.cleanup_start is None else region.cleanup_start
                )

        regions = self._zero_cost_eh_region_stack
        if self._current_block.zero_cost_finally_exception_consumed:
            regions = regions[:-1]
        for region in reversed(regions):
            if region.cleanup_start is None or region.cleanup_start <= current_index:
                return self._zero_cost_region_unwind_label(region), (
                    fallback if region.cleanup_start is None else region.cleanup_start
                )
        return None, 0

    def _active_zero_cost_cleanup_start(
        self: ExceptionLoweringHost, fallback: int
    ) -> int:
        """Return the earliest local value to clean up before the exception propagates to the current receiving region."""

        if self._active_zero_cost_catch_cleanup_label() is not None:
            region = self._zero_cost_catch_cleanup_stack[-1].region
        elif self._active_zero_cost_unwind_label() is None:
            return 0
        else:
            region_index = (
                -2 if self._current_block.zero_cost_finally_exception_consumed else -1
            )
            if len(self._zero_cost_eh_region_stack) < -region_index:
                return fallback
            region = self._zero_cost_eh_region_stack[region_index]
        return (
            fallback
            if region.cleanup_start is None
            else region.cleanup_start
        )

    def _zero_cost_scope_cleanup_rethrow_unwind_label(
        self: ExceptionLoweringHost, parent_unwind_label: str | None
    ) -> str | None:
        if not self._uses_zero_cost_exceptions() or parent_unwind_label is None:
            return None
        if not self._current_func or not self._current_block:
            return None
        scope_stack = self._scope_stack
        cleanup_vars = self._cleanup_vars
        start = self._active_zero_cost_cleanup_start(scope_stack[-1] if scope_stack else 0)
        is_function_exit = self._is_function_exit_unwind_label(parent_unwind_label)
        temp_entries = (
            []
            if is_function_exit
            else [
                entry
                for entry in cleanup_vars[start:]
                if entry.variable_name.startswith("%")
                and self._cleanup_entry_has_effect(entry)
            ]
        )
        if is_function_exit:
            has_cleanup = (
                self._dynamic_cleanup_stack is not None
                or self._cleanup_range_has_effect(0, len(cleanup_vars))
                or self._constructor_cleanup_has_initialized_fields()
            )
        else:
            has_cleanup = bool(temp_entries)
        if not has_cleanup:
            return parent_unwind_label

        cleanup_block = self._current_func.new_block("call_exception_cleanup")
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[
                MirCatchClause(
                    type_name=None, type_id=None, target_label=cleanup_block.label
                )
            ],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self.activate_mir_block(cleanup_block)
        caught_exception = self._current_func.new_var(
            f"{cleanup_block.label}_exception"
        )
        caught_exception.type = HirUrefType()
        cleanup_block.instructions.append(
            MirBeginCatchInstr(
                landing_pad=landing_pad.result,
                dest=caught_exception,
            )
        )
        previous_cleanup_landing_state = self.set_zero_cost_cleanup_landing(True)
        try:
            if is_function_exit:
                if self._dynamic_cleanup_stack is not None:
                    self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
                else:
                    self._emit_cleanup_range(0, len(cleanup_vars))
                self._emit_constructor_initialized_fields_cleanup()
            else:
                self._emit_temp_cleanup_entries(temp_entries, active_unwind=False)
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing_state)
        active_cleanup_block = self._current_block
        previous = active_cleanup_block.cleanup_emitted_start
        emitted_start = 0 if is_function_exit else start
        active_cleanup_block.cleanup_emitted_start = (
            emitted_start if previous is None else min(previous, emitted_start)
        )
        active_cleanup_block.terminator = MirRethrowTerminator(
            caught_exception=caught_exception,
            unwind_label=parent_unwind_label,
        )
        self.activate_mir_block(saved_block)
        return cleanup_block.label

    def _active_zero_cost_region_handles_scope_cleanup(
        self: ExceptionLoweringHost,
    ) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        stack = self._zero_cost_eh_region_stack
        if not stack:
            return False
        return stack[-1].name.startswith("zero_finally")

    def _outer_zero_cost_unwind_label(self: ExceptionLoweringHost) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        stack = self._zero_cost_eh_region_stack
        if not stack or len(stack) < 2:
            return None
        return self._zero_cost_region_unwind_label(stack[-2])

    def _zero_cost_region_unwind_label(
        self: ExceptionLoweringHost,
        region: MirEHRegion,
    ) -> str | None:
        return region.landing_pad.label
