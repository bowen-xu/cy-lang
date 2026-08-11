"""组合 HIR 类型检查职责。"""

from __future__ import annotations

from cyc.hir.semantic_analysis.type_assignability import TypeAssignabilityMixin
from cyc.hir.semantic_analysis.type_callable_specialization import (
    CallableSpecializationTypeCheckMixin,
)
from cyc.hir.semantic_analysis.type_interface_runtime_abi import (
    InterfaceRuntimeAbiTypeCheckMixin,
)
from cyc.hir.semantic_analysis.type_resolution_support import (
    TypeResolutionSupportMixin,
)
from cyc.hir.semantic_analysis.type_runtime_shapes import (
    RuntimeShapeTypeCheckMixin,
)

__all__: list[str] = ["TypeCheckSupportMixin"]


class TypeCheckSupportMixin(
    TypeResolutionSupportMixin,
    TypeAssignabilityMixin,
    InterfaceRuntimeAbiTypeCheckMixin,
    CallableSpecializationTypeCheckMixin,
    RuntimeShapeTypeCheckMixin,
):
    """按既有 MRO 组合类型解析、赋值、callable ABI 与形状检查。"""

    _type_error_cls: type[TypeError] = TypeError
