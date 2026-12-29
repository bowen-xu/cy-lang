"""Responsibility slice 2 of zero_cost_lowering for exception lowering."""

from __future__ import annotations

from collections.abc import Sequence

from cyc.mir.exception_lowering_host import ExceptionLoweringHost

__all__: list[str] = ["ExceptionFinallyCleanupRegionsMixin"]

from cyc.hir.nodes import (
    HirBreak,
    HirClass,
    HirContinue,
    HirFor,
    HirFunction,
    HirIf,
    HirMatch,
    HirPrimitiveType,
    HirRaise,
    HirReturn,
    HirStatement,
    HirTry,
    HirUnresolvedType,
    HirUrefType,
    HirWhile,
    PrimitiveKind,
)
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    FINALLY_BODY_UNWIND_REGION_NAME,
    MirBeginCatchInstr,
    MirBuildStrValueInstr,
    MirCatchClause,
    MirCatchCleanupLayout,
    MirCatchLandingSequence,
    MirCaughtExceptionField,
    MirCaughtExceptionFieldInstr,
    MirEHRegion,
    MirEndCatchInstr,
    MirLandingPad,
    MirResumeTerminator,
    MirRethrowTerminator,
    MirThrowTerminator,
)
from cyc.mir.exception_abi import exception_object_values
from cyc.mir.ir import MirBasicBlock, MirVar
from cyc.mir.lower_contract import FinallyBody


def _statements_may_override_finally(
    statements: Sequence[HirStatement],
    *,
    loop_depth: int = 0,
) -> bool:
    for stmt in statements:
        if isinstance(stmt, (HirFunction, HirClass)):
            continue
        if isinstance(stmt, (HirReturn, HirRaise)):
            return True
        if isinstance(stmt, (HirBreak, HirContinue)):
            if loop_depth == 0:
                return True
            continue
        if isinstance(stmt, (HirFor, HirWhile)):
            if _statements_may_override_finally(stmt.body, loop_depth=loop_depth + 1):
                return True
            continue
        if isinstance(stmt, HirIf):
            if _statements_may_override_finally(stmt.then_body, loop_depth=loop_depth):
                return True
            if any(
                _statements_may_override_finally(elif_body, loop_depth=loop_depth)
                for _, elif_body in stmt.elif_clauses
            ):
                return True
            if stmt.else_body and _statements_may_override_finally(
                stmt.else_body, loop_depth=loop_depth
            ):
                return True
            continue
        if isinstance(stmt, HirMatch):
            if any(
                _statements_may_override_finally(case.body, loop_depth=loop_depth)
                for case in stmt.cases
            ):
                return True
            continue
        if isinstance(stmt, HirTry):
            if _statements_may_override_finally(stmt.body, loop_depth=loop_depth):
                return True
            if any(
                _statements_may_override_finally(except_body, loop_depth=loop_depth)
                for _, _, except_body in stmt.except_clauses
            ):
                return True
            if _statements_may_override_finally(
                stmt.finally_body, loop_depth=loop_depth
            ):
                return True
    return False


class ExceptionFinallyCleanupRegionsMixin:
    """Encapsulate zero-cost EH behavior for zero_cost_lowering."""

    def _build_zero_cost_finally_body_unwind_region(
        self: ExceptionLoweringHost,
        *,
        pending_landing_pad: MirLandingPad,
        parent_unwind_label: str | None,
        pending_exception: MirCatchLandingSequence | None,
    ) -> MirEHRegion:
        """Build the region that receives what the ``finally`` body raises.

        The landing pad ends the exception the body ran for, which destroys its payload, and
        lets the new one continue. When the new one leaves the function, the locals are
        destroyed as well. The pad destroys nothing the body owns: the values alive in the
        body are destroyed before an exception reaches it.

        Args:
            pending_landing_pad: Landing pad that received the pending exception; the
                exception is caught through it when the body ran without a catch.
            parent_unwind_label: Landing pad the pending exception was going to, ``None`` at
                the function exit.
            pending_exception: The exception the body runs for, or ``None`` when it was not
                caught because no statement of the body can override it.

        Returns:
            The region to lower the body in.
        """

        mf = self._current_func
        saved_block = self._current_block
        landing_block = mf.new_block(
            f"{FINALLY_BODY_UNWIND_REGION_NAME}_cleanup_landing"
        )
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=True,
            catches=[
                MirCatchClause(
                    type_name=None, type_id=None, target_label=landing_block.label
                ),
            ]
            if parent_unwind_label is not None
            else [],
        )
        landing_pad.result = MirVar(name=f"%{landing_block.label}_lp")
        mf.locals.append(landing_pad.result)
        mf.landing_blocks[landing_block.label] = landing_pad
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY

        self.activate_mir_block(landing_block)
        overridden = pending_exception
        if overridden is None:
            # No statement of the body can override the exception, so it was not caught; a
            # call of the body can still raise over it, and then its payload is destroyed
            # here as it would have been by the catch of the body.
            overridden = self._emit_zero_cost_finally_pending_exception_sequence(
                pending_landing_pad
            )
        self._emit_exception_payload_dynamic_value_cleanup(
            overridden.payload,
            overridden.type_id,
        )
        self._current_block.instructions.append(MirEndCatchInstr())
        is_function_exit = self._is_function_exit_unwind_label(parent_unwind_label)
        if is_function_exit and self._zero_cost_function_needs_cleanup():
            previous_cleanup_landing = self.set_zero_cost_cleanup_landing(True)
            try:
                if self._dynamic_cleanup_stack is not None:
                    self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
                else:
                    self._emit_cleanup_range(0, len(self._cleanup_vars))
                self._emit_constructor_initialized_fields_cleanup()
            finally:
                _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing)
        if parent_unwind_label is None:
            self._current_block.terminator = MirResumeTerminator(
                landing_pad=landing_pad.result
            )
        else:
            new_exception = self._emit_zero_cost_finally_pending_exception_sequence(
                landing_pad
            )
            self._current_block.terminator = MirRethrowTerminator(
                caught_exception=new_exception.caught_exception,
                unwind_label=parent_unwind_label,
            )
        self.activate_mir_block(saved_block)

        region = MirEHRegion(
            name=FINALLY_BODY_UNWIND_REGION_NAME, landing_pad=landing_pad
        )
        mf.eh_regions.append(region)
        return region

    def _build_zero_cost_finally_cleanup_region(
        self: ExceptionLoweringHost,
        finally_body: FinallyBody,
        *,
        region_name: str,
    ) -> tuple[
        MirBasicBlock,
        MirBasicBlock,
        MirLandingPad,
        MirEHRegion,
        bool,
        str | None,
    ]:
        mf = self._current_func
        parent_unwind_label = self._active_zero_cost_unwind_label()
        after_block = mf.new_block("zero_finally_after")
        cleanup_block = mf.new_block("zero_finally_cleanup")
        handles_override = self._finally_body_always_exits(
            finally_body
        ) or self._finally_body_may_override(finally_body)
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[
                MirCatchClause(
                    type_name=None, type_id=None, target_label=cleanup_block.label
                ),
            ]
            if handles_override or parent_unwind_label is not None
            else [],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        mf.locals.append(landing_pad.result)
        mf.landing_blocks[cleanup_block.label] = landing_pad
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY
        region = MirEHRegion(name=region_name, landing_pad=landing_pad)
        mf.eh_regions.append(region)
        return (
            after_block,
            cleanup_block,
            landing_pad,
            region,
            handles_override,
            parent_unwind_label,
        )

    def _finally_body_may_override(
        self: ExceptionLoweringHost,
        body: FinallyBody,
    ) -> bool:
        _ = self
        return _statements_may_override_finally(body)

    def _finally_body_always_raises(
        self: ExceptionLoweringHost,
        body: FinallyBody,
    ) -> bool:
        if not body:
            return False
        last = body[-1]
        if isinstance(last, HirRaise):
            return True
        if isinstance(last, HirIf):
            return (
                self._finally_body_always_raises(last.then_body)
                and all(
                    self._finally_body_always_raises(elif_body)
                    for _, elif_body in last.elif_clauses
                )
                and last.else_body is not None
                and self._finally_body_always_raises(last.else_body)
            )
        return False

    def _finally_body_always_exits(
        self: ExceptionLoweringHost,
        body: FinallyBody,
    ) -> bool:
        if not body:
            return False
        last = body[-1]
        if isinstance(last, (HirRaise, HirReturn, HirBreak, HirContinue)):
            return True
        if isinstance(last, HirIf):
            return (
                self._finally_body_always_exits(last.then_body)
                and all(
                    self._finally_body_always_exits(elif_body)
                    for _, elif_body in last.elif_clauses
                )
                and last.else_body is not None
                and self._finally_body_always_exits(last.else_body)
            )
        return False

    def _emit_zero_cost_finally_pending_exception_sequence(
        self: ExceptionLoweringHost,
        landing_pad: MirLandingPad,
    ) -> MirCatchLandingSequence:
        mf = self._current_func
        caught_exception = mf.new_var("zero_finally_exception")
        caught_exception.type = HirUrefType()
        type_id = mf.new_var("zero_finally_type")
        type_id.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        message_ptr = mf.new_var("zero_finally_message_ptr")
        message_ptr.type = HirUrefType()
        message_len = mf.new_var("zero_finally_message_len")
        message_len.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        payload = mf.new_var("zero_finally_payload")
        payload.type = HirUrefType()
        landing_result = landing_pad.result
        if landing_result is None:
            raise TypeError("zero-cost finally landing pad requires a result value")
        self._current_block.instructions.extend(
            [
                MirBeginCatchInstr(landing_pad=landing_result, dest=caught_exception),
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
            ]
        )
        return MirCatchLandingSequence(
            landing_pad=landing_pad,
            caught_exception=caught_exception,
            type_id=type_id,
            message_ptr=message_ptr,
            message_len=message_len,
            payload=payload,
        )

    def _build_zero_cost_catch_cleanup_layout(
        self: ExceptionLoweringHost,
        cleanup_class_name: str | None,
        landing_sequence: MirCatchLandingSequence,
        *,
        name_prefix: str,
    ) -> MirCatchCleanupLayout:
        """Create the unwind cleanup for calls emitted inside a catch body."""

        mf = self._current_func
        outer_unwind_label = self._active_zero_cost_unwind_label()
        cleanup_block = mf.new_block(f"{name_prefix}_catch_cleanup_landing")
        needs_caught_exception = (
            outer_unwind_label is not None or cleanup_class_name is not None
        )
        landing_pad = MirLandingPad(
            label=cleanup_block.label,
            cleanup=True,
            catches=[]
            if not needs_caught_exception
            else [
                MirCatchClause(
                    type_name=None, type_id=None, target_label=cleanup_block.label
                )
            ],
        )
        landing_pad.result = MirVar(name=f"%{cleanup_block.label}_lp")
        mf.locals.append(landing_pad.result)
        if mf.personality is None:
            mf.personality = DEFAULT_EH_PERSONALITY
        mf.landing_blocks[cleanup_block.label] = landing_pad
        region = MirEHRegion(
            name=f"{name_prefix}_catch_cleanup", landing_pad=landing_pad
        )
        mf.eh_regions.append(region)

        previous_block = self._current_block
        self.activate_mir_block(cleanup_block)
        is_function_exit = self._is_function_exit_unwind_label(outer_unwind_label)
        if not needs_caught_exception:
            self._emit_zero_cost_catch_consumed_cleanup(
                cleanup_class_name, landing_sequence
            )
            if is_function_exit and self._zero_cost_function_needs_cleanup():
                previous_cleanup_landing = self.set_zero_cost_cleanup_landing(True)
                try:
                    if self._dynamic_cleanup_stack is not None:
                        self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
                    else:
                        self._emit_cleanup_range(0, len(self._cleanup_vars))
                    self._emit_constructor_initialized_fields_cleanup()
                finally:
                    _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing)
            self._current_block.terminator = MirResumeTerminator(
                landing_pad=landing_pad.result
            )
            self.activate_mir_block(previous_block)
            return MirCatchCleanupLayout(
                region=region,
                landing_block=cleanup_block,
                landing_pad=landing_pad,
            )

        caught_exception = mf.new_var(f"{cleanup_block.label}_exception")
        caught_exception.type = HirUrefType()
        type_id = mf.new_var(f"{cleanup_block.label}_type")
        type_id.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        message_ptr = mf.new_var(f"{cleanup_block.label}_message_ptr")
        message_ptr.type = HirUrefType()
        message_len = mf.new_var(f"{cleanup_block.label}_message_len")
        message_len.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        payload = mf.new_var(f"{cleanup_block.label}_payload")
        payload.type = HirUrefType()
        cleanup_block.instructions.extend(
            [
                MirBeginCatchInstr(
                    landing_pad=landing_pad.result, dest=caught_exception
                ),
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
            ]
        )
        message = mf.new_var(f"{cleanup_block.label}_message")
        message.type = HirUnresolvedType(name="str")
        cleanup_block.instructions.append(
            MirBuildStrValueInstr(
                ptr=message_ptr,
                length=message_len,
                dest=message,
            )
        )
        thrown_object = self._build_zero_cost_exception_object_from_values(
            exception_object_values(
                type_id=type_id,
                message=message,
                payload=payload,
                payload_class_name=None,
            ),
            f"{cleanup_block.label}_rethrow",
        )
        self._current_block.instructions.append(MirEndCatchInstr())
        self._emit_zero_cost_catch_consumed_cleanup_unless_payload(
            cleanup_class_name,
            landing_sequence,
            payload,
        )
        if is_function_exit and self._zero_cost_function_needs_cleanup():
            previous_cleanup_landing = self.set_zero_cost_cleanup_landing(True)
            try:
                if self._dynamic_cleanup_stack is not None:
                    self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
                else:
                    self._emit_cleanup_range(0, len(self._cleanup_vars))
                self._emit_constructor_initialized_fields_cleanup()
            finally:
                _ = self.set_zero_cost_cleanup_landing(previous_cleanup_landing)
        self._current_block.terminator = MirThrowTerminator(
            exception_object=thrown_object.object,
            unwind_label=outer_unwind_label,
        )
        self.activate_mir_block(previous_block)
        return MirCatchCleanupLayout(
            region=region,
            landing_block=cleanup_block,
            landing_pad=landing_pad,
        )
