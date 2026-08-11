"""异常 unwind 分析职责使用的运行时空宿主边界。"""

__all__: list[str] = ["ExceptionUnwindHost"]


class ExceptionUnwindHost:
    """仅供静态类型声明配对；运行时不提供 lowering 能力。"""
