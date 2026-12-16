"""Dependency walkers used after HIR calls have been resolved."""

from __future__ import annotations

import copy
from collections.abc import Iterable, Iterator

from cyc.hir.nodes import (
    HirArrayIteratorType,
    HirArrayType,
    HirAssign,
    HirBinOp,
    HirCall,
    HirClass,
    HirConstrainedProtocolType,
    HirConstType,
    HirCrefType,
    HirFor,
    HirFunction,
    HirFuncType,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirImport,
    HirModule,
    HirNameRef,
    HirNode,
    HirParam,
    HirPtrType,
    HirRefType,
    HirSubscript,
    HirTupleIteratorType,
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
    """When importing a function, the current module nominally imports only that function, but its body may still depend on:
    - Other functions in its defining module.
    - Classes it uses.
    - Initializers of global variables it references.
    - Classes appearing in type annotations.

    `append_resolved_import_dependencies()` starts from already-resolved calls and type references to append these indirect dependencies to the current module's declarations.
    This step is important for subsequent MIR lowering and LLVM codegen: the backend typically needs to see all functions and classes referenced by generated code in the current module's declaration list.
    Declarations it appends are marked with `provenance.imported_dependency=True` so later stages can distinguish them from declarations written directly by the user in the current module.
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
            if (
                resolved.provenance.is_std_prelude
                and not resolved.is_generic_class_instance
            ):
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
            if resolved.is_local_function or resolved.provenance.is_std_prelude:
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
    """Retain base classes and field types that class layout depends on."""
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
    """Retain classes recursively referenced by function signatures for cross-module layout and lifetime handling."""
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
            HirPtrType,
            HirRefType,
            HirCrefType,
            HirVrefType,
            HirConstType,
            HirTypeObjectType,
            HirArrayType,
            HirArrayIteratorType,
        ),
    ):
        return _type_class_refs(typ.inner, origin_decl, modules_by_name)
    if isinstance(typ, HirTupleIteratorType):
        iter_refs: list[HirNameRef] = []
        for element in typ.elements:
            iter_refs.extend(_type_class_refs(element, origin_decl, modules_by_name))
        iter_refs.extend(_type_class_refs(typ.value_type, origin_decl, modules_by_name))
        return iter_refs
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
    """Iterate over global variable declarations referenced by name bindings."""

    for node in walk_hir(nodes):
        if not isinstance(node, HirNameRef):
            continue
        target = node.resolved_def
        if isinstance(target, HirVarDecl) and target.is_global:
            yield target


def loading_module_refs(node: HirNode) -> Iterator[str]:
    """Iterate over loading module names referenced by expressions."""

    for child in walk_hir([node]):
        if not isinstance(child, HirNameRef):
            continue
        resolved = child.resolved_def
        if isinstance(resolved, HirModule) and resolved.is_loading:
            yield resolved.name


def walk_resolved_calls(nodes: Iterable[HirNode]) -> Iterator[HirFunction]:
    """Iterate over all static function targets already resolved for call nodes."""

    for node in walk_hir(nodes):
        if isinstance(node, HirGenericClassConsExpr):
            resolved_cons = node.call_metadata.fallback or node.resolved_call
            if isinstance(resolved_cons, HirCall):
                if isinstance(resolved_cons.resolved_func, HirFunction):
                    yield resolved_cons.resolved_func
                if isinstance(resolved_cons.class_assign_function, HirFunction):
                    yield resolved_cons.class_assign_function
            continue
        if isinstance(node, HirFor):
            for candidate in (
                node.loop_dispatch.sequence_len_function,
                node.loop_dispatch.sequence_getitem_function,
                node.loop_dispatch.iterator_iter_function,
                node.loop_dispatch.iterator_next_function,
                node.loop_dispatch.iterator_next_opt_function,
            ):
                if isinstance(candidate, HirFunction):
                    yield candidate
            continue
        if isinstance(node, HirBinOp):
            for candidate in (
                node.resolved_operator_function,
                node.membership_dispatch.contains_function,
                node.membership_dispatch.sequence_len_function,
                node.membership_dispatch.sequence_getitem_function,
            ):
                if isinstance(candidate, HirFunction):
                    yield candidate
            continue
        if isinstance(node, HirSubscript):
            for candidate in (
                node.resolved_getitem_function,
                node.resolved_setitem,
            ):
                if isinstance(candidate, HirFunction):
                    yield candidate
            continue
        if isinstance(node, (HirVarDecl, HirAssign, HirParam)):
            if isinstance(node.class_assign_function, HirFunction):
                yield node.class_assign_function
            continue
        if not isinstance(node, HirCall):
            continue
        if isinstance(node.class_assign_function, HirFunction):
            yield node.class_assign_function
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
    """Iterate over class declarations referenced by expressions, type objects, and vref."""

    for node in walk_hir(nodes):
        if isinstance(node, HirNameRef) and isinstance(node.resolved_def, HirClass):
            yield node.resolved_def
        if isinstance(node, HirVrefExpr):
            for ref in _type_class_refs(node.target_type, None, modules_by_name):
                if isinstance(ref.resolved_def, HirClass):
                    yield ref.resolved_def
        if isinstance(node, HirGenericClassConsExpr):
            for type_arg in node.type_args:
                for ref in _type_class_refs(type_arg, None, modules_by_name):
                    if isinstance(ref.resolved_def, HirClass):
                        yield ref.resolved_def
            resolved_cons = node.call_metadata.fallback or node.resolved_call
            if (
                isinstance(resolved_cons, HirCall)
                and isinstance(resolved_cons.callee, HirNameRef)
                and isinstance(resolved_cons.callee.resolved_def, HirClass)
            ):
                yield resolved_cons.callee.resolved_def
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
