"""Distinguishable source-program diagnostic during HIR construction."""

from __future__ import annotations

__all__: list[str] = ["DuplicateKeywordArgumentError"]


class DuplicateKeywordArgumentError(ValueError):
    """Duplicate explicit keyword argument in the same call; must not overwrite with the later argument."""
