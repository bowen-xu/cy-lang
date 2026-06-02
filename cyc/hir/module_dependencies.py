"""Dependency walkers used after HIR calls have been resolved."""

from __future__ import annotations

import copy

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirFunction,
    HirModule,
    HirNameRef,
    HirVarDecl,
)
from cyc.hir.traversal import walk_hir


def append_resolved_import_dependencies(hir_module: HirModule) -> None:
    existing = {id(decl) for decl in hir_module.declarations}
    existing_names = {
        decl.name for decl in hir_module.declarations
        if isinstance(decl, HirFunction)
    }
    while True:
        deps: list[HirFunction] = []
        for resolved in walk_resolved_calls(_dependency_roots(hir_module)):
            if not isinstance(resolved, HirFunction):
                continue
            if getattr(resolved, "_local_function", False):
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

        if not deps:
            return
        hir_module.declarations.extend(deps)


def _dependency_roots(hir_module: HirModule):
    roots = []
    for decl in hir_module.declarations:
        if isinstance(decl, HirFunction):
            roots.extend(decl.body)
            roots.extend(_referenced_global_initializers(decl.body))
        elif isinstance(decl, HirClass):
            for member in decl.members:
                if isinstance(member, HirFunction):
                    roots.extend(member.body)
                    roots.extend(_referenced_global_initializers(member.body))
        elif isinstance(decl, HirVarDecl) and decl.initializer is not None:
            roots.append(decl.initializer)
            roots.extend(_referenced_global_initializers([decl.initializer]))
    return roots


def _referenced_global_initializers(nodes):
    roots = []
    seen: set[int] = set()
    for global_decl in walk_resolved_globals(nodes):
        if id(global_decl) in seen:
            continue
        seen.add(id(global_decl))
        if global_decl.initializer is not None:
            roots.append(global_decl.initializer)
    return roots


def walk_resolved_globals(nodes):
    for node in walk_hir(nodes):
        if not isinstance(node, HirNameRef):
            continue
        target = getattr(node, "resolved_def", None)
        if isinstance(target, HirVarDecl) and getattr(target, "is_global", False):
            yield target


def loading_module_refs(node):
    for child in walk_hir([node]):
        if not isinstance(child, HirNameRef):
            continue
        resolved = getattr(child, "resolved_def", None)
        if isinstance(resolved, HirModule) and getattr(resolved, "_loading", False):
            yield resolved.name


def walk_resolved_calls(nodes):
    for node in walk_hir(nodes):
        if not isinstance(node, HirCall):
            continue
        if getattr(node, "resolved_func", None) is not None:
            yield node.resolved_func
