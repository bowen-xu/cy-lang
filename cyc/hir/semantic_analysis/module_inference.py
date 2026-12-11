"""Module-level HIR type inference orchestration."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirModule,
    HirNode,
    HirProtocol,
    HirType,
    HirTypeAlias,
    HirVarDecl,
)
from cyc.hir.semantic_analysis.module_binding_analyzer import (
    ModuleBindingAnalyzer,
)

__all__: list[str] = [
    "ModuleInferenceHost",
    "ModuleInferenceOrchestrator",
    "append_monomorphized_functions",
    "infer_module_declarations",
    "prepare_module_bindings",
]


class ModuleInferenceHost(Protocol):
    """Minimal TypeInferrer collaboration interface required for module orchestration."""

    def configure_module_bindings(
        self,
        classes: dict[str, HirClass],
        type_aliases: dict[str, HirType],
        protocols: dict[str, HirProtocol],
        grounding: GroundingSpace,
        module_assigned: set[str],
    ) -> None:
        """Receive module-level type indices and initial assignment sets."""
        ...

    def mark_module_variable_assigned(self, name: str) -> None:
        """Register definite-assignment facts for module variables."""
        ...

    def resolve_module_type_alias(self, alias: HirTypeAlias) -> None:
        """Resolve a module-level type alias."""
        ...

    def infer_module_declaration(self, node: HirNode) -> None:
        """Infer a module-level declaration."""
        ...

    def check_explicit_protocol_impls(self, cls: HirClass) -> None:
        """Check protocols explicitly implemented by a class declaration."""
        ...

    def monomorphized_function_count(self) -> int:
        """Return the number of monomorphized functions currently pending append."""
        ...

    def monomorphized_function_at(self, index: int) -> HirFunction:
        """Return the pending monomorphized function at the specified position."""
        ...

    def infer_monomorphized_function(self, func: HirFunction) -> None:
        """Infer a pending monomorphized function."""
        ...

    def cache_protocol_runtime_classes(self) -> None:
        """Cache the protocol runtime classes for the current module."""
        ...


@dataclass(slots=True)
class ModuleInferenceOrchestrator:
    """Own the stable phase order of module-level HIR inference."""

    host: ModuleInferenceHost
    binding_analyzer: ModuleBindingAnalyzer = field(default_factory=ModuleBindingAnalyzer)

    def run(self, module: HirModule) -> HirModule:
        """Complete module inference in the order of bindings, declarations, protocol caching, and monomorphization."""

        prepare_module_bindings(self.host, module, self.binding_analyzer)
        infer_module_declarations(self.host, module)
        self.host.cache_protocol_runtime_classes()
        append_monomorphized_functions(self.host, module)
        return module


def prepare_module_bindings(
    host: ModuleInferenceHost,
    module: HirModule,
    binding_analyzer: ModuleBindingAnalyzer | None = None,
) -> None:
    """Collect module-level types, protocols, aliases, and initialized names."""

    snapshot = (binding_analyzer or ModuleBindingAnalyzer()).analyze(module)
    host.configure_module_bindings(
        snapshot.classes,
        snapshot.type_aliases,
        snapshot.protocols,
        snapshot.grounding,
        snapshot.module_assigned,
    )


def infer_module_declarations(host: ModuleInferenceHost, module: HirModule) -> None:
    """Complete module-level type aliases, declarations, and protocol checks in declaration order."""

    for decl in module.declarations:
        if isinstance(decl, HirVarDecl):
            host.mark_module_variable_assigned(decl.name)
        elif isinstance(decl, HirTypeAlias):
            host.resolve_module_type_alias(decl)
    for decl in module.declarations:
        host.infer_module_declaration(decl)
    for decl in module.declarations:
        if isinstance(decl, HirClass):
            host.check_explicit_protocol_impls(decl)


def append_monomorphized_functions(
    host: ModuleInferenceHost, module: HirModule
) -> None:
    """Infer newly added monomorphized functions and append them to module declarations in stable order."""

    # Register and infer monomorphized instances. Some instances are created
    # for callable runtime dispatch rather than direct call sites, so no
    # caller inference pass will otherwise force their bodies.
    index = 0
    while index < host.monomorphized_function_count():
        func = host.monomorphized_function_at(index)
        host.infer_monomorphized_function(func)
        if func.name not in [
            d.name
            for d in module.declarations
            if isinstance(
                d,
                (HirClass, HirFunction, HirProtocol, HirTypeAlias, HirVarDecl),
            )
        ]:
            module.declarations.append(func)
        index += 1
