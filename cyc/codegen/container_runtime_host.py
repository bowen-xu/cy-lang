"""Provide an empty runtime host for container runtime fragments."""

from __future__ import annotations

__all__: list[str] = ["ContainerRuntimeHost"]


class ContainerRuntimeHost:
    """Carry static capability; declare no runtime methods to avoid shadowing composite MRO."""
