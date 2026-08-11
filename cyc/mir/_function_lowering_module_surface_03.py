"""Function lowering 的 module_surface 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.function_specialization import FunctionSpecializationKind
from cyc.hir.type_identity import semantic_type_spelling, semantic_types_equal

from cyc.mir.functions import (
    HirArrayType,
    HirClass,
    HirConstrainedProtocolType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirListType,
    HirModule,
    HirProtocol,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVarDecl,
    HirVrefType,
    class_linearization,
    decorators_mark_const_method,
    decorators_mark_staticmethod,
    direct_nominal_base_names,
    is_variant_family_type,
    is_vref_protocol_method_name,
)

class _FunctionLoweringModuleSurface03:
    """封装 module_surface 相关的 MIR lowering 行为。"""

    def _update_vref_callable_param_abi_metadata(
        self,
        interface_method: HirFunction,
        actual_methods: list[HirFunction],
    ) -> None:
        callable_indices = {
            index
            for index, param in enumerate(interface_method.params)
            if index != 0
            and not getattr(param, "is_args", False)
            and not getattr(param, "is_kwargs", False)
            and self._vref_param_type_can_use_clean_callable_storage_abi(
                param.type_annotation or getattr(param, "resolved_type", None)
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
                        actual.params[index].type_annotation or getattr(actual.params[index], "resolved_type", None)
                    )
                    or not semantic_types_equal(
                        self._canonical_type(
                            actual.params[index].type_annotation
                            or getattr(actual.params[index], "resolved_type", None)
                        ),
                        self._canonical_type(
                            interface_method.params[index].type_annotation
                            or getattr(interface_method.params[index], "resolved_type", None)
                        ),
                    )
                ):
                    clean_indices.discard(index)
        current = getattr(interface_method, "_vref_clean_callable_param_indices", None)
        if current is None:
            interface_method._vref_clean_callable_param_indices = clean_indices
        else:
            interface_method._vref_clean_callable_param_indices = set(current) & clean_indices

    def _vref_method_param_uses_clean_callable_abi(self, method: HirFunction, param_index: int) -> bool:
        return param_index in (getattr(method, "_vref_clean_callable_param_indices", None) or set())

    def _vref_param_type_can_use_clean_callable_storage_abi(self, typ) -> bool:
        return self._type_can_use_clean_callable_storage_context(typ)

    def _vref_method_requires_legacy_actual_abi(self, method: HirFunction) -> bool:
        return not self._function_supports_zero_cost_fast_path(method)

    def _vref_runtime_class_actual_method(
        self,
        actual_cls: HirClass,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        impls_by_actual = getattr(interface_method, "_vref_impls_by_actual", {})
        resolved = impls_by_actual.get(actual_cls.name)
        if isinstance(resolved, HirFunction):
            return resolved
        if self._is_class_interface_method(interface_method) and not self._is_vref_protocol_method(interface_method):
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in class_linearization(actual_cls, getattr(self, "_classes", {})):
            if current.scope is not None:
                overloads = current.scope.overloads.get(source)
                if overloads is not None:
                    candidates.extend(overloads.funcs)
            candidates.extend(
                member for member in getattr(current, "members", [])
                if (
                    isinstance(member, HirFunction)
                    and member.specialization.interface_slot is not None
                    and (member.source_name or member.name) == source
                )
            )
        for candidate in reversed(candidates):
            if getattr(candidate, "is_ellipsis_body", False):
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

    def _is_class_interface_method(self, method: HirFunction) -> bool:
        return getattr(method, "_owner_class_name", None) is not None or getattr(method, "_owner_class_base_name", None) is not None

    def _is_vref_protocol_method(self, method: HirFunction) -> bool:
        return is_vref_protocol_method_name(method.source_name or method.name)

    def _collect_runtime_vref_target_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                self._collect_runtime_vref_target_names_from_function(decl, names)
            elif isinstance(decl, HirClass):
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        self._collect_runtime_vref_target_names_from_function(member, names)
                    elif isinstance(member, HirVarDecl):
                        self._collect_runtime_vref_target_names_from_type(
                            member.type_annotation or getattr(member, "resolved_type", None),
                            names,
                        )
            elif isinstance(decl, HirVarDecl):
                self._collect_runtime_vref_target_names_from_type(decl.type_annotation or decl.resolved_type, names)
                if decl.initializer is not None:
                    self._collect_runtime_vref_target_names_from_expr(decl.initializer, names)
        return names

    def _collect_runtime_vref_target_names_from_function(self, func: HirFunction, names: set[str]) -> None:
        self._collect_runtime_vref_target_names_from_type(func.return_type, names)
        for param in func.params:
            self._collect_runtime_vref_target_names_from_type(param.type_annotation or getattr(param, "resolved_type", None), names)
        for stmt in self._walk_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                self._collect_runtime_vref_target_names_from_type(stmt.type_annotation or stmt.resolved_type, names)
            for expr in self._stmt_expressions(stmt):
                self._collect_runtime_vref_target_names_from_expr(expr, names)

    def _collect_runtime_vref_target_names_from_expr(self, expr: HirExpression, names: set[str]) -> None:
        for node in self._walk_expressions(expr):
            self._collect_runtime_vref_target_names_from_type(getattr(node, "resolved_type", None), names)
            target_type = getattr(node, "target_type", None)
            if target_type is not None:
                self._collect_runtime_vref_target_names_from_type(target_type, names)

    def _collect_runtime_vref_target_names_from_type(self, typ: HirType | None, names: set[str]) -> None:
        typ = self._canonical_type(typ)
        if typ is None:
            return
        if isinstance(typ, HirVrefType):
            inner = self._canonical_type(typ.inner)
            if isinstance(inner, HirUnresolvedType):
                names.add(inner.name)
            elif isinstance(inner, HirConstrainedProtocolType):
                key = self._protocol_runtime_key(inner)
                if key is not None:
                    names.add(key)
            self._collect_runtime_vref_target_names_from_type(inner, names)
            return
        if isinstance(typ, HirTypeObjectType):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, (HirRefType, HirCrefType)):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, HirArrayType):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, (HirListType, HirSetType)):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, HirDictType):
            self._collect_runtime_vref_target_names_from_type(typ.key, names)
            self._collect_runtime_vref_target_names_from_type(typ.value, names)
        elif isinstance(typ, HirTupleType):
            for element in typ.elements:
                self._collect_runtime_vref_target_names_from_type(element, names)
        elif is_variant_family_type(typ):
            for member in typ.members:
                self._collect_runtime_vref_target_names_from_type(member, names)
        elif isinstance(typ, HirFuncType):
            self._collect_runtime_vref_target_names_from_type(typ.return_type, names)
            for param in typ.params:
                self._collect_runtime_vref_target_names_from_type(param, names)

    def _vref_class_interface_methods(self, cls: HirClass) -> list[HirFunction]:
        methods: list[HirFunction] = []
        index_by_key: dict[tuple, int] = {}
        for current in reversed(self._class_inheritance_chain(cls)):
            if getattr(current, "scope", None) is None:
                for member in current.members:
                    if isinstance(member, HirFunction) and self._is_class_vref_surface_method(member):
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

    def _is_class_vref_surface_method(self, method: HirFunction) -> bool:
        name = method.source_name or method.name
        if name in {"__init__", "__del__"}:
            return False
        if decorators_mark_staticmethod(getattr(method, "decorator_calls", [])):
            return False
        return bool(getattr(method, "is_interface_abi", False) or is_vref_protocol_method_name(name))

    def _class_vref_surface_key(self, method: HirFunction) -> tuple:
        value_params = method.params[1:] if method.params and method.params[0].name == "self" else method.params
        return (
            method.source_name or method.name,
            self._class_vref_receiver_key(method),
            tuple(self._class_vref_type_key(self._vref_param_declared_type(param)) for param in value_params),
            self._class_vref_type_key(method.return_type),
        )

    def _class_vref_receiver_key(self, method: HirFunction) -> str:
        if decorators_mark_staticmethod(getattr(method, "decorator_calls", [])):
            return "static"
        if decorators_mark_const_method(getattr(method, "decorator_calls", [])):
            return "cref"
        return "ref"

    def _class_vref_type_key(self, typ: HirType | None) -> str:
        if typ is None:
            return "None"
        return semantic_type_spelling(self._normalize_vref_type_for_key(typ))

    def _vref_class_for_target_name(self, target_name: str) -> HirClass | None:
        classes = getattr(self, "_classes", {})
        cls = classes.get(target_name)
        if cls is not None:
            return cls
        for candidate in classes.values():
            if target_name in (getattr(candidate, "_vref_interface_methods_by_key", {}) or {}):
                return candidate
        return None

    def _vref_class_interface_methods_for_target_name(self, target_name: str) -> list[HirFunction]:
        cls = self._vref_class_for_target_name(target_name)
        if cls is None:
            return []
        methods_by_key = getattr(cls, "_vref_interface_methods_by_key", {}) or {}
        if target_name in methods_by_key:
            return list(methods_by_key[target_name])
        return self._vref_class_interface_methods(cls)

    def _vref_runtime_classes_for_target(self, target_name: str) -> list[HirClass]:
        result: list[HirClass] = []
        for cls in getattr(self, "_classes", {}).values():
            if cls.name == target_name or self._class_derives_from(cls, target_name):
                result.append(cls)
        return result

    def _class_derives_from(self, cls: HirClass, base_name: str) -> bool:
        seen: set[str] = set()
        stack = list(direct_nominal_base_names(cls))
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            if current_name == base_name:
                return True
            seen.add(current_name)
            current = getattr(self, "_classes", {}).get(current_name)
            if current is not None:
                stack.extend(direct_nominal_base_names(current))
        return False

    def _class_inheritance_chain(self, cls: HirClass) -> list[HirClass]:
        ordered: list[HirClass] = []
        seen: set[str] = set()

        def visit(current: HirClass) -> None:
            if current.name in seen:
                return
            seen.add(current.name)
            for base_name in direct_nominal_base_names(current):
                base = getattr(self, "_classes", {}).get(base_name)
                if base is not None:
                    visit(base)
            ordered.append(current)

        visit(cls)
        return ordered

    def _collect_runtime_vref_methods_for_protocol(self, protocol: HirProtocol, names: set[str]) -> None:
        protocol_type = HirUnresolvedType(name=protocol.name)
        runtime_class_names = set(getattr(protocol, "_runtime_class_names", []) or [])
        for keyed_names in (getattr(protocol, "_runtime_class_names_by_key", {}) or {}).values():
            runtime_class_names.update(keyed_names)
        for class_name in runtime_class_names:
            cls = getattr(self, "_classes", {}).get(class_name)
            if cls is None:
                continue
            for method in getattr(protocol, "_all_methods", protocol.methods):
                resolved = self._runtime_vref_requirement_method(cls, protocol, method, protocol_type)
                if resolved is not None and self._vref_method_requires_legacy_actual_abi(resolved):
                    names.add(self._lowered_function_name(resolved))

    def _collect_runtime_vref_reachable_methods_for_protocol(self, protocol: HirProtocol, names: set[str]) -> None:
        protocol_type = HirUnresolvedType(name=protocol.name)
        runtime_class_names = set(getattr(protocol, "_runtime_class_names", []) or [])
        for keyed_names in (getattr(protocol, "_runtime_class_names_by_key", {}) or {}).values():
            runtime_class_names.update(keyed_names)
        for class_name in runtime_class_names:
            cls = getattr(self, "_classes", {}).get(class_name)
            if cls is None:
                continue
            for method in getattr(protocol, "_all_methods", protocol.methods):
                resolved = self._runtime_vref_requirement_method(cls, protocol, method, protocol_type)
                if resolved is not None:
                    names.add(self._lowered_function_name(resolved))
