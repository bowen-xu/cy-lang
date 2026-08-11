"""try/finally 分析使用的运行时空宿主边界。"""

__all__: list[str] = ["ExceptionFinallyHost"]


class ExceptionFinallyHost:
    """仅与静态声明配对；运行时不提供 lowering 能力。"""
