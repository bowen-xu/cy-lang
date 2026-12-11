"""Recover ambiguous generic type arguments as subscript expressions."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAssociatedTypeRef,
    HirAttr,
    HirClass,
    HirExpression,
    HirGenericClassType,
    HirGenericClassTypeObjectExpr,
    HirNameRef,
    HirNode,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.scope_contract import SemanticScopeView

__all__: list[str] = ["generic_subscript_fallback_index"]


def generic_subscript_fallback_index(
    index: HirType,
    scope: SemanticScopeView[HirNode, HirNode] | None,
) -> HirExpression | None:
    """Recover a value subscript expressible in type syntax under current name bindings.

    Args:
        index: Raw generic argument form.
        scope: Lexical scope of the enclosing expression.

    Returns:
        The recovered expression, or ``None`` if not usable as an expression.
    """
    index_scope = index.scope or scope
    if isinstance(index, HirAssociatedTypeRef):
        resolved = (
            index_scope.lookup(index.protocol_name) if index_scope is not None else None
        )
        if isinstance(resolved, HirClass):
            return None
        obj = HirNameRef(name=index.protocol_name, resolved_def=resolved)
        obj.scope = index_scope
        expression = HirAttr(obj=obj, name=index.name)
        expression.scope = index_scope
        return expression
    if isinstance(index, HirUnresolvedType):
        resolved = index_scope.lookup(index.name) if index_scope is not None else None
        expression = HirNameRef(name=index.name, resolved_def=resolved)
        expression.scope = index_scope
        return expression
    if isinstance(index, HirGenericClassType):
        resolved = index_scope.lookup(index.name) if index_scope is not None else None
        expression = HirGenericClassTypeObjectExpr(
            class_name=index.name,
            type_args=index.type_args,
            resolved_def=resolved,
        )
        expression.scope = index_scope
        return expression
    if isinstance(index, HirExpression):
        if index.scope is None:
            index.scope = scope
        return index
    return None
