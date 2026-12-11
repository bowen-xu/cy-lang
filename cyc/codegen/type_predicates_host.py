"""Provide an empty runtime host for LLVM type predicate responsibilities."""

from __future__ import annotations

__all__: list[str] = ["LLVMTypePredicateHost"]


class LLVMTypePredicateHost:
    """Serve as a static capability anchor for type predicate mixins without runtime implementation."""
