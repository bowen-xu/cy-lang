"""定义 function codegen 消费的 MIR 类型与控制流 payload 契约。"""

from __future__ import annotations

from typing import Protocol, cast

from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.eh import MirLandingPad
from cyc.mir.ir import MirFunction, MirInstr, MirOperand, MirVar

__all__: list[str] = [
    "FunctionIRFunctionLike",
    "FunctionIRValueLike",
    "branch_target_label",
    "conditional_branch_labels",
    "function_landing_blocks",
    "mir_variable_type",
    "noreturn_argument_values",
    "noreturn_callee_name",
    "required_lhs",
    "tuple_callable_storage_abi",
]


class FunctionIRValueLike(Protocol):
    """声明 function lowering 消费的 backend value 最小接口。"""

    type: object
    name: str


class FunctionIRFunctionLike(FunctionIRValueLike, Protocol):
    """声明 function lowering 消费的 backend function 最小接口。"""


def mir_variable_type(variable: MirVar) -> object | None:
    """返回 MIR variable 上可能为 HIR 或 backend type 的兼容字段。"""

    return cast(object, variable.type)


def function_landing_blocks(function: MirFunction) -> dict[str, MirLandingPad]:
    """把 MIR function 的兼容 landing-pad 字典收窄为 EH metadata。"""

    return cast(dict[str, MirLandingPad], cast(object, function.landing_blocks))


def tuple_callable_storage_abi(
    storage_abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """仅在 recursive ABI 描述 tuple storage 时返回该节点。"""

    if storage_abi is None or storage_abi.kind != "tuple":
        return None
    return storage_abi


def required_lhs(instruction: MirInstr) -> MirOperand:
    """返回 terminator 必需的左操作数。"""

    if instruction.lhs is None:
        raise TypeError(f"{instruction.opcode.name} requires a left operand")
    return instruction.lhs


def branch_target_label(instruction: MirInstr) -> str:
    """返回 BR terminator 的目标 block label。"""

    if instruction.lhs is None:
        return "entry"
    label = cast(object, instruction.lhs.value)
    if not isinstance(label, str):
        raise TypeError("BR target must be a block label")
    return label


def conditional_branch_labels(instruction: MirInstr) -> tuple[str, str]:
    """返回 BR_COND terminator 的 true/false block labels。"""

    if instruction.rhs is None:
        return "entry", "entry"
    labels = cast(object, instruction.rhs.value)
    if not isinstance(labels, tuple):
        raise TypeError("BR_COND targets must be two block labels")
    label_values = cast(tuple[object, ...], labels)
    if len(label_values) != 2 or not all(
        isinstance(label, str) for label in label_values
    ):
        raise TypeError("BR_COND targets must be two block labels")
    return cast(tuple[str, str], label_values)


def noreturn_callee_name(instruction: MirInstr) -> str | None:
    """返回 CALL_NORETURN terminator 的可选 symbol 名。"""

    if instruction.lhs is None:
        return None
    value = cast(object, instruction.lhs.value)
    return value if isinstance(value, str) else None


def noreturn_argument_values(instruction: MirInstr) -> list[object]:
    """返回 CALL_NORETURN terminator 已验证的实参数组。"""

    if instruction.rhs is None:
        return []
    value = cast(object, instruction.rhs.value)
    if not isinstance(value, list):
        return []
    return cast(list[object], value)
