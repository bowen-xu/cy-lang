"""Provide a runtime empty host base class for expression lowering fragments."""

from __future__ import annotations

__all__: list[str] = ["ExpressionLoweringContext"]


class ExpressionLoweringContext:
    """Participate only in runtime mixin composition without declaring methods that shadow the lowerer."""
