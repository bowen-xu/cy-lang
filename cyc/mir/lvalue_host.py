"""Runtime no-op host base class for lvalue lowering."""

from __future__ import annotations

__all__: list[str] = ["LvalueLoweringHost"]


class LvalueLoweringHost:
    """Compose host capabilities only without shadowing the full lowerer implementation at runtime."""
