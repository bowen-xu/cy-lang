"""Empty runtime host boundary used by exception unwind analysis."""

__all__: list[str] = ["ExceptionUnwindHost"]


class ExceptionUnwindHost:
    """For static type declaration pairing only; provides no runtime lowering capability."""
