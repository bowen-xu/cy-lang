"""Provide a runtime base class for shared type-checking responsibilities without shadowing the MRO."""

from __future__ import annotations

from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)

__all__: list[str] = ["TypeCheckMixinBase"]


class TypeCheckMixinBase(SemanticInferenceHostBase):
    """Carries the static host contract; declares no type-checking methods at runtime."""
