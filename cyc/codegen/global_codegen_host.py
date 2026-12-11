"""Provide a runtime empty host for globals codegen fragments."""

from __future__ import annotations

__all__: list[str] = ["GlobalCodegenHost"]


class GlobalCodegenHost:
    """Carry static global declaration capability; composed at runtime by LLVMCodeGen."""
