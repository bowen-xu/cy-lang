"""定义 zero-cost EH codegen 使用的窄 IR 与 MIR 契约。"""

from __future__ import annotations

from typing import Protocol, cast

from cyc.hir.nodes import HirType
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = [
    "EHIRLandingPadLike",
    "EHIRSwitchLike",
    "EHIRValueLike",
    "constant_callee_name",
    "ir_pointer_pointee",
    "ir_value_type",
    "mir_var_type",
]


class EHIRValueLike(Protocol):
    """声明 EH emitter 消费的 backend value 最小接口。"""

    type: object
    name: str


class EHIRSwitchLike(Protocol):
    """声明 catch dispatch switch 的 case 注册能力。"""

    def add_case(self, value: object, block: object) -> None:
        """登记一个 exact type-id 分支。"""

        ...


class EHIRLandingPadLike(EHIRValueLike, Protocol):
    """声明 landingpad instruction 的 clause 注册能力。"""

    def add_clause(self, clause: object) -> None:
        """登记一个 runtime catch clause。"""

        ...


class _EHIRPointerTypeLike(Protocol):
    """声明带显式 pointee metadata 的 backend pointer type。"""

    pointee: object


def ir_value_type(value: object) -> object:
    """返回已由 backend capability 确认为 IR value 的类型。"""

    return cast(EHIRValueLike, value).type


def ir_pointer_pointee(typ: object) -> object:
    """读取 invoke function pointer 必需的 pointee metadata。

    Clean callable 会由 ABI attachment 直接返回 function type；只有普通
    function pointer 走此边界，因此 opaque pointer 缺少 metadata 时应明确失败。
    """

    try:
        return cast(_EHIRPointerTypeLike, typ).pointee
    except AttributeError as error:
        raise TypeError("invoke function pointer requires pointee metadata") from error


def mir_var_type(variable: MirVar) -> HirType | None:
    """把 MIR 兼容类型字段收窄为 HIR 类型。"""

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None


def constant_callee_name(operand: MirOperand) -> str:
    """返回 invoke const operand 中经过校验的 symbol 名。"""

    value = cast(object, operand.value)
    if isinstance(value, str):
        return value
    raise TypeError("constant invoke callee requires a symbol name")
