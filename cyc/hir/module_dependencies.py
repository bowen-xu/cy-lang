"""Dependency walkers used after HIR calls have been resolved."""

from __future__ import annotations

import copy

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirIf,
    HirListLiteral,
    HirModule,
    HirNameRef,
    HirRaise,
    HirReturn,
    HirSetLiteral,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirUnaryOp,
    HirVariantConsExpr,
    HirVarDecl,
    HirWhile,
)


def append_resolved_import_dependencies(hir_module: HirModule) -> None:
    existing = {id(decl) for decl in hir_module.declarations}
    existing_names = {
        decl.name for decl in hir_module.declarations
        if isinstance(decl, HirFunction)
    }
    deps: list[HirFunction] = []

    for func in walk_functions(hir_module.declarations):
        for resolved in walk_resolved_calls(func.body):
            if not isinstance(resolved, HirFunction):
                continue
            if id(resolved) in existing:
                continue
            if resolved.name in existing_names:
                continue
            if not getattr(resolved, "_imported_dependency", False):
                resolved = copy.deepcopy(resolved)
                resolved._imported_dependency = True
            deps.append(resolved)
            existing.add(id(resolved))
            existing_names.add(resolved.name)

    hir_module.declarations.extend(deps)


def loading_module_refs(node):
    if isinstance(node, HirNameRef):
        resolved = getattr(node, "resolved_def", None)
        if isinstance(resolved, HirModule) and getattr(resolved, "_loading", False):
            yield resolved.name
    elif isinstance(node, HirAttr):
        yield from loading_module_refs(node.obj)
    elif isinstance(node, HirCall):
        yield from loading_module_refs(node.callee)
        for arg in node.args:
            yield from loading_module_refs(arg)
        for arg in node.kwargs.values():
            yield from loading_module_refs(arg)
    elif isinstance(node, HirBinOp):
        yield from loading_module_refs(node.left)
        yield from loading_module_refs(node.right)
    elif isinstance(node, HirUnaryOp):
        yield from loading_module_refs(node.operand)
    elif isinstance(node, HirTernary):
        yield from loading_module_refs(node.cond)
        yield from loading_module_refs(node.true_val)
        yield from loading_module_refs(node.false_val)
    elif isinstance(node, HirVariantConsExpr):
        yield from loading_module_refs(node.value)
    elif isinstance(node, HirCrefLoadExpr):
        yield from loading_module_refs(node.source)
    elif isinstance(node, (HirTupleLiteral, HirListLiteral, HirSetLiteral)):
        for item in node.elements:
            yield from loading_module_refs(item)
    elif isinstance(node, HirDictLiteral):
        for key, value in node.entries:
            yield from loading_module_refs(key)
            yield from loading_module_refs(value)


def walk_functions(nodes):
    for node in nodes:
        if isinstance(node, HirFunction):
            yield node
            yield from walk_functions(node.body)
        elif isinstance(node, HirClass):
            yield from walk_functions(node.members)


def walk_resolved_calls(nodes):
    for node in nodes:
        yield from _walk_resolved_calls_in_node(node)


def _walk_resolved_calls_in_node(node):
    if isinstance(node, HirCall):
        if getattr(node, "resolved_func", None) is not None:
            yield node.resolved_func
        yield from walk_resolved_calls([node.callee])
        yield from walk_resolved_calls(node.args)
        yield from walk_resolved_calls(node.kwargs.values())
    elif isinstance(node, HirReturn):
        if node.value:
            yield from walk_resolved_calls([node.value])
    elif isinstance(node, HirExprStmt):
        yield from walk_resolved_calls([node.expr])
    elif isinstance(node, HirVarDecl):
        if node.initializer:
            yield from walk_resolved_calls([node.initializer])
    elif isinstance(node, HirAssign):
        yield from walk_resolved_calls([node.target, node.value])
    elif isinstance(node, HirIf):
        yield from walk_resolved_calls([node.cond])
        yield from walk_resolved_calls(node.then_body)
        for cond, body in node.elif_clauses:
            yield from walk_resolved_calls([cond])
            yield from walk_resolved_calls(body)
        if node.else_body:
            yield from walk_resolved_calls(node.else_body)
    elif isinstance(node, HirWhile):
        yield from walk_resolved_calls([node.cond])
        yield from walk_resolved_calls(node.body)
    elif isinstance(node, HirFor):
        yield from walk_resolved_calls([node.iterable])
        yield from walk_resolved_calls(node.body)
    elif isinstance(node, HirTry):
        yield from walk_resolved_calls(node.body)
        for _, _, body in node.catch_clauses:
            yield from walk_resolved_calls(body)
    elif isinstance(node, HirRaise):
        if node.expr:
            yield from walk_resolved_calls([node.expr])
    elif isinstance(node, HirFunction):
        yield from walk_resolved_calls(node.body)
    elif isinstance(node, HirBinOp):
        yield from walk_resolved_calls([node.left, node.right])
    elif isinstance(node, HirUnaryOp):
        yield from walk_resolved_calls([node.operand])
    elif isinstance(node, HirAttr):
        yield from walk_resolved_calls([node.obj])
    elif isinstance(node, HirVariantConsExpr):
        yield from walk_resolved_calls([node.value])
    elif isinstance(node, HirCrefLoadExpr):
        yield from walk_resolved_calls([node.source])
