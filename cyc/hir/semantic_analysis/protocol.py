"""Structural protocol helpers used by HIR type inference."""

from __future__ import annotations

import copy

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.class_layout import class_linearization, is_interface_only_class
from cyc.hir.decorators import decorators_mark_const_method, decorators_mark_staticmethod
from cyc.hir.interface_keys import interface_type_signature_key
from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirCall,
    HirConstrainedProtocolType,
    HirConstType,
    HirFunction,
    HirIListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirProtocol,
    HirAssociatedTypeDecl,
    HirProtocolMethod,
    HirDictType,
    HirFuncType,
    HirGenericClassType,
    HirListType,
    HirRefType,
    HirCrefType,
    HirSetType,
    HirSubscript,
    HirType,
    HirTupleType,
    HirUnresolvedType,
    HirUnionType,
    HirVariantType,
    HirVrefExpr,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.protocol_defaults import protocol_default_function


class ProtocolInferenceMixin:
    """Resolve currently supported structural sequence/iterator protocols."""

    def _infer_protocol(self, protocol: HirProtocol) -> None:
        if id(protocol) in getattr(self, "_inferred_protocols", set()):
            return
        if id(protocol) in getattr(self, "_inferring_protocols", set()):
            if getattr(protocol, "_vref_interface_methods", None) is not None:
                return
            raise self._type_error_cls(f"protocol inheritance cycle involving {protocol.name}")
        self._inferring_protocols.add(id(protocol))
        try:
            protocol.base_types = [self._resolve_protocol_base_type(protocol, base) for base in getattr(protocol, "base_types", [])]
            associated_type_seen: set[str] = set()
            all_associated_types: list[HirAssociatedTypeDecl] = []
            seen: set[str] = set()
            interface_methods = []
            all_methods: list[HirProtocolMethod] = []
            for base_type in protocol.base_types:
                base_protocol = self._protocols[base_type.name]
                self._infer_protocol(base_protocol)
                for associated_type in self._protocol_all_associated_types(base_protocol):
                    self._add_protocol_associated_type(protocol, associated_type, associated_type_seen, all_associated_types)
                for method in self._protocol_all_methods(base_protocol):
                    self._add_protocol_requirement(protocol, method, seen, all_methods)
            local_associated_types: set[str] = set()
            for associated_type in getattr(protocol, "associated_types", []):
                if associated_type.name in local_associated_types:
                    raise self._type_error_cls(f"protocol {protocol.name} defines duplicate associated type {associated_type.name}")
                local_associated_types.add(associated_type.name)
                if associated_type.type_annotation is not None:
                    associated_names = {
                        decl.name
                        for decl in [*all_associated_types, *getattr(protocol, "associated_types", [])]
                    }
                    if self._type_mentions_associated_name(associated_type.type_annotation, associated_names):
                        raise self._type_error_cls(
                            f"protocol {protocol.name} associated type {associated_type.name} default cannot reference another associated type"
                        )
                    associated_type.type_annotation = self._resolve_type(associated_type.type_annotation)
                    if self._type_contains_associated_type_ref(associated_type.type_annotation):
                        raise self._type_error_cls(
                            f"protocol {protocol.name} associated type {associated_type.name} default cannot reference another associated type"
                        )
                self._add_protocol_associated_type(
                    protocol,
                    associated_type,
                    associated_type_seen,
                    all_associated_types,
                    prefer_incoming=True,
                )
            self._check_unresolved_associated_type_default_conflicts(protocol, all_associated_types)
            protocol._all_associated_types = all_associated_types
            local_seen: set[str] = set()
            for method in protocol.methods:
                if method.name in local_seen:
                    raise self._type_error_cls(f"protocol {protocol.name} defines duplicate method {method.name}")
                local_seen.add(method.name)
                method._declaring_protocol_name = protocol.name
                self._infer_protocol_method(protocol, method)
                self._add_protocol_requirement(protocol, method, seen, all_methods)
            for method in all_methods:
                interface_methods.append(self._protocol_method_function(protocol, method))
            protocol._all_methods = all_methods
            protocol._vref_interface_methods = interface_methods
            for method in all_methods:
                default_func = self._protocol_default_target(protocol, method)
                if default_func is not None:
                    self._infer_function(default_func)
            self._inferred_protocols.add(id(protocol))
        finally:
            self._inferring_protocols.discard(id(protocol))

    def _infer_protocol_method(self, protocol: HirProtocol, method: HirProtocolMethod) -> None:
        for param in method.params:
            if param.type_annotation is not None:
                param.type_annotation = self._resolve_protocol_signature_type(protocol, param.type_annotation)
            if param.default is not None:
                raise self._type_error_cls(f"protocol method {protocol.name}.{method.name} cannot define default values")
            if param.is_args or param.is_kwargs:
                raise self._type_error_cls(f"protocol method {protocol.name}.{method.name} cannot use *args or **kwargs")
        if method.return_type is not None:
            method.return_type = self._resolve_protocol_signature_type(protocol, method.return_type)

    def _resolve_protocol_signature_type(self, protocol: HirProtocol, typ: HirType) -> HirType:
        associated_names = {decl.name for decl in self._protocol_all_associated_types(protocol)}
        return self._map_type(
            typ,
            lambda item: self._resolve_protocol_signature_type_leaf(protocol, item, associated_names),
        )

    def _resolve_protocol_signature_type_leaf(
        self,
        protocol: HirProtocol,
        typ: HirType,
        associated_names: set[str],
    ) -> HirType:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            if typ.protocol_name not in {"Self", protocol.name}:
                return typ
            if typ.name not in associated_names:
                raise self._type_error_cls(f"protocol {protocol.name} has no associated type {typ.name}")
            return HirAssociatedTypeRef(protocol_name=protocol.name, name=typ.name)
        if isinstance(typ, HirUnresolvedType) and typ.name in associated_names:
            return HirAssociatedTypeRef(protocol_name=protocol.name, name=typ.name)
        return typ

    def _resolve_protocol_base_type(self, protocol: HirProtocol, base_type: HirType) -> HirUnresolvedType:
        base_type = self._resolve_type(base_type)
        if not isinstance(base_type, HirUnresolvedType) or base_type.name not in getattr(self, "_protocols", {}):
            name = getattr(base_type, "name", base_type)
            raise self._type_error_cls(f"protocol {protocol.name} base {name} must be a protocol")
        if base_type.name == protocol.name:
            raise self._type_error_cls(f"protocol inheritance cycle involving {protocol.name}")
        return base_type

    def _add_protocol_associated_type(
        self,
        protocol: HirProtocol,
        associated_type: HirAssociatedTypeDecl,
        seen: set[str],
        all_associated_types: list[HirAssociatedTypeDecl],
        *,
        prefer_incoming: bool = False,
    ) -> None:
        if associated_type.name in seen:
            existing_index = next(
                index for index, existing in enumerate(all_associated_types)
                if existing.name == associated_type.name
            )
            existing = all_associated_types[existing_index]
            merged = self._merge_associated_type_decl(
                protocol,
                existing,
                associated_type,
                prefer_incoming=prefer_incoming,
            )
            all_associated_types[existing_index] = merged
            return
        seen.add(associated_type.name)
        all_associated_types.append(associated_type)

    def _merge_associated_type_decl(
        self,
        protocol: HirProtocol,
        existing: HirAssociatedTypeDecl,
        incoming: HirAssociatedTypeDecl,
        *,
        prefer_incoming: bool = False,
    ) -> HirAssociatedTypeDecl:
        existing_default = existing.type_annotation
        incoming_default = incoming.type_annotation
        existing_conflict = getattr(existing, "_default_conflict", False)
        incoming_conflict = getattr(incoming, "_default_conflict", False)
        if prefer_incoming:
            return incoming
        if existing_conflict:
            return existing
        if incoming_conflict:
            return incoming
        if existing_default is None:
            return incoming
        if incoming_default is None:
            return existing
        if repr(self._resolve_type(existing_default)) != repr(self._resolve_type(incoming_default)):
            conflict = HirAssociatedTypeDecl(name=existing.name)
            conflict._default_conflict = True
            return conflict
        return existing

    def _check_unresolved_associated_type_default_conflicts(
        self,
        protocol: HirProtocol,
        associated_types: list[HirAssociatedTypeDecl],
    ) -> None:
        for associated_type in associated_types:
            if getattr(associated_type, "_default_conflict", False):
                raise self._type_error_cls(
                    f"protocol {protocol.name} defines conflicting associated type default {associated_type.name}"
                )

    def _add_protocol_requirement(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        seen: set[str],
        all_methods: list[HirProtocolMethod],
    ) -> None:
        if method.name in seen:
            existing_index = next(index for index, existing in enumerate(all_methods) if existing.name == method.name)
            existing = all_methods[existing_index]
            if not self._protocol_method_signatures_match(existing, method):
                raise self._type_error_cls(f"protocol {protocol.name} defines conflicting method {method.name}")
            if getattr(method, "body", None):
                all_methods[existing_index] = method
            return
        seen.add(method.name)
        all_methods.append(method)

    def _protocol_method_signatures_match(self, left: HirProtocolMethod, right: HirProtocolMethod) -> bool:
        if len(left.params) != len(right.params):
            return False
        for lparam, rparam in zip(left.params, right.params):
            if lparam.name != rparam.name:
                return False
            if self._protocol_declaration_signature_key(lparam.type_annotation) != self._protocol_declaration_signature_key(rparam.type_annotation):
                return False
        left_return = left.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        right_return = right.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return self._protocol_declaration_signature_key(left_return) == self._protocol_declaration_signature_key(right_return)

    def _protocol_declaration_signature_key(self, typ: HirType | None):
        return self._normalize_protocol_declaration_key(self._protocol_signature_key(typ))

    def _normalize_protocol_declaration_key(self, key):
        if isinstance(key, tuple):
            if len(key) == 3 and key[0] == "associated":
                return ("associated", key[2])
            return tuple(self._normalize_protocol_declaration_key(part) for part in key)
        return key

    def _protocol_signature_key(self, typ: HirType | None):
        return interface_type_signature_key(typ, resolve_type=self._resolve_type)

    def _normalize_class_protocol_impls(self, cls) -> None:
        if getattr(cls, "_protocol_impls_normalized", False):
            return
        raw_bases = list(getattr(cls, "base_types", []) or [])
        if not raw_bases and getattr(cls, "base_type", None) is not None:
            raw_bases = [cls.base_type]
        raw_bases.extend(getattr(cls, "protocol_impls", []) or [])

        nominal_bases = []
        protocol_impls = []
        seen_nominal: set[str] = set()
        hard_protocol_marker = False
        for base in raw_bases:
            base_type = self._resolve_type(base)
            if isinstance(base_type, HirUnresolvedType) and base_type.name == "Protocol":
                hard_protocol_marker = True
                continue
            if self._is_protocol_type(base_type) or (
                isinstance(base_type, HirUnresolvedType)
                and base_type.name in getattr(self, "_protocols", {})
            ):
                protocol_impls.append(base_type)
                continue
            if (
                isinstance(base_type, HirUnresolvedType)
                and base_type.name not in self._classes
                and base_type.name not in BUILTIN_EXCEPTIONS
            ):
                raise self._type_error_cls(f"Unknown base class {base_type.name} for class {cls.name}")
            if isinstance(base_type, HirUnresolvedType):
                if base_type.name == cls.name:
                    raise self._type_error_cls(f"class {cls.name} cannot inherit from itself")
                if base_type.name in seen_nominal:
                    raise self._type_error_cls(f"class {cls.name} cannot inherit base class {base_type.name} more than once")
                seen_nominal.add(base_type.name)
            nominal_bases.append(base_type)

        seen: set[str] = set()
        normalized_impls = []
        for protocol_type in protocol_impls:
            protocol_type = self._resolve_type(protocol_type)
            if not self._is_protocol_type(protocol_type):
                name = getattr(protocol_type, "name", protocol_type)
                raise self._type_error_cls(f"class {cls.name} base {name} must be a class or protocol")
            if protocol_type.name in seen:
                continue
            seen.add(protocol_type.name)
            normalized_impls.append(protocol_type)
        cls.base_types = nominal_bases
        cls.base_type = nominal_bases[0] if nominal_bases else None
        cls.protocol_impls = normalized_impls
        cls._is_hard_protocol = hard_protocol_marker
        cls._protocol_impls_normalized = True

    def _class_interface_requirement_methods(self, cls) -> list[HirFunction]:
        return [
            member for member in getattr(cls, "members", [])
            if (
                isinstance(member, HirFunction)
                and getattr(member, "is_interface_abi", False)
                and getattr(member, "is_ellipsis_body", False)
            )
        ]

    def _class_instance_interface_methods(self, cls) -> list[HirFunction]:
        methods: list[HirFunction] = []
        index_by_key: dict[tuple, int] = {}
        for current in class_linearization(cls, getattr(self, "_classes", {})):
            for member in getattr(current, "members", []):
                if not isinstance(member, HirFunction):
                    continue
                if not getattr(member, "is_interface_abi", False):
                    continue
                if decorators_mark_staticmethod(getattr(member, "decorator_calls", [])):
                    continue
                key = self._class_requirement_key(member)
                if key in index_by_key:
                    methods[index_by_key[key]] = member
                else:
                    index_by_key[key] = len(methods)
                    methods.append(member)
        return methods

    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        typ = self._resolve_type(typ) if typ is not None else None
        if isinstance(typ, HirUnresolvedType):
            return typ.name in getattr(self, "_classes", {})
        if isinstance(typ, HirConstrainedProtocolType):
            return typ.name in getattr(self, "_classes", {})
        return False

    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        typ = self._resolve_type(typ)
        if not isinstance(typ, HirUnresolvedType):
            return typ
        cls = getattr(self, "_classes", {}).get(typ.name)
        if cls is None or not getattr(cls, "generic_params", []):
            return typ
        completed = self._complete_generic_class_type_args(cls, [])
        if len(completed) != len(cls.generic_params):
            missing = next(param.name for param in cls.generic_params[len(completed):])
            raise self._type_error_cls(
                f"vref target {cls.name} is open because generic parameter {missing} is not bound"
            )
        concrete = self._generic_class_instance_for_type(
            HirGenericClassType(name=cls.name, type_args=[]),
            target=cls,
        )
        return HirUnresolvedType(name=concrete.name)

    def _class_interface_type_name(self, typ: HirType | None) -> str | None:
        typ = self._resolve_type(typ) if typ is not None else None
        if isinstance(typ, (HirUnresolvedType, HirConstrainedProtocolType)):
            if typ.name in getattr(self, "_classes", {}):
                return typ.name
        return None

    def _class_associated_type_decls(self, cls) -> list[HirAssociatedTypeDecl]:
        decls: list[HirAssociatedTypeDecl] = []
        index_by_name: dict[str, int] = {}
        for current in class_linearization(cls, getattr(self, "_classes", {})):
            for member in getattr(current, "members", []):
                if not isinstance(member, HirAssociatedTypeDecl):
                    continue
                if member.name in index_by_name:
                    decls[index_by_name[member.name]] = member
                else:
                    index_by_name[member.name] = len(decls)
                    decls.append(member)
        return decls

    def _class_associated_type_defaults(self, cls) -> dict[str, HirType]:
        defaults = self._class_associated_type_base_bindings(cls)
        for associated_type in self._class_associated_type_decls(cls):
            if associated_type.type_annotation is not None:
                defaults[associated_type.name] = self._resolve_type(associated_type.type_annotation)
        return defaults

    def _class_associated_type_base_bindings(self, cls) -> dict[str, HirType]:
        bindings: dict[str, HirType] = {}
        for base_type in getattr(cls, "base_types", []) or []:
            resolved = self._resolve_type(base_type)
            if not isinstance(resolved, HirConstrainedProtocolType):
                continue
            if resolved.name not in getattr(self, "_classes", {}):
                continue
            for name, typ in resolved.associated_types.items():
                bindings[name] = self._resolve_type(typ)
        return bindings

    def _class_interface_signature_associated_type_names(self, cls) -> set[str]:
        return self._class_methods_signature_associated_type_names(
            cls,
            [
                *self._class_instance_interface_methods(cls),
                *self._class_raw_hard_requirement_methods(cls),
            ],
        )

    def _class_methods_signature_associated_type_names(self, cls, methods: list[HirFunction]) -> set[str]:
        names: set[str] = set()
        associated_names = {decl.name for decl in self._class_associated_type_decls(cls)}
        for method in methods:
            for param in method.params:
                names.update(self._type_associated_type_ref_names(param.type_annotation))
                names.update(self._type_unresolved_associated_names(param.type_annotation, associated_names))
            names.update(self._type_associated_type_ref_names(method.return_type))
            names.update(self._type_unresolved_associated_names(method.return_type, associated_names))
        return names

    def _class_raw_hard_requirement_methods(self, cls) -> list[HirFunction]:
        methods: list[HirFunction] = []
        seen: set[tuple] = set()
        for current in class_linearization(cls, getattr(self, "_classes", {})):
            for method in self._class_interface_requirement_methods(current):
                key = self._class_requirement_key(method)
                if key in seen:
                    continue
                seen.add(key)
                methods.append(method)
        return methods

    def _type_unresolved_associated_names(self, typ: HirType | None, associated_names: set[str]) -> set[str]:
        return {
            name for name in associated_names
            if self._type_mentions_associated_name(typ, {name})
        }

    def _class_interface_runtime_bindings(self, interface_type: HirType) -> dict[str, HirType]:
        class_name = self._class_interface_type_name(interface_type)
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return {}
        self._infer_class(cls)
        bindings = self._class_associated_type_defaults(cls)
        if not isinstance(interface_type, HirConstrainedProtocolType):
            interface_type = self._resolve_type(interface_type)
        if isinstance(interface_type, HirConstrainedProtocolType):
            allowed = {decl.name for decl in self._class_associated_type_decls(cls)}
            for name, typ in interface_type.associated_types.items():
                if name not in allowed:
                    raise self._type_error_cls(f"class {cls.name} has no associated type {name}")
                bindings[name] = self._resolve_type(typ)
        return bindings

    def _ensure_class_interface_can_be_runtime_vref(self, interface_type: HirType) -> None:
        class_name = self._class_interface_type_name(interface_type)
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return
        self._infer_class(cls)
        signature_names = self._class_interface_signature_associated_type_names(cls)
        if signature_names and not signature_names <= set(self._class_interface_runtime_bindings(interface_type)):
            raise self._type_error_cls(
                f"class {cls.name} interface uses associated types in method signatures without complete defaults or explicit runtime bindings"
            )
        self._class_interface_methods_for_type(interface_type)

    def _class_interface_methods_for_type(self, interface_type: HirType) -> list[HirFunction]:
        class_name = self._class_interface_type_name(interface_type)
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return []
        self._infer_class(cls)
        key = self._protocol_runtime_key(interface_type)
        bindings = self._class_interface_runtime_bindings(interface_type)
        methods = self._class_instance_interface_methods(cls)
        signature_names = self._class_methods_signature_associated_type_names(cls, methods)
        if key == cls.name and not (signature_names & set(bindings)):
            return list(methods)
        methods_by_key = getattr(cls, "_vref_interface_methods_by_key", {})
        if key not in methods_by_key:
            methods_by_key[key] = [
                self._class_runtime_interface_method(method, bindings, key)
                for method in methods
            ]
            cls._vref_interface_methods_by_key = methods_by_key
            interface_types_by_key = getattr(cls, "_vref_interface_types_by_key", {})
            interface_types_by_key[key] = copy.deepcopy(self._resolve_type(interface_type))
            cls._vref_interface_types_by_key = interface_types_by_key
        return list(methods_by_key[key])

    def _record_class_interface_runtime_target(self, interface_type: HirType) -> None:
        class_name = self._class_interface_type_name(interface_type)
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return
        key = self._protocol_runtime_key(interface_type)
        if key == cls.name:
            return
        self._class_interface_methods_for_type(interface_type)

    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        class_name = self._class_interface_type_name(interface_type)
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return False
        if not is_interface_only_class(cls, getattr(self, "_classes", {})):
            return False
        return bool(
            self._class_instance_interface_methods(cls)
            or self._class_raw_hard_requirement_methods(cls)
        )

    def _class_satisfies_class_interface(self, actual_type: HirType, interface_type: HirType) -> bool | None:
        actual_type = self._resolve_type(actual_type)
        if not isinstance(actual_type, HirUnresolvedType):
            return None
        actual_cls = getattr(self, "_classes", {}).get(actual_type.name)
        class_name = self._class_interface_type_name(interface_type)
        target_cls = getattr(self, "_classes", {}).get(class_name)
        if actual_cls is None or target_cls is None:
            return None
        self._infer_class(target_cls)
        self._infer_class(actual_cls)
        if self._is_subclass(actual_cls.name, target_cls.name):
            return self._class_interface_explicit_bindings_match_actual(actual_cls, interface_type)
        if not is_interface_only_class(target_cls, getattr(self, "_classes", {})):
            return None
        structural_interface_type = self._class_interface_type_for_actual_bindings(
            interface_type,
            target_cls,
            actual_cls,
        )
        if structural_interface_type is None:
            return False
        if getattr(target_cls, "_is_hard_protocol", False):
            methods = self._class_hard_requirement_methods_for_type(structural_interface_type)
        else:
            methods = self._class_interface_methods_for_type(structural_interface_type)
        if not methods:
            return None
        return all(
            self._class_concrete_method_for_requirement(actual_cls, method) is not None
            for method in methods
        )

    def _class_interface_type_for_actual_bindings(self, interface_type: HirType, target_cls, actual_cls) -> HirType | None:
        interface_type = self._resolve_type(interface_type)
        if isinstance(interface_type, HirConstrainedProtocolType):
            return interface_type if self._class_interface_explicit_bindings_match_actual(actual_cls, interface_type) else None
        bindings = self._class_associated_type_defaults(target_cls)
        bindings.update(getattr(actual_cls, "_associated_type_bindings", {}) or {})
        associated_names = {decl.name for decl in self._class_associated_type_decls(target_cls)}
        if not associated_names:
            return interface_type
        if not associated_names <= set(bindings):
            return None
        return HirConstrainedProtocolType(
            name=target_cls.name,
            associated_types={name: copy.deepcopy(bindings[name]) for name in sorted(associated_names)},
        )

    def _class_interface_explicit_bindings_match_actual(self, actual_cls, interface_type: HirType) -> bool:
        interface_type = self._resolve_type(interface_type)
        if not isinstance(interface_type, HirConstrainedProtocolType):
            return True
        actual_bindings = self._class_associated_type_defaults(actual_cls)
        for name, required in interface_type.associated_types.items():
            actual = actual_bindings.get(name)
            if actual is None:
                return False
            if repr(self._resolve_type(actual)) != repr(self._resolve_type(required)):
                return False
        return True

    def _class_runtime_interface_method(
        self,
        method: HirFunction,
        bindings: dict[str, HirType],
        interface_key: str,
    ) -> HirFunction:
        signatures = getattr(method, "_class_interface_signatures", None)
        if signatures is None:
            signatures = {}
            method._class_interface_signatures = signatures
        existing = signatures.get(interface_key)
        if isinstance(existing, HirFunction):
            return existing
        source_name = method.source_name or method.name
        func = HirFunction(
            name=f"{interface_key}__{method.name}",
            generic_params=list(method.generic_params),
            params=[
                self._protocol_runtime_interface_param(param, bindings)
                for param in method.params
            ],
            return_type=(
                self._substitute_associated_types(method.return_type, bindings)
                if (
                    method.return_type is not None
                    and self._type_associated_type_ref_names(method.return_type) <= set(bindings)
                )
                else method.return_type
            ),
            body=[],
        )
        func.source_name = source_name
        func.decorator_calls = list(getattr(method, "decorator_calls", []))
        func.decorators = list(getattr(method, "decorators", []))
        func.is_interface_abi = True
        func.is_ellipsis_body = getattr(method, "is_ellipsis_body", False)
        func._owner_class_name = interface_key
        func._owner_class_base_name = getattr(method, "_owner_class_name", None) or interface_key.split("__", 1)[0]
        self._validate_closed_interface_signature_defaults(func)
        signatures[interface_key] = func
        return func

    def _class_hard_requirement_methods_for_type(self, interface_type: HirType) -> list[HirFunction]:
        class_name = self._class_interface_type_name(interface_type)
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return []
        self._infer_class(cls)
        methods = self._class_raw_hard_requirement_methods(cls)
        interface_key = self._protocol_runtime_key(interface_type)
        bindings = self._class_interface_runtime_bindings(interface_type)
        signature_names = self._class_methods_signature_associated_type_names(cls, methods)
        if interface_key == cls.name and not (signature_names & set(bindings)):
            return methods
        methods_by_key = getattr(cls, "_hard_requirement_methods_by_key", {})
        if interface_key not in methods_by_key:
            methods_by_key[interface_key] = [
                self._class_runtime_interface_method(method, bindings, interface_key)
                for method in methods
            ]
            cls._hard_requirement_methods_by_key = methods_by_key
        return list(methods_by_key[interface_key])

    def _class_hard_protocol_requirements(self, cls) -> list[HirFunction]:
        requirements: list[HirFunction] = []
        seen: set[tuple] = set()
        for base_type in getattr(cls, "base_types", []) or []:
            base = getattr(self, "_classes", {}).get(getattr(base_type, "name", ""))
            if base is None:
                continue
            base_requirements = (
                self._class_hard_requirement_methods_for_type(
                    self._class_interface_type_with_context_bindings(base_type, cls)
                )
                if getattr(base, "_is_hard_protocol", False)
                else self._class_hard_protocol_requirements(base)
            )
            for method in base_requirements:
                key = self._class_requirement_key(method)
                if key not in seen:
                    seen.add(key)
                    requirements.append(method)
        if getattr(cls, "_is_hard_protocol", False):
            for method in self._class_interface_requirement_methods(cls):
                key = self._class_requirement_key(method)
                if key not in seen:
                    seen.add(key)
                    requirements.append(method)
        return requirements

    def _class_interface_type_with_context_bindings(self, interface_type: HirType, context_cls) -> HirType:
        resolved = self._resolve_type(interface_type)
        if isinstance(resolved, HirConstrainedProtocolType):
            return resolved
        class_name = self._class_interface_type_name(resolved)
        interface_cls = getattr(self, "_classes", {}).get(class_name)
        if interface_cls is None:
            return interface_type
        context_bindings = self._class_associated_type_defaults(context_cls)
        if not context_bindings:
            return interface_type
        allowed = {decl.name for decl in self._class_associated_type_decls(interface_cls)}
        bindings = {
            name: copy.deepcopy(typ)
            for name, typ in context_bindings.items()
            if name in allowed
        }
        if not bindings:
            return interface_type
        return HirConstrainedProtocolType(name=interface_cls.name, associated_types=bindings)

    def _class_requirement_key(self, method: HirFunction) -> tuple:
        params = tuple(
            self._protocol_signature_key(param.type_annotation)
            for param in method.params
            if param.name != "self"
        )
        return_type = method.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return (
            method.source_name or method.name,
            self._interface_receiver_key(method),
            params,
            self._protocol_signature_key(return_type),
        )

    def _interface_receiver_key(self, method: HirFunction) -> str:
        if decorators_mark_staticmethod(getattr(method, "decorator_calls", [])):
            return "static"
        if decorators_mark_const_method(getattr(method, "decorator_calls", [])):
            return "cref"
        return "ref"

    def _class_concrete_method_for_requirement(self, cls, requirement: HirFunction) -> HirFunction | None:
        source = requirement.source_name or requirement.name
        impls_by_actual = getattr(requirement, "_vref_impls_by_actual", {})
        if cls.name in impls_by_actual:
            return impls_by_actual[cls.name]
        candidates: list[HirFunction] = []
        for current in class_linearization(cls, getattr(self, "_classes", {})):
            if current.scope is None:
                continue
            overloads = current.scope.overloads.get(source)
            if overloads is not None:
                candidates.extend(overloads.funcs)
        for candidate in reversed(candidates):
            if candidate is requirement:
                if getattr(candidate, "is_ellipsis_body", False):
                    continue
                impls_by_actual = getattr(requirement, "_vref_impls_by_actual", {})
                impls_by_actual[cls.name] = candidate
                requirement._vref_impls_by_actual = impls_by_actual
                return candidate
            if getattr(candidate, "is_ellipsis_body", False):
                continue
            if self._protocol_method_function_signatures_compatible(candidate, requirement):
                if getattr(candidate, "is_interface_abi", False):
                    impls_by_actual = getattr(requirement, "_vref_impls_by_actual", {})
                    impls_by_actual[cls.name] = candidate
                    requirement._vref_impls_by_actual = impls_by_actual
                    return candidate
                instance = self._instantiate_method_for_interface_slot(
                    cls,
                    candidate,
                    requirement,
                    force_instance=True,
                )
                if instance is not None:
                    impls_by_actual = getattr(requirement, "_vref_impls_by_actual", {})
                    impls_by_actual[cls.name] = instance
                    requirement._vref_impls_by_actual = impls_by_actual
                    return instance
                continue
            instance = self._instantiate_method_for_interface_slot(cls, candidate, requirement)
            if instance is not None:
                impls_by_actual = getattr(requirement, "_vref_impls_by_actual", {})
                impls_by_actual[cls.name] = instance
                requirement._vref_impls_by_actual = impls_by_actual
                return instance
        return None

    def _instantiate_method_for_interface_slot(
        self,
        owner_cls,
        candidate: HirFunction,
        requirement: HirFunction,
        *,
        force_instance: bool = False,
    ) -> HirFunction | None:
        candidate_static = decorators_mark_staticmethod(getattr(candidate, "decorator_calls", []))
        requirement_static = decorators_mark_staticmethod(getattr(requirement, "decorator_calls", []))
        if candidate_static != requirement_static:
            return None
        if not candidate_static and self._interface_receiver_key(candidate) != self._interface_receiver_key(requirement):
            return None

        cand_params = [param for param in candidate.params if param.name != "self"]
        req_params = [param for param in requirement.params if param.name != "self"]
        if len(req_params) > len(cand_params):
            return None

        generic_params = list(getattr(candidate, "generic_params", []) or [])
        generic_names = {param.name for param in generic_params}
        type_args: dict[str, HirType] = {}
        concrete_types: dict[str, HirType] = {}
        associated_bindings = getattr(owner_cls, "_associated_type_bindings", {}) or self._class_associated_type_defaults(owner_cls)
        for cand, req in zip(cand_params, req_params):
            if req.type_annotation is None:
                return None
            expected = self._resolve_type(req.type_annotation)
            if cand.type_annotation is None:
                concrete_types[cand.name] = copy.deepcopy(expected)
                continue
            if generic_names:
                self._bind_generic_arg_types(cand.type_annotation, expected, generic_names, type_args)
            concrete_cand_type = self._interface_slot_candidate_type(
                cand.type_annotation,
                type_args,
                associated_bindings=associated_bindings,
            )
            if self._protocol_signature_key(concrete_cand_type) != self._protocol_signature_key(expected):
                return None
        for cand in cand_params[len(req_params):]:
            if cand.default is None or cand.type_annotation is None:
                return None
            concrete_cand_type = self._interface_slot_candidate_type(
                cand.type_annotation,
                type_args,
                associated_bindings=associated_bindings,
            )
            reason = self._interface_slot_extra_default_open_type_reason(concrete_cand_type)
            if reason is not None:
                return None
            if self._interface_type_has_unbound_generics(concrete_cand_type, generic_names, type_args):
                return None
        uses_default_args = len(cand_params) > len(req_params)

        req_return = requirement.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        req_return_is_variant = isinstance(self._resolve_type(req_return), (HirUnionType, HirVariantType))
        if candidate.return_type is not None:
            if generic_names:
                self._bind_generic_arg_types(candidate.return_type, req_return, generic_names, type_args)
            concrete_return = self._interface_slot_candidate_type(
                candidate.return_type,
                type_args,
                associated_bindings=associated_bindings,
            )
            if self._protocol_signature_key(concrete_return) == self._protocol_signature_key(req_return):
                return_type = None
            elif (
                self._interface_slot_type_is_closed_for_return_coercion(req_return)
                and self._closed_interface_value_mismatch(req_return, concrete_return) is None
            ):
                return_type = copy.deepcopy(req_return)
            else:
                return None
        else:
            return_type = copy.deepcopy(req_return)

        if generic_names and len(type_args) != len(generic_params):
            return None
        if not force_instance and not uses_default_args and not concrete_types and return_type is None and not type_args:
            return None

        type_key_parts = [f"slot_params_{tuple(self._protocol_signature_key(param.type_annotation) for param in req_params)}"]
        type_key_parts.extend(f"{name}_{self._protocol_signature_key(typ)}" for name, typ in sorted(concrete_types.items()))
        type_key_parts.extend(f"{name}_{self._protocol_signature_key(typ)}" for name, typ in sorted(type_args.items()))
        type_key_parts.append(f"return_{self._protocol_signature_key(req_return)}")
        safe_key = "_".join(
            ch if ch.isalnum() or ch == "_" else "_"
            for ch in "_".join(type_key_parts)
        )
        key = f"{candidate.name}__iface_{safe_key}"
        existing = next(
            (item for item in owner_cls.members if isinstance(item, HirFunction) and item.name == key),
            None,
        )
        if existing is not None:
            return existing

        instance = copy.deepcopy(candidate)
        instance.name = key
        instance.generic_params = []
        instance.is_template = False
        instance._interface_slot_instance = True
        instance._interface_slot_template = candidate
        instance._interface_slot_requires_wrapper = bool(return_type is not None or req_return_is_variant)
        instance._duck_param_instance = True
        instance._monomorphized = bool(type_args)
        instance._owner_class_name = owner_cls.name
        instance._duck_param_template = False
        instance._generic_template = False
        instance._class_constraint_param_template = False
        instance._union_param_template = False
        instance._varargs_template = False
        instance._kwargs_template = False
        if type_args:
            instance.return_type = self._substitute_type_args(instance.return_type, type_args) if instance.return_type else None
            instance.body = [self._substitute_type_object_exprs(stmt, type_args) for stmt in instance.body]
        if associated_bindings and instance.return_type is not None:
            instance.return_type = self._interface_slot_candidate_type(
                instance.return_type,
                {},
                associated_bindings=associated_bindings,
            )
        for param in instance.params:
            if type_args and param.type_annotation is not None:
                param.type_annotation = self._substitute_type_args(param.type_annotation, type_args)
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
            if associated_bindings and param.type_annotation is not None:
                param.type_annotation = self._interface_slot_candidate_type(
                    param.type_annotation,
                    {},
                    associated_bindings=associated_bindings,
                )
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
            if param.name in concrete_types:
                param.type_annotation = copy.deepcopy(concrete_types[param.name])
                if getattr(param, "_var_decl", None) is not None:
                    param._var_decl.type_annotation = param.type_annotation
                    param._var_decl.resolved_type = param.type_annotation
        if return_type is not None:
            instance.return_type = return_type
        self._clear_inferred_function(instance)
        owner_cls.members.append(instance)
        try:
            self._infer_function_with_owner_class(instance, owner_cls)
        except self._type_error_cls:
            owner_cls.members.remove(instance)
            return None
        instance._duck_param_template = False
        instance._generic_template = False
        instance._class_constraint_param_template = False
        instance._union_param_template = False
        instance._varargs_template = False
        instance._kwargs_template = False
        instance._duck_param_instance = True
        instance._class_constraint_param_instance = True
        return instance

    def _interface_slot_candidate_type(
        self,
        typ: HirType,
        type_args: dict[str, HirType],
        *,
        associated_bindings: dict[str, HirType] | None = None,
    ) -> HirType:
        concrete = self._substitute_type_args(typ, type_args) if type_args else typ
        if associated_bindings:
            associated_names = set(associated_bindings)
            mentioned = self._type_unresolved_associated_names(concrete, associated_names)
            mentioned.update(self._type_associated_type_ref_names(concrete))
            if mentioned and mentioned <= associated_names:
                concrete = self._substitute_associated_types(concrete, associated_bindings)
        return self._resolve_type(concrete)

    def _interface_slot_extra_default_open_type_reason(self, typ: HirType | None) -> str | None:
        if typ is None:
            return None
        typ = self._resolve_type(typ)
        if isinstance(typ, HirUnionType):
            return "union constraints are not closed ABI types"
        if isinstance(typ, HirAssociatedTypeRef):
            return f"associated type {typ.name} is not bound"
        if isinstance(typ, HirUnresolvedType):
            cls = getattr(self, "_classes", {}).get(typ.name)
            if cls is not None and getattr(cls, "generic_params", None):
                missing = [
                    param.name
                    for param in cls.generic_params
                    if getattr(param, "default", None) is None
                ]
                if missing:
                    return f"generic class {typ.name} requires type arguments for closed ABI"
            return None
        if isinstance(typ, HirGenericClassType):
            for type_arg in typ.type_args:
                reason = self._interface_slot_extra_default_open_type_reason(type_arg)
                if reason is not None:
                    return reason
            return None
        if isinstance(typ, HirFuncType):
            for param in typ.params:
                reason = self._interface_slot_extra_default_open_type_reason(param)
                if reason is not None:
                    return reason
            return self._interface_slot_extra_default_open_type_reason(typ.return_type)
        for attr in ("inner", "key", "value"):
            child = getattr(typ, attr, None)
            if child is not None:
                reason = self._interface_slot_extra_default_open_type_reason(child)
                if reason is not None:
                    return reason
        for child in getattr(typ, "elements", []) or []:
            reason = self._interface_slot_extra_default_open_type_reason(child)
            if reason is not None:
                return reason
        for child in getattr(typ, "members", []) or []:
            reason = self._interface_slot_extra_default_open_type_reason(child)
            if reason is not None:
                return reason
        return None

    def _interface_type_has_unbound_generics(
        self,
        typ: HirType,
        generic_names: set[str],
        type_args: dict[str, HirType],
    ) -> bool:
        if not generic_names:
            return False
        concrete = self._substitute_type_args(typ, type_args)
        return self._interface_type_contains_generic(concrete, generic_names - set(type_args))

    def _interface_type_contains_generic(self, typ: HirType | None, names: set[str]) -> bool:
        if typ is None or not names:
            return False
        if isinstance(typ, HirUnresolvedType):
            return typ.name in names
        for attr in ("inner", "key", "value", "return_type"):
            child = getattr(typ, attr, None)
            if self._interface_type_contains_generic(child, names):
                return True
        for child in getattr(typ, "elements", []) or []:
            if self._interface_type_contains_generic(child, names):
                return True
        for child in getattr(typ, "members", []) or []:
            if self._interface_type_contains_generic(child, names):
                return True
        for child in getattr(typ, "type_args", []) or []:
            if self._interface_type_contains_generic(child, names):
                return True
        return False

    def _interface_slot_type_is_closed_for_return_coercion(self, typ: HirType | None) -> bool:
        if typ is None:
            return True
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return False
        if isinstance(typ, HirUnresolvedType):
            return typ.name in getattr(self, "_classes", {}) or typ.name in getattr(self, "_protocols", {})
        for attr in ("inner", "key", "value"):
            child = getattr(typ, attr, None)
            if child is not None and not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        for child in getattr(typ, "elements", []) or []:
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        for child in getattr(typ, "members", []) or []:
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        for child in getattr(typ, "params", []) or []:
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        for child in getattr(typ, "type_args", []) or []:
            if not self._interface_slot_type_is_closed_for_return_coercion(child):
                return False
        return True

    def _class_missing_interface_methods(self, target_cls, actual_cls) -> list[HirFunction]:
        return [
            method for method in self._class_instance_interface_methods(target_cls)
            if self._class_concrete_method_for_requirement(actual_cls, method) is None
        ]

    def _class_missing_interface_methods_for_type(self, interface_type: HirType, actual_cls) -> list[HirFunction]:
        return [
            method for method in self._class_interface_methods_for_type(interface_type)
            if self._class_concrete_method_for_requirement(actual_cls, method) is None
        ]

    def _class_missing_associated_type_bindings_for_interface(self, interface_type: HirType, actual_cls) -> list[str]:
        interface_type = self._resolve_type(interface_type)
        class_name = self._class_interface_type_name(interface_type)
        target_cls = getattr(self, "_classes", {}).get(class_name)
        if target_cls is None:
            return []
        self._infer_class(target_cls)
        self._infer_class(actual_cls)
        actual_bindings = getattr(actual_cls, "_associated_type_bindings", {}) or {}
        target_defaults = self._class_associated_type_defaults(target_cls)
        explicit_bindings = (
            interface_type.associated_types
            if isinstance(interface_type, HirConstrainedProtocolType)
            else {}
        )
        missing: list[str] = []
        for decl in self._class_associated_type_decls(target_cls):
            if decl.name in explicit_bindings:
                continue
            if decl.name in actual_bindings:
                continue
            if decl.name in target_defaults:
                continue
            missing.append(decl.name)
        return missing

    def _protocol_method_function_signatures_compatible(self, candidate: HirFunction, requirement: HirFunction) -> bool:
        if (candidate.source_name or candidate.name) != (requirement.source_name or requirement.name):
            return False
        candidate_static = decorators_mark_staticmethod(getattr(candidate, "decorator_calls", []))
        requirement_static = decorators_mark_staticmethod(getattr(requirement, "decorator_calls", []))
        if candidate_static != requirement_static:
            return False
        if not candidate_static and self._interface_receiver_key(candidate) != self._interface_receiver_key(requirement):
            return False
        cand_params = [param for param in candidate.params if param.name != "self"]
        req_params = [param for param in requirement.params if param.name != "self"]
        if len(cand_params) != len(req_params):
            return False
        for cand, req in zip(cand_params, req_params):
            if self._protocol_signature_key(cand.type_annotation) != self._protocol_signature_key(req.type_annotation):
                return False
        cand_return = candidate.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        req_return = requirement.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        return self._protocol_signature_key(cand_return) == self._protocol_signature_key(req_return)

    def _class_unimplemented_hard_protocol_requirements(self, cls) -> list[HirFunction]:
        requirements = self._class_hard_protocol_requirements(cls)
        return [
            requirement for requirement in requirements
            if self._class_concrete_method_for_requirement(cls, requirement) is None
        ]

    def _class_unimplemented_hard_protocol_requirement_names(self, cls) -> list[str]:
        names = [
            requirement.source_name or requirement.name
            for requirement in self._class_unimplemented_hard_protocol_requirements(cls)
        ]
        bindings = getattr(cls, "_associated_type_bindings", {}) or {}
        for decl in self._class_associated_type_decls(cls):
            if decl.type_annotation is None and decl.name not in bindings:
                names.append(decl.name)
        return names

    def _ensure_concrete_class(self, cls, context: str) -> None:
        missing = self._class_unimplemented_hard_protocol_requirement_names(cls)
        if missing:
            names = ", ".join(missing)
            raise self._type_error_cls(f"class {cls.name} has unimplemented hard protocol requirement(s) for {context}: {names}")

    def _check_explicit_protocol_impls(self, cls) -> None:
        self._normalize_class_protocol_impls(cls)
        for protocol_type in getattr(cls, "protocol_impls", []):
            if not self._class_satisfies_protocol(HirUnresolvedType(name=cls.name), protocol_type):
                raise self._type_error_cls(f"class {cls.name} does not satisfy protocol {protocol_type.name}")

    def _cache_protocol_runtime_classes(self) -> None:
        for protocol in getattr(self, "_protocols", {}).values():
            protocol_type = HirUnresolvedType(name=protocol.name)
            protocol._runtime_class_names = [
                class_name
                for class_name in sorted(getattr(self, "_classes", {}))
                if self._class_satisfies_protocol_runtime(HirUnresolvedType(name=class_name), protocol_type)
            ]
            runtime_class_names_by_key = {}
            protocol_types_by_key = getattr(protocol, "_vref_protocol_types_by_key", {})
            for key, keyed_protocol_type in sorted(protocol_types_by_key.items()):
                runtime_class_names_by_key[key] = [
                    class_name
                    for class_name in sorted(getattr(self, "_classes", {}))
                    if self._class_satisfies_protocol_runtime(HirUnresolvedType(name=class_name), keyed_protocol_type)
                ]
            protocol._runtime_class_names_by_key = runtime_class_names_by_key
        self._cache_class_interface_runtime_classes()

    def _cache_class_interface_runtime_classes(self) -> None:
        for cls in getattr(self, "_classes", {}).values():
            class_type = HirUnresolvedType(name=cls.name)
            result = [
                class_name
                for class_name in sorted(getattr(self, "_classes", {}))
                if self._class_satisfies_class_interface(HirUnresolvedType(name=class_name), class_type)
            ]
            cls._runtime_class_names = result
            runtime_class_names_by_key = {}
            interface_types_by_key = getattr(cls, "_vref_interface_types_by_key", {})
            for key, interface_type in sorted(interface_types_by_key.items()):
                runtime_class_names_by_key[key] = [
                    class_name
                    for class_name in sorted(getattr(self, "_classes", {}))
                    if self._class_satisfies_class_interface(HirUnresolvedType(name=class_name), interface_type)
                ]
            cls._runtime_class_names_by_key = runtime_class_names_by_key

    def _is_protocol_type(self, typ: HirType) -> bool:
        return self._protocol_type_name(typ) in getattr(self, "_protocols", {})

    def _protocol_type_name(self, typ: HirType | None) -> str | None:
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirConstrainedProtocolType):
            return typ.name
        typ = self._resolve_type(typ)
        if isinstance(typ, HirUnresolvedType):
            return typ.name
        if isinstance(typ, HirConstrainedProtocolType):
            return typ.name
        return None

    def _protocol_runtime_key(self, protocol_type: HirType) -> str:
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            protocol_type = self._resolve_type(protocol_type)
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            return getattr(protocol_type, "name", repr(protocol_type))
        parts = [
            f"{name}_{self._protocol_type_key(typ)}"
            for name, typ in sorted(protocol_type.associated_types.items())
        ]
        return protocol_type.name + "__" + "__".join(parts)

    def _protocol_type_key(self, typ: HirType) -> str:
        text = repr(self._resolve_type(typ))
        for old, new in (("[", "_"), ("]", "_"), (", ", "_"), (" ", ""), ("=", "_"), ("|", "_or_"), (".", "_")):
            text = text.replace(old, new)
        return text

    def _protocol_runtime_bindings(self, protocol_type: HirType) -> dict[str, HirType]:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = getattr(self, "_protocols", {}).get(protocol_name)
        if protocol is None:
            return {}
        self._infer_protocol(protocol)
        bindings = self._protocol_associated_type_defaults(protocol)
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            protocol_type = self._resolve_type(protocol_type)
        if isinstance(protocol_type, HirConstrainedProtocolType):
            allowed = {decl.name for decl in self._protocol_all_associated_types(protocol)}
            for name, typ in protocol_type.associated_types.items():
                if name not in allowed:
                    raise self._type_error_cls(f"protocol {protocol.name} has no associated type {name}")
                bindings[name] = self._resolve_type(typ)
        return bindings

    def _protocol_explicit_bindings(self, protocol_type: HirType) -> dict[str, HirType]:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = getattr(self, "_protocols", {}).get(protocol_name)
        if protocol is None:
            return {}
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            protocol_type = self._resolve_type(protocol_type)
        if not isinstance(protocol_type, HirConstrainedProtocolType):
            return {}
        self._infer_protocol(protocol)
        allowed = {decl.name for decl in self._protocol_all_associated_types(protocol)}
        bindings: dict[str, HirType] = {}
        for name, typ in protocol_type.associated_types.items():
            if name not in allowed:
                raise self._type_error_cls(f"protocol {protocol.name} has no associated type {name}")
            bindings[name] = self._resolve_type(typ)
        return bindings

    def _protocol_storage_type(self, typ: HirType) -> HirType:
        typ = self._resolve_type(typ)
        if self._is_protocol_type(typ):
            self._ensure_protocol_can_be_runtime_vref(typ)
            return HirVrefType(inner=typ)
        return typ

    def _coerce_protocol_value(self, expected_type: HirType, expr):
        expected_type = self._resolve_type(expected_type)
        if not self._is_protocol_type(expected_type):
            return expr
        self._ensure_protocol_can_be_runtime_vref(expected_type)
        if isinstance(self._resolve_type(getattr(expr, "resolved_type", None)), HirVrefType):
            return expr
        wrapped = HirVrefExpr(target=expr, target_type=expected_type)
        self._infer_vref_expr(wrapped)
        return wrapped

    def _check_protocol_return_value(self, protocol_type: HirType, expr) -> None:
        protocol_type = self._resolve_type(protocol_type)
        if not self._is_protocol_type(protocol_type):
            return
        self._ensure_protocol_can_be_runtime_vref(protocol_type)
        expr_type = self._resolve_type(getattr(expr, "resolved_type", None))
        if isinstance(expr_type, HirVrefType):
            return
        protocol_name = self._protocol_type_name(protocol_type)
        raise self._type_error_cls(
            f"Cannot return {expr_type} as protocol {protocol_name}; return an existing vref[{protocol_name}] value"
        )

    def _class_satisfies_protocol(self, cls_type: HirUnresolvedType, protocol_type: HirType) -> bool:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = getattr(self, "_protocols", {}).get(protocol_name)
        cls = self._classes.get(cls_type.name)
        if protocol is None or cls is None:
            return False
        self._infer_class(cls)
        self._infer_protocol(protocol)
        bindings = self._protocol_associated_type_bindings_for_class(protocol, cls)
        required_bindings = self._protocol_explicit_bindings(protocol_type)
        for name, required in required_bindings.items():
            actual = bindings.get(name)
            if actual is None or repr(self._resolve_type(actual)) != repr(self._resolve_type(required)):
                return False
        for associated_type in self._protocol_all_associated_types(protocol):
            if associated_type.name not in bindings:
                return False
        for requirement in self._protocol_all_methods(protocol):
            if (
                self._resolve_protocol_requirement(cls, requirement, bindings) is None
                and self._protocol_default_target(protocol, requirement) is None
            ):
                return False
        return True

    def _class_satisfies_protocol_runtime(self, cls_type: HirUnresolvedType, protocol_type: HirType) -> bool:
        if not self._class_satisfies_protocol(cls_type, protocol_type):
            return False
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = getattr(self, "_protocols", {}).get(protocol_name)
        cls = self._classes.get(cls_type.name)
        if protocol is None or cls is None:
            return False
        signature_names = self._protocol_signature_associated_type_names(protocol)
        if not signature_names:
            return True
        runtime_bindings = self._protocol_runtime_bindings(protocol_type)
        if not signature_names <= set(runtime_bindings):
            return False
        bindings = self._protocol_associated_type_bindings_for_class(protocol, cls)
        for name in signature_names:
            binding = bindings.get(name)
            expected = runtime_bindings.get(name)
            if binding is None or expected is None:
                return False
            if repr(self._resolve_type(binding)) != repr(self._resolve_type(expected)):
                return False
        return True

    def _protocol_all_associated_types(self, protocol: HirProtocol) -> list[HirAssociatedTypeDecl]:
        return list(getattr(protocol, "_all_associated_types", getattr(protocol, "associated_types", [])))

    def _protocol_associated_type_bindings_for_class(self, protocol: HirProtocol, cls) -> dict[str, HirType]:
        bindings = self._protocol_associated_type_defaults(protocol)
        bindings.update(getattr(cls, "_associated_type_bindings", {}) or {})
        return bindings

    def _protocol_associated_type_defaults(self, protocol: HirProtocol) -> dict[str, HirType]:
        defaults: dict[str, HirType] = {}
        for associated_type in self._protocol_all_associated_types(protocol):
            if associated_type.type_annotation is not None:
                defaults[associated_type.name] = self._resolve_type(associated_type.type_annotation)
        return defaults

    def _protocol_has_signature_associated_types(self, protocol: HirProtocol) -> bool:
        return bool(self._protocol_signature_associated_type_names(protocol))

    def _protocol_signature_associated_type_names(self, protocol: HirProtocol) -> set[str]:
        self._infer_protocol(protocol)
        names: set[str] = set()
        for method in self._protocol_all_methods(protocol):
            for param in method.params:
                names.update(self._type_associated_type_ref_names(param.type_annotation))
            names.update(self._type_associated_type_ref_names(method.return_type))
        return names

    def _protocol_has_complete_associated_type_defaults(self, protocol: HirProtocol) -> bool:
        signature_names = self._protocol_signature_associated_type_names(protocol)
        if not signature_names:
            return True
        defaults = self._protocol_associated_type_defaults(protocol)
        return all(name in defaults for name in signature_names)

    def _ensure_protocol_can_be_runtime_vref(self, protocol_type: HirType) -> None:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = getattr(self, "_protocols", {}).get(protocol_name)
        if (
            protocol is not None
            and self._protocol_has_signature_associated_types(protocol)
            and not self._protocol_signature_associated_type_names(protocol) <= set(self._protocol_runtime_bindings(protocol_type))
        ):
            raise self._type_error_cls(
                f"protocol {protocol.name} uses associated types in method signatures without complete defaults or explicit runtime bindings"
            )
        if protocol is not None:
            self._protocol_interface_methods(protocol_type)

    def _protocol_interface_methods(self, protocol_type: HirType) -> list[HirFunction]:
        protocol_name = self._protocol_type_name(protocol_type)
        protocol = getattr(self, "_protocols", {}).get(protocol_name)
        if protocol is None:
            return []
        self._infer_protocol(protocol)
        key = self._protocol_runtime_key(protocol_type)
        if key == protocol.name:
            return list(getattr(protocol, "_vref_interface_methods", []))
        methods_by_key = getattr(protocol, "_vref_interface_methods_by_key", {})
        if key not in methods_by_key:
            bindings = self._protocol_runtime_bindings(protocol_type)
            methods_by_key[key] = [
                self._protocol_method_function(
                    protocol,
                    method,
                    runtime_bindings=bindings,
                    interface_key=key,
                )
                for method in self._protocol_all_methods(protocol)
            ]
            protocol._vref_interface_methods_by_key = methods_by_key
            protocol_types_by_key = getattr(protocol, "_vref_protocol_types_by_key", {})
            protocol_types_by_key[key] = copy.deepcopy(self._resolve_type(protocol_type))
            protocol._vref_protocol_types_by_key = protocol_types_by_key
        return list(methods_by_key[key])

    def _protocol_all_methods(self, protocol: HirProtocol) -> list[HirProtocolMethod]:
        return list(getattr(protocol, "_all_methods", protocol.methods))

    def _protocol_method_function(
        self,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        *,
        runtime_bindings: dict[str, HirType] | None = None,
        interface_key: str | None = None,
    ) -> HirFunction:
        signatures = getattr(method, "_function_signatures", None)
        if signatures is None:
            signatures = {}
            method._function_signatures = signatures
        key = interface_key or protocol.name
        existing = signatures.get(key)
        if isinstance(existing, HirFunction):
            return existing
        runtime_bindings = runtime_bindings or self._protocol_associated_type_defaults(protocol)
        func = HirFunction(
            name=f"{key}__{method.name}",
            generic_params=list(method.generic_params),
            params=[
                self._protocol_runtime_interface_param(param, runtime_bindings)
                for param in method.params
            ],
            return_type=(
                self._substitute_associated_types(method.return_type, runtime_bindings)
                if (
                    method.return_type is not None
                    and self._type_associated_type_ref_names(method.return_type) <= set(runtime_bindings)
                )
                else method.return_type
            ),
            body=[],
        )
        func.source_name = method.name
        func._owner_protocol_name = key
        func._owner_protocol_base_name = protocol.name
        signatures[key] = func
        return func

    def _protocol_runtime_interface_param(self, param, bindings: dict[str, HirType]):
        cloned = copy.copy(param)
        if cloned.default is not None:
            cloned.default = copy.deepcopy(cloned.default)
        if cloned.type_annotation is not None and self._type_associated_type_ref_names(cloned.type_annotation) <= set(bindings):
            cloned.type_annotation = self._substitute_associated_types(cloned.type_annotation, bindings)
        return cloned

    def _protocol_default_target(self, protocol: HirProtocol, method: HirProtocolMethod) -> HirFunction | None:
        return protocol_default_function(protocol, method)

    def _protocol_default_target_for_interface_method(self, interface_method: HirFunction) -> HirFunction | None:
        protocol_name = getattr(interface_method, "_owner_protocol_name", None)
        protocol = getattr(self, "_protocols", {}).get(protocol_name)
        if protocol is None:
            return None
        self._infer_protocol(protocol)
        for method in self._protocol_all_methods(protocol):
            if method.name == (interface_method.source_name or interface_method.name):
                return self._protocol_default_target(protocol, method)
        return None

    def _resolve_protocol_requirement(
        self,
        cls,
        requirement: HirProtocolMethod,
        bindings: dict[str, HirType],
    ) -> HirFunction | None:
        call = HirCall(
            callee=HirNameRef(name=requirement.name),
            args=[
                self._protocol_dummy_arg(param, bindings)
                for param in requirement.params
                if param.name != "self"
            ],
        )
        method = self._resolve_method_by_call(cls, requirement.name, call)
        if method is None:
            return None
        expected_return = self._substitute_associated_types(
            requirement.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE),
            bindings,
        )
        actual_return = method.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        try:
            self._check_assignable(expected_return, actual_return)
        except Exception:
            return None
        return method

    def _protocol_dummy_arg(self, param, bindings: dict[str, HirType]) -> HirNameRef:
        arg = HirNameRef(name=f"__protocol_arg_{param.name}")
        arg.resolved_type = (
            self._substitute_associated_types(param.type_annotation, bindings)
            if param.type_annotation is not None
            else HirUnresolvedType(name="?")
        )
        return arg

    def _substitute_associated_types(self, typ: HirType, bindings: dict[str, HirType]) -> HirType:
        typ = copy.deepcopy(typ)
        return self._map_type(
            typ,
            lambda item: self._substitute_associated_type_leaf(item, bindings),
        )

    def _substitute_associated_type_leaf(self, typ: HirType, bindings: dict[str, HirType]) -> HirType:
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            replacement = bindings.get(typ.name)
            if replacement is None:
                raise self._type_error_cls(f"Missing associated type binding {typ.name}")
            return copy.deepcopy(self._resolve_type(replacement))
        if isinstance(typ, HirUnresolvedType) and typ.name in bindings:
            return copy.deepcopy(self._resolve_type(bindings[typ.name]))
        return typ

    def _type_contains_associated_type_ref(self, typ: HirType | None) -> bool:
        if typ is None:
            return False
        if isinstance(typ, HirGenericClassType):
            return any(self._type_contains_associated_type_ref(type_arg) for type_arg in typ.type_args)
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return True
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirListType, HirIListType, HirSetType)):
            return self._type_contains_associated_type_ref(typ.inner)
        if isinstance(typ, HirDictType):
            return self._type_contains_associated_type_ref(typ.key) or self._type_contains_associated_type_ref(typ.value)
        if isinstance(typ, HirTupleType):
            return any(self._type_contains_associated_type_ref(element) for element in typ.elements)
        if isinstance(typ, HirArrayType):
            return self._type_contains_associated_type_ref(typ.inner)
        if isinstance(typ, HirFuncType):
            return any(self._type_contains_associated_type_ref(param) for param in typ.params) or self._type_contains_associated_type_ref(typ.return_type)
        if isinstance(typ, (HirVariantType, HirUnionType)):
            return any(self._type_contains_associated_type_ref(member) for member in typ.members)
        return False

    def _type_associated_type_ref_names(self, typ: HirType | None) -> set[str]:
        if typ is None:
            return set()
        if isinstance(typ, HirGenericClassType):
            names: set[str] = set()
            for type_arg in typ.type_args:
                names.update(self._type_associated_type_ref_names(type_arg))
            return names
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return {typ.name}
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirListType, HirIListType, HirSetType)):
            return self._type_associated_type_ref_names(typ.inner)
        if isinstance(typ, HirDictType):
            return self._type_associated_type_ref_names(typ.key) | self._type_associated_type_ref_names(typ.value)
        if isinstance(typ, HirTupleType):
            names: set[str] = set()
            for element in typ.elements:
                names.update(self._type_associated_type_ref_names(element))
            return names
        if isinstance(typ, HirArrayType):
            return self._type_associated_type_ref_names(typ.inner)
        if isinstance(typ, HirFuncType):
            names: set[str] = set()
            for param in typ.params:
                names.update(self._type_associated_type_ref_names(param))
            names.update(self._type_associated_type_ref_names(typ.return_type))
            return names
        if isinstance(typ, (HirVariantType, HirUnionType)):
            names: set[str] = set()
            for member in typ.members:
                names.update(self._type_associated_type_ref_names(member))
            return names
        return set()

    def _type_mentions_associated_name(self, typ: HirType | None, names: set[str]) -> bool:
        if typ is None:
            return False
        if isinstance(typ, HirGenericClassType):
            return any(self._type_mentions_associated_name(type_arg, names) for type_arg in typ.type_args)
        typ = self._resolve_type(typ)
        if isinstance(typ, HirAssociatedTypeRef):
            return typ.name in names
        if isinstance(typ, HirUnresolvedType):
            return typ.name in names
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType, HirConstType, HirListType, HirIListType, HirSetType)):
            return self._type_mentions_associated_name(typ.inner, names)
        if isinstance(typ, HirDictType):
            return (
                self._type_mentions_associated_name(typ.key, names)
                or self._type_mentions_associated_name(typ.value, names)
            )
        if isinstance(typ, HirTupleType):
            return any(self._type_mentions_associated_name(element, names) for element in typ.elements)
        if isinstance(typ, HirArrayType):
            return self._type_mentions_associated_name(typ.inner, names)
        if isinstance(typ, HirFuncType):
            return (
                any(self._type_mentions_associated_name(param, names) for param in typ.params)
                or self._type_mentions_associated_name(typ.return_type, names)
            )
        if isinstance(typ, (HirVariantType, HirUnionType)):
            return any(self._type_mentions_associated_name(member, names) for member in typ.members)
        return False

    def _map_type(self, typ: HirType, leaf_mapper):
        if isinstance(typ, HirGenericClassType):
            typ.type_args = [self._map_type(type_arg, leaf_mapper) for type_arg in typ.type_args]
            return leaf_mapper(typ)
        typ = leaf_mapper(typ)
        if isinstance(typ, (HirAssociatedTypeRef, HirUnresolvedType, HirPrimitiveType)):
            return typ
        if isinstance(typ, HirRefType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirCrefType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirVrefType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirConstType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirListType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirIListType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirSetType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirDictType):
            typ.key = self._map_type(typ.key, leaf_mapper)
            typ.value = self._map_type(typ.value, leaf_mapper)
            return typ
        if isinstance(typ, HirTupleType):
            typ.elements = [self._map_type(element, leaf_mapper) for element in typ.elements]
            return typ
        if isinstance(typ, HirArrayType):
            typ.inner = self._map_type(typ.inner, leaf_mapper)
            return typ
        if isinstance(typ, HirFuncType):
            typ.params = [self._map_type(param, leaf_mapper) for param in typ.params]
            typ.return_type = self._map_type(typ.return_type, leaf_mapper) if typ.return_type else None
            return typ
        if isinstance(typ, HirVariantType):
            typ.members = [self._map_type(member, leaf_mapper) for member in typ.members]
            return typ
        if isinstance(typ, HirUnionType):
            typ.members = [self._map_type(member, leaf_mapper) for member in typ.members]
            return typ
        return typ

    def _sequence_protocol_methods(self, typ: HirType) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._protocol_owner_type(typ)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        len_method = self._resolve_method_by_call(cls, "__len__", HirCall(callee=HirNameRef(name="__len__"), args=[]))
        getitem_call = HirCall(
            callee=HirNameRef(name="__getitem__"),
            args=[HirLiteral(value=0, kind="int")],
        )
        getitem_call.args[0].resolved_type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        getitem = self._resolve_method_by_call(cls, "__getitem__", getitem_call)
        if len_method is None or getitem is None:
            return None
        self._check_assignable(HirPrimitiveType(kind=PrimitiveKind.INT64), self._resolve_type(len_method.return_type))
        return len_method, getitem

    def _sequence_item_type(self, return_type: HirType | None) -> HirType:
        item_type = self._resolve_type(return_type) if return_type else HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        if isinstance(item_type, (HirRefType, HirCrefType)):
            return self._resolve_type(item_type.inner)
        return item_type

    def _resolve_sequence_getitem(self, obj_type: HirType, expr: HirSubscript) -> HirFunction | None:
        owner_type = self._protocol_owner_type(obj_type)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        call = HirCall(callee=HirNameRef(name="__getitem__"), args=[expr.index])
        return self._resolve_method_by_call(cls, "__getitem__", call)

    def _resolve_sequence_setitem(
        self,
        obj_type: HirType,
        expr: HirSubscript,
        value: HirExpression,
    ) -> HirFunction | None:
        owner_type = self._protocol_owner_type(obj_type)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        call = HirCall(callee=HirNameRef(name="__setitem__"), args=[expr.index, value])
        return self._resolve_method_by_call(cls, "__setitem__", call)

    def _iterator_protocol_methods(self, typ: HirType) -> tuple[HirFunction, HirFunction] | None:
        owner_type = self._protocol_owner_type(typ)
        cls = self._classes.get(owner_type.name) if isinstance(owner_type, HirUnresolvedType) else None
        if cls is None:
            return None
        iter_method = self._resolve_method_by_call(cls, "__iter__", HirCall(callee=HirNameRef(name="__iter__"), args=[]))
        next_method = self._resolve_method_by_call(cls, "__next__", HirCall(callee=HirNameRef(name="__next__"), args=[]))
        if iter_method is None or next_method is None:
            return None
        iter_return = self._resolve_type(iter_method.return_type) if iter_method.return_type else None
        if iter_return is None:
            raise self._type_error_cls(f"{cls.name}.__iter__ must return an iterator value")
        return iter_method, next_method

    def _protocol_owner_type(self, typ: HirType) -> HirType | None:
        typ = self._resolve_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            typ = self._resolve_type(typ.inner)
        if isinstance(typ, HirUnresolvedType) and typ.name in self._classes:
            return typ
        return None
