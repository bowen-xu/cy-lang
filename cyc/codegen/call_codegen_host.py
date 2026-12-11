"""Provide an empty runtime host for call codegen responsibilities."""

from __future__ import annotations

__all__: list[str] = ["CallCodegenHost"]


class CallCodegenHost:
    """Host static capabilities; declare no runtime methods to avoid shadowing the composite MRO."""
