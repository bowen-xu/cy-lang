"""Variant lowering 的稳定数据契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypedDict

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirLiteral,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "ConstructorDefaultArgumentKey",
    "ConstructorTableArguments",
    "TypeObjectConstructorCallPayload",
    "TypeObjectDispatchPayload",
    "TypeObjectStaticCallPayload",
    "TypeObjectStaticCase",
    "VariantLoweringResult",
    "VariantMemberProjectionPayload",
    "VariantNewPayload",
    "VariantTypePayload",
    "variant_call_receiver",
]


TypeObjectStaticCase = tuple[HirType, HirFunction]
ConstructorTableArguments = tuple[
    list[HirExpression],
    tuple[HirType | None, ...],
]
VariantLoweringResult = tuple[MirVar, HirType | None]


@dataclass(frozen=True, slots=True)
class ConstructorDefaultArgumentKey:
    """跨 constructor case 比较的无副作用默认实参键。"""

    kind: str
    value: int | float | str | bool | None

    @classmethod
    def from_literal(cls, literal: HirLiteral) -> ConstructorDefaultArgumentKey:
        """从 HIR literal 构造稳定比较键。"""

        return cls(kind=literal.kind, value=literal.value)


class VariantTypePayload(TypedDict):
    """MIR variant tag 操作携带的静态类型。"""

    variant_type: HirType | None


class VariantNewPayload(TypedDict):
    """MIR variant 构造指令的 member metadata。"""

    variant_type: HirType | None
    selected_index: int
    value_type: HirType


class VariantMemberProjectionPayload(TypedDict):
    """MIR variant member 投影 metadata。"""

    variant_type: HirType | None
    member_index: int
    member_type: HirType


class TypeObjectDispatchPayload(TypedDict):
    """MIR type-object table dispatch metadata。"""

    table_symbol: str
    entry_kind: Literal["constructor", "static"]
    case_labels: list[str]
    trap_label: str


class TypeObjectStaticCallPayload(TypedDict):
    """MIR type-object static call 的完整 ABI payload。"""

    table_symbol: str
    case_count: int
    args: list[MirVar]
    function_type: HirFuncType
    callable_param_abis: tuple[str | None, ...]
    callable_param_storage_abis: tuple[CallableStorageAbi | None, ...]
    unwind_label: str | None


class TypeObjectConstructorCallPayload(TypedDict):
    """MIR type-object constructor call 的完整 ABI payload。"""

    table_symbol: str | None
    case_count: int
    args: list[MirVar]
    arg_types: tuple[HirType | None, ...]
    arg_callable_abis: tuple[str | None, ...]
    arg_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
    variant_type: HirType | None
    result_kind: Literal["owned", "variant"]
    result_address: MirVar | None
    unwind_label: str | None


def variant_call_receiver(call: HirCall) -> HirExpression:
    """返回已解析 member call 的 receiver。"""

    if not isinstance(call.callee, HirAttr):
        raise TypeError("variant member call callee 必须是 HirAttr")
    return call.callee.obj
