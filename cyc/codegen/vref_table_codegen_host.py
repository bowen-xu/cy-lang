"""Provide an empty runtime host for vref table codegen responsibilities."""

from __future__ import annotations

__all__: list[str] = ["VrefTableCodegenHost"]


class VrefTableCodegenHost:
    """Carry static capability; declare no runtime methods to avoid shadowing the composite MRO."""
