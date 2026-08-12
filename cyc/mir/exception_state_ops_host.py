"""提供显式异常状态读写职责的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["ExplicitExceptionOpsHost"]


class ExplicitExceptionOpsHost:
    """作为异常状态操作 mixin 的静态能力锚点，不提供运行时实现。"""
