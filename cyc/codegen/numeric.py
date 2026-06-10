"""LLVM lowering helpers for numeric, comparison, and bitwise MIR opcodes."""

from __future__ import annotations

import llvmlite.ir as ll

from cyc.hir.nodes import HirRefType, HirCrefType, HirUnresolvedType
from cyc.mir.ir import Opcode


class NumericCodegenMixin:
    """Emit scalar arithmetic and comparison instructions for ``LLVMCodeGen``."""

    _ARITHMETIC_OPS = {
        Opcode.ZERO,
        Opcode.ADD,
        Opcode.SUB,
        Opcode.MUL,
        Opcode.DIV,
        Opcode.IDIV,
        Opcode.MOD,
        Opcode.NEG,
    }
    _COMPARE_OPS = {
        Opcode.CMP_EQ,
        Opcode.CMP_NE,
        Opcode.CMP_LT,
        Opcode.CMP_LE,
        Opcode.CMP_GT,
        Opcode.CMP_GE,
    }
    _BITWISE_OPS = {
        Opcode.AND,
        Opcode.OR,
        Opcode.XOR,
        Opcode.SHL,
        Opcode.SHR,
    }

    def _emit_numeric_instr(self, instr) -> bool:
        if instr.opcode in self._ARITHMETIC_OPS:
            self._emit_arithmetic_instr(instr)
            return True
        if instr.opcode in self._COMPARE_OPS:
            self._emit_compare_instr(instr)
            return True
        if instr.opcode in self._BITWISE_OPS:
            self._emit_bitwise_instr(instr)
            return True
        return False

    def _emit_arithmetic_instr(self, instr) -> None:
        builder = self._builder
        name = instr.dest.name.strip("%")

        if instr.opcode == Opcode.ZERO:
            result = self._zero_constant_for_type(instr.dest.type)
            self._bind_mir_var(instr.dest, result)
            self._mark_unsigned(result, instr.dest.type)
            return

        if instr.opcode == Opcode.ADD:
            left = self._get_operand(instr.lhs)
            right = self._get_operand(instr.rhs)
            if self._is_str_value(left) and self._is_str_value(right):
                result = self._emit_str_concat(left, right, name)
                self._bind_mir_var(instr.dest, result)
                return
            if instr.lhs and instr.rhs and instr.lhs.kind == "const" and instr.rhs.kind == "const":
                result = self._make_const(instr.lhs.value + instr.rhs.value, instr.dest.type)
            else:
                left, right = self._coerce_numeric_pair(left, right)
                result = builder.fadd(left, right, name=name) if self._is_float(left) or self._is_float(right) else builder.add(left, right, name=name)
            self._record_numeric_result(instr, result, mark_unsigned=True)
            return

        if instr.opcode == Opcode.NEG:
            operand = self._get_operand(instr.lhs)
            if self._is_float(operand):
                result = builder.fsub(ll.Constant(operand.type, 0.0), operand, name=name)
            else:
                result = builder.sub(ll.Constant(operand.type, 0), operand, name=name)
            self._record_numeric_result(instr, result, mark_unsigned=True)
            return

        left = self._get_operand(instr.lhs)
        right = self._get_operand(instr.rhs)
        left, right = self._coerce_numeric_pair(left, right)

        if instr.opcode == Opcode.SUB:
            result = builder.fsub(left, right, name=name) if self._is_float(left) or self._is_float(right) else builder.sub(left, right, name=name)
        elif instr.opcode == Opcode.MUL:
            result = builder.fmul(left, right, name=name) if self._is_float(left) or self._is_float(right) else builder.mul(left, right, name=name)
        elif instr.opcode == Opcode.DIV:
            if self._division_result_is_float(instr):
                left, right = self._coerce_division_pair_to_result_type(left, right, instr.dest.type)
                result = builder.fdiv(left, right, name=name)
            elif self._is_float(left) or self._is_float(right):
                result = builder.fdiv(left, right, name=name)
            elif self._is_unsigned(left):
                result = builder.udiv(left, right, name=name)
            else:
                result = builder.sdiv(left, right, name=name)
        elif instr.opcode == Opcode.IDIV:
            result = builder.udiv(left, right, name=name) if self._is_unsigned(left) else builder.sdiv(left, right, name=name)
        elif instr.opcode == Opcode.MOD:
            result = builder.urem(left, right, name=name) if self._is_unsigned(left) else builder.srem(left, right, name=name)
        else:
            raise NotImplementedError(f"Unsupported arithmetic opcode: {instr.opcode}")

        self._record_numeric_result(instr, result, mark_unsigned=True)

    def _emit_compare_instr(self, instr) -> None:
        left = self._get_operand(instr.lhs)
        right = self._get_operand(instr.rhs)
        name = instr.dest.name.strip("%")

        if self._compare_uses_class_equality(instr):
            result = self._emit_class_compare(left, right, self._mir_operand_hir_type(instr.lhs), name, instr.opcode)
            self._bind_mir_var(instr.dest, result)
            return

        if self._is_str_value(left) and self._is_str_value(right):
            result = self._emit_str_compare(left, right, instr.opcode, name)
            self._bind_mir_var(instr.dest, result)
            return

        if hasattr(left.type, "pointee") or hasattr(right.type, "pointee"):
            left, right = self._coerce_pointer_compare_pair(left, right)
            if instr.opcode not in {Opcode.CMP_EQ, Opcode.CMP_NE}:
                raise TypeError("pointer values support only == and !=")
            result = self._builder.icmp_unsigned(self._compare_predicate(instr.opcode), left, right, name=name)
            self._bind_mir_var(instr.dest, result)
            return

        left, right = self._coerce_numeric_pair(left, right)

        if self._is_float(left) or self._is_float(right):
            result = self._builder.fcmp_ordered(self._compare_predicate(instr.opcode), left, right, name=name)
        elif instr.opcode in {Opcode.CMP_LT, Opcode.CMP_LE, Opcode.CMP_GT, Opcode.CMP_GE} and self._is_unsigned(left):
            result = self._builder.icmp_unsigned(self._compare_predicate(instr.opcode), left, right, name=name)
        else:
            result = self._builder.icmp_signed(self._compare_predicate(instr.opcode), left, right, name=name)

        self._bind_mir_var(instr.dest, result)

    def _is_str_value(self, value: ll.Value) -> bool:
        return isinstance(value.type, ll.LiteralStructType) and str(value.type) == str(self._str_type)

    def _coerce_pointer_compare_pair(self, lhs: ll.Value, rhs: ll.Value) -> tuple[ll.Value, ll.Value]:
        if hasattr(lhs.type, "pointee") and isinstance(rhs.type, ll.IntType):
            return lhs, ll.Constant(lhs.type, None)
        if hasattr(rhs.type, "pointee") and isinstance(lhs.type, ll.IntType):
            return ll.Constant(rhs.type, None), rhs
        if lhs.type == rhs.type:
            return lhs, rhs
        if hasattr(lhs.type, "pointee") and hasattr(rhs.type, "pointee"):
            return lhs, self._builder.bitcast(rhs, lhs.type)
        raise TypeError(f"Cannot compare pointer value {lhs.type} with {rhs.type}")

    def _emit_str_compare(self, left: ll.Value, right: ll.Value, opcode: Opcode, name: str) -> ll.Value:
        if opcode not in {Opcode.CMP_EQ, Opcode.CMP_NE}:
            raise TypeError("str supports only == and !=")
        eq = self._emit_str_equal(left, right, f"{name}_eq")
        if opcode == Opcode.CMP_EQ:
            return eq
        return self._builder.not_(eq, name=name)

    def _compare_uses_class_equality(self, instr) -> bool:
        if instr.opcode not in {Opcode.CMP_EQ, Opcode.CMP_NE}:
            return False
        left_type = self._mir_operand_hir_type(instr.lhs)
        right_type = self._mir_operand_hir_type(instr.rhs)
        left_name = self._class_name_for_hir_type(left_type)
        right_name = self._class_name_for_hir_type(right_type)
        return left_name is not None and left_name == right_name

    def _mir_operand_hir_type(self, operand) -> object | None:
        if operand is None or getattr(operand, "kind", None) != "var":
            return getattr(operand, "type", None)
        value = getattr(operand, "value", None)
        return getattr(value, "type", None)

    def _class_name_for_hir_type(self, hir_type) -> str | None:
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            return None
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in getattr(self, "_hir_class_map", {}):
            return hir_type.name
        return None

    def _emit_class_compare(self, left: ll.Value, right: ll.Value, hir_type, name: str, opcode: Opcode) -> ll.Value:
        class_name = self._class_name_for_hir_type(hir_type)
        if class_name is None:
            raise TypeError(f"Cannot compare class values without a class type: {hir_type}")
        eq_fn = self._eq_wrapper_for_class(class_name)
        left_raw = self._emit_temp_ptr(left, self._llvm_type(hir_type), f"{name}_left")
        right_raw = self._emit_temp_ptr(right, self._llvm_type(hir_type), f"{name}_right")
        eq_i64 = self._builder.call(eq_fn, [left_raw, right_raw], name=f"{name}_eq")
        eq = self._builder.icmp_unsigned("!=", eq_i64, ll.Constant(self._int64, 0), name=f"{name}_eq_bool")
        if opcode == Opcode.CMP_EQ:
            return eq
        return self._builder.not_(eq, name=name)

    def _emit_str_concat(self, left: ll.Value, right: ll.Value, name: str) -> ll.Value:
        left_ptr = self._builder.extract_value(left, 0, name=f"{name}_left_ptr")
        left_len = self._builder.extract_value(left, 1, name=f"{name}_left_len")
        right_ptr = self._builder.extract_value(right, 0, name=f"{name}_right_ptr")
        right_len = self._builder.extract_value(right, 1, name=f"{name}_right_len")
        total_len = self._builder.add(left_len, right_len, name=f"{name}_len")
        raw = self._builder.call(
            self._llvm_module.get_global("cy_alloc"),
            [total_len, ll.Constant(self._int64, 1)],
            name=f"{name}_raw",
        )
        self._emit_str_copy_loop(raw, left_ptr, left_len, f"{name}_left")
        right_dest = self._builder.gep(raw, [left_len], name=f"{name}_right_dest")
        self._emit_str_copy_loop(right_dest, right_ptr, right_len, f"{name}_right")
        result = ll.Constant(self._str_type, None)
        result = self._builder.insert_value(result, raw, 0, name=f"{name}_value_ptr")
        return self._builder.insert_value(result, total_len, 1, name=name)

    def _emit_str_copy_loop(self, dest_ptr: ll.Value, src_ptr: ll.Value, length: ll.Value, name: str) -> None:
        func = self._builder.block.function
        start_block = self._builder.block
        cond_block = func.append_basic_block(f"{name}_copy_cond")
        body_block = func.append_basic_block(f"{name}_copy_body")
        done_block = func.append_basic_block(f"{name}_copy_done")
        self._builder.branch(cond_block)

        self._builder.position_at_end(cond_block)
        idx = self._builder.phi(self._int64, name=f"{name}_idx")
        idx.add_incoming(ll.Constant(self._int64, 0), start_block)
        has_next = self._builder.icmp_signed("<", idx, length, name=f"{name}_has_next")
        self._builder.cbranch(has_next, body_block, done_block)

        self._builder.position_at_end(body_block)
        src_byte_ptr = self._builder.gep(src_ptr, [idx], name=f"{name}_src")
        byte = self._builder.load(src_byte_ptr, name=f"{name}_byte")
        dest_byte_ptr = self._builder.gep(dest_ptr, [idx], name=f"{name}_dest")
        self._builder.store(byte, dest_byte_ptr)
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next")
        idx.add_incoming(next_idx, body_block)
        self._builder.branch(cond_block)

        self._builder.position_at_end(done_block)

    def _emit_str_equal(self, left: ll.Value, right: ll.Value, name: str) -> ll.Value:
        left_ptr = self._builder.extract_value(left, 0, name=f"{name}_left_ptr")
        left_len = self._builder.extract_value(left, 1, name=f"{name}_left_len")
        right_ptr = self._builder.extract_value(right, 0, name=f"{name}_right_ptr")
        right_len = self._builder.extract_value(right, 1, name=f"{name}_right_len")
        len_eq = self._builder.icmp_signed("==", left_len, right_len, name=f"{name}_len_eq")

        func = self._builder.function
        start_block = self._builder.block
        loop_block = func.append_basic_block(f"{name}_loop")
        body_block = func.append_basic_block(f"{name}_body")
        mismatch_block = func.append_basic_block(f"{name}_mismatch")
        equal_block = func.append_basic_block(f"{name}_equal")
        done_block = func.append_basic_block(f"{name}_done")
        self._builder.cbranch(len_eq, loop_block, mismatch_block)

        self._builder.position_at_end(loop_block)
        idx = self._builder.phi(self._int64, name=f"{name}_idx")
        idx.add_incoming(ll.Constant(self._int64, 0), start_block)
        done = self._builder.icmp_signed(">=", idx, left_len, name=f"{name}_done_cmp")
        self._builder.cbranch(done, equal_block, body_block)

        self._builder.position_at_end(body_block)
        left_char_ptr = self._builder.gep(left_ptr, [idx], name=f"{name}_left_char_ptr")
        right_char_ptr = self._builder.gep(right_ptr, [idx], name=f"{name}_right_char_ptr")
        left_char = self._builder.load(left_char_ptr, name=f"{name}_left_char")
        right_char = self._builder.load(right_char_ptr, name=f"{name}_right_char")
        char_eq = self._builder.icmp_unsigned("==", left_char, right_char, name=f"{name}_char_eq")
        next_idx = self._builder.add(idx, ll.Constant(self._int64, 1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        self._builder.cbranch(char_eq, loop_block, mismatch_block)

        self._builder.position_at_end(mismatch_block)
        self._builder.branch(done_block)
        mismatch_incoming = self._builder.block

        self._builder.position_at_end(equal_block)
        self._builder.branch(done_block)
        equal_incoming = self._builder.block

        self._builder.position_at_end(done_block)
        result = self._builder.phi(self._int1, name=name)
        result.add_incoming(ll.Constant(self._int1, 0), mismatch_incoming)
        result.add_incoming(ll.Constant(self._int1, 1), equal_incoming)
        return result

    def _emit_bitwise_instr(self, instr) -> None:
        left = self._get_operand(instr.lhs)
        right = self._get_operand(instr.rhs)
        name = instr.dest.name.strip("%")

        if instr.opcode in {Opcode.SHL, Opcode.SHR}:
            left, right = self._coerce_numeric_pair(left, right)

        if instr.opcode == Opcode.AND:
            result = self._builder.and_(left, right, name=name)
            mark_unsigned = False
        elif instr.opcode == Opcode.OR:
            result = self._builder.or_(left, right, name=name)
            mark_unsigned = False
        elif instr.opcode == Opcode.XOR:
            result = self._builder.xor(left, right, name=name)
            mark_unsigned = False
        elif instr.opcode == Opcode.SHL:
            result = self._builder.shl(left, right, name=name)
            mark_unsigned = True
        elif instr.opcode == Opcode.SHR:
            result = self._builder.lshr(left, right, name=name) if self._is_unsigned(left) else self._builder.ashr(left, right, name=name)
            mark_unsigned = True
        else:
            raise NotImplementedError(f"Unsupported bitwise opcode: {instr.opcode}")

        self._record_numeric_result(instr, result, mark_unsigned=mark_unsigned)

    def _zero_constant_for_type(self, hir_type):
        llvm_type = self._llvm_type(hir_type) if hir_type is not None else self._int64
        if isinstance(llvm_type, (ll.LiteralStructType, ll.ArrayType)):
            return ll.Constant(llvm_type, None)
        if hasattr(llvm_type, "pointee"):
            return ll.Constant(llvm_type, None)
        if isinstance(llvm_type, ll.DoubleType):
            return ll.Constant(llvm_type, 0.0)
        return ll.Constant(llvm_type, 0)

    def _record_numeric_result(self, instr, result, *, mark_unsigned: bool) -> None:
        self._bind_mir_var(instr.dest, result)
        if mark_unsigned:
            self._mark_unsigned(result, instr.dest.type)

    def _coerce_numeric_pair(self, lhs: ll.Value, rhs: ll.Value) -> tuple[ll.Value, ll.Value]:
        """Coerce numeric operands to compatible LLVM types for arithmetic/cmp."""
        if self._is_float(lhs) or self._is_float(rhs):
            target_type = self._double if isinstance(lhs.type, ll.DoubleType) or isinstance(rhs.type, ll.DoubleType) else ll.FloatType()
            if isinstance(lhs.type, ll.IntType):
                lhs = self._builder.uitofp(lhs, target_type) if self._is_unsigned(lhs) else self._builder.sitofp(lhs, target_type)
            if isinstance(rhs.type, ll.IntType):
                rhs = self._builder.uitofp(rhs, target_type) if self._is_unsigned(rhs) else self._builder.sitofp(rhs, target_type)
            return lhs, rhs

        if isinstance(lhs.type, ll.IntType) and isinstance(rhs.type, ll.IntType) and lhs.type.width != rhs.type.width:
            target_width = max(lhs.type.width, rhs.type.width)
            target_type = ll.IntType(target_width)
            if lhs.type.width < target_width:
                lhs_was_unsigned = self._is_unsigned(lhs)
                lhs = self._builder.zext(lhs, target_type)
                if lhs_was_unsigned:
                    self._mark_llvm_unsigned(lhs)
            elif lhs.type.width > target_width:
                lhs_was_unsigned = self._is_unsigned(lhs)
                lhs = self._builder.trunc(lhs, target_type)
                if lhs_was_unsigned:
                    self._mark_llvm_unsigned(lhs)
            if rhs.type.width < target_width:
                rhs_was_unsigned = self._is_unsigned(rhs)
                rhs = self._builder.zext(rhs, target_type)
                if rhs_was_unsigned:
                    self._mark_llvm_unsigned(rhs)
            elif rhs.type.width > target_width:
                rhs_was_unsigned = self._is_unsigned(rhs)
                rhs = self._builder.trunc(rhs, target_type)
                if rhs_was_unsigned:
                    self._mark_llvm_unsigned(rhs)
        return lhs, rhs

    def _is_float(self, value: ll.Value) -> bool:
        return isinstance(value.type, (ll.FloatType, ll.DoubleType))

    def _division_result_is_float(self, instr) -> bool:
        return isinstance(self._llvm_type(instr.dest.type), (ll.FloatType, ll.DoubleType))

    def _coerce_division_pair_to_result_type(self, lhs: ll.Value, rhs: ll.Value, hir_type) -> tuple[ll.Value, ll.Value]:
        target_type = self._llvm_type(hir_type)
        if not isinstance(target_type, (ll.FloatType, ll.DoubleType)):
            return lhs, rhs
        if lhs.type != target_type:
            lhs = self._coerce_value_to_type(lhs, target_type)
        if rhs.type != target_type:
            rhs = self._coerce_value_to_type(rhs, target_type)
        return lhs, rhs

    def _compare_predicate(self, opcode: Opcode) -> str:
        predicates = {
            Opcode.CMP_EQ: "==",
            Opcode.CMP_NE: "!=",
            Opcode.CMP_LT: "<",
            Opcode.CMP_LE: "<=",
            Opcode.CMP_GT: ">",
            Opcode.CMP_GE: ">=",
        }
        return predicates[opcode]
