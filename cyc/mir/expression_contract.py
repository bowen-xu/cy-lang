"""MIR expression lowering 共享的数据模型与纯计算。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import cast

from cyc.grounding.grounded import GroundedFunction
from cyc.hir.nodes import HirType, PrimitiveKind
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "INLINE_PRIMITIVE_OPERATOR_KINDS",
    "ExpressionLoweringResult",
    "ListConcatPayload",
    "SliceConstructionPayload",
    "grounded_function_symbol",
    "mir_callable_storage_abi",
    "mir_hir_type",
]


ExpressionLoweringResult = tuple[MirVar, HirType | None]

INLINE_PRIMITIVE_OPERATOR_KINDS: frozenset[PrimitiveKind] = frozenset(
    {
        PrimitiveKind.INT8,
        PrimitiveKind.INT16,
        PrimitiveKind.INT32,
        PrimitiveKind.INT64,
        PrimitiveKind.UINT8,
        PrimitiveKind.UINT16,
        PrimitiveKind.UINT32,
        PrimitiveKind.UINT64,
        PrimitiveKind.FLOAT32,
        PrimitiveKind.FLOAT64,
        PrimitiveKind.BOOL,
    }
)


@dataclass(frozen=True, slots=True)
class SliceConstructionPayload:
    """描述 slice 值的边界、步长与显式提供状态。"""

    start: MirVar
    stop: MirVar
    step: MirVar
    has_start: bool
    has_stop: bool
    has_step: bool

    def as_metadata(self) -> dict[str, object]:
        """返回 MIR 指令消费的 slice metadata。

        Returns:
            包含三个 lowered 值及其显式提供状态的固定字段字典。
        """

        return {
            "start": self.start,
            "stop": self.stop,
            "step": self.step,
            "has_start": self.has_start,
            "has_stop": self.has_stop,
            "has_step": self.has_step,
        }


@dataclass(frozen=True, slots=True)
class ListConcatPayload:
    """描述 list 拼接的右值、元素类型与递归 callable ABI。"""

    right: MirVar
    element_type: HirType
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """返回 LIST_CONCAT 指令消费的稳定 metadata。

        Returns:
            包含拼接右值、元素类型和 callable ABI 投影的字典。
        """

        return {
            "right": self.right,
            "elem_type": self.element_type,
            **self.callable_metadata,
            "callable_storage_abi": self.callable_storage_abi,
        }


def grounded_function_symbol(function: GroundedFunction) -> str:
    """返回 grounded function 的可调用符号。

    Args:
        function: 已解析的 primitive grounded function。

    Returns:
        优先使用 C symbol，否则使用 registry name。
    """

    return function.c_symbol or function.name


def mir_callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """校验 MIR 变量携带的递归 callable storage ABI。

    Args:
        variable: 携带容器存储 ABI 的 MIR 变量。

    Returns:
        有效递归 ABI；变量未标记 clean callable 存储时返回 ``None``。

    Raises:
        TypeError: 字段值不是约定的 ABI 数据模型。
    """

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def mir_hir_type(variable: MirVar) -> HirType | None:
    """收窄 MIR 变量携带的 HIR 静态类型。

    Args:
        variable: 待读取静态类型的 MIR 变量。

    Returns:
        HIR 类型；字段尚未写入或不是 HIR 类型时返回 ``None``。
    """

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None
