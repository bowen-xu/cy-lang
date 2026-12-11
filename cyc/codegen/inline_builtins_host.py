"""Provide an empty runtime host for inline builtin fragments."""

from __future__ import annotations

__all__: list[str] = ["InlineBuiltinCodegenHost"]


class InlineBuiltinCodegenHost:
    """Hold static capabilities for inline builtins without shadowing the composition root MRO."""

