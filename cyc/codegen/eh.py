"""Compose LLVM codegen responsibilities for MIR zero-cost EH."""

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
    """Compose EH terminator, catch, invoke, and personality codegen."""
