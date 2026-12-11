"""Provide an empty runtime host for container cleanup fragments."""

from __future__ import annotations

__all__: list[str] = ["ContainerCleanupHost"]


class ContainerCleanupHost:
    """Host static capabilities; declare no runtime methods to avoid shadowing the composite MRO."""
