"""Provide common traversal helpers for HIR trees."""

from __future__ import annotations

from collections.abc import Iterable, Iterator

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDel,
    HirDictLiteral,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGenericClassConsExpr,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirMatch,
    HirMatchCase,
    HirNewExpr,
    HirNode,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirTypeExpr,
    HirUnaryOp,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
    HirWhile,
)

__all__: list[str] = [
    "direct_hir_children",
    "walk_functions",
    "walk_hir",
    "walk_hir_children",
]


def walk_hir(nodes: Iterable[HirNode]) -> Iterator[HirNode]:
    """Traverse the given node and its expression and statement children in preorder."""
    for node in nodes:
        yield node
        yield from walk_hir_children(node)


def walk_hir_children(node: HirNode) -> Iterator[HirNode]:
    """Recursively traverse the semantic children of an HIR node."""
    children = direct_hir_children(node)
    if children:
        yield from walk_hir(children)


def direct_hir_children(node: HirNode) -> list[HirNode]:
    """Return direct HIR child nodes of common expression or statement nodes."""
    if isinstance(node, HirArrayConsExpr):
        return list(node.elements)
    if isinstance(node, HirGenericClassConsExpr):
        return [*node.args, *node.kwargs.values(), *node.kw_unpack_args]
    if isinstance(node, HirCall):
        return [node.callee, *node.args, *node.kwargs.values(), *node.kw_unpack_args]
    if isinstance(node, HirNewExpr):
        children: list[HirNode] = []
        if node.placement is not None:
            children.append(node.placement)
        children.extend(node.args)
        children.extend(node.kwargs.values())
        children.extend(node.kw_unpack_args)
        return children
    if isinstance(node, HirStarArg):
        return [node.value]
    if isinstance(node, HirKwStarArg):
        return [node.value]
    if isinstance(node, HirReturn):
        return [node.value] if node.value else []
    if isinstance(node, HirExprStmt):
        return [node.expr]
    if isinstance(node, HirDel):
        return [node.target]
    if isinstance(node, HirVarDecl):
        return [node.initializer] if node.initializer else []
    if isinstance(node, HirAssign):
        return [node.target, node.value]
    if isinstance(node, HirIf):
        children = [node.cond, *node.then_body]
        for cond, body in node.elif_clauses:
            children.extend([cond, *body])
        if node.else_body:
            children.extend(node.else_body)
        return children
    if isinstance(node, HirMatch):
        children = [node.subject]
        for case in node.cases:
            children.extend(_match_pattern_expr_children(case))
            if case.guard is not None:
                children.append(case.guard)
            children.extend(case.body)
        return children
    if isinstance(node, HirWhile):
        return [node.cond, *node.body]
    if isinstance(node, HirFor):
        return [node.iterable, *node.body]
    if isinstance(node, HirTry):
        children = list(node.body)
        for _, _, body in node.except_clauses:
            children.extend(body)
        children.extend(node.finally_body)
        return children
    if isinstance(node, HirRaise):
        return [node.expr] if node.expr else []
    if isinstance(node, HirFunction):
        return list(node.body)
    if isinstance(node, HirClass):
        return list(node.members)
    if isinstance(node, HirBinOp):
        return [node.left, node.right]
    if isinstance(node, HirUnaryOp):
        return [node.operand]
    if isinstance(node, HirTernary):
        return [node.cond, node.true_val, node.false_val]
    if isinstance(node, HirAttr):
        return [node.obj]
    if isinstance(node, HirSubscript):
        return [node.obj, node.index]
    if isinstance(node, HirSlice):
        return [
            child for child in (node.start, node.stop, node.step) if child is not None
        ]
    if isinstance(node, HirIsinstance):
        return [node.expr]
    if isinstance(node, HirHasattr):
        return [node.obj]
    if isinstance(node, HirTypeExpr):
        return [node.expr]
    if isinstance(node, HirVariantConsExpr):
        return [node.value]
    if isinstance(node, (HirRefExpr, HirCrefExpr)):
        return [node.target]
    if isinstance(node, HirCrefLoadExpr):
        return [node.source]
    if isinstance(node, HirUnsafeCastExpr):
        return [node.value]
    if isinstance(node, HirVrefExpr):
        return [node.target]
    if isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
        return list(node.elements)
    if isinstance(node, HirDictLiteral):
        children = []
        for key, value in node.entries:
            children.extend([key, value])
        return children
    return []


def _match_pattern_expr_children(case: HirMatchCase) -> list[HirNode]:
    children: list[HirNode] = []
    if case.pattern_expr is not None:
        children.append(case.pattern_expr)
    for element in case.pattern_elements:
        children.extend(_match_pattern_expr_children(element))
    for field in case.pattern_fields:
        children.extend(_match_pattern_expr_children(field))
    return children


def walk_functions(nodes: Iterable[HirNode]) -> Iterator[HirFunction]:
    """Return all function declarations in HIR preorder traversal order."""
    for node in walk_hir(nodes):
        if isinstance(node, HirFunction):
            yield node
