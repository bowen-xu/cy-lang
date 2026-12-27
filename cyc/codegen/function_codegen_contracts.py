"""Define MIR type and control-flow payload contracts consumed by function codegen."""

from __future__ import annotations

from typing import Protocol, cast

from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import (
    MirExceptionSlot,
    MirLandingPad,
    exception_slot,
    is_exception_slot_instruction,
)
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar

__all__: list[str] = [
    "FunctionIRFunctionLike",
    "FunctionIRValueLike",
    "branch_target_label",
    "conditional_branch_labels",
    "function_exception_slots",
    "function_landing_blocks",
    "mir_variable_type",
    "noreturn_argument_values",
    "noreturn_callee_name",
    "required_lhs",
    "tuple_callable_storage_abi",
]


class FunctionIRValueLike(Protocol):
    """Declare the minimal backend value interface consumed by function lowering."""

    type: object
    name: str


class FunctionIRFunctionLike(FunctionIRValueLike, Protocol):
    """Declare the minimal backend function interface consumed by function lowering."""


def mir_variable_type(variable: MirVar) -> object | None:
    """Return the compatibility field on a MIR variable that may hold an HIR or backend type."""

    return cast(object, variable.type)


def function_landing_blocks(function: MirFunction) -> dict[str, MirLandingPad]:
    """Narrow the compatibility landing-pad dictionary on a MIR function to EH metadata."""

    return cast(dict[str, MirLandingPad], cast(object, function.landing_blocks))


def function_exception_slots(function: MirFunction) -> frozenset[MirExceptionSlot]:
    """Return the slots in which landing pads of ``function`` keep a value of the exception.

    Only a function with landing pads has such instructions, so the others are not searched.
    """

    if not function.landing_blocks:
        return frozenset()
    return frozenset(
        exception_slot(instruction)
        for block in function.blocks.values()
        for instruction in block.instructions
        if is_exception_slot_instruction(instruction)
    )


def tuple_callable_storage_abi(
    storage_abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return this node only when the recursive ABI describes tuple storage."""

    if storage_abi is None or storage_abi.kind != "tuple":
        return None
    return storage_abi


def required_lhs(instruction: MirInstr) -> MirOperand:
    """Return the required left operand of the terminator."""

    if instruction.lhs is None:
        raise TypeError(f"{instruction.opcode.name} requires a left operand")
    return instruction.lhs


def branch_target_label(instruction: MirInstr) -> str:
    """Return the target block label of a BR terminator."""

    if instruction.lhs is None:
        return "entry"
    label = instruction.lhs.value
    if not isinstance(label, str):
        raise TypeError("BR target must be a block label")
    return label


def conditional_branch_labels(instruction: MirInstr) -> tuple[str, str]:
    """Return the true/false block labels of a BR_COND terminator."""

    if instruction.rhs is None:
        return "entry", "entry"
    labels = instruction.rhs.value
    if not isinstance(labels, tuple):
        raise TypeError("BR_COND targets must be two block labels")
    label_values = cast(tuple[object, ...], labels)
    if len(label_values) != 2 or not all(
        isinstance(label, str) for label in label_values
    ):
        raise TypeError("BR_COND targets must be two block labels")
    return cast(tuple[str, str], label_values)


def noreturn_callee_name(instruction: MirInstr) -> str | None:
    """Return the optional symbol name of a CALL_NORETURN terminator."""

    if instruction.lhs is None:
        return None
    value = instruction.lhs.value
    return value if isinstance(value, str) else None


def noreturn_argument_values(instruction: MirInstr) -> list[object]:
    """Return the validated argument list of a CALL_NORETURN terminator."""

    if instruction.rhs is None:
        return []
    value = instruction.rhs.value
    if not isinstance(value, list):
        return []
    return cast(list[object], value)
