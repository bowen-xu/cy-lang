"""Typed failure boundary for semantic candidate probing."""

from __future__ import annotations

__all__: list[str] = ["CandidateMismatch"]


class CandidateMismatch(Exception):
    """Indicate that the current candidate violates user program constraints rather than an internal compiler error."""
