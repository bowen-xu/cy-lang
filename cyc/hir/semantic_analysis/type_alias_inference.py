"""Self-contained responsibility for HIR type alias initialization and resolution."""

from __future__ import annotations

import copy
from collections.abc import Callable

from cyc.hir.nodes import (
    HirClass,
    HirGenericClassType,
    HirModule,
    HirProtocol,
    HirType,
    HirTypeAlias,
)

__all__: list[str] = [
    "attach_type_alias_constructor_metadata",
    "collect_class_bindings",
    "collect_protocol_bindings",
    "collect_type_alias_bindings",
    "resolve_type_alias",
]


def collect_class_bindings(module: HirModule) -> dict[str, HirClass]:
    """Collect class bindings from module declarations and lexical scopes."""

    bindings = {
        declaration.name: declaration
        for declaration in module.declarations
        if isinstance(declaration, HirClass)
    }
    scope = module.scope
    if scope is not None:
        for name, declaration in scope.symbols.items():
            if isinstance(declaration, HirClass):
                _ = bindings.setdefault(name, declaration)
    return bindings


def collect_protocol_bindings(module: HirModule) -> dict[str, HirProtocol]:
    """Collect protocol bindings from module declarations and lexical scopes."""

    bindings = {
        declaration.name: declaration
        for declaration in module.declarations
        if isinstance(declaration, HirProtocol)
    }
    scope = module.scope
    if scope is not None:
        for name, declaration in scope.symbols.items():
            if isinstance(declaration, HirProtocol):
                _ = bindings.setdefault(name, declaration)
    return bindings


def collect_type_alias_bindings(module: HirModule) -> dict[str, HirType]:
    """Collect type alias targets in module scope."""

    scope = module.scope
    if scope is None:
        return {
            declaration.name: declaration.target_type
            for declaration in module.declarations
            if isinstance(declaration, HirTypeAlias)
        }
    return {
        name: declaration.target_type
        for name, declaration in scope.symbols.items()
        if isinstance(declaration, HirTypeAlias)
    }


def resolve_type_alias(
    alias: HirTypeAlias,
    *,
    classes: dict[str, HirClass],
    protocols: dict[str, HirProtocol],
    type_aliases: dict[str, HirType],
    type_error_cls: type[Exception],
    storage_type_context: Callable[[HirType], HirType],
    resolve_type: Callable[[HirType], HirType],
) -> None:
    """Validate and resolve a type alias while preserving original HIR metadata and ownership semantics."""

    if alias.name in classes or alias.name in protocols:
        raise type_error_cls(f"type alias {alias.name} redefines an existing type")
    alias.declared_target_type = copy.deepcopy(alias.target_type)
    attach_type_alias_constructor_metadata(alias, classes)
    alias.target_type = storage_type_context(alias.target_type)
    if alias.provenance.origin_module_name is not None:
        type_aliases[alias.name] = alias.target_type
    alias.resolved_type = resolve_type(alias.target_type)


def attach_type_alias_constructor_metadata(
    alias: HirTypeAlias,
    classes: dict[str, HirClass],
) -> None:
    """Record generic class templates in the type alias's explicit constructor metadata."""

    declared_type = alias.declared_target_type or alias.target_type
    if not isinstance(declared_type, HirGenericClassType):
        return
    template = alias.generic_class_template
    if isinstance(template, HirClass):
        return
    scope = declared_type.scope
    target = scope.lookup(declared_type.name) if scope is not None else None
    if not isinstance(target, HirClass):
        target = classes.get(declared_type.name)
    if isinstance(target, HirClass):
        alias.generic_class_template = target
