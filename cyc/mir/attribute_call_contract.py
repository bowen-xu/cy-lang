"""MIR attribute-call fragments 共享的数据模型与纯 helper。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, NotRequired, TypedDict, cast

from cyc.hir.nodes import HirCall, HirFunction, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "AttributeCallResult",
    "CollectionElementMutationPayload",
    "DictRemovePayload",
    "StringByteSlicePayload",
    "VrefCallPayload",
    "VrefMethodPointerPayload",
    "VrefRawObjectPayload",
    "mir_callable_storage_abi",
    "mir_hir_type",
    "resolved_call_function",
]


AttributeCallResult = tuple[MirVar, HirType | None]


@dataclass(frozen=True, slots=True)
class CollectionElementMutationPayload:
    """封装 list/set 元素修改指令的类型与 callable metadata。"""

    element_type: HirType
    value: MirVar
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """返回现有 MIR 指令消费的稳定 metadata 字典。

        Returns:
            同时包含固定字段与过渡期 callable 投影的 metadata。
        """

        return {
            "elem_type": self.element_type,
            "value": self.value,
            **self.callable_metadata,
            "callable_storage_abi": self.callable_storage_abi,
        }


@dataclass(frozen=True, slots=True)
class DictRemovePayload:
    """封装 dict.remove 的 key/value 类型与 value callable ABI。"""

    key_type: HirType
    value_type: HirType
    key: MirVar
    value_callable_abi: str | None

    def as_metadata(self) -> dict[str, object]:
        """返回 DICT_REMOVE 指令消费的 metadata。

        Returns:
            仅包含 dict.remove 稳定字段的 metadata。
        """

        return {
            "key_type": self.key_type,
            "value_type": self.value_type,
            "key": self.key,
            "value_callable_abi": self.value_callable_abi,
        }


class StringByteSlicePayload(TypedDict):
    """描述 UTF-8 byte slice 的起止 MIR 值。"""

    start: MirVar
    stop: MirVar


class VrefCallPayload(TypedDict):
    """描述 vref 方法调用的已解析目标与实参。"""

    method: HirFunction
    args: list[MirVar]
    target_type: HirType
    vref_abi: NotRequired[Literal["clean"]]


class VrefRawObjectPayload(TypedDict):
    """描述从 vref 中提取 raw object 的 MIR 操作。"""

    extract_raw_object: Literal[True]


class VrefMethodPointerPayload(TypedDict):
    """描述从 vref 中提取 clean method pointer 的 MIR 操作。"""

    extract_method_ptr: Literal[True]
    method: HirFunction
    target_type: HirType
    vref_abi: Literal["clean"]


def resolved_call_function(expression: HirCall) -> HirFunction | None:
    """收窄 HirCall 上过渡期的 resolved function 字段。

    Args:
        expression: 已经过 HIR 语义决议的调用表达式。

    Returns:
        已解析函数；不存在函数目标时返回 ``None``。
    """

    resolved = cast(object, expression.resolved_func)
    return resolved if isinstance(resolved, HirFunction) else None


def mir_callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """校验 MIR 变量携带的递归 callable storage ABI。

    Args:
        variable: 携带容器存储 ABI 的 MIR 变量。

    Returns:
        有效的递归 ABI；未标记 clean callable 存储时返回 ``None``。

    Raises:
        TypeError: 字段值不是约定的 ABI 模型。
    """

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def mir_hir_type(variable: MirVar) -> HirType | None:
    """收窄 MIR 变量上过渡期的 HIR 类型字段。

    Args:
        variable: 待读取静态类型的 MIR 变量。

    Returns:
        经过运行时收窄的 HIR 类型；非 HIR 类型时返回 ``None``。
    """

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None
