"""Provide an empty runtime host for list container fragments."""

from __future__ import annotations

__all__: list[str] = ["ListContainerHost"]


class ListContainerHost:
    """Carry static capabilities; declare no methods at runtime to avoid shadowing the composite MRO."""
