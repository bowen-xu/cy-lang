"""组合名称解析阶段的控制流职责。"""

from __future__ import annotations

from abc import ABC

from cyc.hir.semantic_analysis.name_resolution_branch_ambiguity import (
    BranchAmbiguityNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_read_write import (
    ReadWriteNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_scope_markers import (
    ScopeMarkerNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_static_conditions import (
    StaticConditionNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_static_types import (
    StaticTypeNameResolutionMixin,
)

__all__: list[str] = ["FlowNameResolutionMixin"]


class FlowNameResolutionMixin(
    ScopeMarkerNameResolutionMixin,
    StaticConditionNameResolutionMixin,
    StaticTypeNameResolutionMixin,
    BranchAmbiguityNameResolutionMixin,
    ReadWriteNameResolutionMixin,
    ABC,
):
    """组合作用域标记、静态判断、分支歧义与读写收集职责。"""
