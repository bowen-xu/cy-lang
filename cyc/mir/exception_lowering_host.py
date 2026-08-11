"""raise 与 zero-cost cleanup lowering 的运行时空宿主边界。"""

__all__: list[str] = ["ExceptionLoweringHost"]


class ExceptionLoweringHost:
    """仅与静态声明配对；运行时不提供 lowering 能力。"""
