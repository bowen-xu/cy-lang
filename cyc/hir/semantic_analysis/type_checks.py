"""Compose HIR type-checking responsibilities."""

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
    """Compose type resolution, assignment, callable ABI, and shape checks following the existing MRO."""

    _type_error_cls: type[Exception] = TypeError
