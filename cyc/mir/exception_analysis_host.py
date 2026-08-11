"""异常纯分析职责使用的运行时空宿主边界。"""

__all__: list[str] = ["ExceptionAnalysisHost"]


class ExceptionAnalysisHost:
    """仅供静态类型声明配对；运行时不提供 lowering 能力。"""
