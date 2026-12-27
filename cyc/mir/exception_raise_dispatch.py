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
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.cleanup_landing_pads import (
    ClassCleanupEntryState,
    CleanupLandingPad,
    cleanup_landing_pad_entry_states,
    find_cleanup_landing_pad_to_continue,
    separate_cleanup_landing_pad_body,
)
from cyc.mir.cleanup_models import mir_hir_type, required_class_cleanup_metadata
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    FINALLY_BODY_UNWIND_REGION_NAME,
    MirBeginCatchInstr,
    MirCatchClause,
    MirEHRegion,
    MirExceptionSlot,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
    store_exception_slot,
)
from cyc.mir.ir import (
    MirBasicBlock,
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

    def _active_zero_cost_eh_regions(
        self: ExceptionLoweringHost,
    ) -> list[MirEHRegion]:
        """Return the exception regions an exception raised here reaches, innermost last.

        A ``raise``, ``return``, ``break`` or ``continue`` of a ``finally`` body runs for an
        exception ends it, and the rest of that statement is lowered as code after the
        ``try`` statement: the region of the body, whose landing pad ends that exception,
        is left until the statement ends. The lowerer moves to another block many times
        while lowering a statement, so this is lowering state and not a property of a block.
        """

        stack = self._zero_cost_eh_region_stack
        ended = self._zero_cost_finally_ended_exception
        if not stack or ended is None:
            return stack
        pending = self._zero_cost_finally_pending_exception_stack
        if not pending or pending[-1] is not ended:
            return stack
        left = self._zero_cost_finally_body_stack[-1].region
        if left is None:
            return stack
        return [region for region in stack if region is not left]

    def _loop_leaves_pending_finally_body(
        self: ExceptionLoweringHost, loop_count: int
    ) -> bool:
        """Return whether a ``break`` or ``continue`` leaves the body of a pending ``finally``.

        Args:
            loop_count: Number of loops on the loop stack; the statement leaves the
                innermost.

        The loops around the ``try`` statement were on the stack when its body was lowered
        for the exception, so leaving one of them leaves the body. A loop of the body itself
        came later: leaving it the body goes on, and its exception stays pending.
        """

        bodies = self._zero_cost_finally_body_stack
        return not bodies or loop_count <= bodies[-1].loop_count

    def _active_zero_cost_unwind_label(self: ExceptionLoweringHost) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        regions = self._active_zero_cost_eh_regions()
        if not regions:
            return None
        return self._zero_cost_region_unwind_label(regions[-1])

    def _cleanup_landing_pads_are_emitted_at_the_call(
        self: ExceptionLoweringHost,
    ) -> bool:
        """Report whether a call lowered here gets a landing pad emitted with the call itself.

        Unless it shares the pad of a ``finally`` region, a call unwinds to a pad that is
        created and filled while the call is lowered: the pad of the function exit outside
        every exception region, or a pad of its own inside one. Cleanup emitted for a later
        call therefore cannot run before lowering has reached that later point. A pad that is
        filled in later, the unmatched path of a ``try`` block or the cleanup of an enclosing
        ``finally``, is reached only after the pad of the call has run: an argument snapshot
        is owned from its copy to the call that takes it, and every call in between has a pad
        already.

        In the region of a protected block the calls share the pad of the region, which is
        filled in when the block ends and also serves the calls made before a release, so
        values released by a call there have to stay in it. The calls of a ``finally`` body
        lowered for a pending exception keep a pad of their own.
        """

        return (
            self._uses_zero_cost_exceptions()
            and not self._active_zero_cost_region_handles_scope_cleanup()
        )

    def _cleanup_landing_pads_depend_on_the_cleanup_list(
        self: ExceptionLoweringHost, is_function_exit: bool
    ) -> bool:
        """Report whether what a landing pad destroys here is fixed by the cleanup list alone.

        The runtime cleanup stack is read at run time, and a constructor also destroys the fields
        initialized so far; the recorded entry states describe neither.
        """

        return self._dynamic_cleanup_stack is None and not (
            is_function_exit and self._constructor_cleanup_has_initialized_fields()
        )

    def _class_cleanup_entry_state(
        self: ExceptionLoweringHost, entry: CleanupEntry
    ) -> ClassCleanupEntryState | None:
        """Describe the destruction of a class cleanup entry; other kinds cannot share a pad."""

        if entry.kind != "class":
            return None
        metadata = required_class_cleanup_metadata(entry)
        flag = metadata.initialized_flag
        allocation = self._alloc_for_name(entry.variable_name)
        return ClassCleanupEntryState(
            entry=entry,
            class_name=metadata.class_name,
            flag=flag,
            flag_type=None if flag is None else mir_hir_type(flag),
            allocation=allocation,
            moved=self._cleanup_owner_moved("class", allocation),
            field_guard=None
            if allocation is None
            else self._class_field_guard_state.get(allocation.name),
        )

    def _cleanup_entry_is_skipped_at_function_exit(
        self: ExceptionLoweringHost, entry: CleanupEntry
    ) -> bool:
        """Report whether the cleanup of the whole list emits nothing for an entry.

        The cleanup skips an entry whose owner was moved. Of the other entries only a class
        entry without a class name is known to emit nothing.
        """

        if self._cleanup_owner_moved(entry.kind, self._alloc_for_name(entry.variable_name)):
            return True
        return entry.kind == "class" and required_class_cleanup_metadata(entry).class_name is None

    def _cleanup_entry_is_skipped_in_scope(
        self: ExceptionLoweringHost, entry: CleanupEntry
    ) -> bool:
        """Report whether the cleanup of compiler temporaries emits nothing for an entry."""

        return not entry.variable_name.startswith("%") or not self._cleanup_entry_has_effect(entry)

    def _temp_cleanup_entries_with_effect(
        self: ExceptionLoweringHost, start: int
    ) -> list[CleanupEntry]:
        """Return the compiler temporaries from ``start`` on whose cleanup emits an instruction."""

        return [
            entry
            for entry in self._cleanup_vars[start:]
            if entry.variable_name.startswith("%")
            and self._cleanup_entry_has_effect(entry)
        ]

    def _cleanup_landing_pad_to_continue(
        self: ExceptionLoweringHost,
        parent_unwind_label: str | None,
        start: int,
        *,
        is_function_exit: bool,
    ) -> CleanupLandingPad | None:
        """Return the recorded landing pad that a pad lowered here would repeat, if there is one.

        The pad of a function exit destroys the whole list whatever scope it was lowered in, so
        such pads are recorded from the first entry. A call here either unwinds to that pad,
        because every entry newer than those it covers emits nothing, or gets a pad that
        destroys the newer entries and continues into the body of that one.
        """

        if not self._cleanup_landing_pads_depend_on_the_cleanup_list(is_function_exit):
            return None
        pads = self._reusable_cleanup_landing_pads
        function = self._current_func
        if not pads or not function:
            return None
        return find_cleanup_landing_pad_to_continue(
            pads,
            self._cleanup_vars,
            function=function,
            parent_unwind_label=parent_unwind_label,
            start=0 if is_function_exit else start,
            entry_state=self._class_cleanup_entry_state,
        )

    def _cleanup_landing_pad_serves(
        self: ExceptionLoweringHost,
        pad: CleanupLandingPad,
        *,
        is_function_exit: bool,
    ) -> bool:
        """Report whether a recorded pad destroys everything a pad lowered here would."""

        if is_function_exit:
            newer_entry_is_silent = self._cleanup_entry_is_skipped_at_function_exit
        else:
            newer_entry_is_silent = self._cleanup_entry_is_skipped_in_scope
        return all(
            newer_entry_is_silent(entry) for entry in self._cleanup_vars[pad.covered :]
        )

    def _continue_cleanup_landing_pad(
        self: ExceptionLoweringHost, pad: CleanupLandingPad
    ) -> None:
        """End the landing pad being emitted with a branch into the body of ``pad``."""

        body_label = separate_cleanup_landing_pad_body(self._current_func, pad)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=body_label)
        )

    def _remember_cleanup_landing_pad(
        self: ExceptionLoweringHost,
        label: str,
        parent_unwind_label: str | None,
        start: int,
        *,
        is_function_exit: bool,
        end_block: MirBasicBlock,
    ) -> None:
        """Record a landing pad whose destruction depends on nothing but the cleanup list."""

        function = self._current_func
        if not function or not self._cleanup_landing_pads_depend_on_the_cleanup_list(
            is_function_exit
        ):
            return
        entries = self._cleanup_vars
        first = 0 if is_function_exit else start
        states = cleanup_landing_pad_entry_states(entries, first, self._class_cleanup_entry_state)
        if states is None:
            return
        self._reusable_cleanup_landing_pads.append(
            CleanupLandingPad(
                label,
                parent_unwind_label,
                first,
                len(entries),
                states,
                function=function,
                end_block=end_block,
            )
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
        continued = self._cleanup_landing_pad_to_continue(
            None, 0, is_function_exit=True
        )
        if continued is not None and self._cleanup_landing_pad_serves(
            continued, is_function_exit=True
        ):
            return continued.label
        cleanup_block = self._current_func.new_block("function_cleanup_landing")
        landing_pad = MirLandingPad(label=cleanup_block.label, cleanup=True)
        landing_pad_value = MirVar(name=f"%{cleanup_block.label}_lp")
        landing_pad.result = landing_pad_value
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY
        if continued is not None:
            # The body this pad continues into resumes with the exception that entered here.
            cleanup_block.instructions.append(
                store_exception_slot(
                    MirExceptionSlot.LANDING_PAD_VALUE, landing_pad_value
                )
            )

        saved_block = self._current_block
        self.activate_mir_block(cleanup_block)
        previous_cleanup_landing_state = self.set_zero_cost_cleanup_landing(True)
        try:
            if continued is None:
                if self._dynamic_cleanup_stack is not None:
                    self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
                else:
                    self._emit_cleanup_range(0, len(self._cleanup_vars))
                self._emit_constructor_initialized_fields_cleanup()
            else:
                # The body this pad continues into destroys the entries it covers as well.
                self._emit_cleanup_range(continued.covered, len(self._cleanup_vars))
        finally:
            _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing_state)
        if continued is None:
            self._current_block.terminator = MirResumeTerminator(
                landing_pad=landing_pad_value
            )
        else:
            self._continue_cleanup_landing_pad(continued)
        end_block = self._current_block
        self.activate_mir_block(saved_block)
        self._remember_cleanup_landing_pad(
            cleanup_block.label, None, 0, is_function_exit=True, end_block=end_block
        )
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

        for region in reversed(self._active_zero_cost_eh_regions()):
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
            region = self._active_zero_cost_eh_regions()[-1]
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
            [] if is_function_exit else self._temp_cleanup_entries_with_effect(start)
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

        continued = self._cleanup_landing_pad_to_continue(
            parent_unwind_label, start, is_function_exit=is_function_exit
        )
        if continued is not None and self._cleanup_landing_pad_serves(
            continued, is_function_exit=is_function_exit
        ):
            return continued.label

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
        if continued is not None:
            # The body this pad continues into rethrows the exception caught here.
            cleanup_block.instructions.append(
                store_exception_slot(MirExceptionSlot.CAUGHT_EXCEPTION, caught_exception)
            )
        previous_cleanup_landing_state = self.set_zero_cost_cleanup_landing(True)
        try:
            if continued is not None:
                # The body this pad continues into destroys the entries it covers as well.
                if is_function_exit:
                    self._emit_cleanup_range(continued.covered, len(cleanup_vars))
                else:
                    self._emit_temp_cleanup_entries(
                        self._temp_cleanup_entries_with_effect(continued.covered),
                        active_unwind=False,
                    )
            elif is_function_exit:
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
        if continued is None:
            active_cleanup_block.terminator = MirRethrowTerminator(
                caught_exception=caught_exception,
                unwind_label=parent_unwind_label,
            )
        else:
            self._continue_cleanup_landing_pad(continued)
        self.activate_mir_block(saved_block)
        self._remember_cleanup_landing_pad(
            cleanup_block.label,
            parent_unwind_label,
            start,
            is_function_exit=is_function_exit,
            end_block=active_cleanup_block,
        )
        return cleanup_block.label

    def _active_zero_cost_region_handles_scope_cleanup(
        self: ExceptionLoweringHost,
    ) -> bool:
        """Report whether a call lowered here unwinds to the landing pad of the innermost region.

        Only the regions of a ``finally`` clause have such a pad. It is filled in when the
        protected block ends, so it serves every call of the block, whatever is released in
        between. The region that receives what the ``finally`` body raises is not one of them:
        its pad ends the pending exception and destroys nothing of the body.
        """

        if not self._uses_zero_cost_exceptions():
            return False
        stack = self._zero_cost_eh_region_stack
        if not stack:
            return False
        name = stack[-1].name
        return (
            name.startswith("zero_finally") and name != FINALLY_BODY_UNWIND_REGION_NAME
        )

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
