"""Define explicit HIR-stage metadata for callable union dispatch."""

from __future__ import annotations

from typing import Generic, TypedDict, TypeVar

__all__: list[str] = [
    "CallableUnionDispatch",
    "CallableUnionDispatchCase",
]


_FunctionT = TypeVar("_FunctionT")
_TypeT = TypeVar("_TypeT")


class CallableUnionDispatchCase(TypedDict, Generic[_FunctionT, _TypeT]):
    """Describe the specialized function instance for a set of callable union tags."""

    tags: tuple[int, ...]
    types: tuple[_TypeT, ...]
    function: _FunctionT


class CallableUnionDispatch(TypedDict, Generic[_FunctionT, _TypeT]):
    """Describe a union-parameter dispatch table for a callable type."""

    type: _TypeT
    positions: tuple[int, ...]
    cases: list[CallableUnionDispatchCase[_FunctionT, _TypeT]]
