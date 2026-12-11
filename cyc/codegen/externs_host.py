"""Runtime-empty host marker for extern declaration fragments."""

from __future__ import annotations

__all__: list[str] = ["ExternDeclCodegenHost"]


class ExternDeclCodegenHost:
    """Carry static capabilities for extern declarations without shadowing the composition root."""
