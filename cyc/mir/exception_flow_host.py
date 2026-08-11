"""异常控制流分析职责使用的运行时空宿主边界。"""

__all__: list[str] = ["ExceptionFlowHost"]


class ExceptionFlowHost:
    """仅供静态类型声明配对；运行时不提供 lowering 能力。"""
