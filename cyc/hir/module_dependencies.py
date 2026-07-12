"""Dependency walkers used after HIR calls have been resolved."""

from __future__ import annotations

import copy

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirIListType,
    HirImport,
    HirListType,
    HirModule,
    HirNameRef,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    HirArrayType,
    HirConstrainedProtocolType,
    HirGenericClassType,
    HirVrefExpr,
)
from cyc.hir.traversal import walk_hir


def append_resolved_import_dependencies(hir_module: HirModule) -> None:
    """
    import 一个函数时，当前模块表面上只导入了这个函数，但这个函数体内部可能还依赖：
    - 它所在模块里的其他函数。
    - 它使用的类。
    - 它引用的全局变量 initializer。
    - 类型注解里出现的类。

    `append_resolved_import_dependencies()` 会从已经解析过的调用和类型引用出发，把这些间接依赖补进当前模块 declarations。
    这一步对后续 MIR lowering 和 LLVM codegen 很重要：后端通常需要在当前 module 的声明列表里看到所有会被生成代码引用的函数和类。
    它补进来的声明会设置 `provenance.imported_dependency=True`，便于后续阶段区分这些声明不是用户在当前模块里直接写的声明。
    """
    modules_by_name = _dependency_modules_by_name(hir_module)
    existing = {id(decl) for decl in hir_module.declarations}
    existing_class_names = {
        decl.name for decl in hir_module.declarations
        if isinstance(decl, HirClass)
    }
    existing_names = {
        decl.name for decl in hir_module.declarations
        if isinstance(decl, HirFunction)
    }
    while True:
        class_deps: list[HirClass] = []
        for resolved in walk_resolved_classes(_dependency_roots(hir_module, modules_by_name), modules_by_name):
            if id(resolved) in existing:
                continue
            if resolved.name in existing_class_names:
                continue
            if not resolved.provenance.imported_dependency:
                resolved = copy.deepcopy(resolved)
                resolved.provenance.imported_dependency = True
            class_deps.append(resolved)
            existing.add(id(resolved))
            existing_class_names.add(resolved.name)
        hir_module.declarations.extend(class_deps)

        deps: list[HirFunction] = []
        for resolved in walk_resolved_calls(_dependency_roots(hir_module, modules_by_name)):
            if not isinstance(resolved, HirFunction):
                continue
            if getattr(resolved, "_local_function", False):
                continue
            if id(resolved) in existing:
                continue
            if resolved.name in existing_names:
                continue
            if not resolved.provenance.imported_dependency:
                resolved = copy.deepcopy(resolved)
                resolved.provenance.imported_dependency = True
            deps.append(resolved)
            existing.add(id(resolved))
            existing_names.add(resolved.name)

        if not class_deps and not deps:
            return
        hir_module.declarations.extend(deps)


def _dependency_modules_by_name(hir_module: HirModule) -> dict[str, HirModule]:
    modules = {hir_module.name: hir_module}
    for decl in hir_module.body:
        if not isinstance(decl, HirImport):
            continue
        for namespace in decl.import_metadata.resolved_modules:
            modules[getattr(namespace, "name", "")] = namespace
        for import_info in decl.import_metadata.resolved_imports:
            imported = getattr(import_info, "imported_module", None)
            if isinstance(imported, HirModule):
                modules[imported.name] = imported
    return {name: module for name, module in modules.items() if name}


def _dependency_roots(hir_module: HirModule, modules_by_name: dict[str, HirModule]):
    roots = []
    for decl in hir_module.declarations:
        if isinstance(decl, HirFunction):
            roots.extend(decl.body)
            roots.extend(_referenced_global_initializers(decl.body, modules_by_name))
        elif isinstance(decl, HirClass):
            for member in decl.members:
                if isinstance(member, HirFunction):
                    roots.extend(member.body)
                    roots.extend(_referenced_global_initializers(member.body, modules_by_name))
        elif isinstance(decl, HirVarDecl) and decl.initializer is not None:
            roots.append(decl.initializer)
            roots.extend(_referenced_global_initializers([decl.initializer], modules_by_name))
    return roots


def _referenced_global_initializers(nodes, modules_by_name: dict[str, HirModule]):
    roots = []
    seen: set[int] = set()
    for global_decl in walk_resolved_globals(nodes):
        if id(global_decl) in seen:
            continue
        seen.add(id(global_decl))
        if global_decl.initializer is not None:
            roots.append(global_decl.initializer)
        roots.extend(_global_decl_type_class_refs(global_decl, modules_by_name))
    return roots


def _global_decl_type_class_refs(global_decl: HirVarDecl, modules_by_name: dict[str, HirModule]):
    refs = []
    for typ in (global_decl.resolved_type, global_decl.type_annotation):
        refs.extend(_type_class_refs(typ, global_decl, modules_by_name))
    return refs


def _type_class_refs(typ, origin_decl: HirVarDecl | None, modules_by_name: dict[str, HirModule]):
    if typ is None:
        return []
    if isinstance(typ, HirUnresolvedType):
        resolved = getattr(typ, "resolved_def", None)
        if not isinstance(resolved, HirClass):
            resolved = _class_from_origin_module(typ.name, origin_decl, modules_by_name)
        if not isinstance(resolved, HirClass):
            resolved = _class_from_any_module(typ.name, modules_by_name)
        if not isinstance(resolved, HirClass):
            return []
        return [HirNameRef(name=typ.name, resolved_def=resolved)]
    if isinstance(typ, HirConstrainedProtocolType):
        refs = _type_class_refs(HirUnresolvedType(name=typ.name), origin_decl, modules_by_name)
        for associated_type in typ.associated_types.values():
            refs.extend(_type_class_refs(associated_type, origin_decl, modules_by_name))
        return refs
    if isinstance(typ, HirGenericClassType):
        refs = _type_class_refs(HirUnresolvedType(name=typ.name), origin_decl, modules_by_name)
        for arg in typ.type_args:
            refs.extend(_type_class_refs(arg, origin_decl, modules_by_name))
        return refs
    if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirTypeObjectType, HirListType, HirIListType, HirSetType, HirArrayType)):
        return _type_class_refs(typ.inner, origin_decl, modules_by_name)
    if isinstance(typ, HirDictType):
        return (
            _type_class_refs(typ.key, origin_decl, modules_by_name)
            + _type_class_refs(typ.value, origin_decl, modules_by_name)
        )
    if isinstance(typ, HirTupleType):
        refs = []
        for element in typ.elements:
            refs.extend(_type_class_refs(element, origin_decl, modules_by_name))
        return refs
    if isinstance(typ, (HirVariantType, HirUnionType)):
        refs = []
        for member in typ.members:
            refs.extend(_type_class_refs(member, origin_decl, modules_by_name))
        return refs
    if isinstance(typ, HirFuncType):
        refs = []
        for param in typ.params:
            refs.extend(_type_class_refs(param, origin_decl, modules_by_name))
        refs.extend(_type_class_refs(typ.return_type, origin_decl, modules_by_name))
        return refs
    return []


def _class_from_origin_module(
    name: str,
    origin_decl: HirVarDecl | None,
    modules_by_name: dict[str, HirModule],
) -> HirClass | None:
    if origin_decl is None:
        return None
    module_name = origin_decl.provenance.origin_module_name
    module = modules_by_name.get(module_name)
    if module is None:
        return None
    return _class_from_module(name, module)


def _class_from_any_module(name: str, modules_by_name: dict[str, HirModule]) -> HirClass | None:
    for module in modules_by_name.values():
        found = _class_from_module(name, module)
        if found is not None:
            return found
    return None


def _class_from_module(name: str, module: HirModule) -> HirClass | None:
    for decl in module.declarations:
        if isinstance(decl, HirClass) and decl.name == name:
            return decl
    return None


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
        for case in getattr(node, "_variant_method_cases", []) or []:
            if len(case) >= 3 and isinstance(case[2], HirFunction):
                yield case[2]
        for case in getattr(node, "_type_object_static_method_cases", []) or []:
            if len(case) >= 2 and isinstance(case[1], HirFunction):
                yield case[1]
        for case in getattr(node, "_interface_type_object_constructor_cases", []) or []:
            ctor = case.get("ctor") if isinstance(case, dict) else None
            if isinstance(ctor, HirFunction):
                yield ctor


def walk_resolved_classes(nodes, modules_by_name: dict[str, HirModule]):
    for node in walk_hir(nodes):
        if isinstance(node, HirNameRef) and isinstance(getattr(node, "resolved_def", None), HirClass):
            yield node.resolved_def
        if isinstance(node, HirVrefExpr):
            for ref in _type_class_refs(node.target_type, None, modules_by_name):
                if isinstance(getattr(ref, "resolved_def", None), HirClass):
                    yield ref.resolved_def
        if isinstance(node, HirCall):
            for case in getattr(node, "_type_object_static_method_cases", []) or []:
                if len(case) >= 1 and isinstance(case[0], HirClass):
                    yield case[0]
                    continue
                method = case[1] if len(case) >= 2 and isinstance(case[1], HirFunction) else None
                class_name = None
                actual_type = case[0] if len(case) >= 1 else None
                if isinstance(actual_type, HirUnresolvedType):
                    resolved = getattr(actual_type, "resolved_def", None)
                    if isinstance(resolved, HirClass):
                        yield resolved
                        continue
                    class_name = actual_type.name
                if class_name is None and method is not None:
                    class_name = getattr(method, "_owner_class_name", None)
                if class_name:
                    module_name = (
                        method.provenance.origin_module_name
                        if method is not None
                        else None
                    )
                    module = modules_by_name.get(module_name)
                    found = _class_from_module(class_name, module) if module is not None else None
                    if found is None:
                        found = _class_from_any_module(class_name, modules_by_name)
                    if isinstance(found, HirClass):
                        yield found
            for attr_name in (
                "_type_alias_constructor_class",
                "_type_object_constructor_class",
            ):
                target = getattr(node, attr_name, None)
                if isinstance(target, HirClass):
                    yield target
            for case in getattr(node, "_variant_type_object_constructor_cases", []) or []:
                target = case.get("class") if isinstance(case, dict) else None
                if isinstance(target, HirClass):
                    yield target
            for case in getattr(node, "_interface_type_object_constructor_cases", []) or []:
                target = case.get("class") if isinstance(case, dict) else None
                if isinstance(target, HirClass):
                    yield target
