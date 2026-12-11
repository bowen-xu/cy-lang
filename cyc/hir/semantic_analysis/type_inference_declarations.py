"""Declaration-level dispatch for HIR type inference."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirNode,
    HirProtocol,
    HirTypeAlias,
    HirVarDecl,
)

__all__: list[str] = [
    "TypeInferenceDeclarationHost",
    "TypeInferenceDeclarationOrchestrator",
    "infer_declaration",
]


class TypeInferenceDeclarationHost(Protocol):
    """Minimal semantic inference capabilities required for declaration dispatch."""

    def infer_function_declaration(self, func: HirFunction) -> None:
        """Infer a function declaration."""
        ...

    def infer_class_declaration(self, cls: HirClass) -> None:
        """Infer a class declaration."""
        ...

    def infer_protocol_declaration(self, protocol: HirProtocol) -> None:
        """Infer a protocol declaration."""
        ...

    def infer_variable_declaration(self, decl: HirVarDecl) -> None:
        """Infer a variable declaration in a module or function."""
        ...


@dataclass(slots=True)
class TypeInferenceDeclarationOrchestrator:
    """Own declaration type dispatch ordering so the composition root does not hold dispatch logic directly."""

    host: TypeInferenceDeclarationHost

    def run(self, node: HirNode) -> None:
        """Dispatch a declaration to its single semantic inference handler."""

        infer_declaration(self.host, node)


def infer_declaration(host: TypeInferenceDeclarationHost, node: HirNode) -> None:
    """Dispatch inference by HIR declaration type; type aliases are resolved in a separate prepass."""

    if isinstance(node, HirFunction):
        host.infer_function_declaration(node)
    elif isinstance(node, HirClass):
        host.infer_class_declaration(node)
    elif isinstance(node, HirProtocol):
        host.infer_protocol_declaration(node)
    elif isinstance(node, HirVarDecl):
        host.infer_variable_declaration(node)
    elif isinstance(node, HirTypeAlias):
        return
