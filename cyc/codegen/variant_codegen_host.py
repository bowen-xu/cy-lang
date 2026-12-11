"""Provide a runtime empty host for variant codegen fragments."""

from __future__ import annotations

__all__: list[str] = ["VariantCodegenHost"]


class VariantCodegenHost:
    """Carry static capabilities; declare no runtime methods to avoid shadowing the composite MRO."""
