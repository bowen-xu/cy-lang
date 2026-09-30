"""定义 vref table lowering 的固定 MIR payload 与 provider IR 契约。"""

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
    """返回已由 MIR lowering 固定的 type-object dispatch payload。"""

    if instruction.rhs is None:
        raise TypeError("TYPE_OBJECT_TABLE_DISPATCH requires a mapping payload")
    value = cast(object, instruction.rhs.value)
    if not isinstance(value, dict):
        raise TypeError("TYPE_OBJECT_TABLE_DISPATCH requires a mapping payload")
    return cast(TypeObjectDispatchPayload, cast(object, value))


def static_call_payload(instruction: MirInstr) -> TypeObjectStaticCallPayload:
    """返回已由 MIR lowering 固定的 type-object static-call payload。"""

    if instruction.rhs is None:
        raise TypeError("TYPE_OBJECT_STATIC_CALL requires a mapping payload")
    value = cast(object, instruction.rhs.value)
    if not isinstance(value, dict):
        raise TypeError("TYPE_OBJECT_STATIC_CALL requires a mapping payload")
    return cast(TypeObjectStaticCallPayload, cast(object, value))


def constructor_call_payload(
    instruction: MirInstr,
) -> TypeObjectConstructorCallPayload:
    """返回已由 MIR lowering 固定的 type-object constructor payload。"""

    if instruction.rhs is None:
        raise TypeError("TYPE_OBJECT_CONSTRUCTOR_CALL requires a mapping payload")
    value = cast(object, instruction.rhs.value)
    if not isinstance(value, dict):
        raise TypeError("TYPE_OBJECT_CONSTRUCTOR_CALL requires a mapping payload")
    return cast(TypeObjectConstructorCallPayload, cast(object, value))


def mir_instruction_lhs(instruction: MirInstr) -> MirOperand:
    """返回要求存在的 MIR 指令左操作数。"""

    if instruction.lhs is None:
        raise TypeError(f"{instruction.opcode.name} requires lhs")
    return instruction.lhs


def mir_instruction_dest(instruction: MirInstr) -> MirVar:
    """返回要求存在的 MIR 指令目标变量。"""

    if instruction.dest is None:
        raise TypeError(f"{instruction.opcode.name} requires dest")
    return instruction.dest


def mir_operand_string(operand: MirOperand | None, *, field: str) -> str:
    """返回要求为字符串的 MIR operand payload。"""

    if operand is None:
        raise TypeError(f"missing MIR operand for {field}")
    value = cast(object, operand.value)
    if not isinstance(value, str):
        raise TypeError(f"MIR operand {field} requires str")
    return value


def mir_var_hir_type(variable: MirVar) -> HirType | None:
    """返回 MIR variable 携带的 HIR type metadata。"""

    return cast(HirType | None, cast(object, variable.type))


def required_mir_var_hir_type(variable: MirVar) -> HirType:
    """返回 vref ABI boundary 要求存在的 MIR HIR type。"""

    value = mir_var_hir_type(variable)
    if value is None:
        raise TypeError(f"MIR variable {variable.name!r} requires HIR type metadata")
    return value
