"""Emit LLVM IR for call instruction dispatch and basic string builtins."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import (
    CallArgument,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    call_instruction_arguments,
    call_target_name,
    required_destination,
    required_lhs,
)
from cyc.codegen.call_codegen_host import CallCodegenHost
from cyc.codegen.container_runtime_contracts import ContainerIRFunctionLike

__all__: list[str] = ["CallCodegenDispatchAndStringBuiltinsMixin"]


class CallCodegenDispatchAndStringBuiltinsMixin:
    """Encapsulate LLVM call emission for dispatch_and_strings."""

    def _emit_call_instr(self: CallCodegenHost, instr: MirInstr) -> bool:
        """Dispatch MIR CALL and callable lifecycle instructions."""

        if instr.opcode == Opcode.CALLABLE_COPY:
            self._emit_callable_copy(instr)
            return True
        if instr.opcode == Opcode.CALLABLE_FREE:
            self._emit_callable_free(instr)
            return True
        if instr.opcode != Opcode.CALL:
            return False

        func_name = call_target_name(instr)
        args_raw = call_instruction_arguments(instr)

        if func_name == "_print":
            self._emit_print_call(args_raw)
            return True

        if func_name == "_str_literal":
            self._emit_str_literal_call(instr, args_raw)
            return True

        if func_name == "_function_ptr":
            self._emit_function_ptr_value(instr, args_raw)
            return True

        if func_name == "_closure_value":
            self._emit_closure_value(instr, args_raw)
            return True

        if required_lhs(instr).kind == "var":
            self._emit_indirect_function_call(instr, args_raw)
            return True

        grounded = self._grounding.function(func_name)
        if grounded:
            self._emit_grounded_call(instr, grounded, args_raw)
            return True

        support_fn = self._find_global(func_name)
        if self._is_function_value(support_fn):
            self._emit_llvm_function_call(instr, support_fn, args_raw)
            return True

        callee = self._func_cache.get(func_name)
        if callee is not None:
            self._emit_llvm_function_call(
                instr,
                cast(ContainerIRFunctionLike, callee),
                args_raw,
            )
            return True

        raise NameError(f"Unknown function during LLVM codegen: {func_name}")

    def _emit_print_call(self: CallCodegenHost, args_raw: list[CallArgument]) -> None:
        """Emit a print support call passing ``str`` as ``{ ptr, i64 }`` by value."""

        if len(args_raw) != 1 or not isinstance(args_raw[0], MirVar):
            raise TypeError("_print expects exactly one str value")
        str_val = self._get_operand(MirOperand(kind="var", value=args_raw[0]))
        fn = self._get_global("_print")
        if fn:
            if self._str_llvm_type is not None:
                str_val = self._coerce_value_to_type(str_val, self._str_llvm_type)
            _ = self._call(fn, [str_val])

    def _emit_str_literal_call(
        self: CallCodegenHost,
        instr: MirInstr,
        args_raw: list[CallArgument],
    ) -> None:
        """Create an internal global and string value for a UTF-8 literal."""

        data = args_raw[0] if args_raw and isinstance(args_raw[0], bytes) else b""
        arr_type = self._array_type(self._int8, len(data))
        idx = len(self._global_strs)
        gs = self._global_variable(f"str_{idx}", arr_type)
        self._global_strs.append(gs)
        self._set_initializer(gs, self._const(arr_type, bytearray(data)))
        self._set_global_constant(gs, True)
        self._set_linkage(gs, "internal")
        zero = self._const_i32(0)
        ptr = self._gep(gs, [zero, zero])
        value = self._null(self._str_llvm_type)
        value = self._insert_value(value, ptr, 0, name="str_ptr")
        value = self._insert_value(value, self._const_i64(len(data)), 1, name="str_val")
        _ = self._bind_mir_var(required_destination(instr), value)
