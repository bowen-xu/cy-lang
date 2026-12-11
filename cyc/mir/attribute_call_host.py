"""Provide an empty runtime host base class for attribute-call fragments."""

from __future__ import annotations

__all__: list[str] = ["AttributeCallLoweringContext"]


class AttributeCallLoweringContext:
    """Participate only in runtime mixin composition without declaring methods that shadow the lowerer."""
