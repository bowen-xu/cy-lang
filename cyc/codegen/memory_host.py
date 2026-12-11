"""Provide a shared runtime base class for memory fragments without shadowing the composite MRO."""

from __future__ import annotations

__all__: list[str] = ["MemoryCodegenMixinBase"]


class MemoryCodegenMixinBase:
    """Hold the static host contract; declares no lowering methods at runtime."""
