"""Empty runtime host boundary for match control-flow lowering."""

from __future__ import annotations

__all__: list[str] = ["MatchControlFlowHost"]


class MatchControlFlowHost:
    """Holds lowering capability declarations used only for static type checking."""
