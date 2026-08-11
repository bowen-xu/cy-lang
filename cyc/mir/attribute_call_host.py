"""提供 attribute-call fragments 的运行时空宿主基类。"""

from __future__ import annotations

__all__: list[str] = ["AttributeCallLoweringContext"]


class AttributeCallLoweringContext:
    """仅参与 runtime mixin 组合，不声明会遮蔽 lowerer 的方法。"""
