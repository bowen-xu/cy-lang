"""组合 statement 级名称解析职责。"""

from __future__ import annotations

from cyc.hir.semantic_analysis.name_resolution_match_bindings import (
    MatchBindingNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_statement_dispatch import (
    StatementDispatchNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_statement_scopes import (
    StatementScopeNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_type_aliases import (
    TypeAliasNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_variant_joins import (
    VariantJoinNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_variant_types import (
    VariantTypeNameResolutionMixin,
)

__all__: list[str] = ["StatementNameResolutionMixin"]


class StatementNameResolutionMixin(
    StatementDispatchNameResolutionMixin,
    VariantJoinNameResolutionMixin,
    VariantTypeNameResolutionMixin,
    TypeAliasNameResolutionMixin,
    MatchBindingNameResolutionMixin,
    StatementScopeNameResolutionMixin,
):
    """按既有 MRO 组合 statement 名称解析职责。"""
