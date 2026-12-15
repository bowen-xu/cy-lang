"""Adapt Cy HIR modules, imports, classes, and protocol collections into TypeFlow models."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, cast, override

if TYPE_CHECKING:
    from typeflow.adapters.cy_hir_contract import (
        CyHIRAdapterContract as _CyHIRAdapterHost,
    )
else:
    _CyHIRAdapterHost = object


__all__: list[str] = ["CyHIRModuleAdapter"]

from typeflow.adapters.cy_hir_context import (
    IMPORT_ERROR,
    cy,
)
from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.adapters.metadata import metadata_sequence, optional_attribute
from typeflow.classes import ClassDef, InterfaceDef
from typeflow.functions import ModuleDef
from typeflow.model import Stmt


# Statically inherit host contract only.
class CyHIRModuleAdapter(  # pyright: ignore[reportImplicitAbstractClass]
    _CyHIRAdapterHost
):
    """Internal implementation slice preserving the original collaborator method contract."""

    def __init__(self: _CyHIRAdapterHost) -> None:
        if cy is None:
            raise RuntimeError("cyc.hir.nodes is not importable") from IMPORT_ERROR
        self._local_function_scopes: list[frozenset[str]] = []
        self._class_alias_scopes: list[dict[str, str]] = []
        self._type_alias_scopes: list[dict[str, str]] = []

    @override
    def adapt_module_body(self: _CyHIRAdapterHost, nodes: object) -> list[Stmt]:
        """Provide the adapt_module_body operation for TypeFlow."""
        if isinstance(nodes, cy.HirModule):
            nodes = nodes.body or nodes.declarations
        if not isinstance(nodes, list):
            raise UnsupportedHIRNode(nodes)
        nodes = cast(list[object], nodes)
        self._push_alias_scope(nodes)
        try:
            statements: list[Stmt] = []
            for node in nodes:
                if isinstance(
                    node,
                    (
                        cy.HirImport,
                        cy.HirResolvedImport,
                        cy.HirFunction,
                        cy.HirClass,
                        cy.HirProtocol,
                    ),
                ):
                    continue
                statements.append(self.adapt_stmt(node))
            return statements
        finally:
            self._pop_alias_scope()

    @override
    def adapt_module(self: _CyHIRAdapterHost, node: object) -> ModuleDef:
        """Provide the adapt_module operation for TypeFlow."""
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = node.body or node.declarations
        alias_nodes = (
            (*body, *node.declarations)
            if node.body and node.declarations
            else body
        )
        self._push_alias_scope(alias_nodes)
        try:
            functions = tuple(
                self.adapt_function(item, module=node.name)
                for item in self._module_function_items(node, body)
            )
            globals_ = tuple(
                self.adapt_stmt(item)
                for item in body
                if isinstance(item, cy.HirVarDecl)
                and self._compile_time_alias_kind(item) is None
                and not self._is_runtime_metadata_global(item)
            )
            imports = self._adapt_import_modules(body)
            import_aliases = self._adapt_import_aliases(body)
            import_symbols = self._adapt_import_symbols(body)
            import_wildcards = tuple(
                item.module
                for item in body
                if isinstance(item, cy.HirImport) and item.is_wildcard
            )
            type_aliases = {
                item.name: self.adapt_type(item.target_type) or "unknown"
                for item in body
                if isinstance(item, cy.HirTypeAlias)
            }
            for item in body:
                alias = self._type_alias_target(item)
                if alias is not None:
                    name = optional_attribute(item, "name")
                    if not isinstance(name, str):
                        raise UnsupportedHIRNode(item)
                    type_aliases[name] = alias
            return ModuleDef(
                node.name,
                functions=functions,
                imports=imports,
                globals=globals_,
                type_aliases=type_aliases,
                import_aliases=import_aliases,
                import_symbols=import_symbols,
                import_wildcards=import_wildcards,
            )
        finally:
            self._pop_alias_scope()

    @override
    def _module_function_items(
        self: _CyHIRAdapterHost, node: object, body: Sequence[object]
    ) -> tuple[object, ...]:
        result: list[object] = []
        seen: set[str] = set()
        declarations = metadata_sequence(
            optional_attribute(node, "declarations", ()), node
        )
        for item in (*body, *declarations):
            if not isinstance(item, cy.HirFunction):
                continue
            if optional_attribute(item, "captured_vars", ()):
                continue
            if item.provenance.imported_dependency or item.provenance.is_std_prelude:
                continue
            if item.name in seen:
                continue
            seen.add(item.name)
            result.append(item)
        return tuple(result)

    @override
    def _adapt_import_modules(
        self: _CyHIRAdapterHost, body: Sequence[object]
    ) -> tuple[str, ...]:
        modules: list[str] = []
        seen: set[str] = set()
        for item in body:
            module_name: str | None = None
            if isinstance(item, cy.HirImport):
                module_name = item.module
            elif isinstance(item, cy.HirResolvedImport):
                imported_name = optional_attribute(item.imported_module, "name", None)
                module_name = imported_name if isinstance(imported_name, str) else None
            if module_name is None or module_name in seen:
                continue
            seen.add(module_name)
            modules.append(module_name)
        return tuple(modules)

    @override
    def _adapt_import_aliases(
        self: _CyHIRAdapterHost, body: Sequence[object]
    ) -> dict[str, str]:
        aliases: dict[str, str] = {}
        for item in body:
            if not isinstance(item, cy.HirImport):
                continue
            if not item.is_namespace_import:
                continue
            for name, alias in item.names:
                local_name = alias or name
                if local_name:
                    aliases[local_name] = item.module
        return aliases

    @override
    def _adapt_import_symbols(
        self: _CyHIRAdapterHost, body: Sequence[object]
    ) -> dict[str, str]:
        symbols: dict[str, str] = {}
        for item in body:
            if isinstance(item, cy.HirResolvedImport):
                module_name = optional_attribute(item.imported_module, "name", None)
                if module_name is not None:
                    symbols[item.local_name] = f"{module_name}.{item.source_name}"
                continue
            if not isinstance(item, cy.HirImport):
                continue
            if item.is_namespace_import or item.is_wildcard:
                continue
            for name, alias in item.names:
                local_name = alias or name
                if local_name:
                    symbols[local_name] = f"{item.module}.{name}"
        return symbols

    @override
    def adapt_classes(self: _CyHIRAdapterHost, node: object) -> tuple[ClassDef, ...]:
        """Provide the adapt_classes operation for TypeFlow."""
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = self._module_class_protocol_items(node)
        return tuple(
            self.adapt_class(item, module=node.name)
            for item in body
            if isinstance(item, cy.HirClass)
        )

    @override
    def adapt_protocols(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[InterfaceDef, ...]:
        """Provide the adapt_protocols operation for TypeFlow."""
        if not isinstance(node, cy.HirModule):
            raise UnsupportedHIRNode(node)
        body = self._module_class_protocol_items(node)
        return tuple(
            self.adapt_protocol(item, module=node.name)
            for item in body
            if isinstance(item, cy.HirProtocol)
        )

    @override
    def _module_class_protocol_items(
        self: _CyHIRAdapterHost, node: object
    ) -> tuple[object, ...]:
        items: list[object] = []
        seen: set[int] = set()
        body = metadata_sequence(optional_attribute(node, "body", ()), node)
        declarations = metadata_sequence(
            optional_attribute(node, "declarations", ()), node
        )
        for item in (*body, *declarations):
            if not isinstance(item, (cy.HirClass, cy.HirProtocol)):
                continue
            if item.provenance.is_std_prelude:
                continue
            marker = id(item)
            if marker in seen:
                continue
            seen.add(marker)
            items.append(item)
        return tuple(items)
