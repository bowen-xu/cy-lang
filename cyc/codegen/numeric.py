"""LLVM lowering helpers for numeric, comparison, and bitwise MIR opcodes."""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_runtime_contracts import (
    ContainerIRIntegerTypeLike,
    ContainerIRValueLike,
)
from cyc.codegen.numeric_codegen_host import NumericCodegenHost
from cyc.codegen.value_codegen_contracts import (
    integer_type_width,
    ir_value_type,
    literal_struct_elements,
)
from cyc.hir.nodes import (
    HirCrefType,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["NumericCodegenMixin"]


class NumericCodegenMixin:
    """Emit scalar arithmetic and comparison instructions for ``LLVMCodeGen``."""

    _ARITHMETIC_OPS: frozenset[Opcode] = frozenset(
        {
            Opcode.ZERO,
            Opcode.ADD,
            Opcode.SUB,
            Opcode.MUL,
            Opcode.DIV,
            Opcode.IDIV,
            Opcode.MOD,
            Opcode.NEG,
        }
    )
    _COMPARE_OPS: frozenset[Opcode] = frozenset(
        {
            Opcode.CMP_EQ,
            Opcode.CMP_NE,
            Opcode.CMP_LT,
            Opcode.CMP_LE,
            Opcode.CMP_GT,
            Opcode.CMP_GE,
        }
    )
    _BITWISE_OPS: frozenset[Opcode] = frozenset(
        {
            Opcode.AND,
            Opcode.OR,
            Opcode.XOR,
            Opcode.SHL,
            Opcode.SHR,
        }
    )

    def _emit_numeric_instr(self: NumericCodegenHost, instr: MirInstr) -> bool:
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

    def _emit_arithmetic_instr(self: NumericCodegenHost, instr: MirInstr) -> None:
        if instr.dest is None:
            raise TypeError("numeric instruction requires a destination")
        name = instr.dest.name.strip("%")

        if instr.opcode == Opcode.ZERO:
            result = self._zero_constant_for_type(
                cast(HirType | None, instr.dest.type)
            )
            _ = self._bind_mir_var(instr.dest, result)
            self._mark_unsigned(result, cast(HirType | None, instr.dest.type))
            return

        if instr.opcode == Opcode.ADD:
            left = self._get_operand(instr.lhs)
            right = self._get_operand(instr.rhs)
            if self._is_str_operand(instr.lhs, left) and self._is_str_operand(
                instr.rhs, right
            ):
                result = self._emit_str_concat(left, right, name)
                _ = self._bind_mir_var(instr.dest, result)
                return
            if (
                instr.lhs
                and instr.rhs
                and instr.lhs.kind == "const"
                and instr.rhs.kind == "const"
            ):
                left_const = cast(int | float | bool, instr.lhs.value)
                right_const = cast(int | float | bool, instr.rhs.value)
                result = self._make_const(
                    left_const + right_const,
                    cast(HirType | None, instr.dest.type),
                )
            else:
                left, right = self._coerce_numeric_pair(left, right)
                result = (
                    self._fadd(left, right, name=name)
                    if self._is_float(left) or self._is_float(right)
                    else self._add(left, right, name=name)
                )
            self._record_numeric_result(instr, result, mark_unsigned=True)
            return

        if instr.opcode == Opcode.NEG:
            operand = self._get_operand(instr.lhs)
            if self._is_float(operand):
                result = self._fsub(
                    self._const(operand.type, 0.0), operand, name=name
                )
            else:
                result = self._sub(self._const(operand.type, 0), operand, name=name)
            self._record_numeric_result(instr, result, mark_unsigned=True)
            return

        left = self._get_operand(instr.lhs)
        right = self._get_operand(instr.rhs)
        left, right = self._coerce_numeric_pair(left, right)

        if instr.opcode == Opcode.SUB:
            result = (
                self._fsub(left, right, name=name)
                if self._is_float(left) or self._is_float(right)
                else self._sub(left, right, name=name)
            )
        elif instr.opcode == Opcode.MUL:
            result = (
                self._fmul(left, right, name=name)
                if self._is_float(left) or self._is_float(right)
                else self._mul(left, right, name=name)
            )
        elif instr.opcode == Opcode.DIV:
            if self._division_result_is_float(instr):
                left, right = self._coerce_division_pair_to_result_type(
                    left, right, instr.dest.type
                )
                result = self._fdiv(left, right, name=name)
            elif self._is_float(left) or self._is_float(right):
                result = self._fdiv(left, right, name=name)
            elif self._is_unsigned(left):
                result = self._udiv(left, right, name=name)
            else:
                result = self._sdiv(left, right, name=name)
        elif instr.opcode == Opcode.IDIV:
            result = (
                self._udiv(left, right, name=name)
                if self._is_unsigned(left)
                else self._sdiv(left, right, name=name)
            )
        elif instr.opcode == Opcode.MOD:
            result = (
                self._urem(left, right, name=name)
                if self._is_unsigned(left)
                else self._srem(left, right, name=name)
            )
        else:
            raise NotImplementedError(f"Unsupported arithmetic opcode: {instr.opcode}")

        self._record_numeric_result(instr, result, mark_unsigned=True)

    def _emit_compare_instr(self: NumericCodegenHost, instr: MirInstr) -> None:
        if instr.dest is None:
            raise TypeError("numeric comparison requires a destination")
        left = self._get_operand(instr.lhs)
        right = self._get_operand(instr.rhs)
        name = instr.dest.name.strip("%")

        if self._compare_uses_class_equality(instr):
            result = self._emit_class_compare(
                left, right, self._mir_operand_hir_type(instr.lhs), name, instr.opcode
            )
            _ = self._bind_mir_var(instr.dest, result)
            return

        if self._is_str_operand(instr.lhs, left) and self._is_str_operand(
            instr.rhs, right
        ):
            result = self._emit_str_compare(left, right, instr.opcode, name)
            _ = self._bind_mir_var(instr.dest, result)
            return

        left_type = self._mir_operand_hir_type(instr.lhs)
        right_type = self._mir_operand_hir_type(instr.rhs)
        # The null state of a phantom reference is determined by the object address; a None expression must still be evaluated first.
        if instr.opcode in {Opcode.CMP_EQ, Opcode.CMP_NE}:
            if isinstance(left_type, HirVrefType) and (
                isinstance(right_type, HirPrimitiveType)
                and right_type.kind == PrimitiveKind.NONETYPE
            ):
                left = self._extract_value(left, 0, name=f"{name}_left_obj")
                right = self._null(ir_value_type(left))
            elif isinstance(right_type, HirVrefType) and (
                isinstance(left_type, HirPrimitiveType)
                and left_type.kind == PrimitiveKind.NONETYPE
            ):
                right = self._extract_value(right, 0, name=f"{name}_right_obj")
                left = self._null(ir_value_type(right))

        if self._is_pointer_type(left.type) or self._is_pointer_type(right.type):
            left, right = self._coerce_pointer_compare_pair(left, right)
            if instr.opcode not in {Opcode.CMP_EQ, Opcode.CMP_NE}:
                raise TypeError("pointer values support only == and !=")
            result = self._icmp_unsigned(
                self._compare_predicate(instr.opcode), left, right, name=name
            )
            _ = self._bind_mir_var(instr.dest, result)
            return

        left, right = self._coerce_numeric_pair(left, right)

        if self._is_float(left) or self._is_float(right):
            result = self._fcmp_ordered(
                self._compare_predicate(instr.opcode), left, right, name=name
            )
        elif instr.opcode in {
            Opcode.CMP_LT,
            Opcode.CMP_LE,
            Opcode.CMP_GT,
            Opcode.CMP_GE,
        } and self._is_unsigned(left):
            result = self._icmp_unsigned(
                self._compare_predicate(instr.opcode), left, right, name=name
            )
        else:
            result = self._icmp_signed(
                self._compare_predicate(instr.opcode), left, right, name=name
            )

        _ = self._bind_mir_var(instr.dest, result)

    def _is_str_operand(
        self: NumericCodegenHost, operand: MirOperand | None, value: object
    ) -> bool:
        hir_type = self._mir_operand_hir_type(operand)
        if hir_type is not None:
            return self._is_str_hir_type(hir_type)
        return self._is_str_llvm_value(value)

    def _is_str_hir_type(self: NumericCodegenHost, hir_type: HirType | None) -> bool:
        return (
            isinstance(hir_type, HirPrimitiveType)
            and hir_type.kind == PrimitiveKind.STR
        )

    def _is_str_llvm_value(self: NumericCodegenHost, value: object) -> bool:
        typ = ir_value_type(value)
        if not self._is_literal_struct_type(typ):
            return False
        try:
            elements = literal_struct_elements(typ)
        except AttributeError:
            return self._llvm_types_equivalent(typ, self._str_type)
        if len(elements) != 2:
            return False
        return (
            self._is_pointer_type(elements[0])
            and self._is_int_type(elements[1])
            and integer_type_width(elements[1]) == 64
        )

    def _coerce_pointer_compare_pair(
        self: NumericCodegenHost,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]:
        lhs_type = ir_value_type(lhs)
        rhs_type = ir_value_type(rhs)
        if self._is_pointer_type(lhs_type) and self._is_int_type(rhs_type):
            return lhs, self._null(lhs_type)
        if self._is_pointer_type(rhs_type) and self._is_int_type(lhs_type):
            return self._null(rhs_type), rhs
        if lhs_type == rhs_type:
            return lhs, rhs
        if self._is_pointer_type(lhs_type) and self._is_pointer_type(rhs_type):
            return lhs, self._bitcast(rhs, lhs_type)
        raise TypeError(f"Cannot compare pointer value {lhs_type} with {rhs_type}")

    def _emit_str_compare(
        self: NumericCodegenHost, left: object, right: object, opcode: Opcode, name: str
    ) -> object:
        if opcode not in {Opcode.CMP_EQ, Opcode.CMP_NE}:
            raise TypeError("str supports only == and !=")
        eq = self._emit_str_equal(left, right, f"{name}_eq")
        if opcode == Opcode.CMP_EQ:
            return eq
        return self._not_(eq, name=name)

    def _compare_uses_class_equality(
        self: NumericCodegenHost, instr: MirInstr
    ) -> bool:
        if instr.opcode not in {Opcode.CMP_EQ, Opcode.CMP_NE}:
            return False
        left_type = self._mir_operand_hir_type(instr.lhs)
        right_type = self._mir_operand_hir_type(instr.rhs)
        left_name = self._class_name_for_hir_type(left_type)
        right_name = self._class_name_for_hir_type(right_type)
        return left_name is not None and left_name == right_name

    def _mir_operand_hir_type(
        self: NumericCodegenHost, operand: MirOperand | None
    ) -> HirType | None:
        if operand is None:
            return None
        if operand.kind != "var":
            return operand.type if isinstance(operand.type, HirType) else None
        value = operand.value
        return (
            value.type
            if isinstance(value, MirVar) and isinstance(value.type, HirType)
            else None
        )

    def _class_name_for_hir_type(
        self: NumericCodegenHost, hir_type: HirType | None
    ) -> str | None:
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            return None
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._hir_class_map
        ):
            return hir_type.name
        return None

    def _emit_class_compare(
        self: NumericCodegenHost,
        left: ContainerIRValueLike,
        right: ContainerIRValueLike,
        hir_type: HirType | None,
        name: str,
        opcode: Opcode,
    ) -> object:
        class_name = self._class_name_for_hir_type(hir_type)
        if class_name is None:
            raise TypeError(
                f"Cannot compare class values without a class type: {hir_type}"
            )
        eq_fn = self._eq_wrapper_for_class(class_name)
        left_raw = self._emit_temp_ptr(left, self._llvm_type(hir_type), f"{name}_left")
        right_raw = self._emit_temp_ptr(
            right, self._llvm_type(hir_type), f"{name}_right"
        )
        eq_i64 = self._call(eq_fn, [left_raw, right_raw], name=f"{name}_eq")
        eq = self._icmp_unsigned(
            "!=", eq_i64, self._const_i64(0), name=f"{name}_eq_bool"
        )
        if opcode == Opcode.CMP_EQ:
            return eq
        return self._not_(eq, name=name)

    def _emit_str_concat(
        self: NumericCodegenHost, left: object, right: object, name: str
    ) -> object:
        left_ptr = self._str_data_ptr(
            self._extract_value(left, 0, name=f"{name}_left_ptr"), f"{name}_left"
        )
        left_len = self._extract_value(left, 1, name=f"{name}_left_len")
        right_ptr = self._str_data_ptr(
            self._extract_value(right, 0, name=f"{name}_right_ptr"), f"{name}_right"
        )
        right_len = self._extract_value(right, 1, name=f"{name}_right_len")
        total_len = self._add(left_len, right_len, name=f"{name}_len")
        raw = self._call(
            self._get_global("cy_alloc"),
            [total_len, self._const_i64(1)],
            name=f"{name}_raw",
        )
        raw = self._bitcast(raw, self._ptr_to(self._int8), name=f"{name}_raw_bytes")
        self._emit_str_copy_loop(raw, left_ptr, left_len, f"{name}_left")
        right_dest = self._gep(raw, [left_len], name=f"{name}_right_dest")
        self._emit_str_copy_loop(right_dest, right_ptr, right_len, f"{name}_right")
        result = self._null(self._str_type)
        result = self._insert_value(result, raw, 0, name=f"{name}_value_ptr")
        return self._insert_value(result, total_len, 1, name=name)

    def _emit_str_copy_loop(
        self: NumericCodegenHost,
        dest_ptr: object,
        src_ptr: object,
        length: object,
        name: str,
    ) -> None:
        func = self._current_function()
        start_block = self._current_block()
        cond_block = self._append_basic_block(func, f"{name}_copy_cond")
        body_block = self._append_basic_block(func, f"{name}_copy_body")
        done_block = self._append_basic_block(func, f"{name}_copy_done")
        _ = self._branch(cond_block)

        self._position_at_end(cond_block)
        idx = self._phi(self._int64, name=f"{name}_idx")
        idx.add_incoming(self._const_i64(0), start_block)
        has_next = self._icmp_signed("<", idx, length, name=f"{name}_has_next")
        _ = self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        src_byte_ptr = self._gep(src_ptr, [idx], name=f"{name}_src")
        byte = self._load(src_byte_ptr, name=f"{name}_byte")
        dest_byte_ptr = self._gep(dest_ptr, [idx], name=f"{name}_dest")
        _ = self._store(byte, dest_byte_ptr)
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next")
        idx.add_incoming(next_idx, body_block)
        _ = self._branch(cond_block)

        self._position_at_end(done_block)

    def _emit_str_equal(
        self: NumericCodegenHost, left: object, right: object, name: str
    ) -> object:
        left_ptr = self._str_data_ptr(
            self._extract_value(left, 0, name=f"{name}_left_ptr"), f"{name}_left"
        )
        left_len = self._extract_value(left, 1, name=f"{name}_left_len")
        right_ptr = self._str_data_ptr(
            self._extract_value(right, 0, name=f"{name}_right_ptr"), f"{name}_right"
        )
        right_len = self._extract_value(right, 1, name=f"{name}_right_len")
        len_eq = self._icmp_signed("==", left_len, right_len, name=f"{name}_len_eq")

        func = self._current_function()
        start_block = self._current_block()
        loop_block = self._append_basic_block(func, f"{name}_loop")
        body_block = self._append_basic_block(func, f"{name}_body")
        mismatch_block = self._append_basic_block(func, f"{name}_mismatch")
        equal_block = self._append_basic_block(func, f"{name}_equal")
        done_block = self._append_basic_block(func, f"{name}_done")
        _ = self._cbranch(len_eq, loop_block, mismatch_block)

        self._position_at_end(loop_block)
        idx = self._phi(self._int64, name=f"{name}_idx")
        idx.add_incoming(self._const_i64(0), start_block)
        done = self._icmp_signed(">=", idx, left_len, name=f"{name}_done_cmp")
        _ = self._cbranch(done, equal_block, body_block)

        self._position_at_end(body_block)
        left_char_ptr = self._gep(left_ptr, [idx], name=f"{name}_left_char_ptr")
        right_char_ptr = self._gep(right_ptr, [idx], name=f"{name}_right_char_ptr")
        left_char = self._load(left_char_ptr, name=f"{name}_left_char")
        right_char = self._load(right_char_ptr, name=f"{name}_right_char")
        char_eq = self._icmp_unsigned(
            "==", left_char, right_char, name=f"{name}_char_eq"
        )
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        idx.add_incoming(next_idx, body_block)
        _ = self._cbranch(char_eq, loop_block, mismatch_block)

        self._position_at_end(mismatch_block)
        _ = self._branch(done_block)
        mismatch_incoming = self._current_block()

        self._position_at_end(equal_block)
        _ = self._branch(done_block)
        equal_incoming = self._current_block()

        self._position_at_end(done_block)
        result = self._phi(self._int1, name=name)
        result.add_incoming(self._const_i1(False), mismatch_incoming)
        result.add_incoming(self._const_i1(True), equal_incoming)
        return result

    def _str_data_ptr(self: NumericCodegenHost, value: object, name: str) -> object:
        return self._bitcast(value, self._ptr_to(self._int8), name=f"{name}_bytes")

    def _emit_bitwise_instr(self: NumericCodegenHost, instr: MirInstr) -> None:
        if instr.dest is None:
            raise TypeError("numeric bitwise instruction requires a destination")
        left = self._get_operand(instr.lhs)
        right = self._get_operand(instr.rhs)
        name = instr.dest.name.strip("%")

        if instr.opcode in {Opcode.SHL, Opcode.SHR}:
            left, right = self._coerce_numeric_pair(left, right)

        if instr.opcode == Opcode.AND:
            result = self._and_(left, right, name=name)
            mark_unsigned = False
        elif instr.opcode == Opcode.OR:
            result = self._or_(left, right, name=name)
            mark_unsigned = False
        elif instr.opcode == Opcode.XOR:
            result = self._xor(left, right, name=name)
            mark_unsigned = False
        elif instr.opcode == Opcode.SHL:
            result = self._shl(left, right, name=name)
            mark_unsigned = True
        elif instr.opcode == Opcode.SHR:
            result = (
                self._lshr(left, right, name=name)
                if self._is_unsigned(left)
                else self._ashr(left, right, name=name)
            )
            mark_unsigned = True
        else:
            raise NotImplementedError(f"Unsupported bitwise opcode: {instr.opcode}")

        self._record_numeric_result(instr, result, mark_unsigned=mark_unsigned)

    def _record_numeric_result(
        self: NumericCodegenHost,
        instr: MirInstr,
        result: object,
        *,
        mark_unsigned: bool,
    ) -> None:
        if instr.dest is None:
            raise TypeError("numeric result requires a destination")
        _ = self._bind_mir_var(instr.dest, result)
        if mark_unsigned:
            self._mark_unsigned(result, cast(HirType | None, instr.dest.type))

    def _coerce_numeric_pair(
        self: NumericCodegenHost,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]:
        """Coerce numeric operands to compatible LLVM types for arithmetic/cmp."""
        if self._is_float(lhs) or self._is_float(rhs):
            target_type = (
                self._double
                if self._is_float64_type(lhs.type) or self._is_float64_type(rhs.type)
                else self._float
            )
            if self._is_int_type(lhs.type):
                lhs = (
                    self._uitofp(lhs, target_type)
                    if self._is_unsigned(lhs)
                    else self._sitofp(lhs, target_type)
                )
            if self._is_int_type(rhs.type):
                rhs = (
                    self._uitofp(rhs, target_type)
                    if self._is_unsigned(rhs)
                    else self._sitofp(rhs, target_type)
                )
            return lhs, rhs

        if (
            self._is_int_type(lhs.type)
            and self._is_int_type(rhs.type)
            and cast(ContainerIRIntegerTypeLike, lhs.type).width
            != cast(ContainerIRIntegerTypeLike, rhs.type).width
        ):
            lhs_width = cast(ContainerIRIntegerTypeLike, lhs.type).width
            rhs_width = cast(ContainerIRIntegerTypeLike, rhs.type).width
            target_width = max(lhs_width, rhs_width)
            target_type = self._int_type(target_width)
            if lhs_width < target_width:
                lhs_was_unsigned = self._is_unsigned(lhs)
                lhs = self._zext(lhs, target_type)
                if lhs_was_unsigned:
                    self._mark_llvm_unsigned(lhs)
            elif lhs_width > target_width:
                lhs_was_unsigned = self._is_unsigned(lhs)
                lhs = self._trunc(lhs, target_type)
                if lhs_was_unsigned:
                    self._mark_llvm_unsigned(lhs)
            if rhs_width < target_width:
                rhs_was_unsigned = self._is_unsigned(rhs)
                rhs = self._zext(rhs, target_type)
                if rhs_was_unsigned:
                    self._mark_llvm_unsigned(rhs)
            elif rhs_width > target_width:
                rhs_was_unsigned = self._is_unsigned(rhs)
                rhs = self._trunc(rhs, target_type)
                if rhs_was_unsigned:
                    self._mark_llvm_unsigned(rhs)
        return lhs, rhs

    def _is_float(self: NumericCodegenHost, value: object) -> bool:
        return self._is_float_type(ir_value_type(value))

    def _division_result_is_float(
        self: NumericCodegenHost, instr: MirInstr
    ) -> bool:
        return self._is_float_type(
            self._llvm_type(cast(HirType | None, cast(MirVar, instr.dest).type))
        )

    def _coerce_division_pair_to_result_type(
        self: NumericCodegenHost,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
        hir_type: HirType | None,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]:
        target_type = self._llvm_type(hir_type)
        if not self._is_float_type(target_type):
            return lhs, rhs
        if lhs.type != target_type:
            lhs = self._coerce_value_to_type(lhs, target_type)
        if rhs.type != target_type:
            rhs = self._coerce_value_to_type(rhs, target_type)
        return lhs, rhs

    def _compare_predicate(self: NumericCodegenHost, opcode: Opcode) -> str:
        predicates = {
            Opcode.CMP_EQ: "==",
            Opcode.CMP_NE: "!=",
            Opcode.CMP_LT: "<",
            Opcode.CMP_LE: "<=",
            Opcode.CMP_GT: ">",
            Opcode.CMP_GE: ">=",
        }
        return predicates[opcode]
