"""Translate regular, noreturn, and EH MIR terminators."""

from __future__ import annotations

from cyc.codegen.function_codegen_contracts import (
    branch_target_label,
    conditional_branch_labels,
    noreturn_argument_values,
    noreturn_callee_name,
    required_lhs,
)
from cyc.codegen.function_codegen_host import FunctionCodegenHost
from cyc.mir.eh import MirResumeTerminator
from cyc.mir.ir import MirInstr, MirTerminator, Opcode

__all__: list[str] = ["FunctionCodegenTerminatorsMixin"]


class FunctionCodegenTerminatorsMixin:
    """Map MIR terminators to backend return/branch/trap/EH control flow."""

    def _translate_terminator(
        self: FunctionCodegenHost,
        terminator: MirInstr | MirTerminator,
    ) -> None:
        """Translate a MIR basic block terminator."""

        if self._translate_eh_terminator(terminator):
            return
        if isinstance(terminator, MirResumeTerminator):
            _ = self._translate_eh_resume(terminator)
            return
        if not isinstance(terminator, MirInstr):
            raise TypeError("unsupported non-EH MIR terminator")

        if terminator.opcode == Opcode.RET:
            self._translate_return(terminator)
        elif terminator.opcode == Opcode.RET_VOID:
            _ = self._ret_void(builder=self._builder)
        elif terminator.opcode == Opcode.TRAP:
            panic = self._get_global("cy_panic_null_ref")
            _ = self._call(panic, [], builder=self._builder)
            _ = self._unreachable(builder=self._builder)
        elif terminator.opcode == Opcode.CALL_NORETURN:
            self._translate_noreturn_call(terminator)
        elif terminator.opcode == Opcode.EH_TERMINATE:
            self._emit_eh_terminate(self._get_operand(required_lhs(terminator)))
        elif terminator.opcode == Opcode.THROW:
            exception_object = (
                self._get_operand(terminator.lhs)
                if terminator.lhs is not None
                else None
            )
            self._emit_throw(exception_object)
        elif terminator.opcode == Opcode.BR:
            target = self._block_cache.get(branch_target_label(terminator))
            if target is not None:
                _ = self._branch(target, builder=self._builder)
        elif terminator.opcode == Opcode.BR_COND:
            self._translate_conditional_branch(terminator)

    def _translate_return(self: FunctionCodegenHost, terminator: MirInstr) -> None:
        """Emit RET according to the current MIR function return ABI."""

        value = (
            self._get_operand(terminator.lhs) if terminator.lhs is not None else None
        )
        if value is None:
            _ = self._ret_void(builder=self._builder)
            return

        current_function = self._current_mir_function
        mir_return_type = (
            current_function.return_type if current_function is not None else None
        )
        return_type = (
            self._llvm_return_type_for_function(current_function)
            if current_function is not None and mir_return_type is not None
            else self._function_return_type(self._current_function())
        )
        if value.type != return_type:
            value = self._coerce_value_to_type(
                value,
                return_type,
                target_unsigned=self._is_unsigned_type(mir_return_type),
            )
        _ = self._ret(value, builder=self._builder)

    def _translate_noreturn_call(
        self: FunctionCodegenHost, terminator: MirInstr
    ) -> None:
        """Call a zero-argument noreturn helper and emit unreachable."""

        callee_name = noreturn_callee_name(terminator)
        callee = self._func_cache.get(callee_name) if callee_name else None
        if callee is None and callee_name is not None:
            callee = self._find_global(callee_name)
        if not self._is_function_value(callee):
            raise NameError(
                f"Unknown noreturn callee during LLVM codegen: {callee_name}"
            )
        if noreturn_argument_values(terminator):
            raise NotImplementedError(
                "CALL_NORETURN currently supports only no-argument helpers"
            )
        _ = self._call(callee, [], builder=self._builder)
        _ = self._unreachable(builder=self._builder)

    def _translate_conditional_branch(
        self: FunctionCodegenHost, terminator: MirInstr
    ) -> None:
        """Emit the true/false branch according to the BR_COND payload."""

        condition = self._get_operand(required_lhs(terminator))
        true_label, false_label = conditional_branch_labels(terminator)
        true_block = self._block_cache.get(true_label)
        false_block = self._block_cache.get(false_label)
        if true_block is not None and false_block is not None:
            _ = self._cbranch(
                condition,
                true_block,
                false_block,
                builder=self._builder,
            )
