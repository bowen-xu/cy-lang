"""LLVM definitions for grounded builtins that must inline away."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Protocol, cast

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.inline_builtins_host import InlineBuiltinCodegenHost
from cyc.codegen.type_predicates import LLVMTypePredicateMixin
from cyc.codegen.types import LLVMTypeCodegenMixin
from cyc.grounding.grounded import (
    GroundedFunction,
    Purity,
    inline_primitive_opcode,
)

__all__: list[str] = ["InlineBuiltinCodegenMixin"]


class _InlineIRValue(Protocol):
    """Declare the minimal IR value surface used by the inline primitive emitter."""

    type: object
    name: str


class _InlineIRIntegerType(Protocol):
    """Declare the minimal IR type surface required for integer conversions."""

    width: int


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

    if TYPE_CHECKING:
        _builder: object

    def _define_inline_builtin(
        self: InlineBuiltinCodegenHost, grounded: GroundedFunction
    ) -> ContainerIRFunctionLike:
        symbol = grounded.c_symbol or grounded.name
        existing = self._find_global(symbol)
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
        self._set_linkage(fn, "internal")
        self._function_add_attribute(fn, "alwaysinline")
        self._function_add_attribute(fn, "nounwind")
        if grounded.purity == Purity.READNONE:
            self._function_add_attribute(fn, "readnone")

        block = self._append_basic_block(fn, "entry")
        saved_builder = self._builder
        self._builder = self._ir_builder_at(block)
        if opcode == "pos":
            (operand,) = self._function_args(fn)
            operand.name = "operand"
            result = operand
        elif opcode == "neg":
            (operand,) = self._function_args(fn)
            operand.name = "operand"
            result = self._emit_inline_neg(operand, grounded)
        elif opcode == "invert":
            (operand,) = self._function_args(fn)
            operand.name = "operand"
            result = self._emit_inline_invert(operand)
        elif opcode == "div":
            lhs, rhs = self._function_args(fn)
            lhs.name = "lhs"
            rhs.name = "rhs"
            lhs, rhs = self._coerce_inline_division_operands(
                lhs, rhs, ret_type, grounded
            )
            if self._is_float(lhs) or self._is_float(rhs):
                result = self._fdiv(lhs, rhs, name="result")
            elif self._inline_type_is_unsigned(grounded.return_type):
                result = self._udiv(lhs, rhs, name="result")
            else:
                result = self._sdiv(lhs, rhs, name="result")
        elif opcode == "truncdiv":
            lhs, rhs = self._function_args(fn)
            lhs.name = "lhs"
            rhs.name = "rhs"
            lhs, rhs = self._coerce_inline_arithmetic_operands(
                lhs, rhs, ret_type, grounded
            )
            if self._is_float(lhs) or self._is_float(rhs):
                quotient = self._fdiv(lhs, rhs, name="quotient")
                result = self._emit_float_trunc(quotient, name="result")
            elif self._inline_type_is_unsigned(grounded.return_type):
                result = self._udiv(lhs, rhs, name="result")
            else:
                result = self._sdiv(lhs, rhs, name="result")
        elif opcode in {"add", "sub", "mul"}:
            lhs, rhs = self._function_args(fn)
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_add_sub_mul(opcode, lhs, rhs, ret_type, grounded)
        elif opcode == "mod":
            lhs, rhs = self._function_args(fn)
            lhs.name = "lhs"
            rhs.name = "rhs"
            lhs, rhs = self._coerce_inline_arithmetic_operands(
                lhs, rhs, ret_type, grounded
            )
            if self._inline_type_is_unsigned(grounded.return_type):
                result = self._urem(lhs, rhs, name="result")
            else:
                result = self._srem(lhs, rhs, name="result")
        elif opcode in {"and", "or", "xor"}:
            lhs, rhs = self._function_args(fn)
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_bitwise(opcode, lhs, rhs, ret_type, grounded)
        elif opcode in {"shl", "shr"}:
            lhs, rhs = self._function_args(fn)
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_shift(opcode, lhs, rhs, ret_type, grounded)
        elif opcode in _COMPARE_PREDICATES:
            lhs, rhs = self._function_args(fn)
            lhs.name = "lhs"
            rhs.name = "rhs"
            result = self._emit_inline_compare(opcode, lhs, rhs, grounded)
        else:
            raise NotImplementedError(f"Unsupported inline opcode: {opcode}")
        _ = self._ret(result)
        self._builder = saved_builder
        return fn

    def _emit_inline_neg(
        self: InlineBuiltinCodegenHost,
        operand: _InlineIRValue,
        _grounded: GroundedFunction,
    ) -> _InlineIRValue:
        if self._is_float(operand):
            return self._fsub(self._const(operand.type, 0.0), operand, name="result")
        return self._sub(self._const(operand.type, 0), operand, name="result")

    def _emit_inline_invert(
        self: InlineBuiltinCodegenHost, operand: _InlineIRValue
    ) -> _InlineIRValue:
        return self._xor(operand, self._const(operand.type, -1), name="result")

    def _emit_inline_add_sub_mul(
        self: InlineBuiltinCodegenHost,
        opcode: str,
        lhs: _InlineIRValue,
        rhs: _InlineIRValue,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> _InlineIRValue:
        lhs, rhs = self._coerce_inline_arithmetic_operands(lhs, rhs, ret_type, grounded)
        if self._is_float(lhs):
            if opcode == "add":
                return self._fadd(lhs, rhs, name="result")
            if opcode == "sub":
                return self._fsub(lhs, rhs, name="result")
            if opcode == "mul":
                return self._fmul(lhs, rhs, name="result")
        return self._emit_inline_integer_arithmetic(opcode, lhs, rhs, grounded)

    def _emit_inline_integer_arithmetic(
        self: InlineBuiltinCodegenHost,
        opcode: str,
        lhs: _InlineIRValue,
        rhs: _InlineIRValue,
        _grounded: GroundedFunction,
    ) -> _InlineIRValue:
        if opcode == "add":
            result = self._add(lhs, rhs, name="result")
        elif opcode == "sub":
            result = self._sub(lhs, rhs, name="result")
        elif opcode == "mul":
            result = self._mul(lhs, rhs, name="result")
        else:
            raise NotImplementedError(
                f"Unsupported integer arithmetic opcode: {opcode}"
            )
        return result

    def _emit_inline_bitwise(
        self: InlineBuiltinCodegenHost,
        opcode: str,
        lhs: _InlineIRValue,
        rhs: _InlineIRValue,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> _InlineIRValue:
        lhs, rhs = self._coerce_inline_arithmetic_operands(lhs, rhs, ret_type, grounded)
        if opcode == "and":
            return self._and_(lhs, rhs, name="result")
        if opcode == "or":
            return self._or_(lhs, rhs, name="result")
        if opcode == "xor":
            return self._xor(lhs, rhs, name="result")
        raise NotImplementedError(f"Unsupported bitwise inline opcode: {opcode}")

    def _emit_inline_shift(
        self: InlineBuiltinCodegenHost,
        opcode: str,
        lhs: _InlineIRValue,
        rhs: _InlineIRValue,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> _InlineIRValue:
        lhs = self._coerce_inline_value_to_type(
            lhs, ret_type, grounded.params[0], grounded.return_type
        )
        rhs = self._coerce_inline_value_to_type(
            rhs, ret_type, grounded.params[1], grounded.return_type
        )
        if opcode == "shl":
            return self._shl(lhs, rhs, name="result")
        if opcode == "shr" and self._inline_type_is_unsigned(grounded.return_type):
            return self._lshr(lhs, rhs, name="result")
        if opcode == "shr":
            return self._ashr(lhs, rhs, name="result")
        raise NotImplementedError(f"Unsupported shift inline opcode: {opcode}")

    def _coerce_inline_arithmetic_operands(
        self: InlineBuiltinCodegenHost,
        lhs: _InlineIRValue,
        rhs: _InlineIRValue,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> tuple[_InlineIRValue, _InlineIRValue]:
        if self._is_float_type(ret_type):
            return (
                self._coerce_inline_value_to_type(
                    lhs, ret_type, grounded.params[0], grounded.return_type
                ),
                self._coerce_inline_value_to_type(
                    rhs, ret_type, grounded.params[1], grounded.return_type
                ),
            )
        return (
            self._coerce_inline_value_to_type(
                lhs, ret_type, grounded.params[0], grounded.return_type
            ),
            self._coerce_inline_value_to_type(
                rhs, ret_type, grounded.params[1], grounded.return_type
            ),
        )

    def _coerce_inline_division_operands(
        self: InlineBuiltinCodegenHost,
        lhs: _InlineIRValue,
        rhs: _InlineIRValue,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> tuple[_InlineIRValue, _InlineIRValue]:
        return (
            self._coerce_inline_value_to_type(
                lhs, ret_type, grounded.params[0], grounded.return_type
            ),
            self._coerce_inline_value_to_type(
                rhs, ret_type, grounded.params[1], grounded.return_type
            ),
        )

    def _emit_inline_compare(
        self: InlineBuiltinCodegenHost,
        opcode: str,
        lhs: _InlineIRValue,
        rhs: _InlineIRValue,
        grounded: GroundedFunction,
    ) -> _InlineIRValue:
        compare_type = self._inline_common_numeric_type(
            grounded.params[0], grounded.params[1]
        )
        compare_type_name = self._inline_common_numeric_type_name(
            grounded.params[0], grounded.params[1]
        )
        lhs = self._coerce_inline_value_to_type(
            lhs, compare_type, grounded.params[0], compare_type_name
        )
        rhs = self._coerce_inline_value_to_type(
            rhs, compare_type, grounded.params[1], compare_type_name
        )
        predicate = _COMPARE_PREDICATES[opcode]
        if self._is_float_type(compare_type):
            return self._fcmp_ordered(predicate, lhs, rhs, name="result")
        if opcode in {"lt", "le", "gt", "ge"} and self._inline_type_is_unsigned(
            self._inline_common_numeric_type_name(
                grounded.params[0], grounded.params[1]
            )
        ):
            return self._icmp_unsigned(predicate, lhs, rhs, name="result")
        return self._icmp_signed(predicate, lhs, rhs, name="result")

    def _coerce_inline_value_to_type(
        self: InlineBuiltinCodegenHost,
        value: _InlineIRValue,
        target_type: object,
        source_type_name: str,
        target_type_name: str | None = None,
    ) -> _InlineIRValue:
        converted = self._emit_inline_scalar_conversion(
            value,
            target_type,
            source_unsigned=self._inline_type_is_unsigned(source_type_name),
            target_unsigned=self._inline_type_is_unsigned(target_type_name or ""),
        )
        return value if converted is None else converted

    def _emit_inline_primitive_conversion(
        self: InlineBuiltinCodegenHost,
        value: object,
        target_type: object,
        *,
        source_unsigned: bool = False,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike | None:
        """Emit a primitive scalar conversion, or return None when not applicable."""
        return self._emit_inline_scalar_conversion(
            cast(_InlineIRValue, value),
            target_type,
            source_unsigned=source_unsigned,
            target_unsigned=target_unsigned,
        )

    def _emit_inline_scalar_conversion(
        self: InlineBuiltinCodegenHost,
        value: _InlineIRValue,
        target_type: object,
        *,
        source_unsigned: bool = False,
        target_unsigned: bool = False,
    ) -> _InlineIRValue | None:
        if value.type == target_type:
            return value
        if self._is_int_type(value.type) and self._is_int_type(target_type):
            value_width = cast(_InlineIRIntegerType, value.type).width
            target_width = cast(_InlineIRIntegerType, target_type).width
            if value_width < target_width:
                return (
                    self._zext(value, target_type)
                    if source_unsigned
                    else self._sext(value, target_type)
                )
            if value_width > target_width:
                return self._trunc(value, target_type)
            return value
        if self._is_int_type(value.type) and self._is_float_type(target_type):
            return (
                self._uitofp(value, target_type)
                if source_unsigned
                else self._sitofp(value, target_type)
            )
        if self._is_float_type(value.type) and self._is_int_type(target_type):
            return self._emit_float_to_int_saturating_conversion(
                value,
                target_type,
                target_unsigned=target_unsigned,
            )
        if self._is_float32_type(value.type) and self._is_float64_type(target_type):
            return self._fpext(value, target_type)
        if self._is_float64_type(value.type) and self._is_float32_type(target_type):
            return self._fptrunc(value, target_type)
        return None

    def _inline_type_is_unsigned(
        self: InlineBuiltinCodegenHost, type_name: str
    ) -> bool:
        return type_name == "bool" or bool(re.match(r"^uint\d+$", type_name))

    def _inline_type_width(
        self: InlineBuiltinCodegenHost, type_name: str
    ) -> int:
        if type_name == "bool":
            return 1
        match = re.match(r"^(?:u?int|float)(\d+)$", type_name)
        if not match:
            return 64
        return int(match.group(1))

    def _emit_float_to_int_saturating_conversion(
        self: InlineBuiltinCodegenHost,
        value: _InlineIRValue,
        target_type: object,
        *,
        target_unsigned: bool,
    ) -> _InlineIRValue:
        intrinsic_name = (
            f"llvm.fpto{'u' if target_unsigned else 's'}i.sat."
            f"{self._llvm_intrinsic_int_suffix(target_type)}."
            f"{self._llvm_intrinsic_float_suffix(value.type)}"
        )
        intrinsic = self._find_global(intrinsic_name)
        if intrinsic is None:
            intrinsic = self._create_function(intrinsic_name, target_type, [value.type])
        return self._call(
            intrinsic, [value], name="fptoui_sat" if target_unsigned else "fptosi_sat"
        )

    def _llvm_intrinsic_int_suffix(
        self: InlineBuiltinCodegenHost, typ: _InlineIRIntegerType
    ) -> str:
        return f"i{typ.width}"

    def _llvm_intrinsic_float_suffix(
        self: InlineBuiltinCodegenHost, typ: object
    ) -> str:
        if self._is_float32_type(typ):
            return "f32"
        if self._is_float64_type(typ):
            return "f64"
        raise TypeError(
            f"unsupported floating-point LLVM type for conversion intrinsic: {typ}"
        )

    def _inline_type_is_float_name(
        self: InlineBuiltinCodegenHost, type_name: str
    ) -> bool:
        return type_name.startswith("float")

    def _inline_common_numeric_type_name(
        self: InlineBuiltinCodegenHost, lhs_type: str, rhs_type: str
    ) -> str:
        if self._inline_type_is_float_name(lhs_type) or self._inline_type_is_float_name(
            rhs_type
        ):
            width = max(
                self._inline_type_width(lhs_type)
                if self._inline_type_is_float_name(lhs_type)
                else 0,
                self._inline_type_width(rhs_type)
                if self._inline_type_is_float_name(rhs_type)
                else 0,
            )
            return f"float{width or 64}"
        width = max(
            self._inline_type_width(lhs_type), self._inline_type_width(rhs_type)
        )
        if self._inline_type_is_unsigned(lhs_type) and self._inline_type_is_unsigned(
            rhs_type
        ):
            return f"uint{width}"
        return f"int{width}"

    def _inline_common_numeric_type(
        self: InlineBuiltinCodegenHost, lhs_type: str, rhs_type: str
    ) -> object:
        return self._llvm_type_name(
            self._inline_common_numeric_type_name(lhs_type, rhs_type)
        )

    def _emit_float_trunc(
        self: InlineBuiltinCodegenHost,
        value: _InlineIRValue,
        name: str,
    ) -> _InlineIRValue:
        if self._is_float64_type(value.type):
            intrinsic_name = "llvm.trunc.f64"
        elif self._is_float32_type(value.type):
            intrinsic_name = "llvm.trunc.f32"
        else:
            raise TypeError(
                f"llvm.trunc requires a floating-point value, got {value.type}"
            )
        fn = self._find_global(intrinsic_name)
        if not self._is_function_value(fn):
            fn = self._create_function(intrinsic_name, value.type, [value.type])
        return self._call(fn, [value], name=name)
