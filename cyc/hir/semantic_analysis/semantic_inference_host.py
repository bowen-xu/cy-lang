"""Provide a runtime base class that shares semantic inference responsibilities without shadowing MRO."""

from __future__ import annotations

__all__: list[str] = ["SemanticInferenceHostBase"]


class SemanticInferenceHostBase:
    """Define the shared static contract for expression inference, type resolution, and assignment checking."""
