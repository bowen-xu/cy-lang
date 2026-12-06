"""Dependency walkers used after HIR calls have been resolved."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Iterator

from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirClass,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFunction,
    HirFuncType,
    HirGenericClassType,
    HirIListType,
    HirImport,
    HirListType,
    HirModule,
    HirNameRef,
    HirNode,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefExpr,
    HirVrefType,
)
from cyc.hir.symbol_identity import function_owner_symbol_name
from cyc.hir.traversal import walk_hir

__all__: list[str] = [
    "append_resolved_import_dependencies",
    "loading_module_refs",
    "walk_resolved_calls",
    "walk_resolved_classes",
    "walk_resolved_globals",
]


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
        decl.name for decl in hir_module.declarations if isinstance(decl, HirClass)
    }
    existing_declarations: list[HirFunction] = []
    for decl in hir_module.declarations:
        if isinstance(decl, HirFunction):
            existing_declarations.append(decl)
        elif isinstance(decl, HirClass):
            existing_declarations.extend(
                member for member in decl.members if isinstance(member, HirFunction)
            )
    existing_functions = {
        _function_dependency_key(decl, hir_module.name)
        for decl in existing_declarations
    }
    existing_names = {
        function_owner_symbol_name(decl) for decl in existing_declarations
    }
    inline_prefixes = {
        _function_dependency_key(decl, hir_module.name): prefix
        for decl in existing_declarations
        if (prefix := decl.symbol_identity.inline_name_prefix) is not None
    }
    existing_names.update(
        prefix + function_owner_symbol_name(decl)
        for decl in existing_declarations
        if (prefix := decl.symbol_identity.inline_name_prefix) is not None
    )
    while True:
        class_deps: list[HirClass] = []
        for resolved in walk_resolved_classes(
            _dependency_roots(hir_module, modules_by_name), modules_by_name
        ):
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
        for cls in class_deps:
            for member in cls.members:
                if isinstance(member, HirFunction):
                    existing_functions.add(
                        _function_dependency_key(member, hir_module.name)
                    )
                    existing_names.add(function_owner_symbol_name(member))

        deps: list[HirFunction] = []
        for resolved in walk_resolved_calls(
            _dependency_roots(hir_module, modules_by_name)
        ):
            if resolved.is_local_function:
                continue
            origin = resolved.provenance.origin_module_name or hir_module.name
            key = _function_dependency_key(resolved, hir_module.name)
            base_name = function_owner_symbol_name(resolved)
            if key in inline_prefixes:
                resolved.symbol_identity.inline_name_prefix = inline_prefixes[key]
            if id(resolved) in existing or key in existing_functions:
                continue
            if base_name in existing_names:
                prefix = f"{origin}__"
                suffix = 2
                while prefix + base_name in existing_names:
                    prefix = f"{origin}__{suffix}__"
                    suffix += 1
                inline_prefixes[key] = prefix
                resolved.symbol_identity.inline_name_prefix = prefix
                existing_names.add(prefix + base_name)
            if not resolved.provenance.imported_dependency:
                resolved = copy.deepcopy(resolved)
                resolved.provenance.imported_dependency = True
            deps.append(resolved)
            existing.add(id(resolved))
            existing_functions.add(key)
            existing_names.add(base_name)

        if not class_deps and not deps:
            return
        hir_module.declarations.extend(deps)


def _function_dependency_key(
    function: HirFunction, module_name: str | None
) -> tuple[str | None, str | None, str]:
    return (
        function.provenance.origin_module_name or module_name,
        function.symbol_identity.owner_name,
        function.name,
    )


def _dependency_modules_by_name(hir_module: HirModule) -> dict[str, HirModule]:
    modules = {hir_module.name: hir_module}
    for decl in hir_module.body:
        if not isinstance(decl, HirImport):
            continue
        for namespace in decl.import_metadata.resolved_modules:
            modules[namespace.name] = namespace
        for import_info in decl.import_metadata.resolved_imports:
            imported = import_info.imported_module
            modules[imported.name] = imported
    return {name: module for name, module in modules.items() if name}


def _dependency_roots(
    hir_module: HirModule,
    modules_by_name: dict[str, HirModule],
) -> list[HirNode]:
    roots: list[HirNode] = []
    for decl in hir_module.declarations:
        if isinstance(decl, HirFunction):
            roots.extend(_function_signature_class_refs(decl, modules_by_name))
            defaults = [
                param.default for param in decl.params if param.default is not None
            ]
            roots.extend(defaults)
            roots.extend(_referenced_global_initializers(defaults, modules_by_name))
            roots.extend(decl.body)
            roots.extend(_referenced_global_initializers(decl.body, modules_by_name))
        elif isinstance(decl, HirClass):
            roots.extend(_class_layout_refs(decl, modules_by_name))
            for member in decl.members:
                if isinstance(member, HirFunction):
                    roots.extend(
                        _function_signature_class_refs(member, modules_by_name)
                    )
                    defaults = [
                        param.default
                        for param in member.params
                        if param.default is not None
                    ]
                    roots.extend(defaults)
                    roots.extend(
                        _referenced_global_initializers(defaults, modules_by_name)
                    )
                    roots.extend(member.body)
                    roots.extend(
                        _referenced_global_initializers(member.body, modules_by_name)
                    )
        elif isinstance(decl, HirVarDecl) and decl.initializer is not None:
            roots.append(decl.initializer)
            roots.extend(
                _referenced_global_initializers([decl.initializer], modules_by_name)
            )
    return roots


def _class_layout_refs(
    declaration: HirClass,
    modules_by_name: dict[str, HirModule],
) -> list[HirNameRef]:
    """保留 class 布局依赖的基类和字段类型。"""
    refs: list[HirNameRef] = []
    for base in declaration.base_types:
        refs.extend(_type_class_refs(base, declaration, modules_by_name))
    if not declaration.base_types:
        refs.extend(_type_class_refs(declaration.base_type, declaration, modules_by_name))
    for field_type in declaration.field_types.values():
        refs.extend(_type_class_refs(field_type, declaration, modules_by_name))
    return refs


def _function_signature_class_refs(
    function: HirFunction,
    modules_by_name: dict[str, HirModule],
) -> list[HirNameRef]:
    """保留函数签名递归引用的 class，供跨模块布局和生命周期使用。"""
    refs: list[HirNameRef] = []
    for typ in (
        function.return_type,
        function.return_constraint_type,
        function.surface_return_type,
    ):
        refs.extend(_type_class_refs(typ, function, modules_by_name))
    for param in function.params:
        for typ in (param.type_annotation, param.resolved_type):
            refs.extend(_type_class_refs(typ, function, modules_by_name))
    return refs


def _referenced_global_initializers(
    nodes: Iterable[HirNode],
    modules_by_name: dict[str, HirModule],
) -> list[HirNode]:
    roots: list[HirNode] = []
    seen: set[int] = set()
    for global_decl in walk_resolved_globals(nodes):
        if id(global_decl) in seen:
            continue
        seen.add(id(global_decl))
        if global_decl.initializer is not None:
            roots.append(global_decl.initializer)
        roots.extend(_global_decl_type_class_refs(global_decl, modules_by_name))
    return roots


def _global_decl_type_class_refs(
    global_decl: HirVarDecl,
    modules_by_name: dict[str, HirModule],
) -> list[HirNameRef]:
    refs: list[HirNameRef] = []
    for typ in (global_decl.resolved_type, global_decl.type_annotation):
        refs.extend(_type_class_refs(typ, global_decl, modules_by_name))
    return refs


def _type_class_refs(
    typ: HirType | None,
    origin_decl: HirNode | None,
    modules_by_name: dict[str, HirModule],
) -> list[HirNameRef]:
    if typ is None:
        return []
    if isinstance(typ, HirUnresolvedType):
        resolved = _class_from_origin_module(typ.name, origin_decl, modules_by_name)
        if not isinstance(resolved, HirClass):
            resolved = _class_from_any_module(typ.name, modules_by_name)
        if not isinstance(resolved, HirClass):
            return []
        return [HirNameRef(name=typ.name, resolved_def=resolved)]
    if isinstance(typ, HirConstrainedProtocolType):
        refs = _type_class_refs(
            HirUnresolvedType(name=typ.name), origin_decl, modules_by_name
        )
        for associated_type in typ.associated_types.values():
            refs.extend(_type_class_refs(associated_type, origin_decl, modules_by_name))
        return refs
    if isinstance(typ, HirGenericClassType):
        refs = _type_class_refs(
            HirUnresolvedType(name=typ.name), origin_decl, modules_by_name
        )
        for arg in typ.type_args:
            refs.extend(_type_class_refs(arg, origin_decl, modules_by_name))
        return refs
    if isinstance(
        typ,
        (
            HirRefType,
            HirCrefType,
            HirVrefType,
            HirConstType,
            HirTypeObjectType,
            HirListType,
            HirIListType,
            HirSetType,
            HirArrayType,
        ),
    ):
        return _type_class_refs(typ.inner, origin_decl, modules_by_name)
    if isinstance(typ, HirDictType):
        return _type_class_refs(
            typ.key, origin_decl, modules_by_name
        ) + _type_class_refs(typ.value, origin_decl, modules_by_name)
    if isinstance(typ, HirTupleType):
        tuple_refs: list[HirNameRef] = []
        for element in typ.elements:
            tuple_refs.extend(_type_class_refs(element, origin_decl, modules_by_name))
        return tuple_refs
    if isinstance(typ, (HirVariantType, HirUnionType)):
        member_refs: list[HirNameRef] = []
        for member in typ.members:
            member_refs.extend(_type_class_refs(member, origin_decl, modules_by_name))
        return member_refs
    if isinstance(typ, HirFuncType):
        function_refs: list[HirNameRef] = []
        for param in typ.params:
            function_refs.extend(_type_class_refs(param, origin_decl, modules_by_name))
        function_refs.extend(
            _type_class_refs(typ.return_type, origin_decl, modules_by_name)
        )
        return function_refs
    return []


def _class_from_origin_module(
    name: str,
    origin_decl: HirNode | None,
    modules_by_name: dict[str, HirModule],
) -> HirClass | None:
    if origin_decl is None:
        return None
    module_name = origin_decl.provenance.origin_module_name
    if module_name is None:
        return None
    module = modules_by_name.get(module_name)
    if module is None:
        return None
    return _class_from_module(name, module)


def _class_from_any_module(
    name: str, modules_by_name: dict[str, HirModule]
) -> HirClass | None:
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


def walk_resolved_globals(nodes: Iterable[HirNode]) -> Iterator[HirVarDecl]:
    """遍历名称绑定指向的全局变量声明。"""

    for node in walk_hir(nodes):
        if not isinstance(node, HirNameRef):
            continue
        target = node.resolved_def
        if isinstance(target, HirVarDecl) and target.is_global:
            yield target


def loading_module_refs(node: HirNode) -> Iterator[str]:
    """遍历表达式引用的正在加载模块名称。"""

    for child in walk_hir([node]):
        if not isinstance(child, HirNameRef):
            continue
        resolved = child.resolved_def
        if isinstance(resolved, HirModule) and resolved.is_loading:
            yield resolved.name


def walk_resolved_calls(nodes: Iterable[HirNode]) -> Iterator[HirFunction]:
    """遍历调用节点已经解析的所有静态函数目标。"""

    for node in walk_hir(nodes):
        if not isinstance(node, HirCall):
            continue
        if isinstance(node.resolved_func, HirFunction):
            yield node.resolved_func
        for case in node.runtime_dispatch.variant_method_cases:
            if isinstance(case.method, HirFunction):
                yield case.method
        for (
            _actual_type,
            method,
        ) in node.runtime_dispatch.type_object_static_method_cases:
            if isinstance(method, HirFunction):
                yield method
        for case in node.runtime_dispatch.interface_type_object_constructor_cases:
            if isinstance(case.constructor, HirFunction):
                yield case.constructor


def walk_resolved_classes(
    nodes: Iterable[HirNode],
    modules_by_name: dict[str, HirModule],
) -> Iterator[HirClass]:
    """遍历表达式、类型对象和 vref 引用的类声明。"""

    for node in walk_hir(nodes):
        if isinstance(node, HirNameRef) and isinstance(node.resolved_def, HirClass):
            yield node.resolved_def
        if isinstance(node, HirVrefExpr):
            for ref in _type_class_refs(node.target_type, None, modules_by_name):
                if isinstance(ref.resolved_def, HirClass):
                    yield ref.resolved_def
        if isinstance(node, HirCall):
            for (
                actual_type,
                method,
            ) in node.runtime_dispatch.type_object_static_method_cases:
                class_name = None
                if isinstance(actual_type, HirUnresolvedType):
                    class_name = actual_type.name
                if class_name is None and isinstance(method, HirFunction):
                    class_name = method.symbol_identity.owner_name
                if class_name:
                    module_name = (
                        method.provenance.origin_module_name
                        if isinstance(method, HirFunction)
                        else None
                    )
                    module = (
                        modules_by_name.get(module_name)
                        if module_name is not None
                        else None
                    )
                    found = (
                        _class_from_module(class_name, module)
                        if module is not None
                        else None
                    )
                    if found is None:
                        found = _class_from_any_module(class_name, modules_by_name)
                    if isinstance(found, HirClass):
                        yield found
            for target in (
                node.type_alias_constructor_class,
                node.type_object_constructor_class,
            ):
                if isinstance(target, HirClass):
                    yield target
            for case in node.runtime_dispatch.variant_type_object_constructor_cases:
                if isinstance(case.class_definition, HirClass):
                    yield case.class_definition
            for case in node.runtime_dispatch.interface_type_object_constructor_cases:
                if isinstance(case.class_definition, HirClass):
                    yield case.class_definition
