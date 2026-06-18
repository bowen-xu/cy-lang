"""MIR helpers for migration-period mixed exception ABI calls."""

from __future__ import annotations

from cyc.hir.nodes import HirFunction, HirPrimitiveType, HirUrefType, PrimitiveKind
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEndCatchInstr,
    MirLandingPad,
    MirThrowTerminator,
)
from cyc.mir.exception_abi import (
    ExceptionLoweringMode,
    append_exception_state_args,
    exception_object_values,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class ExceptionBridgeLoweringMixin:
    """Lower compatibility bridges between zero-cost and explicit-state calls."""

    def _append_legacy_exception_state_arg(self, args: list, state) -> bool:
        """Append the migration-period hidden exception-state argument."""

        return append_exception_state_args(args, state)

    def _new_clean_bridge_landing(self, name: str):
        mf = self._current_func
        landing_block = mf.new_block(name)
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=True,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label=landing_block.label)],
        )
        landing_pad.result = MirVar(name=f"%{landing_block.label}_lp")
        mf.locals.append(landing_pad.result)
        mf.landing_blocks[landing_block.label] = landing_pad
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY
        return landing_block, landing_pad

    def _emit_clean_bridge_landing_to_state(
        self,
        landing_block,
        landing_pad: MirLandingPad,
        state,
        *,
        flag_name: str,
        next_label: str,
    ) -> None:
        mf = self._current_func
        caught_exception = mf.new_var(f"{landing_block.label}_exception")
        caught_exception.type = HirUrefType()
        type_id = mf.new_var(f"{landing_block.label}_type")
        type_id.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        message_ptr = mf.new_var(f"{landing_block.label}_message_ptr")
        message_ptr.type = HirUrefType()
        message_len = mf.new_var(f"{landing_block.label}_message_len")
        message_len.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        payload = mf.new_var(f"{landing_block.label}_payload")
        payload.type = HirUrefType()
        message = mf.new_var(f"{landing_block.label}_message")
        message.type = HirPrimitiveType(kind=PrimitiveKind.STR)
        mf.locals.extend([caught_exception, type_id, message_ptr, message_len, payload, message])

        self._current_block = landing_block
        landing_block.instructions.extend([
            MirBeginCatchInstr(landing_pad=landing_pad.result, dest=caught_exception),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.TYPE_ID,
                dest=type_id,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_PTR,
                dest=message_ptr,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.MESSAGE_LEN,
                dest=message_len,
            ),
            MirCaughtExceptionFieldInstr(
                caught_exception=caught_exception,
                field=MirCaughtExceptionField.PAYLOAD,
                dest=payload,
            ),
            MirBuildStrValueInstr(ptr=message_ptr, length=message_len, dest=message),
        ])
        self._store_exception_values(
            state,
            exception_object_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            flag_name=flag_name,
        )
        landing_block.instructions.append(MirEndCatchInstr())
        landing_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_label),
        )

    def _prepare_zero_cost_runtime_callable_legacy_bridge(self, args: list):
        if not self._uses_zero_cost_exceptions() or self._exc_state is not None:
            return None
        state = self._alloc_exception_state("legacy_callable_exc_state")
        self._append_legacy_exception_state_arg(args, state)
        return state

    def _prepare_explicit_state_clean_runtime_callable_bridge(self):
        if self._exc_state is None or self._current_func is None:
            return None
        if self._current_func.exception_lowering_mode == ExceptionLoweringMode.ZERO_COST:
            return None
        return self._exc_state

    def _prepare_zero_cost_legacy_call_bridge(
        self,
        func: HirFunction | None,
        callee_name: str,
        args: list,
    ):
        if not self._uses_zero_cost_exceptions() or self._exc_state is not None:
            return None
        if not self._call_site_should_use_explicit_exception_abi(func, callee_name):
            return None
        state = self._alloc_exception_state("legacy_call_exc_state")
        self._append_legacy_exception_state_arg(args, state)
        return state

    def _prepare_explicit_state_clean_call_bridge(
        self,
        func: HirFunction | None,
    ):
        if self._exc_state is None or not isinstance(func, HirFunction):
            return None
        if self._current_func is None:
            return None
        if self._current_func.exception_lowering_mode == ExceptionLoweringMode.ZERO_COST:
            return None
        if self._call_site_should_use_explicit_exception_abi(func, self._lowered_function_name(func)):
            return None
        if not self._function_may_unwind_in_zero_cost_context(func, set()):
            return None
        return self._exc_state

    def _emit_call_with_explicit_state_clean_bridge(
        self,
        *,
        callee: MirOperand,
        args: list,
        dest,
        return_type,
        state,
    ) -> None:
        mf = self._current_func
        landing_block, landing_pad = self._new_clean_bridge_landing("clean_call_exception_landing")

        self._emit_call_or_invoke(
            callee=callee,
            args=args,
            dest=dest,
            return_type=return_type,
            unwind_label=landing_block.label,
        )
        normal_block = self._current_block
        check_block = mf.new_block("clean_call_exception_check")

        self._emit_clean_bridge_landing_to_state(
            landing_block,
            landing_pad,
            state,
            flag_name="clean_call_exc_on",
            next_label=check_block.label,
        )

        self._current_block = check_block
        self._emit_explicit_exception_state_check_after_call()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
        self._current_block = normal_block

    def _emit_call_with_zero_cost_legacy_bridge(
        self,
        *,
        callee: MirOperand,
        args: list,
        dest,
        return_type,
        state,
        unwind_label: str | None = None,
    ) -> None:
        self._emit_call_or_invoke(
            callee=callee,
            args=args,
            dest=dest,
            return_type=return_type,
            unwind_label=unwind_label,
            may_unwind_for_cleanup=True,
        )
        self._emit_zero_cost_legacy_call_exception_bridge(state, unwind_label=unwind_label)

    def _emit_zero_cost_legacy_call_exception_bridge(
        self,
        state,
        *,
        unwind_label: str | None = None,
    ) -> None:
        """Turn a legacy explicit-ABI call result into a zero-cost throw edge."""

        if self._current_block.terminator is not None:
            return
        mf = self._current_func
        flag_value = self._load_exception_state_flag(state, "legacy_call_flag")
        has_exception = mf.new_var("legacy_call_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))

        throw_block = mf.new_block("legacy_call_exception")
        normal_block = mf.new_block("legacy_call_no_exception")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(throw_block.label, normal_block.label)),
        )

        self._current_block = throw_block
        active_unwind_label = unwind_label
        if active_unwind_label is None:
            active_unwind_label = getattr(self, "_active_zero_cost_catch_cleanup_label", lambda: None)()
        if active_unwind_label is None:
            active_unwind_label = self._active_zero_cost_unwind_label()
        if active_unwind_label is None:
            self._emit_pending_destructors()
            self._emit_constructor_initialized_fields_cleanup()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.THROW,
                    lhs=MirOperand(kind="var", value=self._exception_state_object_value(state)),
                )
        else:
            self._emit_current_scope_cleanups_for_exception()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=self._exception_state_object_value(state),
                    unwind_label=active_unwind_label,
                )

        self._current_block = normal_block
