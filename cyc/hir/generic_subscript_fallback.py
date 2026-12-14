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

__all__: list[str] = ["dotted_name_fallback_expr", "generic_subscript_fallback_index"]


def dotted_name_fallback_expr(
    qualified_name: str,
    scope: SemanticScopeView[HirNode, HirNode] | None,
    *,
    resolved_def: HirNode | None = None,
) -> HirExpression:
    """Build a name or attribute-chain expression for a fallback receiver name."""

    if "." not in qualified_name or resolved_def is not None:
        resolved = (
            resolved_def
            if resolved_def is not None
            else (scope.lookup(qualified_name) if scope is not None else None)
        )
        ref = HirNameRef(name=qualified_name, resolved_def=resolved)
        ref.scope = scope
        return ref

    head, *tail = qualified_name.split(".")
    head_resolved = scope.lookup(head) if scope is not None else None
    current: HirExpression = HirNameRef(name=head, resolved_def=head_resolved)
    current.scope = scope
    for attr_name in tail:
        attr = HirAttr(obj=current, name=attr_name)
        attr.scope = scope
        current = attr
    return current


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
        obj = dotted_name_fallback_expr(index.protocol_name, index_scope)
        expression = HirAttr(obj=obj, name=index.name)
        expression.scope = index_scope
        return expression
    if isinstance(index, HirUnresolvedType):
        return dotted_name_fallback_expr(index.name, index_scope)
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
