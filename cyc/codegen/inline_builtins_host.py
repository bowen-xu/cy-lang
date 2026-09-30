"""提供 inline builtin fragments 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["InlineBuiltinCodegenHost"]


class InlineBuiltinCodegenHost:
    """承载 inline builtin 的静态 capability，不遮蔽组合根 MRO。"""

