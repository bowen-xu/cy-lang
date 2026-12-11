"""Provide a shared runtime base class for protocol inference responsibilities without shadowing MRO."""

from __future__ import annotations

from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)

__all__: list[str] = ["ProtocolInferenceMixinBase"]


class ProtocolInferenceMixinBase(SemanticInferenceHostBase):
    """Hold the static host contract; declare no protocol inference methods at runtime."""
