"""Protocol inference 的 class_interface 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.semantic_analysis.protocol import (
    BUILTIN_EXCEPTIONS,
    HirAssociatedTypeDecl,
    HirConstrainedProtocolType,
    HirFunction,
    HirGenericClassType,
    HirType,
    HirUnresolvedType,
    class_linearization,
    copy,
    decorators_mark_staticmethod,
    is_interface_only_class,
)

class _ProtocolInferenceClassInterface01:
    """封装 class_interface 相关的协议推导规则。"""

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
                self._class_runtime_interface_method(
                    method,
                    bindings,
                    key,
                    cls.name,
                )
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
