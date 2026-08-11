"""构造函数字段清理的跨 feature MIR 状态契约。"""

from __future__ import annotations

from typing import TypedDict

from cyc.mir.ir import MirVar

__all__: list[str] = ["ConstructorCleanupContext"]


class ConstructorCleanupContext(TypedDict):
    """记录构造函数已初始化字段及其清理 guard。"""

    class_name: str
    self_var: MirVar | None
    field_flags: dict[str, MirVar]
    initialized_fields: set[str]
