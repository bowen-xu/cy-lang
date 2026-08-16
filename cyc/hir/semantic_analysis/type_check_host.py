"""提供类型检查职责共用且不遮蔽 MRO 的运行时基类。"""

from __future__ import annotations

from cyc.hir.semantic_analysis.semantic_inference_host import (
    SemanticInferenceHostBase,
)

__all__: list[str] = ["TypeCheckMixinBase"]


class TypeCheckMixinBase(SemanticInferenceHostBase):
    """承载静态宿主契约；运行时不声明任何类型检查方法。"""
