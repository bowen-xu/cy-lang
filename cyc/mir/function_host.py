"""函数 lowering fragments 的运行时空宿主标记。"""

__all__: list[str] = ["FunctionLoweringHost"]


class FunctionLoweringHost:
    """仅供静态类型声明配对；运行时不提供 lowering 能力。"""
