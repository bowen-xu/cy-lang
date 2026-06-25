"""LLVM definitions for grounded builtins that must inline away."""

from __future__ import annotations

import re

from cyc.codegen.types import LLVMTypeCodegenMixin
from cyc.codegen.type_predicates import LLVMTypePredicateMixin

from cyc.grounding.grounded import GroundedFunction, Purity, inline_primitive_opcode, is_supported_inline_primitive

_COMPARE_PREDICATES = {
    "eq": "==",
    "ne": "!=",
    "lt": "<",
    "le": "<=",
    "gt": ">",
    "ge": ">=",
}


class InlineBuiltinCodegenMixin(LLVMTypeCodegenMixin, LLVMTypePredicateMixin):
    """Emit internal always-inline LLVM bodies for selected grounded builtins."""

    def _define_inline_builtin(self, grounded: GroundedFunction):
        symbol = grounded.c_symbol or grounded.name
        existing = self._llvm_module.globals.get(symbol)
        if self._is_function_value(existing) and not existing.is_declaration:
            return existing
        opcode = inline_primitive_opcode(grounded)
        if opcode is None:
            raise NotImplementedError(f"Unsupported inline grounded builtin: {symbol}")

        ret_type = self._llvm_type_name(grounded.return_type)
        arg_types = [self._llvm_type_name(t) for t in grounded.params]
        if self._is_function_value(existing):
            fn = existing
        else:
            fn = self._create_function(symbol, ret_type, arg_types)
        fn.linkage = "internal"
        fn.attributes.add("alwaysinline")
        fn.attributes.add("nounwind")
        if grounded.purity == Purity.READNONE:
            fn.attributes.add("readnone")

        block = fn.append_basic_block("entry")
        saved_builder = self._builder
        self._builder = self._ir_builder_at(block)
        if opcode == "pos":
            (operand,) = fn.args
            operand.name = "operand"
            result = operand
        elif opcode == "neg":
            (operand,) = fn.args
            operand.name = "operand"
            result = self._emit_inline_neg(operand, grounded)
        elif opcode == "invert":
            (operand,) = fn.args
            operand.name = "operand"
            result = self._emit_inline_invert(operand)
        elif opcode == "div":
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            lhs, rhs = self._coerce_inline_division_operands(lhs, rhs, ret_type, grounded)
            if self._is_float(lhs) or self._is_float(rhs):
                result = self._builder.fdiv(lhs, rhs, name="result")
            elif self._inline_type_is_unsigned(grounded.return_type):
                result = self._builder.udiv(lhs, rhs, name="result")
            else:
                result = self._builder.sdiv(lhs, rhs, name="result")
        elif opcode == "truncdiv":
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            lhs, rhs = self._coerce_inline_arithmetic_operands(lhs, rhs, ret_type, grounded)
            if self._is_float(lhs) or self._is_float(rhs):
                quotient = self._builder.fdiv(lhs, rhs, name="quotient")
                result = self._emit_float_trunc(quotient, name="result")
            elif self._inline_type_is_unsigned(grounded.return_type):
                result = self._builder.udiv(lhs, rhs, name="result")
            else:
                result = self._builder.sdiv(lhs, rhs, name="result")
        elif opcode == "add":
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_add_sub_mul(opcode, lhs, rhs, ret_type, grounded)
        elif opcode == "sub":
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_add_sub_mul(opcode, lhs, rhs, ret_type, grounded)
        elif opcode == "mul":
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_add_sub_mul(opcode, lhs, rhs, ret_type, grounded)
        elif opcode == "mod":
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            lhs, rhs = self._coerce_inline_arithmetic_operands(lhs, rhs, ret_type, grounded)
            if self._inline_type_is_unsigned(grounded.return_type):
                result = self._builder.urem(lhs, rhs, name="result")
            else:
                result = self._builder.srem(lhs, rhs, name="result")
        elif opcode in {"and", "or", "xor"}:
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_bitwise(opcode, lhs, rhs, ret_type, grounded)
        elif opcode in {"shl", "shr"}:
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_shift(opcode, lhs, rhs, ret_type, grounded)
        elif opcode in _COMPARE_PREDICATES:
            lhs, rhs = fn.args
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_compare(opcode, lhs, rhs, grounded)
        else:
            raise NotImplementedError(f"Unsupported inline opcode: {opcode}")
        self._builder.ret(result)
        self._builder = saved_builder
        return fn

    def _emit_inline_neg(self, operand, grounded: GroundedFunction):
        if self._is_float(operand):
            return self._builder.fsub(self._const(operand.type, 0.0), operand, name="result")
        return self._builder.sub(self._const(operand.type, 0), operand, name="result")

    def _emit_inline_invert(self, operand):
        return self._builder.xor(operand, self._const(operand.type, -1), name="result")

    def _emit_inline_add_sub_mul(
        self,
        opcode: str,
        lhs,
        rhs,
        ret_type,
        grounded: GroundedFunction,
    ):
        lhs, rhs = self._coerce_inline_arithmetic_operands(lhs, rhs, ret_type, grounded)
        if self._is_float(lhs):
            if opcode == "add":
                return self._builder.fadd(lhs, rhs, name="result")
            if opcode == "sub":
                return self._builder.fsub(lhs, rhs, name="result")
            if opcode == "mul":
                return self._builder.fmul(lhs, rhs, name="result")
        return self._emit_inline_integer_arithmetic(opcode, lhs, rhs, grounded)

    def _emit_inline_integer_arithmetic(
        self,
        opcode: str,
        lhs,
        rhs,
        grounded: GroundedFunction,
    ):
        if opcode == "add":
            result = self._builder.add(lhs, rhs, name="result")
        elif opcode == "sub":
            result = self._builder.sub(lhs, rhs, name="result")
        elif opcode == "mul":
            result = self._builder.mul(lhs, rhs, name="result")
        else:
            raise NotImplementedError(f"Unsupported integer arithmetic opcode: {opcode}")
        return result

    def _emit_inline_bitwise(
        self,
        opcode: str,
        lhs,
        rhs,
        ret_type,
        grounded: GroundedFunction,
    ):
        lhs, rhs = self._coerce_inline_arithmetic_operands(lhs, rhs, ret_type, grounded)
        if opcode == "and":
            return self._builder.and_(lhs, rhs, name="result")
        if opcode == "or":
            return self._builder.or_(lhs, rhs, name="result")
        if opcode == "xor":
            return self._builder.xor(lhs, rhs, name="result")
        raise NotImplementedError(f"Unsupported bitwise inline opcode: {opcode}")

    def _emit_inline_shift(
        self,
        opcode: str,
        lhs,
        rhs,
        ret_type,
        grounded: GroundedFunction,
    ):
        lhs = self._coerce_inline_value_to_type(lhs, ret_type, grounded.params[0], grounded.return_type)
        rhs = self._coerce_inline_value_to_type(rhs, ret_type, grounded.params[1], grounded.return_type)
        if opcode == "shl":
            return self._builder.shl(lhs, rhs, name="result")
        if opcode == "shr" and self._inline_type_is_unsigned(grounded.return_type):
            return self._builder.lshr(lhs, rhs, name="result")
        if opcode == "shr":
            return self._builder.ashr(lhs, rhs, name="result")
        raise NotImplementedError(f"Unsupported shift inline opcode: {opcode}")

    def _coerce_inline_arithmetic_operands(
        self,
        lhs,
        rhs,
        ret_type,
        grounded: GroundedFunction,
    ):
        if self._is_float_type(ret_type):
            return (
                self._coerce_inline_value_to_type(lhs, ret_type, grounded.params[0], grounded.return_type),
                self._coerce_inline_value_to_type(rhs, ret_type, grounded.params[1], grounded.return_type),
            )
        return (
            self._coerce_inline_value_to_type(lhs, ret_type, grounded.params[0], grounded.return_type),
            self._coerce_inline_value_to_type(rhs, ret_type, grounded.params[1], grounded.return_type),
        )

    def _coerce_inline_division_operands(
        self,
        lhs,
        rhs,
        ret_type,
        grounded: GroundedFunction,
    ):
        return (
            self._coerce_inline_value_to_type(lhs, ret_type, grounded.params[0], grounded.return_type),
            self._coerce_inline_value_to_type(rhs, ret_type, grounded.params[1], grounded.return_type),
        )

    def _emit_inline_compare(
        self,
        opcode: str,
        lhs,
        rhs,
        grounded: GroundedFunction,
    ):
        compare_type = self._inline_common_numeric_type(grounded.params[0], grounded.params[1])
        compare_type_name = self._inline_common_numeric_type_name(grounded.params[0], grounded.params[1])
        lhs = self._coerce_inline_value_to_type(lhs, compare_type, grounded.params[0], compare_type_name)
        rhs = self._coerce_inline_value_to_type(rhs, compare_type, grounded.params[1], compare_type_name)
        predicate = _COMPARE_PREDICATES[opcode]
        if self._is_float_type(compare_type):
            return self._builder.fcmp_ordered(predicate, lhs, rhs, name="result")
        if opcode in {"lt", "le", "gt", "ge"} and self._inline_type_is_unsigned(self._inline_common_numeric_type_name(grounded.params[0], grounded.params[1])):
            return self._builder.icmp_unsigned(predicate, lhs, rhs, name="result")
        return self._builder.icmp_signed(predicate, lhs, rhs, name="result")

    def _coerce_inline_value_to_type(
        self,
        value,
        target_type,
        source_type_name: str,
        target_type_name: str | None = None,
    ):
        converted = self._emit_inline_scalar_conversion(
            value,
            target_type,
            source_unsigned=self._inline_type_is_unsigned(source_type_name),
            target_unsigned=self._inline_type_is_unsigned(target_type_name or ""),
        )
        return value if converted is None else converted

    def _emit_inline_primitive_conversion(
        self,
        value,
        target_type,
        *,
        source_unsigned: bool = False,
        target_unsigned: bool = False,
    ):
        """Emit a primitive scalar conversion, or return None when not applicable."""
        return self._emit_inline_scalar_conversion(
            value,
            target_type,
            source_unsigned=source_unsigned,
            target_unsigned=target_unsigned,
        )

    def _emit_inline_scalar_conversion(
        self,
        value,
        target_type,
        *,
        source_unsigned: bool = False,
        target_unsigned: bool = False,
    ):
        if value.type == target_type:
            return value
        if self._is_int_type(value.type) and self._is_int_type(target_type):
            if value.type.width < target_type.width:
                return self._builder.zext(value, target_type) if source_unsigned else self._builder.sext(value, target_type)
            if value.type.width > target_type.width:
                return self._builder.trunc(value, target_type)
            return value
        if self._is_int_type(value.type) and self._is_float_type(target_type):
            return self._builder.uitofp(value, target_type) if source_unsigned else self._builder.sitofp(value, target_type)
        if self._is_float_type(value.type) and self._is_int_type(target_type):
            return self._emit_float_to_int_saturating_conversion(
                value,
                target_type,
                target_unsigned=target_unsigned,
            )
        if self._is_float32_type(value.type) and self._is_float64_type(target_type):
            return self._builder.fpext(value, target_type)
        if self._is_float64_type(value.type) and self._is_float32_type(target_type):
            return self._builder.fptrunc(value, target_type)
        return None

    def _inline_type_is_unsigned(self, type_name: str) -> bool:
        return type_name == "bool" or bool(re.match(r"^uint\d+$", type_name))

    def _inline_type_width(self, type_name: str) -> int:
        if type_name == "bool":
            return 1
        match = re.match(r"^(?:u?int|float)(\d+)$", type_name)
        if not match:
            return 64
        return int(match.group(1))

    def _emit_float_to_int_saturating_conversion(
        self,
        value,
        target_type,
        *,
        target_unsigned: bool,
    ):
        intrinsic_name = (
            f"llvm.fpto{'u' if target_unsigned else 's'}i.sat."
            f"{self._llvm_intrinsic_int_suffix(target_type)}."
            f"{self._llvm_intrinsic_float_suffix(value.type)}"
        )
        intrinsic = self._llvm_module.globals.get(intrinsic_name)
        if intrinsic is None:
            intrinsic = self._create_function(intrinsic_name, target_type, [value.type])
        return self._builder.call(intrinsic, [value], name="fptoui_sat" if target_unsigned else "fptosi_sat")

    def _llvm_intrinsic_int_suffix(self, typ) -> str:
        return f"i{typ.width}"

    def _llvm_intrinsic_float_suffix(self, typ) -> str:
        if self._is_float32_type(typ):
            return "f32"
        if self._is_float64_type(typ):
            return "f64"
        raise TypeError(f"unsupported floating-point LLVM type for conversion intrinsic: {typ}")

    def _inline_type_is_float_name(self, type_name: str) -> bool:
        return type_name.startswith("float")

    def _inline_common_numeric_type_name(self, lhs_type: str, rhs_type: str) -> str:
        if self._inline_type_is_float_name(lhs_type) or self._inline_type_is_float_name(rhs_type):
            width = max(
                self._inline_type_width(lhs_type) if self._inline_type_is_float_name(lhs_type) else 0,
                self._inline_type_width(rhs_type) if self._inline_type_is_float_name(rhs_type) else 0,
            )
            return f"float{width or 64}"
        width = max(self._inline_type_width(lhs_type), self._inline_type_width(rhs_type))
        if self._inline_type_is_unsigned(lhs_type) and self._inline_type_is_unsigned(rhs_type):
            return f"uint{width}"
        return f"int{width}"

    def _inline_common_numeric_type(self, lhs_type: str, rhs_type: str):
        return self._llvm_type_name(self._inline_common_numeric_type_name(lhs_type, rhs_type))

    def _emit_float_trunc(self, value, name: str):
        if self._is_float64_type(value.type):
            intrinsic_name = "llvm.trunc.f64"
        elif self._is_float32_type(value.type):
            intrinsic_name = "llvm.trunc.f32"
        else:
            raise TypeError(f"llvm.trunc requires a floating-point value, got {value.type}")
        fn = self._llvm_module.globals.get(intrinsic_name)
        if not self._is_function_value(fn):
            fn = self._create_function(intrinsic_name, value.type, [value.type])
        return self._builder.call(fn, [value], name=name)
