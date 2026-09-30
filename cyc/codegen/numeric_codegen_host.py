"""提供 numeric codegen fragments 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["NumericCodegenHost"]


class NumericCodegenHost:
    """承载 numeric fragment 的静态 capability，运行时不遮蔽组合根 MRO。"""

