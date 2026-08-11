"""HIR module_scope node definitions。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from cyc.hir._nodes_declarations import (
    HirDecorator,
    HirFunction,
)
from cyc.hir._nodes_types import (
    HirNode,
)
from cyc.hir.metadata import HirImportMetadata, HirModuleMetadata

__all__: list[str] = [
    "HirScope",
    "HirImport",
    "HirResolvedImport",
    "HirModule",
]


@dataclass
class HirScope:
    """Symbol table for a scope."""
    parent: Any | None  # HirScope | None
    symbols: dict[str, HirNode] = field(default_factory=dict)
    overloads: dict[str, Any] = field(default_factory=dict)
    imports: dict[str, Any] = field(default_factory=dict)
    outer_reads_before_local_write: set[str] = field(default_factory=set, repr=False)

    def lookup(self, name: str) -> HirNode | None:
        if name in self.symbols:
            return self.symbols[name]
        if self.parent:
            return self.parent.lookup(name)
        return None

    def lookup_local(self, name: str) -> HirNode | None:
        return self.symbols.get(name)

    def define(self, name: str, node: HirNode):
        self.symbols[name] = node

    def add_definition(self, func: HirFunction):
        from cyc.hir.overloader import add_definition_to_scope

        return add_definition_to_scope(self, func)

    def get_or_create_local_overloads(self, name: str):
        from cyc.hir.overloader import Overloads

        overloads = self.overloads.get(name)
        if overloads is None:
            overloads = Overloads(name, owner_scope=self)
            self.overloads[name] = overloads
        return overloads

    def get_or_materialize_for_definition(self, name: str):
        overloads = self.overloads.get(name)
        if overloads is not None:
            return overloads
        overloads = self.materialize_import(name)
        if overloads is not None:
            return overloads
        return self.get_or_create_local_overloads(name)

    def materialize_import(self, name: str):
        binding = self.imports.get(name)
        if binding is None:
            return None
        overloads = binding.materialize(self)
        self.overloads[name] = overloads
        return overloads

    def lookup_overloads(self, name: str):
        from cyc.hir.overloader import lookup_overloads

        return lookup_overloads(self, name)

@dataclass
class HirImport(HirNode):
    """Import statement."""
    module: str
    names: list[tuple[str, str | None]] = field(default_factory=list)  # (name, alias)
    is_wildcard: bool = False
    is_namespace_import: bool = False
    decorators: list[str] = field(default_factory=list)
    decorator_calls: list[HirDecorator] = field(default_factory=list)
    import_metadata: HirImportMetadata = field(
        default_factory=HirImportMetadata,
        init=False,
        repr=False,
        compare=False,
    )

    def __repr__(self):
        return f"Import({self.module})"

@dataclass
class HirResolvedImport:
    """One resolved import binding in a module's source order."""
    local_name: str
    imported_module: HirModule
    source_name: str
    mode: str = "replace"

@dataclass
class HirModule(HirNode):
    """Top-level module (compilation unit)."""
    name: str
    imports: list[HirImport] = field(default_factory=list)
    declarations: list[HirNode] = field(default_factory=list)  # HirFunction, HirClass, HirProtocol, HirVarDecl
    body: list[HirNode] = field(default_factory=list)  # Source-order top-level imports and declarations
    scope: HirScope | None = None
    module_metadata: HirModuleMetadata = field(
        default_factory=HirModuleMetadata,
        init=False,
        repr=False,
        compare=False,
    )

    def __repr__(self):
        return f"Module({self.name})"
