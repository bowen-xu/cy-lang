"""Declare static host capabilities consumed by inline builtin fragments."""

from collections.abc import Iterable
from typing import Protocol, TypeGuard, override

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.grounding.grounded import GroundedFunction

__all__: list[str] = ["InlineBuiltinCodegenHost"]


class InlineIRFunctionLike(ContainerIRFunctionLike, Protocol):
    """Declare the declaration marker for an inline function handle."""

    is_declaration: bool


class InlineBuiltinCodegenHost(ContainerRuntimeHost, Protocol):
    """Declare IR and type providers required for grounded builtin inline lowering."""

    _builder: object

    def _and_(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _ashr(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...

    def _const(self, typ: object, value: object) -> ContainerIRValueLike: ...
    def _create_function(
        self,
        name: str,
        return_type: object,
        argument_types: Iterable[object] = (),
    ) -> InlineIRFunctionLike: ...
    def _fadd(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _fcmp_ordered(
        self, operator: str, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _fdiv(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _fmul(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _fsub(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _find_global(self, name: str) -> object | None: ...
    def _function_add_attribute(self, function: object, attribute: str) -> None: ...
    def _is_float_type(self, typ: object) -> bool: ...
    def _is_function_value(
        self, value: object | None
    ) -> TypeGuard[InlineIRFunctionLike]: ...
    def _inline_type_is_unsigned(self, type_name: str) -> bool: ...
    def _llvm_type_name(self, name: str) -> object: ...
    def _llvm_type_for_name(self, name: str) -> object: ...
    @override
    def _ret(self, value: object) -> object: ...
    def _is_float(self, value: object) -> bool: ...
    def _is_float32_type(self, typ: object) -> bool: ...
    def _is_float64_type(self, typ: object) -> bool: ...
    def _lshr(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _or_(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _sext(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _shl(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    @override
    def _set_linkage(self, value: object, linkage: str) -> None: ...
    def _sub(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _sitofp(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _fpext(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _fptrunc(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _sdiv(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _udiv(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _srem(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _urem(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    @override
    def _xor(
        self, left: object, right: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _trunc(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...
    def _uitofp(
        self, value: object, target_type: object, *, name: str = ""
    ) -> ContainerIRValueLike: ...

    def _define_inline_builtin(
        self, grounded: GroundedFunction
    ) -> ContainerIRFunctionLike: ...
    def _emit_inline_neg(
        self, operand: ContainerIRValueLike, grounded: GroundedFunction
    ) -> ContainerIRValueLike: ...
    def _emit_inline_invert(
        self, operand: ContainerIRValueLike
    ) -> ContainerIRValueLike: ...
    def _emit_inline_add_sub_mul(
        self,
        opcode: str,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> ContainerIRValueLike: ...
    def _emit_inline_integer_arithmetic(
        self,
        opcode: str,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
        grounded: GroundedFunction,
    ) -> ContainerIRValueLike: ...
    def _emit_inline_bitwise(
        self,
        opcode: str,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> ContainerIRValueLike: ...
    def _emit_inline_shift(
        self,
        opcode: str,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> ContainerIRValueLike: ...
    def _emit_inline_compare(
        self,
        opcode: str,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
        grounded: GroundedFunction,
    ) -> ContainerIRValueLike: ...
    def _coerce_inline_arithmetic_operands(
        self,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]: ...
    def _coerce_inline_division_operands(
        self,
        lhs: ContainerIRValueLike,
        rhs: ContainerIRValueLike,
        ret_type: object,
        grounded: GroundedFunction,
    ) -> tuple[ContainerIRValueLike, ContainerIRValueLike]: ...
    def _coerce_inline_value_to_type(
        self,
        value: ContainerIRValueLike,
        target_type: object,
        source_type_name: str,
        target_type_name: str | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_float_trunc(
        self, value: ContainerIRValueLike, *, name: str
    ) -> ContainerIRValueLike: ...
    def _emit_inline_scalar_conversion(
        self,
        value: ContainerIRValueLike,
        target_type: object,
        *,
        source_unsigned: bool = False,
        target_unsigned: bool = False,
    ) -> ContainerIRValueLike | None: ...
    def _emit_float_to_int_saturating_conversion(
        self,
        value: ContainerIRValueLike,
        target_type: object,
        *,
        target_unsigned: bool,
    ) -> ContainerIRValueLike: ...
    def _inline_common_numeric_type(
        self, lhs_type: str, rhs_type: str
    ) -> object: ...
    def _inline_common_numeric_type_name(
        self, lhs_type: str, rhs_type: str
    ) -> str: ...
    def _inline_type_is_float_name(self, type_name: str) -> bool: ...
    def _inline_type_width(self, type_name: str) -> int: ...
    def _llvm_intrinsic_int_suffix(self, typ: object) -> str: ...
    def _llvm_intrinsic_float_suffix(self, typ: object) -> str: ...
