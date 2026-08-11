"""Match control-flow lowering 的运行时空宿主边界。"""

from __future__ import annotations

__all__: list[str] = ["MatchControlFlowHost"]


class MatchControlFlowHost:
    """承载仅供静态检查使用的 lowering 能力声明。"""
