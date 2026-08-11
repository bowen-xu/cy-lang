"""提供 vref table codegen responsibilities 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["VrefTableCodegenHost"]


class VrefTableCodegenHost:
    """承载静态 capability；运行时不声明方法以免遮蔽 composite MRO。"""
