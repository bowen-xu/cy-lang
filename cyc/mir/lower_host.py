"""Provide an empty runtime host for MIR lower composition fragments."""

from __future__ import annotations

__all__: list[str] = ["LoweringHost"]


class LoweringHost:
    """Participate only in runtime MRO composition without declaring methods that shadow the full lowerer."""
