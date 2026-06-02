"""LLVM lowering helpers for function calls."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.mir.ir import MirOperand, MirVar, Opcode


class CallCodegenMixin:
    """Emit direct Cy, support runtime, and grounded builtin calls."""

    def _emit_call_instr(self, instr) -> bool:
        if instr.opcode != Opcode.CALL:
            return False

        func_name = self._call_target_name(instr)
        args_raw = instr.rhs.value if isinstance(instr.rhs.value, list) else []

        if func_name == "_print":
            self._emit_print_call(args_raw)
            return True

        if func_name == "_str_literal":
            self._emit_str_literal_call(instr, args_raw)
            return True

        grounded = self._grounding.function(func_name)
        if grounded:
            self._emit_grounded_call(instr, grounded, args_raw)
            return True

        support_fn = self._llvm_module.globals.get(func_name)
        if isinstance(support_fn, ll.Function):
            self._emit_llvm_function_call(instr, support_fn, args_raw)
            return True

        callee = self._func_cache.get(func_name)
        if callee is not None:
            self._emit_llvm_function_call(instr, callee, args_raw)
            return True

        raise NameError(f"Unknown function during LLVM codegen: {func_name}")

    def _call_target_name(self, instr) -> str:
        if isinstance(instr.lhs.value, str):
            func_name = instr.lhs.value
        elif hasattr(instr.lhs.value, "name"):
            func_name = instr.lhs.value.name
        else:
            func_name = None
        if not func_name:
            raise NameError(f"Cannot resolve callee for CALL instruction: {instr}")
        return func_name

    def _emit_print_call(self, args_raw: list) -> None:
        if len(args_raw) != 1 or not isinstance(args_raw[0], MirVar):
            raise TypeError("_print expects exactly one str value")
        str_val = self._get_operand(MirOperand(kind="var", value=args_raw[0]))
        fn = self._llvm_module.get_global("_print")
        if fn:
            self._builder.call(fn, [str_val])

    def _emit_str_literal_call(self, instr, args_raw: list) -> None:
        data = args_raw[0] if args_raw and isinstance(args_raw[0], bytes) else b""
        arr_type = ll.ArrayType(self._int8, len(data))
        idx = len(self._global_strs)
        gs = ll.GlobalVariable(self._llvm_module, arr_type, name=f"str_{idx}")
        self._global_strs.append(gs)
        gs.initializer = ll.Constant(arr_type, bytearray(data))
        gs.global_constant = True
        gs.linkage = "internal"
        zero = ll.Constant(self._int32, 0)
        ptr = self._builder.gep(gs, [zero, zero])
        value = ll.Constant(self._str_llvm_type, None)
        value = self._builder.insert_value(value, ptr, 0, name="str_ptr")
        value = self._builder.insert_value(value, ll.Constant(self._int64, len(data)), 1, name="str_val")
        self._var_cache[instr.dest.name] = value

    def _emit_grounded_call(self, instr, grounded, args_raw: list) -> None:
        ll_args = []
        for arg in args_raw:
            if isinstance(arg, MirOperand):
                ll_args.append(self._get_operand(arg))
            elif isinstance(arg, MirVar):
                ll_args.append(self._get_operand(MirOperand(kind="var", value=arg)))
        fn = self._llvm_module.get_global(grounded.c_symbol or grounded.name)
        if fn:
            result = self._builder.call(fn, ll_args, name=instr.dest.name.strip("%"))
            self._var_cache[instr.dest.name] = result

    def _emit_llvm_function_call(self, instr, fn: ll.Function, args_raw: list) -> None:
        args = []
        for idx, arg in enumerate(args_raw):
            if isinstance(arg, MirVar):
                value = self._get_operand(MirOperand(kind="var", value=arg))
            else:
                value = self._get_operand(arg)
            if idx < len(fn.function_type.args):
                value = self._coerce_value_to_type(value, fn.function_type.args[idx])
            args.append(value)
        if isinstance(fn.function_type.return_type, ll.VoidType):
            self._builder.call(fn, args)
        else:
            result = self._builder.call(fn, args, name=instr.dest.name.strip("%"))
            self._var_cache[instr.dest.name] = result
