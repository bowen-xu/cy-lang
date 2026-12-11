"""TypeFlow class and interface relation responsibilities."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

__all__ = ["ClassInterfaceRelations"]

from typeflow.classes import (
    ClassDef,
    InterfaceDef,
)
from typeflow.engine_model import TypeFlowError
from typeflow.functions import FunctionDef
from typeflow.types import parse_type


class _ClassInterfaceRelationsHost(Protocol):
    """Declare the minimal host contract required for class/interface relation analysis."""

    _qualified_class_name: Callable[..., str]
    _lookup_class_by_name: Callable[..., ClassDef | None]
    _class_type_arg_bindings: Callable[..., dict[str, str]]
    _substitute_annotation: Callable[..., str | None]
    _type_identity_key: Callable[..., str]
    _canonical_class_value_name: Callable[..., str]
    _closed_class_value_name: Callable[..., str]
    _class_type_base_matches: Callable[..., bool]
    _interface_defs: Callable[..., tuple[InterfaceDef, ...]]
    _qualified_interface_name: Callable[..., str]
    _interface_constraint: Callable[..., tuple[str, dict[str, str]]]
    _lookup_interface_by_name: Callable[..., InterfaceDef | None]
    _class_associated_bindings_for_interface: Callable[..., dict[str, str]]
    _lookup_method: Callable[..., FunctionDef | None]
    _signature_accepts_all_required_arities: Callable[..., bool]
    _validate_interface_method_signature: Callable[..., None]
    _resolve_annotation: Callable[..., str | None]
    _soft_interface_method_signature_compatible: Callable[..., bool]

    _class_mro: Callable[..., tuple[ClassDef, ...]]
    _class_is_subclass: Callable[..., bool]
    _class_type_surface_name: Callable[..., str]
    _class_type_names_match: Callable[..., bool]
    _class_type_name_has_explicit_args: Callable[..., bool]
    _class_name_matches: Callable[..., bool]
    _validate_interface_inheritance: Callable[[], None]
    _interface_mro: Callable[..., tuple[InterfaceDef, ...]]
    _interface_satisfies: Callable[..., bool]
    _interface_associated_types: Callable[..., dict[str, str | None]]
    _interface_methods: Callable[..., tuple[FunctionDef, ...]]
    _lookup_soft_interface_class_by_name: Callable[..., ClassDef | None]
    _is_soft_interface_class: Callable[..., bool]
    _soft_interface_methods: Callable[..., tuple[FunctionDef, ...]]
    _soft_interface_slot_methods: Callable[..., tuple[FunctionDef, ...]]
    _soft_interface_associated_types: Callable[..., dict[str, str | None]]
    _class_implements: Callable[..., bool]
    _class_satisfies_interface: Callable[..., bool]
    _class_satisfies_soft_interface: Callable[..., bool]
    _class_associated_bindings_for_soft_interface: Callable[..., dict[str, str]]
    _substitute_soft_interface_annotation: Callable[..., str | None]


class ClassInterfaceRelations:
    """Compute class/interface MRO, inheritance, and implementation relations."""

    def _class_mro(
        self: _ClassInterfaceRelationsHost,
        class_def: ClassDef,
        stack: tuple[str, ...] = (),
    ) -> tuple[ClassDef, ...]:
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_mro = (
            # Cross-responsibility host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        class_key = qualified_class_name(class_def)
        if class_key in stack:
            cycle = " -> ".join((*stack, class_key))
            raise TypeFlowError(f"cyclic class inheritance: {cycle}")
        result = [class_def]
        for base_name in class_def.bases:
            base = lookup_class_by_name(base_name, module=class_def.module)
            if base is None:
                raise TypeFlowError(
                    f"class '{class_def.name}' extends unknown base '{base_name}'"
                )
            result.extend(class_mro(base, (*stack, class_key)))
        deduped: list[ClassDef] = []
        seen: set[str] = set()
        for item in result:
            item_key = qualified_class_name(item)
            if item_key not in seen:
                deduped.append(item)
                seen.add(item_key)
        return tuple(deduped)

    def _class_is_subclass(
        self: _ClassInterfaceRelationsHost,
        actual_name: str,
        expected_name: str,
        stack: tuple[str, ...] = (),
    ) -> bool:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_surface_name = (
            # Cross-responsibility host contract.
            self._class_type_surface_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_names_match = (
            # Cross-responsibility host contract.
            self._class_type_names_match  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_arg_bindings = (
            # Cross-responsibility host contract.
            self._class_type_arg_bindings  # pyright: ignore[reportPrivateUsage]
        )
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        class_is_subclass = (
            # Cross-responsibility host contract.
            self._class_is_subclass  # pyright: ignore[reportPrivateUsage]
        )
        class_def = lookup_class_by_name(actual_name)
        if class_def is None:
            return False
        actual_surface = class_type_surface_name(actual_name, class_def)
        if class_type_names_match(actual_surface, expected_name):
            return True
        class_key = qualified_class_name(class_def)
        if class_key in stack:
            return False
        bindings = class_type_arg_bindings(actual_surface, class_def)
        for base_name in class_def.bases:
            substituted_base = substitute_annotation(base_name, bindings) or base_name
            base = lookup_class_by_name(substituted_base, module=class_def.module)
            if base is None:
                continue
            base_surface = class_type_surface_name(substituted_base, base)
            if class_is_subclass(base_surface, expected_name, (*stack, class_key)):
                return True
        return False

    def _class_type_names_match(
        self: _ClassInterfaceRelationsHost, actual_name: str, expected_name: str
    ) -> bool:
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_name_has_explicit_args = (
            # Cross-responsibility host contract.
            self._class_type_name_has_explicit_args  # pyright: ignore[reportPrivateUsage]
        )
        class_type_surface_name = (
            # Cross-responsibility host contract.
            self._class_type_surface_name  # pyright: ignore[reportPrivateUsage]
        )
        type_identity_key = (
            # Cross-responsibility host contract.
            self._type_identity_key  # pyright: ignore[reportPrivateUsage]
        )
        actual_class = lookup_class_by_name(actual_name)
        expected_class = lookup_class_by_name(expected_name)
        if actual_class is not None and actual_class is expected_class:
            if not actual_class.type_params:
                return True
            if not class_type_name_has_explicit_args(expected_name, expected_class):
                return True
            if not class_type_name_has_explicit_args(actual_name, actual_class):
                return False
            return class_type_surface_name(
                actual_name, actual_class
            ) == class_type_surface_name(expected_name, expected_class)
        try:
            return type_identity_key(parse_type(actual_name)) == type_identity_key(
                parse_type(expected_name)
            )
        except ValueError:
            return actual_name == expected_name

    def _class_type_surface_name(
        self: _ClassInterfaceRelationsHost, class_name: str, class_def: ClassDef
    ) -> str:
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_arg_bindings = (
            # Cross-responsibility host contract.
            self._class_type_arg_bindings  # pyright: ignore[reportPrivateUsage]
        )
        closed_class_value_name = (
            # Cross-responsibility host contract.
            self._closed_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        canonical = canonical_class_value_name(class_name, class_def)
        bindings = class_type_arg_bindings(canonical, class_def)
        return closed_class_value_name(canonical, class_def, bindings)

    def _class_type_name_has_explicit_args(
        self: _ClassInterfaceRelationsHost, class_name: str, class_def: ClassDef
    ) -> bool:
        canonical_class_value_name = (
            # Cross-responsibility host contract.
            self._canonical_class_value_name  # pyright: ignore[reportPrivateUsage]
        )
        class_type_base_matches = (
            # Cross-responsibility host contract.
            self._class_type_base_matches  # pyright: ignore[reportPrivateUsage]
        )
        canonical = canonical_class_value_name(class_name, class_def)
        return ("[" in canonical and canonical.endswith("]")) or (
            "__" in canonical
            and class_type_base_matches(canonical.split("__", 1)[0], class_def)
        )

    def _class_name_matches(
        self: _ClassInterfaceRelationsHost, class_def: ClassDef, name: str
    ) -> bool:
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_class_by_name = (
            # Cross-responsibility host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        if class_def.name == name or qualified_class_name(class_def) == name:
            return True
        target = lookup_class_by_name(name)
        return target is class_def

    def _validate_interface_inheritance(self: _ClassInterfaceRelationsHost) -> None:
        interface_defs = (
            # Cross-responsibility host contract.
            self._interface_defs  # pyright: ignore[reportPrivateUsage]
        )
        interface_mro = (
            # Cross-responsibility host contract.
            self._interface_mro  # pyright: ignore[reportPrivateUsage]
        )
        qualified_interface_name = (
            # Cross-responsibility host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        for interface in interface_defs():
            _ = interface_mro(qualified_interface_name(interface))

    def _interface_mro(
        self: _ClassInterfaceRelationsHost,
        interface_name: str,
        stack: tuple[str, ...] = (),
    ) -> tuple[InterfaceDef, ...]:
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-responsibility host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        qualified_interface_name = (
            # Cross-responsibility host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_mro = (
            # Cross-concern host contract.
            self._interface_mro  # pyright: ignore[reportPrivateUsage]
        )
        base_name, _ = interface_constraint(interface_name)
        interface = lookup_interface_by_name(base_name)
        if interface is None:
            raise TypeFlowError(f"unknown interface '{interface_name}'")
        interface_key = qualified_interface_name(interface)
        if interface_key in stack:
            cycle = " -> ".join((*stack, interface_key))
            raise TypeFlowError(f"cyclic interface inheritance: {cycle}")
        result = [interface]
        for inherited in interface.bases:
            inherited_name, _ = interface_constraint(inherited)
            inherited_interface = lookup_interface_by_name(
                inherited_name, module=interface.module
            )
            if inherited_interface is None:
                raise TypeFlowError(
                    f"interface '{base_name}' extends unknown interface '{inherited}'"
                )
            result.extend(
                interface_mro(
                    qualified_interface_name(inherited_interface),
                    (*stack, interface_key),
                )
            )
        deduped: list[InterfaceDef] = []
        seen: set[str] = set()
        for item in result:
            item_key = qualified_interface_name(item)
            if item_key not in seen:
                deduped.append(item)
                seen.add(item_key)
        return tuple(deduped)

    def _interface_satisfies(
        self: _ClassInterfaceRelationsHost,
        actual_name: str,
        expected_name: str,
        *,
        actual_module: str | None = None,
        expected_module: str | None = None,
    ) -> bool:
        interface_constraint = (
            # Cross-concern host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-concern host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_mro = (
            # Cross-concern host contract.
            self._interface_mro  # pyright: ignore[reportPrivateUsage]
        )
        qualified_interface_name = (
            # Cross-concern host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        actual_base, _ = interface_constraint(actual_name)
        expected_base, _ = interface_constraint(expected_name)
        actual_interface = lookup_interface_by_name(actual_base, module=actual_module)
        expected_interface = lookup_interface_by_name(
            expected_base, module=expected_module
        )
        if actual_interface is None or expected_interface is None:
            return False
        if actual_interface is expected_interface:
            return True
        return any(
            interface is expected_interface
            for interface in interface_mro(qualified_interface_name(actual_interface))
        )

    def _interface_associated_types(
        self: _ClassInterfaceRelationsHost, interface_name: str
    ) -> dict[str, str | None]:
        interface_mro = (
            # Cross-concern host contract.
            self._interface_mro  # pyright: ignore[reportPrivateUsage]
        )
        merged: dict[str, str | None] = {}
        for interface in reversed(interface_mro(interface_name)):
            if interface.associated_types:
                merged.update(interface.associated_types)
        return merged

    def _interface_methods(
        self: _ClassInterfaceRelationsHost, interface_name: str
    ) -> tuple[FunctionDef, ...]:
        interface_mro = (
            # Cross-concern host contract.
            self._interface_mro  # pyright: ignore[reportPrivateUsage]
        )
        by_name: dict[str, FunctionDef] = {}
        order: list[str] = []
        for interface in reversed(interface_mro(interface_name)):
            for method in interface.methods:
                if method.name not in by_name:
                    order.append(method.name)
                by_name[method.name] = method
        return tuple(by_name[name] for name in order)

    def _lookup_soft_interface_class_by_name(
        self: _ClassInterfaceRelationsHost, name: str, module: str | None = None
    ) -> ClassDef | None:
        lookup_class_by_name = (
            # Cross-concern host contract.
            self._lookup_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        is_soft_interface_class = (
            # Cross-concern host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        class_def = lookup_class_by_name(name, module=module)
        if class_def is not None and is_soft_interface_class(class_def):
            return class_def
        return None

    def _is_soft_interface_class(
        self: _ClassInterfaceRelationsHost, class_def: ClassDef
    ) -> bool:
        is_soft_interface_class = (
            # Cross-concern host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        class_mro = (
            # Cross-concern host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        if any(
            method.external and not method.name.startswith("__")
            for method in class_def.methods
        ):
            return True
        if class_def.fields:
            return False
        if any(not method.external for method in class_def.methods):
            return False
        return any(is_soft_interface_class(base) for base in class_mro(class_def)[1:])

    def _soft_interface_methods(
        self: _ClassInterfaceRelationsHost, interface_class: ClassDef
    ) -> tuple[FunctionDef, ...]:
        class_mro = (
            # Cross-concern host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        by_name: dict[str, FunctionDef] = {}
        order: list[str] = []
        for current in reversed(class_mro(interface_class)):
            for method in current.methods:
                if not method.external or method.name.startswith("__"):
                    continue
                if method.name not in by_name:
                    order.append(method.name)
                by_name[method.name] = method
        return tuple(by_name[name] for name in order)

    def _soft_interface_slot_methods(
        self: _ClassInterfaceRelationsHost, interface_class: ClassDef
    ) -> tuple[FunctionDef, ...]:
        class_mro = (
            # Cross-concern host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        methods: list[FunctionDef] = []
        seen: set[tuple[str, tuple[str | None, ...], str | None]] = set()
        for current in reversed(class_mro(interface_class)):
            for method in current.methods:
                if not method.external or method.name.startswith("__"):
                    continue
                key = (
                    method.name,
                    tuple(param.annotation for param in method.params),
                    method.return_annotation,
                )
                if key in seen:
                    continue
                seen.add(key)
                methods.append(method)
        return tuple(methods)

    def _soft_interface_associated_types(
        self: _ClassInterfaceRelationsHost, interface_class: ClassDef
    ) -> dict[str, str | None]:
        class_mro = (
            # Cross-concern host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        merged: dict[str, str | None] = {}
        for current in reversed(class_mro(interface_class)):
            if current.associated_types:
                merged.update(current.associated_types)
        return merged

    def _class_implements(
        self: _ClassInterfaceRelationsHost,
        class_def: ClassDef,
        interface_name: str,
        *,
        class_name: str | None = None,
    ) -> bool:
        interface_constraint = (
            # Cross-concern host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        interface_satisfies = (
            # Cross-concern host contract.
            self._interface_satisfies  # pyright: ignore[reportPrivateUsage]
        )
        class_mro = (
            # Cross-concern host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        class_associated_bindings_for_interface = (
            # Cross-concern host contract.
            self._class_associated_bindings_for_interface  # pyright: ignore[reportPrivateUsage]
        )
        target_name, required_bindings = interface_constraint(interface_name)
        if not any(
            interface_satisfies(
                interface_constraint(implemented)[0],
                target_name,
                actual_module=current.module,
            )
            for current in class_mro(class_def)
            for implemented in current.implements
        ):
            return False
        if not required_bindings:
            return True
        actual_bindings = class_associated_bindings_for_interface(
            class_def,
            target_name,
            class_name=class_name,
        )
        return all(
            actual_bindings.get(name) == expected
            for name, expected in required_bindings.items()
        )

    def _class_satisfies_interface(
        self: _ClassInterfaceRelationsHost,
        class_def: ClassDef,
        interface_name: str,
        *,
        class_name: str | None = None,
    ) -> bool:
        class_implements = (
            # Cross-concern host contract.
            self._class_implements  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-concern host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        lookup_interface_by_name = (
            # Cross-concern host contract.
            self._lookup_interface_by_name  # pyright: ignore[reportPrivateUsage]
        )
        lookup_soft_interface_class_by_name = (
            # Cross-concern host contract.
            self._lookup_soft_interface_class_by_name  # pyright: ignore[reportPrivateUsage]
        )
        class_satisfies_soft_interface = (
            # Cross-concern host contract.
            self._class_satisfies_soft_interface  # pyright: ignore[reportPrivateUsage]
        )
        is_soft_interface_class = (
            # Cross-concern host contract.
            self._is_soft_interface_class  # pyright: ignore[reportPrivateUsage]
        )
        class_name_matches = (
            # Cross-concern host contract.
            self._class_name_matches  # pyright: ignore[reportPrivateUsage]
        )
        class_associated_bindings_for_interface = (
            # Cross-concern host contract.
            self._class_associated_bindings_for_interface  # pyright: ignore[reportPrivateUsage]
        )
        qualified_interface_name = (
            # Cross-concern host contract.
            self._qualified_interface_name  # pyright: ignore[reportPrivateUsage]
        )
        interface_methods = (
            # Cross-concern host contract.
            self._interface_methods  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method = (
            # Cross-concern host contract.
            self._lookup_method  # pyright: ignore[reportPrivateUsage]
        )
        signature_accepts_all_required_arities = (
            # Cross-concern host contract.
            self._signature_accepts_all_required_arities  # pyright: ignore[reportPrivateUsage]
        )
        validate_interface_method_signature = (
            # Cross-concern host contract.
            self._validate_interface_method_signature  # pyright: ignore[reportPrivateUsage]
        )
        if class_implements(class_def, interface_name, class_name=class_name):
            return True
        target_name, required_bindings = interface_constraint(interface_name)
        interface = lookup_interface_by_name(target_name, module=class_def.module)
        if interface is None:
            soft_interface = lookup_soft_interface_class_by_name(
                target_name, module=class_def.module
            )
            if soft_interface is None:
                return False
            return class_satisfies_soft_interface(
                class_def, soft_interface, interface_name, required_bindings
            )
        if is_soft_interface_class(class_def) and class_name_matches(
            class_def, target_name
        ):
            return False
        if required_bindings:
            actual_bindings = class_associated_bindings_for_interface(
                class_def,
                target_name,
                class_name=class_name,
            )
            if any(
                actual_bindings.get(name) != expected
                for name, expected in required_bindings.items()
            ):
                return False
        resolved_interface_name = qualified_interface_name(interface)
        for requirement in interface_methods(resolved_interface_name):
            implementation = lookup_method(class_def, requirement.name)
            if implementation is None:
                return False
            if not signature_accepts_all_required_arities(
                implementation.params, requirement.params
            ):
                return False
            try:
                validate_interface_method_signature(
                    class_def,
                    interface_name,
                    requirement,
                    implementation,
                    class_name=class_name,
                )
            except TypeFlowError:
                return False
        return True

    def _class_satisfies_soft_interface(
        self: _ClassInterfaceRelationsHost,
        class_def: ClassDef,
        interface_class: ClassDef,
        interface_name: str,
        required_bindings: dict[str, str],
    ) -> bool:
        class_name_matches = (
            # Cross-concern host contract.
            self._class_name_matches  # pyright: ignore[reportPrivateUsage]
        )
        soft_interface_associated_types = (
            # Cross-concern host contract.
            self._soft_interface_associated_types  # pyright: ignore[reportPrivateUsage]
        )
        class_associated_bindings_for_soft_interface = (
            # Cross-concern host contract.
            self._class_associated_bindings_for_soft_interface  # pyright: ignore[reportPrivateUsage]
        )
        soft_interface_methods = (
            # Cross-concern host contract.
            self._soft_interface_methods  # pyright: ignore[reportPrivateUsage]
        )
        lookup_method = (
            # Cross-concern host contract.
            self._lookup_method  # pyright: ignore[reportPrivateUsage]
        )
        signature_accepts_all_required_arities = (
            # Cross-concern host contract.
            self._signature_accepts_all_required_arities  # pyright: ignore[reportPrivateUsage]
        )
        soft_interface_method_signature_compatible = (
            # Cross-concern host contract.
            self._soft_interface_method_signature_compatible  # pyright: ignore[reportPrivateUsage]
        )
        if class_name_matches(class_def, interface_class.name):
            return True
        associated_types = soft_interface_associated_types(interface_class)
        if required_bindings:
            actual_bindings = class_associated_bindings_for_soft_interface(
                class_def, associated_types
            )
            if any(
                actual_bindings.get(name) != expected
                for name, expected in required_bindings.items()
            ):
                return False
        for requirement in soft_interface_methods(interface_class):
            implementation = lookup_method(class_def, requirement.name)
            if implementation is None:
                return False
            if not signature_accepts_all_required_arities(
                implementation.params, requirement.params
            ):
                return False
            if not soft_interface_method_signature_compatible(
                class_def, interface_class, interface_name, requirement, implementation
            ):
                return False
        return True

    def _class_associated_bindings_for_soft_interface(
        self: _ClassInterfaceRelationsHost,
        class_def: ClassDef,
        associated_types: dict[str, str | None],
    ) -> dict[str, str]:
        resolve_annotation = (
            # Cross-concern host contract.
            self._resolve_annotation  # pyright: ignore[reportPrivateUsage]
        )
        class_mro = (
            # Cross-concern host contract.
            self._class_mro  # pyright: ignore[reportPrivateUsage]
        )
        bindings: dict[str, str] = {
            name: resolve_annotation(annotation) or annotation
            for name, annotation in associated_types.items()
            if annotation is not None
        }
        for current in reversed(class_mro(class_def)):
            if current.associated_types:
                bindings.update(
                    {
                        name: resolve_annotation(annotation) or annotation
                        for name, annotation in current.associated_types.items()
                        if annotation is not None
                    }
                )
        return bindings

    def _substitute_soft_interface_annotation(
        self: _ClassInterfaceRelationsHost,
        annotation: str | None,
        interface_class: ClassDef,
        class_def: ClassDef,
        interface_name: str | None = None,
    ) -> str | None:
        class_associated_bindings_for_soft_interface = (
            # Cross-responsibility host contract.
            self._class_associated_bindings_for_soft_interface  # pyright: ignore[reportPrivateUsage]
        )
        soft_interface_associated_types = (
            # Cross-responsibility host contract.
            self._soft_interface_associated_types  # pyright: ignore[reportPrivateUsage]
        )
        interface_constraint = (
            # Cross-responsibility host contract.
            self._interface_constraint  # pyright: ignore[reportPrivateUsage]
        )
        class_type_arg_bindings = (
            # Cross-responsibility host contract.
            self._class_type_arg_bindings  # pyright: ignore[reportPrivateUsage]
        )
        qualified_class_name = (
            # Cross-responsibility host contract.
            self._qualified_class_name  # pyright: ignore[reportPrivateUsage]
        )
        substitute_annotation = (
            # Cross-responsibility host contract.
            self._substitute_annotation  # pyright: ignore[reportPrivateUsage]
        )
        if annotation is None:
            return None
        bindings = class_associated_bindings_for_soft_interface(
            class_def,
            soft_interface_associated_types(interface_class),
        )
        if interface_name is not None:
            _, required_bindings = interface_constraint(interface_name)
            bindings.update(required_bindings)
            bindings.update(class_type_arg_bindings(interface_name, interface_class))
        result = annotation
        interface_refs = {
            interface_class.name,
            qualified_class_name(interface_class),
        }
        for name, value in sorted(
            bindings.items(), key=lambda item: len(item[0]), reverse=True
        ):
            for interface_ref in sorted(interface_refs, key=len, reverse=True):
                result = result.replace(f"{interface_ref}.{name}", value)
            result = result.replace(f"Self.{name}", value)
            if result == name:
                result = value
        if bindings:
            result = substitute_annotation(result, bindings) or result
        return result
