"""Shared data models and pure helpers for MIR attribute-call fragments."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict, cast

from cyc.hir.nodes import HirCall, HirFunction, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "AttributeCallResult",
    "VrefCallPayload",
    "VrefMethodPointerPayload",
    "VrefRawObjectPayload",
    "mir_callable_storage_abi",
    "mir_hir_type",
    "resolved_call_function",
]


AttributeCallResult = tuple[MirVar, HirType | None]


class VrefCallPayload(TypedDict):
    """Describe the resolved target and arguments for a vref method call."""

    method: HirFunction
    args: list[MirVar]
    target_type: HirType
    vref_abi: NotRequired[Literal["clean"]]


class VrefRawObjectPayload(TypedDict):
    """Describe the MIR operation that extracts the raw object from a vref."""

    extract_raw_object: Literal[True]


class VrefMethodPointerPayload(TypedDict):
    """Describe the MIR operation that extracts the clean method pointer from a vref."""

    extract_method_ptr: Literal[True]
    method: HirFunction
    target_type: HirType
    vref_abi: Literal["clean"]


def resolved_call_function(expression: HirCall) -> HirFunction | None:
    """Narrow the transitional resolved function field on HirCall.

    Args:
        expression: Call expression already resolved by HIR semantics.

    Returns:
        The resolved function, or ``None`` if there is no function target.
    """

    resolved = cast(object, expression.resolved_func)
    return resolved if isinstance(resolved, HirFunction) else None


def mir_callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """Validate the recursive callable storage ABI carried by a MIR variable.

    Args:
        variable: MIR variable carrying container storage ABI.

    Returns:
        Valid recursive ABI, or ``None`` if clean callable storage is not marked.

    Raises:
        TypeError: If the field value is not an expected ABI model.
    """

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def mir_hir_type(variable: MirVar) -> HirType | None:
    """Narrow the transitional HIR type field on a MIR variable.

    Args:
        variable: MIR variable whose static type is being read.

    Returns:
        Runtime-narrowed HIR type, or ``None`` if it is not an HIR type.
    """

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None
