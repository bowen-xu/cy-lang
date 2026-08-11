"""组合函数、类、协议与变量声明体的名称解析职责。"""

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
    """按既有 MRO 组合五项声明体名称解析职责。"""
