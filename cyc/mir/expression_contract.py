"""Shared data models and pure computations for MIR expression lowering."""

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
    """Describe the bounds, step, and explicit-presence flags of a slice value."""

    start: MirVar
    stop: MirVar
    step: MirVar
    has_start: bool
    has_stop: bool
    has_step: bool

    def as_metadata(self) -> dict[str, object]:
        """Return slice metadata consumed by MIR instructions.

        Returns:
            A fixed-field dict containing the three lowered values and their explicit-presence flags.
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
    """Describe the RHS value, element type, and recursive callable ABI for list concatenation."""

    right: MirVar
    element_type: HirType
    callable_storage_abi: CallableStorageAbi | None
    callable_metadata: Mapping[str, object]

    def as_metadata(self) -> dict[str, object]:
        """Return stable metadata consumed by the LIST_CONCAT instruction.

        Returns:
            A dict containing the concatenated RHS value, element type, and callable ABI projection.
        """

        return {
            "right": self.right,
            "elem_type": self.element_type,
            **self.callable_metadata,
            "callable_storage_abi": self.callable_storage_abi,
        }


def grounded_function_symbol(function: GroundedFunction) -> str:
    """Return the callable symbol of a grounded function.

    Args:
        function: Resolved primitive grounded function.

    Returns:
        The C symbol if available, otherwise the registry name.
    """

    return function.c_symbol or function.name


def mir_callable_storage_abi(variable: MirVar) -> CallableStorageAbi | None:
    """Validate the recursive callable storage ABI carried by a MIR variable.

    Args:
        variable: MIR variable carrying container storage ABI.

    Returns:
        The valid recursive ABI, or ``None`` if the variable is not marked with clean callable storage.

    Raises:
        TypeError: If the field value is not the expected ABI data model.
    """

    value = cast(object, variable.callable_storage_abi)
    if value is None or isinstance(value, CallableStorageAbi):
        return value
    raise TypeError("MIR variable has invalid callable storage ABI metadata")


def mir_hir_type(variable: MirVar) -> HirType | None:
    """Narrow the HIR static type carried by a MIR variable.

    Args:
        variable: MIR variable whose static type is to be read.

    Returns:
        The HIR type, or ``None`` if the field is unset or not an HIR type.
    """

    value = cast(object, variable.type)
    return value if isinstance(value, HirType) else None
