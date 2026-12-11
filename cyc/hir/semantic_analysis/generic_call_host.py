"""Provide a shared runtime base class for generic call responsibilities without shadowing the MRO."""

from __future__ import annotations

from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)

__all__: list[str] = ["GenericCallInferenceMixinBase"]


class GenericCallInferenceMixinBase(SemanticInferenceHostBase):
    """Carry the static host contract without declaring any generic call methods at runtime."""
