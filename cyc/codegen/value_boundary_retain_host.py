"""Provide an empty runtime host for value-boundary retain and array copy codegen."""

from __future__ import annotations

__all__: list[str] = ["ValueBoundaryRetainHost"]


class ValueBoundaryRetainHost:
    """Host static capabilities; declare no runtime methods to avoid shadowing the composite MRO."""
