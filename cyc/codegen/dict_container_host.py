"""Provides a runtime empty host for dict container fragments."""

from __future__ import annotations

__all__: list[str] = ["DictContainerHost"]


class DictContainerHost:
    """Carry static capability; omit runtime methods to avoid shadowing the composite MRO."""
