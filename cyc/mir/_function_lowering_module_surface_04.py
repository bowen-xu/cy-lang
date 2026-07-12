"""Function lowering 的 module_surface 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirClass,
    HirFunction,
    HirProtocol,
    HirType,
)

class _FunctionLoweringModuleSurface04:
    """封装 module_surface 相关的 MIR lowering 行为。"""

    def _runtime_vref_requirement_method(
        self,
        cls: HirClass,
        protocol: HirProtocol,
        method,
        protocol_type: HirType,
    ) -> HirFunction | None:
        resolver = getattr(self, "_resolve_protocol_requirement", None)
        if resolver is None:
            return None
        bindings_for_class = getattr(self, "_protocol_associated_type_bindings_for_class", None)
        if bindings_for_class is None:
            bindings = {}
        else:
            bindings = bindings_for_class(protocol, cls)
        try:
            return resolver(cls, method, bindings)
        except Exception:
            return None
