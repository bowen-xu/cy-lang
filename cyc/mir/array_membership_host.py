"""提供 array membership lowering 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["ArrayMembershipLoweringHost"]


class ArrayMembershipLoweringHost:
    """作为 array membership mixin 的静态能力锚点，不提供运行时实现。"""
