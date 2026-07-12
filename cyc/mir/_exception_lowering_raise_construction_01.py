"""Exception lowering 的 raise_construction 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    DEFAULT_EH_PERSONALITY,
    HirCall,
    HirFunction,
    HirNameRef,
    HirRaise,
    HirUrefType,
    MirBeginCatchInstr,
    MirCatchClause,
    MirCatchCleanupLayout,
    MirCatchLandingSequence,
    MirEHRegion,
    MirInstr,
    MirLandingPad,
    MirOperand,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
    MirVar,
    Opcode,
)

class _ExceptionLoweringRaiseConstruction01:
    """封装 raise_construction 相关的 zero-cost EH 行为。"""

    def _init_exception_lowering_state(self) -> None:
        self._exc_state = None
        self._try_stack: list[dict] = []
        self._except_exception_type_stack: list[MirVar] = []
        self._except_exception_payload_class_stack: list[str | None] = []
        self._except_exception_decl_stack: list[object | None] = []
        self._except_record_view_alias_stack: list[set[str]] = []
        self._finally_pending_exception_stack: list[object | None] = []
        self._zero_cost_finally_pending_exception_stack: list[MirCatchLandingSequence | None] = []
        self._zero_cost_eh_region_stack: list[MirEHRegion] = []
        self._zero_cost_catch_sequence_stack: list[MirCatchLandingSequence] = []
        self._zero_cost_catch_cleanup_stack: list[MirCatchCleanupLayout] = []
        self._zero_cost_try_transferred_class_cleanup_stack: list[set[str]] = []
        self._suppress_zero_cost_catch_body_consumption = False

    def _lower_raise(self, stmt: HirRaise):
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
        if self._is_user_exception_object_raise(stmt) and self._uses_zero_cost_exceptions() and self._zero_cost_catch_sequence_stack:
            self._lower_zero_cost_user_exception_object_reraise(stmt)
            return
        if (
            self._uses_zero_cost_exceptions()
            and self._zero_cost_catch_sequence_stack
            and not self._suppress_zero_cost_catch_body_consumption
            and self._zero_cost_catch_new_exception_raise_supported(
                stmt,
                current_func=self._current_func,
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
            thrown_object = self._build_zero_cost_raise_object(stmt) if self._uses_zero_cost_exceptions() else None
            if active_unwind_label is None:
                self._emit_pending_destructors()
                self._emit_constructor_initialized_fields_cleanup()
            else:
                self._emit_current_scope_cleanups_for_exception()
            unwind_label = active_unwind_label if thrown_object is not None else None
            if unwind_label is not None:
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=thrown_object.object,
                    unwind_label=unwind_label,
                )
                return
            self._current_block.terminator = MirInstr(
                opcode=Opcode.THROW if thrown_object is not None else Opcode.TRAP,
                lhs=MirOperand(kind="var", value=thrown_object.object) if thrown_object is not None else None,
            )
            return

        is_exception_record_raise = self._is_exception_record_raise(stmt)
        if self._explicit_catch_new_exception_can_store_before_cleanup(stmt):
            if self._is_user_exception_raise(stmt):
                self._lower_user_exception_raise(stmt)
            else:
                self._store_exception_payload(self._exc_state, stmt)
            self._emit_active_caught_exception_payload_cleanup()
            self._emit_exception_transfer(self._exc_state, emit_pending_destructors=True)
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

    def _is_stop_iteration_raise(self, stmt: HirRaise) -> bool:
        if stmt.expr is None:
            return False
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name == "StopIteration"
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name == "StopIteration"
        return False

    def _raise_exception_name(self, stmt: HirRaise) -> str:
        expr = stmt.expr
        if isinstance(expr, HirNameRef):
            return expr.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            return expr.callee.name
        raise NotImplementedError("raise currently supports only built-in exception names")

    def _uses_zero_cost_exceptions(self, func: HirFunction | None = None) -> bool:
        current_func = func or getattr(self, "_current_func", None)
        if isinstance(current_func, HirFunction):
            return True
        return current_func is not None and self._mir_function_uses_zero_cost_exception_abi(current_func)

    def _active_zero_cost_unwind_label(self) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        stack = getattr(self, "_zero_cost_eh_region_stack", None)
        if not stack:
            return None
        if self._current_block.zero_cost_finally_exception_consumed:
            if len(stack) < 2:
                return None
            return self._zero_cost_region_unwind_label(stack[-2])
        return self._zero_cost_region_unwind_label(stack[-1])

    def _zero_cost_function_cleanup_unwind_label(self, *, force: bool = False) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        if not self._current_func or not self._current_block:
            return None
        if not force and not self._cleanup_vars and not self._constructor_cleanup_has_initialized_fields():
            return None
        cleanup_block = self._current_func.new_block("function_cleanup_landing")
        landing_pad = MirLandingPad(label=cleanup_block.label, cleanup=True)
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self._current_block = cleanup_block
        previous_cleanup_landing_state = getattr(self, "_emitting_zero_cost_cleanup_landing", False)
        self._emitting_zero_cost_cleanup_landing = True
        try:
            self._emit_cleanup_range(0, len(self._cleanup_vars))
            self._emit_constructor_initialized_fields_cleanup()
        finally:
            self._emitting_zero_cost_cleanup_landing = previous_cleanup_landing_state
        self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
        self._current_block = saved_block
        return cleanup_block.label

    def _zero_cost_function_needs_cleanup(self) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        cleanup_vars = getattr(self, "_cleanup_vars", [])
        range_has_effect = getattr(self, "_cleanup_range_has_effect", None)
        has_cleanup = (
            range_has_effect(0, len(cleanup_vars))
            if range_has_effect is not None
            else bool(cleanup_vars)
        )
        return has_cleanup or self._constructor_cleanup_has_initialized_fields()

    def _zero_cost_remaining_cleanup_unwind_label(self, start: int, end: int) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        if not self._current_func or not self._current_block:
            return None
        if end <= start:
            return None
        range_has_effect = getattr(self, "_cleanup_range_has_effect", None)
        has_cleanup = (
            range_has_effect(start, end)
            if range_has_effect is not None
            else True
        )
        if not has_cleanup:
            return None

        cleanup_block = self._current_func.new_block("remaining_cleanup_landing")
        landing_pad = MirLandingPad(label=cleanup_block.label, cleanup=True)
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self._current_block = cleanup_block
        previous_cleanup_landing_state = getattr(self, "_emitting_zero_cost_cleanup_landing", False)
        self._emitting_zero_cost_cleanup_landing = True
        try:
            self._emit_cleanup_range(start, end)
        finally:
            self._emitting_zero_cost_cleanup_landing = previous_cleanup_landing_state
        self._current_block.terminator = MirResumeTerminator(landing_pad=landing_pad.result)
        self._current_block = saved_block
        return cleanup_block.label

    def _zero_cost_scope_cleanup_rethrow_unwind_label(self, parent_unwind_label: str | None) -> str | None:
        if not self._uses_zero_cost_exceptions() or parent_unwind_label is None:
            return None
        if not self._current_func or not self._current_block:
            return None
        scope_stack = getattr(self, "_scope_stack", [])
        cleanup_vars = getattr(self, "_cleanup_vars", [])
        start = scope_stack[-1] if scope_stack else 0
        range_has_effect = getattr(self, "_cleanup_range_has_effect", None)
        has_cleanup = (
            range_has_effect(start, len(cleanup_vars))
            if range_has_effect is not None
            else len(cleanup_vars) > start
        )
        if not has_cleanup:
            return parent_unwind_label

        cleanup_block = self._current_func.new_block("call_exception_cleanup")
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label=cleanup_block.label)],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        self._current_func.locals.append(landing_pad.result)
        self._current_func.landing_blocks[cleanup_block.label] = landing_pad
        if self._current_func.personality is None:
            self._current_func.personality = DEFAULT_EH_PERSONALITY

        saved_block = self._current_block
        self._current_block = cleanup_block
        caught_exception = self._current_func.new_var(f"{cleanup_block.label}_exception")
        caught_exception.type = HirUrefType()
        cleanup_block.instructions.append(MirBeginCatchInstr(
            landing_pad=landing_pad.result,
            dest=caught_exception,
        ))
        previous_cleanup_landing_state = getattr(self, "_emitting_zero_cost_cleanup_landing", False)
        self._emitting_zero_cost_cleanup_landing = True
        try:
            self._emit_cleanup_range(start, len(cleanup_vars))
        finally:
            self._emitting_zero_cost_cleanup_landing = previous_cleanup_landing_state
        previous = getattr(cleanup_block, "_cleanup_emitted_start", None)
        cleanup_block._cleanup_emitted_start = start if previous is None else min(previous, start)
        cleanup_block.terminator = MirRethrowTerminator(
            caught_exception=caught_exception,
            unwind_label=parent_unwind_label,
        )
        self._current_block = saved_block
        return cleanup_block.label

    def _active_zero_cost_region_handles_scope_cleanup(self) -> bool:
        if not self._uses_zero_cost_exceptions():
            return False
        stack = getattr(self, "_zero_cost_eh_region_stack", None)
        if not stack:
            return False
        region = stack[-1]
        name = region.get("name") if isinstance(region, dict) else getattr(region, "name", None)
        return isinstance(name, str) and name.startswith("zero_finally")

    def _outer_zero_cost_unwind_label(self) -> str | None:
        if not self._uses_zero_cost_exceptions():
            return None
        stack = getattr(self, "_zero_cost_eh_region_stack", None)
        if not stack or len(stack) < 2:
            return None
        return self._zero_cost_region_unwind_label(stack[-2])

    def _zero_cost_region_unwind_label(self, region) -> str | None:
        landing_pad = getattr(region, "landing_pad", None)
        if landing_pad is not None:
            return getattr(landing_pad, "label", None)
        if isinstance(region, dict):
            return region.get("unwind_label") or region.get("landing_label")
        return None
