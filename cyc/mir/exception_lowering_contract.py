"""Strongly typed state contract for raise and zero-cost cleanup lowering."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.mir.ir import MirVar

__all__: list[str] = [
    "ExceptionLoweringStateSlots",
    "ExceptionTryTransferFrame",
]


@dataclass(slots=True)
class ExceptionLoweringStateSlots:
    """Hold all MIR slots used by legacy explicit exception state.

    This model expresses only the fixed layout still consumed by exception lowering
    helpers; the zero-cost EH mainline never creates this state.
    """

    flag: MirVar
    object: MirVar
    type_id: MirVar
    message: MirVar
    payload: MirVar
    payload_class_name: str | None = None
    propagates_to_caller: bool = False


@dataclass(frozen=True, slots=True)
class ExceptionTryTransferFrame:
    """Record explicit check targets for legacy try transfer."""

    check_label: str | None
