"""HIR 模块加载阶段的公共错误类型。"""

__all__: list[str] = ["ModuleLoadError"]


class ModuleLoadError(Exception):
    """表示模块加载或前端语义编排失败。"""
