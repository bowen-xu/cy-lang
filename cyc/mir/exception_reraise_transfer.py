"""Zero-cost lowering responsibility slice 4 for exception lowering."""

from __future__ import annotations

from cyc.mir.exception_lowering_host import ExceptionLoweringHost

__all__: list[str] = ["ExceptionReraiseTransferMixin"]

from cyc.features.exceptions.contract import (
    exception_object_value_type,
    exception_record_field,
    exception_record_value_type,
)
from cyc.hir.nodes import (
    HirExpression,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.mir.eh import (
    MirBuildStrValueInstr,
    MirEndCatchInstr,
    MirRethrowTerminator,
    MirThrowTerminator,
)
from cyc.mir.exception_abi import (
    ExceptionObjectSlots,
    ExceptionObjectValues,
    exception_object_slots,
    exception_object_value_field,
    exception_object_values,
)
from cyc.mir.exception_lowering_contract import ExceptionLoweringStateSlots
from cyc.mir.ir import (
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


class ExceptionReraiseTransferMixin:
    """Encapsulate zero-cost EH behavior related to zero_cost_lowering."""

    def _lower_except_binding_reraise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> None:
        expr = stmt.expr
        except_decl = expr.resolved_def if isinstance(expr, HirNameRef) else None
        if (
            not isinstance(except_decl, HirVarDecl)
            or not except_decl.is_exception_binding
        ):
            raise TypeError("raise except binding requires except exception binding")

        if (
            self._uses_zero_cost_exceptions()
            and self._zero_cost_catch_sequence_stack
            and not self._suppress_zero_cost_catch_body_consumption
            and self._active_except_binding_decl() is except_decl
        ):
            self._emit_zero_cost_current_exception_rethrow()
            return

        if self._uses_zero_cost_exceptions():
            binding_slots = self._exception_slots_for_binding(except_decl)
            if binding_slots is None:
                raise TypeError("except binding is missing exception state slots")
            rethrown_payload = self._load_payload(
                binding_slots.payload, "reraise_binding_payload"
            )
            if (
                self._zero_cost_catch_sequence_stack
                and not self._suppress_zero_cost_catch_body_consumption
            ):
                current_class_name = (
                    self._except_exception_payload_class_stack[-1]
                    if self._except_exception_payload_class_stack
                    else None
                )
                current_sequence = self._zero_cost_catch_sequence_stack[-1]
                with self._without_zero_cost_catch_cleanup():
                    self._emit_current_scope_cleanups_for_exception()
                    self._emit_zero_cost_catch_consumed_cleanup_unless_payload(
                        current_class_name,
                        current_sequence,
                        rethrown_payload,
                    )
                    unwind_label = self._active_zero_cost_unwind_label()
                    if unwind_label is not None:
                        self._current_block.terminator = MirThrowTerminator(
                            exception_object=binding_slots.object,
                            unwind_label=unwind_label,
                        )
                        return
                    self._current_block.terminator = MirInstr(
                        opcode=Opcode.THROW,
                        lhs=MirOperand(kind="var", value=binding_slots.object),
                    )
                return
            self._emit_current_scope_cleanups_for_exception()
            unwind_label = self._active_zero_cost_unwind_label()
            if unwind_label is not None:
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=binding_slots.object,
                    unwind_label=unwind_label,
                )
                return
            self._current_block.terminator = MirInstr(
                opcode=Opcode.THROW,
                lhs=MirOperand(kind="var", value=binding_slots.object),
            )
            return

        if self._active_except_binding_decl() is not except_decl:
            self._emit_active_caught_exception_payload_cleanup()

        binding_slots = self._exception_slots_for_binding(except_decl)
        if binding_slots is None:
            raise TypeError("except binding is missing exception state slots")

        if self._exc_state is None:
            self._emit_exception_payload_cleanup_by_slots(
                binding_slots.payload,
                binding_slots.type_id,
                binding_slots.payload_class_name,
            )
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return

        self._copy_exception_object_slots_to_state(
            binding_slots,
            self._exc_state,
            "except_raise_exc",
            flag_name="exc_on",
        )
        self._emit_exception_transfer(self._exc_state, emit_pending_destructors=True)

    def _emit_zero_cost_current_exception_rethrow(self: ExceptionLoweringHost) -> None:
        sequence = self._zero_cost_catch_sequence_stack[-1]
        with self._without_zero_cost_catch_cleanup():
            unwind_label = self._active_zero_cost_unwind_label()
            if unwind_label is not None and unwind_label != "main_uncaught_landing":
                message = self._current_func.new_var("current_rethrow_message")
                message.type = HirUnresolvedType(name="str")
                self._current_block.instructions.append(
                    MirBuildStrValueInstr(
                        ptr=sequence.message_ptr,
                        length=sequence.message_len,
                        dest=message,
                    )
                )
                thrown_object = self._build_zero_cost_exception_object_from_values(
                    exception_object_values(
                        type_id=sequence.type_id,
                        message=message,
                        payload=sequence.payload,
                        payload_class_name=None,
                    ),
                    "current_rethrow",
                )
                self._emit_current_scope_cleanups_for_exception()
                self._current_block.instructions.append(MirEndCatchInstr())
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=thrown_object.object,
                    unwind_label=unwind_label,
                )
                return
            self._emit_current_scope_cleanups_for_exception()
            caught = sequence.caught_exception
            self._current_block.terminator = MirRethrowTerminator(
                caught_exception=caught,
                unwind_label=unwind_label,
            )

    def _lower_zero_cost_user_exception_object_reraise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> None:
        class_name, payload = self._lower_zero_cost_user_exception_object_payload(stmt)
        current_payload = self._zero_cost_catch_sequence_stack[-1].payload
        same_payload = self._current_func.new_var("user_obj_raise_same_payload")
        same_payload.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=same_payload,
                lhs=MirOperand(kind="var", value=payload),
                rhs=MirOperand(kind="var", value=current_payload),
            )
        )

        rethrow_block = self._current_func.new_block("user_obj_raise_rethrow_current")
        throw_block = self._current_func.new_block("user_obj_raise_throw_object")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=same_payload),
            rhs=MirOperand(
                kind="const", value=(rethrow_block.label, throw_block.label)
            ),
        )

        self.activate_mir_block(rethrow_block)
        self._emit_zero_cost_current_exception_rethrow()

        self.activate_mir_block(throw_block)
        current_class_name = (
            self._except_exception_payload_class_stack[-1]
            if self._except_exception_payload_class_stack
            else None
        )
        current_sequence = self._zero_cost_catch_sequence_stack[-1]
        with self._without_zero_cost_catch_cleanup():
            self._emit_current_scope_cleanups_for_exception()
            self._emit_zero_cost_catch_consumed_cleanup(
                current_class_name,
                current_sequence,
            )
            thrown_object = self._build_zero_cost_exception_object_from_values(
                exception_object_values(
                    type_id=self._type_id(HirUnresolvedType(name=class_name)),
                    message=None,
                    payload=payload,
                    payload_class_name=class_name,
                ),
                "throw_user_obj_exc",
            )
            unwind_label = self._active_zero_cost_unwind_label()
            if unwind_label is not None:
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=thrown_object.object,
                    unwind_label=unwind_label,
                )
                return
            self._current_block.terminator = MirInstr(
                opcode=Opcode.THROW,
                lhs=MirOperand(kind="var", value=thrown_object.object),
            )

    def _is_exception_record_raise(self: ExceptionLoweringHost, stmt: HirRaise) -> bool:
        return stmt.raise_metadata.is_exception_record

    def _lower_exception_record_raise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> None:
        if self._uses_zero_cost_exceptions():
            self._lower_zero_cost_exception_record_raise(stmt)
            return
        if self._exc_state is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return
        expression = stmt.expr
        if expression is None:
            raise TypeError("ExceptionRecord raise requires an expression")
        record_addr = (
            self._lower_lvalue_addr(expression)
            if self._is_lowerable_lvalue_expr(expression)
            else self._lower_record_temp_addr(expression)
        )
        record_values = self._load_exception_record_values(record_addr, "record_raise")
        payload_value = exception_object_value_field(record_values, "payload")
        if not isinstance(payload_value, MirVar):
            raise TypeError(
                "ExceptionRecord payload field did not lower to a MIR value"
            )
        self._emit_active_caught_exception_payload_cleanup_unless_payload(payload_value)
        self._store_exception_values(
            self._exc_state,
            record_values,
            flag_name="exc_on",
        )

    def _lower_zero_cost_exception_record_raise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> None:
        expression = stmt.expr
        if expression is None:
            raise TypeError("ExceptionRecord raise requires an expression")
        record_addr = (
            self._lower_lvalue_addr(expression)
            if self._is_lowerable_lvalue_expr(expression)
            else self._lower_record_temp_addr(expression)
        )
        record_values = self._load_exception_record_values(record_addr, "record_raise")
        thrown_object = self._build_zero_cost_exception_object_from_values(
            record_values, "record_raise"
        )
        self._emit_current_scope_cleanups_for_exception()
        unwind_label = self._active_zero_cost_unwind_label()
        if unwind_label is not None:
            self._current_block.terminator = MirThrowTerminator(
                exception_object=thrown_object.object,
                unwind_label=unwind_label,
            )
            return
        self._current_block.terminator = MirInstr(
            opcode=Opcode.THROW,
            lhs=MirOperand(kind="var", value=thrown_object.object),
        )

    def _build_zero_cost_exception_object_from_values(
        self: ExceptionLoweringHost,
        values: ExceptionObjectValues,
        name: str,
    ) -> ExceptionObjectSlots:
        obj = MirVar(name=f"%{name}_exc_obj", type=exception_object_value_type())
        self._current_func.locals.append(obj)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=obj)
        )
        slots = exception_object_slots(obj)
        self._bind_exception_object_field_slots(obj, slots)
        self._store_active_exception_object(slots, values)
        return slots

    def _lower_record_temp_addr(
        self: ExceptionLoweringHost,
        expr: HirExpression,
    ) -> MirVar:
        value, _ = self._lower_expr(expr)
        slot = self._current_func.new_var("record_raise_tmp")
        slot.type = exception_record_value_type()
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=slot),
            )
        )
        return slot

    def _exception_record_field_slot(
        self: ExceptionLoweringHost, record_addr: MirVar, field_name: str, name: str
    ) -> MirVar:
        field = exception_record_field(field_name)
        if field is None:
            raise KeyError(f"Unknown ExceptionRecord field {field_name}")
        slot = self._current_func.new_var(name)
        slot.type = field.type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=slot,
                lhs=MirOperand(kind="var", value=record_addr),
                rhs=MirOperand(kind="const", value=field.index),
            )
        )
        return slot

    def _load_exception_record_field(
        self: ExceptionLoweringHost, record_addr: MirVar, field_name: str, name: str
    ) -> MirVar:
        slot = self._exception_record_field_slot(
            record_addr, field_name, f"{name}_slot"
        )
        field = exception_record_field(field_name)
        if field is None:
            raise KeyError(f"Unknown ExceptionRecord field {field_name}")
        value = self._current_func.new_var(name)
        value.type = field.type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=slot),
            )
        )
        return value

    def _load_exception_record_values(
        self: ExceptionLoweringHost, record_addr: MirVar, name: str
    ) -> ExceptionObjectValues:
        return exception_object_values(
            type_id=self._load_exception_record_field(
                record_addr, "type_id", f"{name}_type"
            ),
            message=self._load_exception_record_field(
                record_addr, "message", f"{name}_message"
            ),
            payload=self._load_exception_record_field(
                record_addr, "payload", f"{name}_payload"
            ),
            payload_class_name=None,
        )

    def _active_except_binding_decl(
        self: ExceptionLoweringHost,
    ) -> HirVarDecl | None:
        if not self._except_exception_decl_stack:
            return None
        return self._except_exception_decl_stack[-1]

    def _emit_current_scope_cleanups_for_exception(self: ExceptionLoweringHost) -> None:
        start = self._scope_stack[-1] if self._scope_stack else 0
        start = self._active_zero_cost_cleanup_start(start)
        active_label = self._active_zero_cost_unwind_label()
        is_function_exit = self._is_function_exit_unwind_label(active_label)
        previous_propagating = self.set_propagating_exception_cleanup(True)
        try:
            if is_function_exit:
                if self._dynamic_cleanup_stack is not None:
                    self._emit_dynamic_cleanup_drain(mark=None, active_unwind=False)
                else:
                    self._emit_cleanup_range(0, len(self._cleanup_vars))
                self._emit_constructor_initialized_fields_cleanup()
            else:
                # Exception handled by enclosing try/except/finally: clean up only compiler temporaries; keep user variables alive.
                self._emit_temp_cleanup_entries(
                    self._cleanup_vars[start:], active_unwind=False
                )
        finally:
            _ = self.set_propagating_exception_cleanup(previous_propagating)
        previous = self._current_block.cleanup_emitted_start
        emitted_start = 0 if is_function_exit else start
        self._current_block.cleanup_emitted_start = (
            emitted_start if previous is None else min(previous, emitted_start)
        )

    def _emit_try_finally_uncaught_propagation(
        self: ExceptionLoweringHost,
        exc_state: ExceptionLoweringStateSlots,
        outer_exc_state: ExceptionLoweringStateSlots | None,
    ) -> None:
        if self._current_block.terminator is not None:
            return
        mf = self._current_func
        flag_value = self._load_exception_state_flag(exc_state, "finally_exc_flag")
        has_exception = mf.new_var("finally_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_NE,
                dest=has_exception,
                lhs=MirOperand(kind="var", value=flag_value),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        propagate_block = mf.new_block("finally_exception")
        normal_block = mf.new_block("finally_no_exception")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(
                kind="const", value=(propagate_block.label, normal_block.label)
            ),
        )

        self.activate_mir_block(propagate_block)
        transfer_state = exc_state
        if outer_exc_state is not None:
            self._copy_exception_state(
                exc_state, outer_exc_state, "finally_exc", flag_name="outer_exc_on"
            )
            transfer_state = outer_exc_state
        self._emit_exception_transfer(transfer_state, emit_pending_destructors=True)

        self.activate_mir_block(normal_block)

    def _emit_exception_transfer(
        self: ExceptionLoweringHost,
        exc_state: ExceptionLoweringStateSlots,
        *,
        emit_pending_destructors: bool = False,
    ) -> None:
        target_check_label = (
            self._try_stack[-1].check_label if self._try_stack else None
        )
        self._emit_active_finally_bodies(target_check_label=target_check_label)
        if self._current_block.terminator is not None:
            return
        if target_check_label is not None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=target_check_label),
            )
            return
        if emit_pending_destructors:
            self._emit_pending_destructors()
            if self._current_block.terminator is not None:
                return
        if self._exception_state_propagates_to_caller(exc_state):
            self._current_block.terminator = self._default_exception_return()
        else:
            self._emit_exception_payload_cleanup_before_trap(exc_state)
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
