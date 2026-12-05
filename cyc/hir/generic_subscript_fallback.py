"""将有歧义的泛型类型参数还原为下标表达式。"""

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
    """按当前名称绑定还原类型语法中可表示的值下标。

    Args:
        index: 原始泛型参数形式。
        scope: 外层表达式的词法作用域。

    Returns:
        可以还原的表达式；不适合用作表达式时返回 ``None``。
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
