"""MIR module lowering 的声明上下文与模块边界状态。"""

from __future__ import annotations

from dataclasses import dataclass, field

from cyc.hir.nodes import HirClass, HirProtocol

__all__: list[str] = ["MirLoweringModuleSession"]


@dataclass(slots=True)
class MirLoweringModuleSession:
    """集中拥有当前 MIR 模块的声明索引。

    函数级 block、cleanup 与 EH 状态仍由 ``MirLowerer`` 的执行状态契约拥有；
    本对象只负责跨 feature fragment 共享的模块声明视图，避免 composition root
    直接散落多组可变声明字段。
    """

    classes: dict[str, HirClass] = field(default_factory=dict)
    protocols: dict[str, HirProtocol] = field(default_factory=dict)
    class_fields: dict[str, dict[str, int]] = field(default_factory=dict)
    class_methods: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def create(cls) -> MirLoweringModuleSession:
        """创建一个空的模块声明 session。"""

        return cls()
