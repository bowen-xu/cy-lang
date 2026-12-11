"""Provide an empty runtime host for array membership lowering."""

from __future__ import annotations

__all__: list[str] = ["ArrayMembershipLoweringHost"]


class ArrayMembershipLoweringHost:
    """Static capability anchor for the array membership mixin without runtime implementation."""
