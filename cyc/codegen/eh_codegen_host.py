"""Provide a runtime-empty host for zero-cost EH codegen fragments."""

from __future__ import annotations

__all__: list[str] = ["EHCodegenHost"]


class EHCodegenHost:
    """Carry static capabilities without shadowing composite codegen implementations at runtime."""
