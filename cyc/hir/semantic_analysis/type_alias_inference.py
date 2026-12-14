"""Self-contained responsibility for HIR type alias initialization and resolution."""

from __future__ import annotations

import copy
from collections.abc import Callable

from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirModule,
    HirProtocol,
    HirPtrType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirVariantType,
    HirVrefType,
)

__all__: list[str] = [
    "attach_type_alias_constructor_metadata",
    "collect_class_bindings",
    "collect_protocol_bindings",
    "collect_type_alias_bindings",
    "contains_ilist_type",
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


def contains_ilist_type(typ: HirType | None) -> bool:
    """Check whether a type tree contains `ilist`, which is only allowed in callable parameters."""

    if typ is None:
        return False
    if isinstance(typ, HirIListType):
        return True
    if isinstance(typ, HirGenericClassType):
        return any(contains_ilist_type(type_arg) for type_arg in typ.type_args)
    if isinstance(
        typ,
        (
            HirPtrType,
            HirRefType,
            HirCrefType,
            HirVrefType,
            HirConstType,
            HirTypeObjectType,
            HirListType,
            HirSetType,
        ),
    ):
        return contains_ilist_type(typ.inner)
    if isinstance(typ, HirDictType):
        return contains_ilist_type(typ.key) or contains_ilist_type(typ.value)
    if isinstance(typ, HirTupleType):
        return any(contains_ilist_type(element) for element in typ.elements)
    if isinstance(typ, HirArrayType):
        return contains_ilist_type(typ.inner)
    if isinstance(typ, HirFuncType):
        return any(contains_ilist_type(param) for param in typ.params) or contains_ilist_type(
            typ.return_type
        )
    if isinstance(typ, (HirVariantType, HirUnionType)):
        return any(contains_ilist_type(member) for member in typ.members)
    return False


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
    if contains_ilist_type(alias.target_type):
        raise type_error_cls("ilist[T] is only valid as a callable parameter type")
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
