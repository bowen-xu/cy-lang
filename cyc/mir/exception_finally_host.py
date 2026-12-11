"""Empty runtime host boundary used by try/finally analysis."""

__all__: list[str] = ["ExceptionFinallyHost"]


class ExceptionFinallyHost:
    """Paired only with static declarations; provides no runtime lowering capability."""
