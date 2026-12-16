"""Public facade composing MIR expression helper responsibilities."""

from __future__ import annotations

from abc import ABC

from cyc.mir.expression_callable_child_projection import (
    ExpressionCallableChildProjectionMixin,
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
    ExpressionValueContextMixin,
    ExpressionScalarOperatorMixin,
    ABC,
):
    """Compose callable metadata, ABI context, and general expression helpers."""
