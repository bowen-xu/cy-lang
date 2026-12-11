"""Define the fixed MIR payload and provider IR contracts for vref table lowering."""

from __future__ import annotations

from typing import cast

from cyc.codegen.vref_wrapper_codegen_contracts import (
    VrefIRFunctionLike,
    VrefIRValueLike,
)
from cyc.hir.nodes import HirType
from cyc.mir.ir import MirInstr, MirOperand, MirVar
from cyc.mir.variant_contract import (
    TypeObjectConstructorCallPayload,
    TypeObjectDispatchPayload,
    TypeObjectStaticCallPayload,
)

__all__: list[str] = [
    "VrefTableIRFunctionLike",
    "VrefTableIRValueLike",
    "constructor_call_payload",
    "dispatch_payload",
    "mir_instruction_dest",
    "mir_instruction_lhs",
    "mir_operand_string",
    "mir_var_hir_type",
    "required_mir_var_hir_type",
    "static_call_payload",
]

type VrefTableIRValueLike = VrefIRValueLike
type VrefTableIRFunctionLike = VrefIRFunctionLike


def dispatch_payload(instruction: MirInstr) -> TypeObjectDispatchPayload:
    """Return the type-object dispatch payload fixed by MIR lowering."""

    if instruction.rhs is None:
        raise TypeError("TYPE_OBJECT_TABLE_DISPATCH requires a mapping payload")
    value = instruction.rhs.value
    if not isinstance(value, dict):
        raise TypeError("TYPE_OBJECT_TABLE_DISPATCH requires a mapping payload")
    return cast(TypeObjectDispatchPayload, cast(object, value))


def static_call_payload(instruction: MirInstr) -> TypeObjectStaticCallPayload:
    """Return the type-object static-call payload fixed by MIR lowering."""

    if instruction.rhs is None:
        raise TypeError("TYPE_OBJECT_STATIC_CALL requires a mapping payload")
    value = instruction.rhs.value
    if not isinstance(value, dict):
        raise TypeError("TYPE_OBJECT_STATIC_CALL requires a mapping payload")
    return cast(TypeObjectStaticCallPayload, cast(object, value))


def constructor_call_payload(
    instruction: MirInstr,
) -> TypeObjectConstructorCallPayload:
    """Return the type-object constructor payload fixed by MIR lowering."""

    if instruction.rhs is None:
        raise TypeError("TYPE_OBJECT_CONSTRUCTOR_CALL requires a mapping payload")
    value = instruction.rhs.value
    if not isinstance(value, dict):
        raise TypeError("TYPE_OBJECT_CONSTRUCTOR_CALL requires a mapping payload")
    return cast(TypeObjectConstructorCallPayload, cast(object, value))


def mir_instruction_lhs(instruction: MirInstr) -> MirOperand:
    """Return the required left operand of a MIR instruction."""

    if instruction.lhs is None:
        raise TypeError(f"{instruction.opcode.name} requires lhs")
    return instruction.lhs


def mir_instruction_dest(instruction: MirInstr) -> MirVar:
    """Return the required destination variable of a MIR instruction."""

    if instruction.dest is None:
        raise TypeError(f"{instruction.opcode.name} requires dest")
    return instruction.dest


def mir_operand_string(operand: MirOperand | None, *, field: str) -> str:
    """Return the MIR operand payload required to be a string."""

    if operand is None:
        raise TypeError(f"missing MIR operand for {field}")
    value = operand.value
    if not isinstance(value, str):
        raise TypeError(f"MIR operand {field} requires str")
    return value


def mir_var_hir_type(variable: MirVar) -> HirType | None:
    """Return the HIR type metadata carried by a MIR variable."""

    return cast(HirType | None, cast(object, variable.type))


def required_mir_var_hir_type(variable: MirVar) -> HirType:
    """Return the required MIR HIR type at the vref ABI boundary."""

    value = mir_var_hir_type(variable)
    if value is None:
        raise TypeError(f"MIR variable {variable.name!r} requires HIR type metadata")
    return value
