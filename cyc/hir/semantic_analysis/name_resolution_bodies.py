"""Compose name resolution responsibilities for function, class, protocol, and variable declaration bodies."""

from __future__ import annotations

from cyc.hir.semantic_analysis.name_resolution_class_initializers import (
    ClassInitializerNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_declaration_bodies import (
    DeclarationBodyNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_interface_overloads import (
    InterfaceOverloadNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_interface_signatures import (
    InterfaceSignatureNameResolutionMixin,
)
from cyc.hir.semantic_analysis.name_resolution_variable_aliases import (
    VariableAliasNameResolutionMixin,
)

__all__: list[str] = ["BodyNameResolutionMixin"]


class BodyNameResolutionMixin(
    DeclarationBodyNameResolutionMixin,
    InterfaceOverloadNameResolutionMixin,
    ClassInitializerNameResolutionMixin,
    InterfaceSignatureNameResolutionMixin,
    VariableAliasNameResolutionMixin,
):
    """Compose five declaration-body name resolution responsibilities following the existing MRO."""
