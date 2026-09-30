"""Runtime-empty host marker for extern declaration fragments."""

from __future__ import annotations

__all__: list[str] = ["ExternDeclCodegenHost"]


class ExternDeclCodegenHost:
    """承载 extern declaration 的静态 capability，不遮蔽组合根实现。"""
