"""Provide a shared runtime base class for call-expression inference responsibilities without shadowing MRO."""

from __future__ import annotations

from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)

__all__: list[str] = ["CallExpressionInferenceMixinBase"]


class CallExpressionInferenceMixinBase(SemanticInferenceHostBase):
    """Carry the static host contract without declaring any call-inference methods at runtime."""
