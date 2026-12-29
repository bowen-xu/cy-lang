"""Normalization and lookup of the class interface protocol surface."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import dataclass
from typing import override

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.class_layout import class_linearization, is_interface_only_class
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirClass,
    HirConstrainedProtocolType,
    HirFunction,
    HirGenericClassType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.semantic_analysis.protocol_host import ProtocolInferenceMixinBase

__all__: list[str] = ["ProtocolClassSurfaceMixin"]


class ProtocolClassSurfaceMixin(ProtocolInferenceMixinBase):
    """Normalize class interface and query its protocol surface."""

    @override
    def _normalize_class_protocol_impls(self, cls: HirClass) -> None:
        if cls.protocol_impls_normalized:
            return
        raw_bases = list(cls.base_types)
        if not raw_bases and cls.base_type is not None:
            raw_bases = [cls.base_type]
        raw_bases.extend(cls.protocol_impls)

        nominal_bases: list[HirType] = []
        protocol_impls: list[HirType] = []
        seen_nominal: set[str] = set()
        hard_protocol_marker = False
        for base in raw_bases:
            base_type = self._resolve_type(base)
            if (
                isinstance(base_type, HirUnresolvedType)
                and base_type.name == "Protocol"
            ):
                hard_protocol_marker = True
                continue
            if self._is_protocol_type(base_type) or (
                isinstance(base_type, HirUnresolvedType)
                and base_type.name in self._protocols
            ):
                protocol_impls.append(base_type)
                continue
            if (
                isinstance(base_type, HirUnresolvedType)
                and base_type.name not in self._classes
                and base_type.name not in BUILTIN_EXCEPTIONS
            ):
                raise self._type_error_cls(
                    f"Unknown base class {base_type.name} for class {cls.name}"
                )
            if isinstance(base_type, HirUnresolvedType):
                if base_type.name == cls.name:
                    raise self._type_error_cls(
                        f"class {cls.name} cannot inherit from itself"
                    )
                if base_type.name in seen_nominal:
                    message = (
                        f"class {cls.name} cannot inherit base class "
                        + f"{base_type.name} more than once"
                    )
                    raise self._type_error_cls(message)
                seen_nominal.add(base_type.name)
            nominal_bases.append(base_type)

        seen: set[str] = set()
        normalized_impls: list[HirType] = []
        for protocol_type in protocol_impls:
            protocol_type = self._resolve_type(protocol_type)
            if not self._is_protocol_type(protocol_type):
                name = (
                    protocol_type.name
                    if isinstance(
                        protocol_type,
                        (HirConstrainedProtocolType, HirUnresolvedType),
                    )
                    else type(protocol_type).__name__
                )
                raise self._type_error_cls(
                    f"class {cls.name} base {name} must be a class or protocol"
                )
            if not isinstance(
                protocol_type,
                (HirConstrainedProtocolType, HirUnresolvedType),
            ):
                raise self._type_error_cls(
                    f"class {cls.name} has invalid protocol implementation type"
                )
            if protocol_type.name in seen:
                continue
            seen.add(protocol_type.name)
            normalized_impls.append(protocol_type)
        cls.base_types = nominal_bases
        cls.base_type = nominal_bases[0] if nominal_bases else None
        cls.protocol_impls = normalized_impls
        cls.is_hard_protocol = hard_protocol_marker
        cls.protocol_impls_normalized = True

    @override
    def _class_interface_requirement_methods(self, cls: HirClass) -> list[HirFunction]:
        return [
            member
            for member in cls.members
            if (
                isinstance(member, HirFunction)
                and member.is_interface_abi
                and member.is_ellipsis_body
            )
        ]

    @override
    def _class_instance_interface_methods(self, cls: HirClass) -> list[HirFunction]:
        methods: list[HirFunction] = []
        index_by_key: dict[tuple[object, ...], int] = {}
        for current in class_linearization(cls, self._classes):
            for member in current.members:
                if not isinstance(member, HirFunction):
                    continue
                if not member.is_interface_abi:
                    continue
                if decorators_mark_staticmethod(member.decorator_calls):
                    continue
                key = self._class_requirement_key(member)
                if key in index_by_key:
                    methods[index_by_key[key]] = member
                else:
                    index_by_key[key] = len(methods)
                    methods.append(member)
        return methods

    @override
    def _is_class_interface_type(self, typ: HirType | None) -> bool:
        typ = self._resolve_type(typ) if typ is not None else None
        if isinstance(typ, HirUnresolvedType):
            return typ.name in self._classes
        if isinstance(typ, HirConstrainedProtocolType):
            return typ.name in self._classes
        return False

    @override
    def _normalize_class_interface_target_type(self, typ: HirType) -> HirType:
        typ = self._resolve_type(typ)
        if not isinstance(typ, HirUnresolvedType):
            return typ
        cls = self._classes.get(typ.name)
        if cls is None or not cls.generic_params:
            return typ
        completed = self._complete_generic_class_type_args(cls, [])
        if len(completed) != len(cls.generic_params):
            missing = next(param.name for param in cls.generic_params[len(completed) :])
            raise self._type_error_cls(
                f"vref target {cls.name} is open because generic parameter {missing} is not bound"
            )
        concrete = self._generic_class_instance_for_type(
            HirGenericClassType(name=cls.name, type_args=[]),
            target=cls,
        )
        return HirUnresolvedType(name=concrete.name)

    @override
    def _class_interface_type_name(self, typ: HirType | None) -> str | None:
        typ = self._resolve_type(typ) if typ is not None else None
        if (
            isinstance(typ, (HirUnresolvedType, HirConstrainedProtocolType))
            and typ.name in self._classes
        ):
            return typ.name
        return None

    @override
    def _class_associated_type_decls(
        self,
        cls: HirClass,
    ) -> list[HirAssociatedTypeDecl]:
        decls: list[HirAssociatedTypeDecl] = []
        index_by_name: dict[str, int] = {}
        for current in class_linearization(cls, self._classes):
            for member in current.members:
                if not isinstance(member, HirAssociatedTypeDecl):
                    continue
                if member.name in index_by_name:
                    decls[index_by_name[member.name]] = member
                else:
                    index_by_name[member.name] = len(decls)
                    decls.append(member)
        return decls

    @override
    def _class_associated_type_defaults(self, cls: HirClass) -> dict[str, HirType]:
        defaults = self._class_associated_type_base_bindings(cls)
        for associated_type in self._class_associated_type_decls(cls):
            if associated_type.type_annotation is not None:
                defaults[associated_type.name] = self._resolve_type(
                    associated_type.type_annotation
                )
        return defaults

    @override
    def _class_associated_type_base_bindings(self, cls: HirClass) -> dict[str, HirType]:
        bindings: dict[str, HirType] = {}
        for base_type in cls.base_types:
            resolved = self._resolve_type(base_type)
            if not isinstance(resolved, HirConstrainedProtocolType):
                continue
            if resolved.name not in self._classes:
                continue
            for name, typ in resolved.associated_types.items():
                bindings[name] = self._resolve_type(typ)
        return bindings

    @override
    def _class_interface_signature_associated_type_names(
        self, cls: HirClass
    ) -> set[str]:
        return self._class_methods_signature_associated_type_names(
            cls,
            [
                *self._class_instance_interface_methods(cls),
                *self._class_raw_hard_requirement_methods(cls),
            ],
        )

    @override
    def _class_methods_signature_associated_type_names(
        self,
        cls: HirClass,
        methods: list[HirFunction],
    ) -> set[str]:
        names: set[str] = set()
        associated_names = {
            decl.name for decl in self._class_associated_type_decls(cls)
        }
        for method in methods:
            for param in method.params:
                names.update(
                    self._type_associated_type_ref_names(param.type_annotation)
                )
                names.update(
                    self._type_unresolved_associated_names(
                        param.type_annotation, associated_names
                    )
                )
            names.update(self._type_associated_type_ref_names(method.return_type))
            names.update(
                self._type_unresolved_associated_names(
                    method.return_type, associated_names
                )
            )
        return names

    @override
    def _class_raw_hard_requirement_methods(self, cls: HirClass) -> list[HirFunction]:
        methods: list[HirFunction] = []
        seen: set[tuple[object, ...]] = set()
        for current in class_linearization(cls, self._classes):
            for method in self._class_interface_requirement_methods(current):
                key = self._class_requirement_key(method)
                if key in seen:
                    continue
                seen.add(key)
                methods.append(method)
        return methods

    @override
    def _type_unresolved_associated_names(
        self, typ: HirType | None, associated_names: set[str]
    ) -> set[str]:
        return {
            name
            for name in associated_names
            if self._type_mentions_associated_name(typ, {name})
        }

    @override
    def _class_interface_runtime_bindings(
        self, interface_type: HirType
    ) -> dict[str, HirType]:
        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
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
                    raise self._type_error_cls(
                        f"class {cls.name} has no associated type {name}"
                    )
                bindings[name] = self._resolve_type(typ)
        return bindings

    @override
    def _ensure_class_interface_can_be_runtime_vref(
        self, interface_type: HirType
    ) -> None:
        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
        if cls is None:
            return
        self._infer_class(cls)
        signature_names = self._class_interface_signature_associated_type_names(cls)
        if signature_names and not signature_names <= set(
            self._class_interface_runtime_bindings(interface_type)
        ):
            message = (
                f"class {cls.name} interface uses associated types in method "
                + "signatures without complete defaults or explicit runtime bindings"
            )
            raise self._type_error_cls(message)
        _ = self._class_interface_methods_for_type(interface_type)

    @override
    def _class_interface_methods_for_type(
        self, interface_type: HirType
    ) -> list[HirFunction]:
        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
        if cls is None:
            return []
        self._infer_class(cls)
        key = self._protocol_runtime_key(interface_type)
        bindings = self._class_interface_runtime_bindings(interface_type)
        methods = self._class_instance_interface_methods(cls)
        signature_names = self._class_methods_signature_associated_type_names(
            cls, methods
        )
        if key == cls.name and not (signature_names & set(bindings)):
            return list(methods)
        methods_by_key = cls.vref_interface_methods_by_key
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
            interface_types_by_key = cls.vref_interface_types_by_key
            interface_types_by_key[key] = copy.deepcopy(
                self._resolve_type(interface_type)
            )
        return list(methods_by_key[key])

    @override
    def _record_class_interface_runtime_target(self, interface_type: HirType) -> None:
        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
        if cls is None:
            return
        key = self._protocol_runtime_key(interface_type)
        if key == cls.name:
            return
        _ = self._class_interface_methods_for_type(interface_type)

    @override
    def _class_interface_target_has_surface(self, interface_type: HirType) -> bool:
        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
        if cls is None:
            return False
        if not is_interface_only_class(cls, self._classes):
            return False
        return bool(
            self._class_instance_interface_methods(cls)
            or self._class_raw_hard_requirement_methods(cls)
        )

    @override
    def _class_satisfies_class_interface(
        self, actual_type: HirType, interface_type: HirType
    ) -> bool | None:
        actual_cls = self._class_of_type(actual_type)
        target = self._class_interface_target(interface_type)
        if actual_cls is None or target is None:
            return None
        self._infer_class(target.cls)
        return self._class_satisfies_resolved_class_interface(
            actual_cls, target, interface_type
        )

    @override
    def _classes_satisfying_class_interface(
        self, interface_type: HirType, names: Sequence[str] | None = None
    ) -> list[str]:
        """Return the classes that satisfy an interface type, in name order.

        The interface is resolved once for all of the classes instead of once per pair. That
        is the same sequence of checks: resolving a class name adds no class, so every pair
        of the original loop met the same target, and the first pair whose class exists is
        also where the target was first inferred.

        Args:
            interface_type: The class interface a class has to satisfy.
            names: Names of the classes of the table to check, in name order. Every class of
                the table is checked when omitted.
        """

        target = self._class_interface_target(interface_type)
        if target is None:
            return []
        self._infer_class(target.cls)
        if names is None:
            names = sorted(self._classes)
        return [
            class_name
            for class_name in names
            if self._class_satisfies_interface_target(
                HirUnresolvedType(name=class_name), target, interface_type
            )
        ]

    def _class_interface_target(
        self, interface_type: HirType
    ) -> _ClassInterfaceTarget | None:
        """Resolve an interface type to the class it names, or ``None`` when it names none."""

        class_name = self._class_interface_type_name(interface_type)
        cls = self._classes.get(class_name) if class_name is not None else None
        return _ClassInterfaceTarget(cls) if cls is not None else None

    @override
    def _class_of_type(self, typ: HirType) -> HirClass | None:
        """Return the class a type names, or ``None`` when it names none of the table."""

        resolved = self._resolve_type(typ)
        if not isinstance(resolved, HirUnresolvedType):
            return None
        return self._classes.get(resolved.name)

    def _class_satisfies_interface_target(
        self,
        actual_type: HirType,
        target: _ClassInterfaceTarget,
        interface_type: HirType,
    ) -> bool | None:
        """Return whether an actual type satisfies the interface a resolved target names."""

        actual_cls = self._class_of_type(actual_type)
        if actual_cls is None:
            return None
        return self._class_satisfies_resolved_class_interface(
            actual_cls, target, interface_type
        )

    def _class_satisfies_resolved_class_interface(
        self,
        actual_cls: HirClass,
        target: _ClassInterfaceTarget,
        interface_type: HirType,
    ) -> bool | None:
        """Return whether a class of the table satisfies the interface a target names."""

        target_cls = target.cls
        self._infer_class(actual_cls)
        if self._is_subclass(actual_cls.name, target_cls.name):
            return self._class_interface_explicit_bindings_match_actual(
                actual_cls, interface_type
            )
        if not target.is_interface_only(self._classes):
            return None
        structural_interface_type = self._class_interface_type_for_actual_bindings(
            interface_type,
            target_cls,
            actual_cls,
        )
        if structural_interface_type is None:
            return False
        if target_cls.is_hard_protocol:
            methods = self._class_hard_requirement_methods_for_type(
                structural_interface_type
            )
        else:
            methods = self._class_interface_methods_for_type(structural_interface_type)
        if not methods:
            return None
        return all(
            self._class_concrete_method_for_requirement(actual_cls, method) is not None
            for method in methods
        )


@dataclass(slots=True)
class _ClassInterfaceTarget:
    """A class interface resolved to the class it names, kept for checks against many classes.

    Attributes:
        cls: The class the interface type names.
        interface_only: Whether ``cls`` contributes interface surface only. ``None`` until a
            class that is not its subclass is checked against it.
        table_size: Size of the class table ``interface_only`` was resolved with.
    """

    cls: HirClass
    interface_only: bool | None = None
    table_size: int = 0

    def is_interface_only(self, classes: dict[str, HirClass]) -> bool:
        """Return whether the class is an interface only, resolving it once per table size.

        The answer is read through the class table, so it is read again when the table changed
        size since it was last resolved.
        """

        if self.interface_only is None or self.table_size != len(classes):
            self.interface_only = is_interface_only_class(self.cls, classes)
            self.table_size = len(classes)
        return self.interface_only
