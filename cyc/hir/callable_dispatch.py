"""定义 callable union 分派的 HIR 阶段显式元数据。"""

from __future__ import annotations

from typing import Generic, TypedDict, TypeVar

__all__: list[str] = [
    "CallableUnionDispatch",
    "CallableUnionDispatchCase",
]


_FunctionT = TypeVar("_FunctionT")
_TypeT = TypeVar("_TypeT")


class CallableUnionDispatchCase(TypedDict, Generic[_FunctionT, _TypeT]):
    """描述一组 callable union tag 对应的专用函数实例。"""

    tags: tuple[int, ...]
    types: tuple[_TypeT, ...]
    function: _FunctionT


class CallableUnionDispatch(TypedDict, Generic[_FunctionT, _TypeT]):
    """描述一个 callable 类型的 union 参数分派表。"""

    type: _TypeT
    positions: tuple[int, ...]
    cases: list[CallableUnionDispatchCase[_FunctionT, _TypeT]]
