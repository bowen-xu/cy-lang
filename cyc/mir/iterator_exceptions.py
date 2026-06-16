"""Exception dispatch helpers for iterator-protocol lowering."""

from __future__ import annotations

from cyc.hir.nodes import HirPrimitiveType, PrimitiveKind
from cyc.mir.eh import MirThrowTerminator
from cyc.mir.exception_abi import ExceptionStateSlots, exception_state_value_slot
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class IteratorExceptionLoweringMixin:
    """Handle StopIteration termination and exception propagation for iterators."""

    def _alloc_iterator_exception_state(self) -> ExceptionStateSlots:
        return self._alloc_exception_state("iter_exc_state")

    def _emit_iterator_exception_dispatch(self, state: ExceptionStateSlots, body_block, merge_block) -> None:
        flag_value = self._load_int64(state.flag, "iter_exc_flag_value")
        has_exception = self._current_func.new_var("iter_has_exception")
        has_exception.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE,
            dest=has_exception,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=0),
        ))
        dispatch_block = self._current_func.new_block("for_iter_exception")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=has_exception),
            rhs=MirOperand(kind="const", value=(dispatch_block.label, body_block.label)),
        )

        self._current_block = dispatch_block
        exc_type_value = self._load_int64(exception_state_value_slot(state, "type_id"), "iter_exc_type_value")
        is_stop = self._compare_exception_type(exc_type_value, self._exception_type_id("StopIteration"))
        propagate_block = self._current_func.new_block("for_iter_propagate")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=is_stop),
            rhs=MirOperand(kind="const", value=(merge_block.label, propagate_block.label)),
        )

        self._current_block = propagate_block
        self._propagate_iterator_exception(state)

    def _emit_iterator_exception_only_dispatch(self, state: ExceptionStateSlots, merge_block) -> None:
        exc_type_value = self._load_int64(exception_state_value_slot(state, "type_id"), "iter_exc_type_value")
        is_stop = self._compare_exception_type(exc_type_value, self._exception_type_id("StopIteration"))
        propagate_block = self._current_func.new_block("for_iter_propagate")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=is_stop),
            rhs=MirOperand(kind="const", value=(merge_block.label, propagate_block.label)),
        )

        self._current_block = propagate_block
        self._propagate_iterator_exception(state)

    def _propagate_iterator_exception(self, state: ExceptionStateSlots) -> None:
        if self._exc_state is not None:
            self._copy_exception_state(state, self._exc_state, "iter_propagate", flag_name="iter_outer_exc_on")
            self._emit_current_scope_cleanups_for_exception()
            if self._try_stack:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=self._try_stack[-1]["check_label"]),
                )
            elif self._exc_state.propagates_to_caller:
                self._current_block.terminator = self._default_exception_return()
            else:
                self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            return
        if self._uses_zero_cost_exceptions():
            active_unwind_label = self._active_zero_cost_unwind_label()
            if active_unwind_label is None:
                self._emit_pending_destructors()
                self._emit_constructor_initialized_fields_cleanup()
                if self._current_block.terminator is None:
                    self._current_block.terminator = MirInstr(
                        opcode=Opcode.THROW,
                        lhs=MirOperand(kind="var", value=state.object),
                    )
                return
            self._emit_current_scope_cleanups_for_exception()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirThrowTerminator(
                    exception_object=state.object,
                    unwind_label=active_unwind_label,
                )
            return
        self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
