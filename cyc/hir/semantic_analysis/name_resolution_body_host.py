"""Provide a shared runtime base class for body name resolution responsibilities without shadowing the MRO."""

from __future__ import annotations

__all__: list[str] = ["BodyNameResolutionMixinBase"]


class BodyNameResolutionMixinBase:
    """Carry the static host contract without declaring any name resolution methods at runtime."""
