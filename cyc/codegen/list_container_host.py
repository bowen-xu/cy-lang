"""提供 list container fragments 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["ListContainerHost"]


class ListContainerHost:
    """承载静态 capability；运行时不声明方法以免遮蔽 composite MRO。"""
