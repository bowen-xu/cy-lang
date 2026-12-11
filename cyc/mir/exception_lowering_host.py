"""Null runtime host boundary for raise and zero-cost cleanup lowering."""

__all__: list[str] = ["ExceptionLoweringHost"]


class ExceptionLoweringHost:
    """Paired only with static declarations; provides no lowering capability at runtime."""
