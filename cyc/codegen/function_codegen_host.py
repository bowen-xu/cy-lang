"""Provide a runtime empty host for function codegen fragments."""

from __future__ import annotations

__all__: list[str] = ["FunctionCodegenHost"]


class FunctionCodegenHost:
    """Carry static capabilities without declaring runtime methods to avoid shadowing the composite MRO."""
