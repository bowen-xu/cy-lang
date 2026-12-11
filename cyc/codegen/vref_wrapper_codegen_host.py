"""Provide an empty runtime host for vref wrapper codegen responsibilities."""

from __future__ import annotations

__all__: list[str] = ["VrefWrapperCodegenHost"]


class VrefWrapperCodegenHost:
    """Carry static capability; declare no runtime methods to avoid shadowing the composite MRO."""
