"""组合 HIR 协议推导职责。"""

from cyc.hir.semantic_analysis.protocol_associated_types import (
    ProtocolAssociatedTypeMixin,
)
from cyc.hir.semantic_analysis.protocol_class_methods import ProtocolClassMethodMixin
from cyc.hir.semantic_analysis.protocol_class_specialization import (
    ProtocolClassSpecializationMixin,
)
from cyc.hir.semantic_analysis.protocol_class_surfaces import ProtocolClassSurfaceMixin
from cyc.hir.semantic_analysis.protocol_class_validation import (
    ProtocolClassValidationMixin,
)
from cyc.hir.semantic_analysis.protocol_declarations import ProtocolDeclarationMixin
from cyc.hir.semantic_analysis.protocol_runtime_defaults import (
    ProtocolRuntimeDefaultMixin,
)
from cyc.hir.semantic_analysis.protocol_runtime_surfaces import (
    ProtocolRuntimeSurfaceMixin,
)
from cyc.hir.semantic_analysis.protocol_sequence_iterators import (
    ProtocolSequenceIteratorMixin,
)

__all__: list[str] = ["ProtocolInferenceMixin"]


class ProtocolInferenceMixin(
    ProtocolDeclarationMixin,
    ProtocolClassSurfaceMixin,
    ProtocolClassMethodMixin,
    ProtocolClassSpecializationMixin,
    ProtocolClassValidationMixin,
    ProtocolRuntimeSurfaceMixin,
    ProtocolRuntimeDefaultMixin,
    ProtocolAssociatedTypeMixin,
    ProtocolSequenceIteratorMixin,
):
    """组合协议声明、class interface、runtime 与 associated type 推导。"""
