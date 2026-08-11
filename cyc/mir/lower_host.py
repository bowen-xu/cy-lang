"""提供 MIR lower composition fragments 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["LoweringHost"]


class LoweringHost:
    """仅参与 runtime MRO 组合，不声明会遮蔽完整 lowerer 的方法。"""
