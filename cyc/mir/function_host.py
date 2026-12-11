"""Runtime empty-host marker for function lowering fragments."""

__all__: list[str] = ["FunctionLoweringHost"]


class FunctionLoweringHost:
    """For static type declaration pairing only; provides no lowering capability at runtime."""
