"""提供 variant codegen fragments 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["VariantCodegenHost"]


class VariantCodegenHost:
    """承载静态 capability；运行时不声明方法以免遮蔽 composite MRO。"""
