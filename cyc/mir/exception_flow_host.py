"""Empty runtime host boundary used by exception control-flow analysis responsibilities."""

__all__: list[str] = ["ExceptionFlowHost"]


class ExceptionFlowHost:
    """For static type declaration pairing only; provides no runtime lowering capability."""
