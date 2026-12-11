"""Stable data contracts for variant lowering."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, TypedDict, cast

from cyc.hir.metadata import HirTypeObjectConstructorCase, HirVariantMethodCase
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirLiteral,
    HirNode,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "ConstructorDefaultArgumentKey",
    "ConstructorTableArguments",
    "TypeObjectConstructorCallPayload",
    "TypeObjectConstructorCase",
    "TypeObjectDispatchPayload",
    "TypeObjectStaticCallPayload",
    "TypeObjectStaticCase",
    "VariantLoweringResult",
    "VariantMemberProjectionPayload",
    "VariantMethodCase",
    "VariantNewPayload",
    "VariantTypePayload",
    "resolved_type_object_constructor_cases",
    "resolved_type_object_static_cases",
    "resolved_variant_method_cases",
    "variant_call_receiver",
]


TypeObjectStaticCase = tuple[HirType, HirFunction]
TypeObjectConstructorCase = HirTypeObjectConstructorCase[
    HirClass,
    HirFunction,
    HirExpression,
]
VariantMethodCase = HirVariantMethodCase[HirFunction]
ConstructorTableArguments = tuple[
    list[HirExpression],
    tuple[HirType | None, ...],
]
VariantLoweringResult = tuple[MirVar, HirType | None]


@dataclass(frozen=True, slots=True)
class ConstructorDefaultArgumentKey:
    """Side-effect-free default argument key for comparison across constructor cases."""

    kind: str
    value: int | float | str | bool | None

    @classmethod
    def from_literal(cls, literal: HirLiteral) -> ConstructorDefaultArgumentKey:
        """Construct a stable comparison key from an HIR literal."""

        return cls(kind=literal.kind, value=literal.value)


class VariantTypePayload(TypedDict):
    """Static types carried by MIR variant tag operations."""

    variant_type: HirType | None


class VariantNewPayload(TypedDict):
    """Member metadata for MIR variant construction instructions."""

    variant_type: HirType | None
    selected_index: int
    value_type: HirType


class VariantMemberProjectionPayload(TypedDict):
    """MIR variant member projection metadata."""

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
    """Full ABI payload for an MIR type-object static call."""

    table_symbol: str
    case_count: int
    args: list[MirVar]
    function_type: HirFuncType
    callable_param_abis: tuple[str | None, ...]
    callable_param_storage_abis: tuple[CallableStorageAbi | None, ...]
    unwind_label: str | None


class TypeObjectConstructorCallPayload(TypedDict):
    """Full ABI payload for an MIR type-object constructor call."""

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
    """Return the receiver of a resolved member call."""

    if not isinstance(call.callee, HirAttr):
        raise TypeError("variant member call callee 必须是 HirAttr")
    return call.callee.obj


def resolved_type_object_constructor_cases(
    cases: Sequence[HirTypeObjectConstructorCase[HirNode, HirNode, HirExpression]],
) -> tuple[TypeObjectConstructorCase, ...]:
    """Validate and narrow HIR type-object constructor dispatch branches."""

    resolved: list[TypeObjectConstructorCase] = []
    for case in cases:
        if not isinstance(case.class_definition, HirClass):
            raise TypeError("type-object constructor case 缺少已解析 class")
        if case.constructor is not None and not isinstance(
            case.constructor,
            HirFunction,
        ):
            raise TypeError("type-object constructor case 的 constructor 未解析")
        resolved.append(cast(TypeObjectConstructorCase, case))
    return tuple(resolved)


def resolved_type_object_static_cases(
    cases: Sequence[tuple[HirType, HirNode]],
) -> tuple[TypeObjectStaticCase, ...]:
    """Validate and narrow HIR type-object static dispatch branches."""

    resolved: list[TypeObjectStaticCase] = []
    for actual_type, function in cases:
        if not isinstance(function, HirFunction):
            raise TypeError("type-object static case 缺少已解析函数")
        resolved.append((actual_type, function))
    return tuple(resolved)


def resolved_variant_method_cases(
    cases: Sequence[HirVariantMethodCase[HirNode]],
) -> tuple[VariantMethodCase, ...]:
    """Validate and narrow HIR variant method dispatch branches."""

    resolved: list[VariantMethodCase] = []
    for case in cases:
        if not isinstance(case.method, HirFunction):
            raise TypeError("variant method case 缺少已解析函数")
        resolved.append(cast(VariantMethodCase, case))
    return tuple(resolved)
