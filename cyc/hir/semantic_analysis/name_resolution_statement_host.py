"""Provide a shared runtime base class for statement name-resolution responsibilities without shadowing MRO."""

from __future__ import annotations

__all__: list[str] = ["StatementNameResolutionMixinBase"]


class StatementNameResolutionMixinBase:
    """Carry the static host contract; declare no name-resolution methods at runtime."""
