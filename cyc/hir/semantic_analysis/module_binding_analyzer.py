"""Explicit analyzer for module-level HIR binding collection."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.grounding.grounding_space import GroundingSpace, grounding_for_module
from cyc.hir.nodes import HirClass, HirModule, HirProtocol, HirType, HirVarDecl
from cyc.hir.semantic_analysis.type_alias_inference import (
    collect_class_bindings,
    collect_protocol_bindings,
    collect_type_alias_bindings,
)

__all__: list[str] = [
    "ModuleBindingAnalyzer",
    "ModuleBindingSnapshot",
]


@dataclass(frozen=True, slots=True)
class ModuleBindingSnapshot:
    """Hold the complete inputs for one module binding preparation pass."""

    classes: dict[str, HirClass]
    type_aliases: dict[str, HirType]
    protocols: dict[str, HirProtocol]
    grounding: GroundingSpace
    module_assigned: set[str]


@dataclass(frozen=True, slots=True)
class ModuleBindingAnalyzer:
    """Collect module-level type bindings while isolating the collection algorithm from the orchestration host."""

    def analyze(self, module: HirModule) -> ModuleBindingSnapshot:
        """Construct a stable class/protocol/alias/grounding snapshot for the module."""

        return ModuleBindingSnapshot(
            classes=collect_class_bindings(module),
            type_aliases=collect_type_alias_bindings(module),
            protocols=collect_protocol_bindings(module),
            grounding=grounding_for_module(module.name),
            module_assigned={
                decl.name
                for decl in module.declarations
                if isinstance(decl, HirVarDecl)
            },
        )
