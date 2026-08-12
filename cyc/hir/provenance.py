"""HIR 节点来源与源码顺序模型。"""

from __future__ import annotations

from dataclasses import dataclass

__all__: list[str] = ["HirProvenance"]


@dataclass(slots=True)
class HirProvenance:
    """记录节点来源、源码顺序与导入身份。"""

    origin_module_name: str | None = None
    module_order: int | None = None
    class_member_order: int | None = None
    builtin_module: str | None = None
    imported_dependency: bool = False
    imported_public_name: str | None = None
