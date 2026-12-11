"""Provide an empty runtime host for numeric codegen fragments."""

from __future__ import annotations

__all__: list[str] = ["NumericCodegenHost"]


class NumericCodegenHost:
    """Carry static capabilities for numeric fragments without shadowing the composition root MRO at runtime."""

