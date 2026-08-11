"""提供 zero-cost EH codegen fragments 的 runtime-empty 宿主。"""

from __future__ import annotations

from cyc.codegen.call_codegen_host import CallCodegenHost

__all__: list[str] = ["EHCodegenHost"]


class EHCodegenHost(CallCodegenHost):
    """承载静态 capability，不在运行时遮蔽 composite codegen 实现。"""
