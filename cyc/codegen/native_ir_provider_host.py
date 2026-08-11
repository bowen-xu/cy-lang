"""Native IR provider 职责模块共享的空运行时宿主。"""

from __future__ import annotations

__all__: list[str] = ["NativeIRProviderHost"]


class NativeIRProviderHost:
    """仅作为静态类型宿主；运行时不提供或遮蔽任何 capability。"""
