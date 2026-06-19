"""LLVM definitions for grounded builtins that must inline away."""

from __future__ import annotations

import re

import llvmlite.ir as ll

from cyc.grounding.grounded import GroundedFunction, Purity, inline_primitive_opcode, is_supported_inline_primitive

_COMPARE_PREDICATES = {
    "eq": "==",
    "ne": "!=",
    "lt": "<",
    "le": "<=",
    "gt": ">",
    "ge": ">=",
}


class InlineBuiltinCodegenMixin:
    """Emit internal always-inline LLVM bodies for selected grounded builtins."""

    def _define_inline_builtin(self, grounded: GroundedFunction) -> ll.Function:
        symbol = grounded.c_symbol or grounded.name
        existing = self._llvm_module.globals.get(symbol)
        if isinstance(existing, ll.Function) and not existing.is_declaration:
            return existing
        opcode = inline_primitive_opcode(grounded)
        if opcode is None:
            raise NotImplementedError(f"Unsupported inline grounded builtin: {symbol}")

        ret_type = self._llvm_type_name(grounded.return_type)
        arg_types = [self._llvm_type_name(t) for t in grounded.params]
        if isinstance(existing, ll.Function):
            fn = existing
        else:
            fn = ll.Function(self._llvm_module, ll.FunctionType(ret_type, arg_types), symbol)
        fn.linkage = "internal"
        fn.attributes.add("alwaysinline")
        fn.attributes.add("nounwind")
        if grounded.purity == Purity.READNONE:
            fn.attributes.add("readnone")

        block = fn.append_basic_block("entry")
        saved_builder = self._builder
        self._builder = ll.IRBuilder(block)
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

    def _emit_inline_neg(self, operand: ll.Value, grounded: GroundedFunction) -> ll.Value:
        if self._is_float(operand):
            return self._builder.fsub(ll.Constant(operand.type, 0.0), operand, name="result")
        return self._builder.sub(ll.Constant(operand.type, 0), operand, name="result")

    def _emit_inline_invert(self, operand: ll.Value) -> ll.Value:
        return self._builder.xor(operand, ll.Constant(operand.type, -1), name="result")

    def _emit_inline_add_sub_mul(
        self,
        opcode: str,
        lhs: ll.Value,
        rhs: ll.Value,
        ret_type: ll.Type,
        grounded: GroundedFunction,
    ) -> ll.Value:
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
        lhs: ll.Value,
        rhs: ll.Value,
        grounded: GroundedFunction,
    ) -> ll.Value:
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
        lhs: ll.Value,
        rhs: ll.Value,
        ret_type: ll.Type,
        grounded: GroundedFunction,
    ) -> ll.Value:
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
        lhs: ll.Value,
        rhs: ll.Value,
        ret_type: ll.Type,
        grounded: GroundedFunction,
    ) -> ll.Value:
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
        lhs: ll.Value,
        rhs: ll.Value,
        ret_type: ll.Type,
        grounded: GroundedFunction,
    ) -> tuple[ll.Value, ll.Value]:
        if isinstance(ret_type, (ll.FloatType, ll.DoubleType)):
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
        lhs: ll.Value,
        rhs: ll.Value,
        ret_type: ll.Type,
        grounded: GroundedFunction,
    ) -> tuple[ll.Value, ll.Value]:
        return (
            self._coerce_inline_value_to_type(lhs, ret_type, grounded.params[0], grounded.return_type),
            self._coerce_inline_value_to_type(rhs, ret_type, grounded.params[1], grounded.return_type),
        )

    def _emit_inline_compare(
        self,
        opcode: str,
        lhs: ll.Value,
        rhs: ll.Value,
        grounded: GroundedFunction,
    ) -> ll.Value:
        compare_type = self._inline_common_numeric_type(grounded.params[0], grounded.params[1])
        compare_type_name = self._inline_common_numeric_type_name(grounded.params[0], grounded.params[1])
        lhs = self._coerce_inline_value_to_type(lhs, compare_type, grounded.params[0], compare_type_name)
        rhs = self._coerce_inline_value_to_type(rhs, compare_type, grounded.params[1], compare_type_name)
        predicate = _COMPARE_PREDICATES[opcode]
        if isinstance(compare_type, (ll.FloatType, ll.DoubleType)):
            return self._builder.fcmp_ordered(predicate, lhs, rhs, name="result")
        if opcode in {"lt", "le", "gt", "ge"} and self._inline_type_is_unsigned(self._inline_common_numeric_type_name(grounded.params[0], grounded.params[1])):
            return self._builder.icmp_unsigned(predicate, lhs, rhs, name="result")
        return self._builder.icmp_signed(predicate, lhs, rhs, name="result")

    def _coerce_inline_value_to_type(
        self,
        value: ll.Value,
        target_type: ll.Type,
        source_type_name: str,
        target_type_name: str | None = None,
    ) -> ll.Value:
        converted = self._emit_inline_scalar_conversion(
            value,
            target_type,
            source_unsigned=self._inline_type_is_unsigned(source_type_name),
            target_unsigned=self._inline_type_is_unsigned(target_type_name or ""),
        )
        return value if converted is None else converted

    def _emit_inline_primitive_conversion(
        self,
        value: ll.Value,
        target_type: ll.Type,
        *,
        source_unsigned: bool = False,
        target_unsigned: bool = False,
    ) -> ll.Value | None:
        """Emit a primitive scalar conversion, or return None when not applicable."""
        return self._emit_inline_scalar_conversion(
            value,
            target_type,
            source_unsigned=source_unsigned,
            target_unsigned=target_unsigned,
        )

    def _emit_inline_scalar_conversion(
        self,
        value: ll.Value,
        target_type: ll.Type,
        *,
        source_unsigned: bool = False,
        target_unsigned: bool = False,
    ) -> ll.Value | None:
        if value.type == target_type:
            return value
        if isinstance(value.type, ll.IntType) and isinstance(target_type, ll.IntType):
            if value.type.width < target_type.width:
                return self._builder.zext(value, target_type) if source_unsigned else self._builder.sext(value, target_type)
            if value.type.width > target_type.width:
                return self._builder.trunc(value, target_type)
            return value
        if isinstance(value.type, ll.IntType) and isinstance(target_type, (ll.FloatType, ll.DoubleType)):
            return self._builder.uitofp(value, target_type) if source_unsigned else self._builder.sitofp(value, target_type)
        if isinstance(value.type, (ll.FloatType, ll.DoubleType)) and isinstance(target_type, ll.IntType):
            return self._emit_float_to_int_saturating_conversion(
                value,
                target_type,
                target_unsigned=target_unsigned,
            )
        if isinstance(value.type, ll.FloatType) and isinstance(target_type, ll.DoubleType):
            return self._builder.fpext(value, target_type)
        if isinstance(value.type, ll.DoubleType) and isinstance(target_type, ll.FloatType):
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
        value: ll.Value,
        target_type: ll.IntType,
        *,
        target_unsigned: bool,
    ) -> ll.Value:
        intrinsic_name = (
            f"llvm.fpto{'u' if target_unsigned else 's'}i.sat."
            f"{self._llvm_intrinsic_int_suffix(target_type)}."
            f"{self._llvm_intrinsic_float_suffix(value.type)}"
        )
        intrinsic = self._llvm_module.globals.get(intrinsic_name)
        if intrinsic is None:
            intrinsic = ll.Function(
                self._llvm_module,
                ll.FunctionType(target_type, [value.type]),
                intrinsic_name,
            )
        return self._builder.call(intrinsic, [value], name="fptoui_sat" if target_unsigned else "fptosi_sat")

    def _llvm_intrinsic_int_suffix(self, typ: ll.IntType) -> str:
        return f"i{typ.width}"

    def _llvm_intrinsic_float_suffix(self, typ: ll.Type) -> str:
        if isinstance(typ, ll.FloatType):
            return "f32"
        if isinstance(typ, ll.DoubleType):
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

    def _inline_common_numeric_type(self, lhs_type: str, rhs_type: str) -> ll.Type:
        return self._llvm_type_name(self._inline_common_numeric_type_name(lhs_type, rhs_type))

    def _emit_float_trunc(self, value: ll.Value, name: str) -> ll.Value:
        if isinstance(value.type, ll.DoubleType):
            intrinsic_name = "llvm.trunc.f64"
        elif isinstance(value.type, ll.FloatType):
            intrinsic_name = "llvm.trunc.f32"
        else:
            raise TypeError(f"llvm.trunc requires a floating-point value, got {value.type}")
        fn = self._llvm_module.globals.get(intrinsic_name)
        if not isinstance(fn, ll.Function):
            fn = ll.Function(self._llvm_module, ll.FunctionType(value.type, [value.type]), intrinsic_name)
        return self._builder.call(fn, [value], name=name)
