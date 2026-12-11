"""Provide an empty runtime host for class layout codegen fragments."""

from __future__ import annotations

__all__: list[str] = ["ClassCodegenHost"]


class ClassCodegenHost:
    """Provide static capabilities for class layout; composed at runtime by LLVMCodeGen."""
