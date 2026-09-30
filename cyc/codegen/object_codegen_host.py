"""提供 object/array lifecycle fragments 的运行时空宿主。"""

from __future__ import annotations

__all__: list[str] = ["ObjectLifecycleCodegenHost"]


class ObjectLifecycleCodegenHost:
    """承载 object lifecycle fragment 的静态 capability。"""

