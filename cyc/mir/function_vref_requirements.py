"""模块 vref 需求分析。"""

from __future__ import annotations

__all__: list[str] = ["FunctionVrefRequirementMixin"]

from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirProtocol,
    HirProtocolMethod,
    HirType,
)
from cyc.mir.function_host import FunctionLoweringHost


class FunctionVrefRequirementMixin:
    """封装 module_surface 相关的 MIR lowering 行为。"""

    def _runtime_vref_requirement_method(
        self: FunctionLoweringHost,
        cls: HirClass,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        protocol_type: HirType,
    ) -> HirFunction | None:
        # HIR 负责解析 protocol requirement；MIR 不在 lowering 阶段重新推导。
        _ = (cls, protocol, method, protocol_type)
        return None
