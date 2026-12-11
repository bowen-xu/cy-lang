"""Module vref requirement analysis."""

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
    """Encapsulate MIR lowering behavior for module_surface."""

    def _runtime_vref_requirement_method(
        self: FunctionLoweringHost,
        cls: HirClass,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        protocol_type: HirType,
    ) -> HirFunction | None:
        # HIR resolves protocol requirements; MIR does not re-infer them during lowering.
        _ = (cls, protocol, method, protocol_type)
        return None
