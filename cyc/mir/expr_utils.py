"""组合 MIR expression helper 职责的公开 facade。"""

from __future__ import annotations

from abc import ABC

from cyc.mir.expression_callable_child_projection import (
    ExpressionCallableChildProjectionMixin,
)
from cyc.mir.expression_container_metadata_application import (
    ExpressionContainerMetadataApplicationMixin,
)
from cyc.mir.expression_container_signature_metadata import (
    ExpressionContainerSignatureMetadataMixin,
)
from cyc.mir.expression_projected_metadata import ExpressionProjectedMetadataMixin
from cyc.mir.expression_result_storage import ExpressionResultStorageMixin
from cyc.mir.expression_scalar_operators import ExpressionScalarOperatorMixin
from cyc.mir.expression_signature_metadata import ExpressionSignatureMetadataMixin
from cyc.mir.expression_value_context import ExpressionValueContextMixin

__all__: list[str] = ["ExpressionHelperMixin"]


class ExpressionHelperMixin(
    ExpressionResultStorageMixin,
    ExpressionCallableChildProjectionMixin,
    ExpressionProjectedMetadataMixin,
    ExpressionSignatureMetadataMixin,
    ExpressionContainerMetadataApplicationMixin,
    ExpressionContainerSignatureMetadataMixin,
    ExpressionValueContextMixin,
    ExpressionScalarOperatorMixin,
    ABC,
):
    """组合 callable metadata、ABI context 与通用表达式 helper。"""
