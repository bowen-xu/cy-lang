"""Prepare module vref public surface."""

from __future__ import annotations

__all__: list[str] = ["FunctionVrefSurfaceMixin"]

from cyc.hir.class_layout import (
    class_linearization,
    direct_nominal_base_names,
)
from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_staticmethod,
)
from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstrainedProtocolType,
    HirCrefType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirModule,
    HirNewExpr,
    HirProtocol,
    HirProtocolMethod,
    HirRefType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVrefExpr,
    HirVrefType,
)
from cyc.hir.type_identity import semantic_type_spelling, semantic_types_equal
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.function_host import FunctionLoweringHost
from cyc.vref_abi import is_vref_protocol_method_name


class FunctionVrefSurfaceMixin:
    """Encapsulate MIR lowering behavior for module_surface."""

    def _update_vref_callable_param_abi_metadata(
        self: FunctionLoweringHost,
        interface_method: HirFunction | HirProtocolMethod,
        actual_methods: list[HirFunction],
    ) -> None:
        callable_indices = {
            index
            for index, param in enumerate(interface_method.params)
            if index != 0
            and not (param).is_args
            and not (param).is_kwargs
            and self._vref_param_type_can_use_clean_callable_storage_abi(
                param.type_annotation or (param).resolved_type
            )
        }
        if not callable_indices:
            return
        clean_indices = set(callable_indices)
        if not actual_methods:
            clean_indices.clear()
        for actual in actual_methods:
            if not self._function_supports_zero_cost_fast_path(actual):
                clean_indices.clear()
                break
            for index in list(clean_indices):
                if (
                    index >= len(actual.params)
                    or not self._vref_param_type_can_use_clean_callable_storage_abi(
                        actual.params[index].type_annotation
                        or (actual.params[index]).resolved_type
                    )
                    or not semantic_types_equal(
                        self._canonical_type(
                            actual.params[index].type_annotation
                            or (actual.params[index]).resolved_type
                        ),
                        self._canonical_type(
                            interface_method.params[index].type_annotation
                            or (interface_method.params[index]).resolved_type
                        ),
                    )
                ):
                    clean_indices.discard(index)
        method_id = id(interface_method)
        current = self._vref_clean_callable_param_indices.get(method_id)
        if current is None:
            self._vref_clean_callable_param_indices[method_id] = frozenset(
                clean_indices
            )
        else:
            self._vref_clean_callable_param_indices[method_id] = frozenset(
                current & clean_indices
            )

    def _vref_method_param_uses_clean_callable_abi(
        self: FunctionLoweringHost,
        method: HirFunction,
        param_index: int,
    ) -> bool:
        return param_index in self._vref_clean_callable_param_indices.get(
            id(method),
            frozenset(),
        )

    def _vref_param_type_can_use_clean_callable_storage_abi(
        self: FunctionLoweringHost,
        typ: HirType | None,
    ) -> bool:
        return self._type_can_use_clean_callable_storage_context(typ)

    def _vref_method_requires_legacy_actual_abi(
        self: FunctionLoweringHost, method: HirFunction
    ) -> bool:
        return not self._function_supports_zero_cost_fast_path(method)

    def _vref_runtime_class_actual_method(
        self: FunctionLoweringHost,
        actual_cls: HirClass,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        impls_by_actual = interface_method.interface_implementations_by_actual_class
        resolved = impls_by_actual.get(actual_cls.name)
        if isinstance(resolved, HirFunction):
            return resolved
        if self._is_class_interface_method(
            interface_method
        ) and not self._is_vref_protocol_method(interface_method):
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in class_linearization(actual_cls, (self)._classes):
            if current.scope is not None:
                overloads = current.scope.overloads.get(source)
                if overloads is not None:
                    candidates.extend(overloads.funcs)
            candidates.extend(
                member
                for member in (current).members
                if (
                    isinstance(member, HirFunction)
                    and member.specialization.interface_slot is not None
                    and (member.source_name or member.name) == source
                )
            )
        for candidate in reversed(candidates):
            if (candidate).is_ellipsis_body:
                continue
            if (
                candidate.specialization.is_template(
                    FunctionSpecializationKind.DUCK_PARAMETER
                )
                or candidate.specialization.is_template(
                    FunctionSpecializationKind.GENERIC
                )
                or candidate.specialization.is_template(
                    FunctionSpecializationKind.CLASS_CONSTRAINT_PARAMETER
                )
                or candidate.specialization.is_template(
                    FunctionSpecializationKind.UNION_PARAMETER
                )
            ):
                continue
            if self._vref_method_accepts_interface_call(candidate, interface_method):
                return candidate
        return None

    def _is_class_interface_method(
        self: FunctionLoweringHost, method: HirFunction
    ) -> bool:
        return (
            method.symbol_identity.owner_name is not None
            or method.owner_class_base_name is not None
        )

    def _is_vref_protocol_method(
        self: FunctionLoweringHost, method: HirFunction
    ) -> bool:
        return is_vref_protocol_method_name(method.source_name or method.name)

    def _collect_runtime_vref_target_names(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> set[str]:
        names: set[str] = set()
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                self._collect_runtime_vref_target_names_from_function(decl, names)
            elif isinstance(decl, HirClass):
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        self._collect_runtime_vref_target_names_from_function(
                            member, names
                        )
                    elif isinstance(member, HirVarDecl):
                        self._collect_runtime_vref_target_names_from_type(
                            member.type_annotation or (member).resolved_type,
                            names,
                        )
            elif isinstance(decl, HirVarDecl):
                self._collect_runtime_vref_target_names_from_type(
                    decl.type_annotation or decl.resolved_type, names
                )
                if decl.initializer is not None:
                    self._collect_runtime_vref_target_names_from_expr(
                        decl.initializer, names
                    )
        return names

    def _collect_runtime_vref_target_names_from_function(
        self: FunctionLoweringHost, func: HirFunction, names: set[str]
    ) -> None:
        self._collect_runtime_vref_target_names_from_type(func.return_type, names)
        for param in func.params:
            self._collect_runtime_vref_target_names_from_type(
                param.type_annotation or (param).resolved_type, names
            )
        for stmt in self._walk_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                self._collect_runtime_vref_target_names_from_type(
                    stmt.type_annotation or stmt.resolved_type, names
                )
            for expr in self._stmt_expressions(stmt):
                self._collect_runtime_vref_target_names_from_expr(expr, names)

    def _collect_runtime_vref_target_names_from_expr(
        self: FunctionLoweringHost, expr: HirExpression, names: set[str]
    ) -> None:
        for node in self._walk_expressions(expr):
            self._collect_runtime_vref_target_names_from_type(
                (node).resolved_type, names
            )
            if isinstance(node, (HirVrefExpr, HirUnsafeCastExpr, HirNewExpr)):
                self._collect_runtime_vref_target_names_from_type(
                    node.target_type,
                    names,
                )

    def _collect_runtime_vref_target_names_from_type(
        self: FunctionLoweringHost,
        typ: HirType | None,
        names: set[str],
        seen_classes: frozenset[str] = frozenset(),
    ) -> None:
        """Collect the vref targets a type mentions, directly or through what it contains.

        Args:
            typ: Type to inspect.
            names: Collects the names of the classes and protocols that are targets.
            seen_classes: Classes already expanded on the way to ``typ``; a class is
                never expanded twice on one path, which is what stops a recursive class.
        """

        typ = self._canonical_type(typ)
        if typ is None:
            return
        # Every level that nests a generic class reaches its type argument again through
        # each field that stores it, so the same type is reached once per path. Each type
        # is visited once per set of classes already expanded instead.
        pending: list[tuple[HirType | None, frozenset[str]]] = [(typ, seen_classes)]
        # The value keeps the type alive, so that a later type cannot reuse its id.
        visited: dict[tuple[int, frozenset[str]], HirType] = {}
        while pending:
            typ, seen_classes = pending.pop()
            if typ is None or (id(typ), seen_classes) in visited:
                continue
            visited[(id(typ), seen_classes)] = typ
            if isinstance(typ, HirVrefType):
                inner = self._canonical_type(typ.inner)
                if isinstance(inner, HirUnresolvedType):
                    names.add(inner.name)
                elif isinstance(inner, HirConstrainedProtocolType):
                    key = self._protocol_runtime_key(inner)
                    if key is not None:
                        names.add(key)
                pending.append((inner, seen_classes))
            elif isinstance(
                typ,
                (
                    HirTypeObjectType,
                    HirRefType,
                    HirCrefType,
                    HirArrayType,
                ),
            ):
                pending.append((typ.inner, seen_classes))
            elif isinstance(typ, HirTupleType):
                pending.extend((element, seen_classes) for element in typ.elements)
            elif is_variant_family_type(typ):
                pending.extend((member, seen_classes) for member in typ.members)
            elif isinstance(typ, HirFuncType):
                pending.append((typ.return_type, seen_classes))
                pending.extend((param, seen_classes) for param in typ.params)
            elif isinstance(typ, HirUnresolvedType) and typ.name not in seen_classes:
                cls = self._classes.get(typ.name)
                if cls is None:
                    continue
                next_seen = seen_classes | {cls.name}
                pending.extend(
                    (type_arg, next_seen) for type_arg in cls.generic_type_args
                )
                fields = cls.field_types or cls.direct_field_types
                pending.extend(
                    (field_type, next_seen) for field_type in fields.values()
                )

    def _vref_class_interface_methods(
        self: FunctionLoweringHost, cls: HirClass
    ) -> list[HirFunction]:
        methods: list[HirFunction] = []
        index_by_key: dict[tuple[str, str, tuple[str, ...], str], int] = {}
        for current in reversed(self._class_inheritance_chain(cls)):
            if (current).scope is None:
                for member in current.members:
                    if isinstance(
                        member, HirFunction
                    ) and self._is_class_vref_surface_method(member):
                        key = self._class_vref_surface_key(member)
                        if key in index_by_key:
                            methods[index_by_key[key]] = member
                        else:
                            index_by_key[key] = len(methods)
                            methods.append(member)
                continue
            for overloads in current.scope.overloads.values():
                for member in overloads.funcs:
                    if self._is_class_vref_surface_method(member):
                        key = self._class_vref_surface_key(member)
                        if key in index_by_key:
                            methods[index_by_key[key]] = member
                        else:
                            index_by_key[key] = len(methods)
                            methods.append(member)
        return methods

    def _is_class_vref_surface_method(
        self: FunctionLoweringHost, method: HirFunction
    ) -> bool:
        name = method.source_name or method.name
        if name in {"__init__", "__del__"}:
            return False
        if decorators_mark_staticmethod((method).decorator_calls):
            return False
        return bool((method).is_interface_abi or is_vref_protocol_method_name(name))

    def _class_vref_surface_key(
        self: FunctionLoweringHost, method: HirFunction
    ) -> tuple[str, str, tuple[str, ...], str]:
        value_params = (
            method.params[1:]
            if method.params and method.params[0].name == "self"
            else method.params
        )
        return (
            method.source_name or method.name,
            self._class_vref_receiver_key(method),
            tuple(
                self._class_vref_type_key(self._vref_param_declared_type(param))
                for param in value_params
            ),
            self._class_vref_type_key(method.return_type),
        )

    def _class_vref_receiver_key(
        self: FunctionLoweringHost, method: HirFunction
    ) -> str:
        if decorators_mark_staticmethod((method).decorator_calls):
            return "static"
        if decorators_mark_const_method((method).decorator_calls):
            return "cref"
        return "ref"

    def _class_vref_type_key(self: FunctionLoweringHost, typ: HirType | None) -> str:
        if typ is None:
            return "None"
        return semantic_type_spelling(self._normalize_vref_type_for_key(typ))

    def _vref_class_for_target_name(
        self: FunctionLoweringHost, target_name: str
    ) -> HirClass | None:
        classes = (self)._classes
        cls = classes.get(target_name)
        if cls is not None:
            return cls
        for candidate in classes.values():
            if target_name in (candidate.vref_interface_methods_by_key):
                return candidate
        return None

    def _vref_class_interface_methods_for_target_name(
        self: FunctionLoweringHost, target_name: str
    ) -> list[HirFunction]:
        cls = self._vref_class_for_target_name(target_name)
        if cls is None:
            return []
        methods_by_key = cls.vref_interface_methods_by_key
        if target_name in methods_by_key:
            return list(methods_by_key[target_name])
        return self._vref_class_interface_methods(cls)

    def _vref_runtime_classes_for_target(
        self: FunctionLoweringHost, target_name: str
    ) -> list[HirClass]:
        result: list[HirClass] = []
        for cls in (self)._classes.values():
            if cls.name == target_name or self._class_derives_from(cls, target_name):
                result.append(cls)
        return result

    def _class_derives_from(
        self: FunctionLoweringHost, cls: HirClass, base_name: str
    ) -> bool:
        seen: set[str] = set()
        stack = list(direct_nominal_base_names(cls))
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            if current_name == base_name:
                return True
            seen.add(current_name)
            current = (self)._classes.get(current_name)
            if current is not None:
                stack.extend(direct_nominal_base_names(current))
        return False

    def _class_inheritance_chain(
        self: FunctionLoweringHost, cls: HirClass
    ) -> list[HirClass]:
        ordered: list[HirClass] = []
        seen: set[str] = set()

        def visit(current: HirClass) -> None:
            if current.name in seen:
                return
            seen.add(current.name)
            for base_name in direct_nominal_base_names(current):
                base = (self)._classes.get(base_name)
                if base is not None:
                    visit(base)
            ordered.append(current)

        visit(cls)
        return ordered

    def _collect_runtime_vref_methods_for_protocol(
        self: FunctionLoweringHost, protocol: HirProtocol, names: set[str]
    ) -> None:
        protocol_type = HirUnresolvedType(name=protocol.name)
        runtime_class_names = set(protocol.runtime_class_names)
        for keyed_names in (protocol.runtime_class_names_by_key).values():
            runtime_class_names.update(keyed_names)
        for class_name in runtime_class_names:
            cls = (self)._classes.get(class_name)
            if cls is None:
                continue
            for method in protocol.all_methods or protocol.methods:
                resolved = self._runtime_vref_requirement_method(
                    cls, protocol, method, protocol_type
                )
                if (
                    resolved is not None
                    and self._vref_method_requires_legacy_actual_abi(resolved)
                ):
                    names.add(self._lowered_function_name(resolved))

    def _collect_runtime_vref_reachable_methods_for_protocol(
        self: FunctionLoweringHost, protocol: HirProtocol, names: set[str]
    ) -> None:
        protocol_type = HirUnresolvedType(name=protocol.name)
        runtime_class_names = set(protocol.runtime_class_names)
        for keyed_names in (protocol.runtime_class_names_by_key).values():
            runtime_class_names.update(keyed_names)
        for class_name in runtime_class_names:
            cls = (self)._classes.get(class_name)
            if cls is None:
                continue
            for method in protocol.all_methods or protocol.methods:
                resolved = self._runtime_vref_requirement_method(
                    cls, protocol, method, protocol_type
                )
                if resolved is not None:
                    names.add(self._lowered_function_name(resolved))
