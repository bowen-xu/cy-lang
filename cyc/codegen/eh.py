"""组合 MIR zero-cost EH 的 LLVM codegen 职责。"""

from __future__ import annotations

from cyc.codegen.eh_catch_fields import EHCatchFieldAccessMixin
from cyc.codegen.eh_invoke_resolution import EHInvokeResolutionMixin
from cyc.codegen.eh_personality_and_landingpad import (
    EHPersonalityAndLandingPadMixin,
)
from cyc.codegen.eh_terminator_dispatch import EHTerminatorDispatchMixin

__all__: list[str] = ["EHCodegenMixin"]


class EHCodegenMixin(
    EHTerminatorDispatchMixin,
    EHCatchFieldAccessMixin,
    EHInvokeResolutionMixin,
    EHPersonalityAndLandingPadMixin,
):
    """组合 EH terminator、catch、invoke 与 personality codegen。"""
