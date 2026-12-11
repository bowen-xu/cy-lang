"""Provide a runtime-empty host boundary for constructor-expression fragments."""

from __future__ import annotations

__all__: list[str] = ["ConstructorExpressionHost"]


class ConstructorExpressionHost:
    """Carry lowerer capability declarations used solely for static checking."""
