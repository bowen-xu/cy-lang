"""提供泛型调用职责共用且不遮蔽 MRO 的运行时基类。"""

from __future__ import annotations

from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)

__all__: list[str] = ["GenericCallInferenceMixinBase"]


class GenericCallInferenceMixinBase(SemanticInferenceHostBase):
    """承载静态宿主契约；运行时不声明任何泛型调用方法。"""
