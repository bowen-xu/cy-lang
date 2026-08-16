"""提供 zero-cost EH codegen fragments 的 runtime-empty 宿主。"""

from __future__ import annotations

__all__: list[str] = ["EHCodegenHost"]


class EHCodegenHost:
    """承载静态 capability，不在运行时遮蔽 composite codegen 实现。"""
