"""Compose statement-level name-resolution responsibilities."""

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
    """Compose statement name-resolution responsibilities preserving existing MRO."""
