"""Standalone implementation of semantic HIR and TypeFlow type relations."""

from __future__ import annotations

__all__ = ["SemanticHIRTypeRelation"]

from collections.abc import Callable, Iterable
from typing import Protocol, TypeVar, override

from typeflow.classes import ClassDef, InterfaceDef
from typeflow.differential import TypeRelation


class _NamedDefinition(Protocol):
    """Name attributes required by the type relation index."""

    @property
    def name(self) -> str:
        """Provide the name used for the type relation index."""

        ...


_NamedDefinitionT = TypeVar("_NamedDefinitionT", bound=_NamedDefinition)


def _short_type_name(name: str) -> str:
    return name.rsplit(".", 1)[-1]


def _unique_by_short_name(
    items: Iterable[_NamedDefinitionT], *, key: Callable[[_NamedDefinitionT], str]
) -> dict[str, _NamedDefinitionT]:
    buckets: dict[str, list[_NamedDefinitionT]] = {}
    for item in items:
        buckets.setdefault(_short_type_name(key(item)), []).append(item)
    return {
        short_name: matches[0]
        for short_name, matches in buckets.items()
        if len(matches) == 1
    }


class SemanticHIRTypeRelation(TypeRelation):
    """Determine TypeFlow subtype relations from semantic HIR class and protocol definitions."""

    def __init__(
        self, classes: Iterable[ClassDef], interfaces: Iterable[InterfaceDef]
    ) -> None:
        class_by_qualified_name = {
            self._qualified_class_name(class_def): class_def for class_def in classes
        }
        interface_by_qualified_name = {
            self._qualified_interface_name(interface): interface
            for interface in interfaces
        }
        self._classes: tuple[ClassDef, ...] = tuple(class_by_qualified_name.values())
        self._interfaces: tuple[InterfaceDef, ...] = tuple(
            interface_by_qualified_name.values()
        )
        self._class_by_qualified_name: dict[str, ClassDef] = {
            self._qualified_class_name(class_def): class_def
            for class_def in self._classes
        }
        self._class_by_short_name: dict[str, ClassDef] = _unique_by_short_name(
            self._classes,
            key=lambda class_def: class_def.name,
        )
        self._interface_by_qualified_name: dict[str, InterfaceDef] = {
            self._qualified_interface_name(interface): interface
            for interface in self._interfaces
        }
        self._interface_by_short_name: dict[str, InterfaceDef] = _unique_by_short_name(
            self._interfaces,
            key=lambda interface: interface.name,
        )

    @override
    def class_is_subtype(self, actual_name: str, expected_name: str) -> bool:
        """Determine whether the actual class satisfies the expected class or protocol."""
        if self._same_class_name(actual_name, expected_name):
            return True
        actual = self._lookup_class(actual_name)
        if actual is None:
            return False
        if any(
            self._same_class_name(self._qualified_class_name(base), expected_name)
            for base in self._class_mro(actual)
        ):
            return True
        expected_interface = self._lookup_interface(expected_name)
        if expected_interface is not None:
            return self._class_satisfies_interface(actual, expected_interface)
        expected_class = self._lookup_class(expected_name)
        if expected_class is not None and self._is_soft_interface_class(expected_class):
            return self._class_satisfies_soft_interface(actual, expected_class)
        return False

    def _qualified_class_name(self, class_def: ClassDef) -> str:
        if class_def.module is None or "." in class_def.name:
            return class_def.name
        return f"{class_def.module}.{class_def.name}"

    def _qualified_interface_name(self, interface: InterfaceDef) -> str:
        if interface.module is None or "." in interface.name:
            return interface.name
        return f"{interface.module}.{interface.name}"

    def _lookup_class(self, name: str) -> ClassDef | None:
        direct = self._class_by_qualified_name.get(name)
        if direct is not None:
            return direct
        return self._class_by_short_name.get(_short_type_name(name))

    def _lookup_interface(self, name: str) -> InterfaceDef | None:
        direct = self._interface_by_qualified_name.get(name)
        if direct is not None:
            return direct
        return self._interface_by_short_name.get(_short_type_name(name))

    def _same_class_name(self, actual_name: str, expected_name: str) -> bool:
        if actual_name == expected_name or _short_type_name(
            actual_name
        ) == _short_type_name(expected_name):
            actual = self._lookup_class(actual_name)
            expected = self._lookup_class(expected_name)
            if actual is not None and expected is not None:
                return actual is expected
            if actual_name == expected_name:
                return True
            return ("." in actual_name) != ("." in expected_name)
        return False

    def _class_mro(
        self, class_def: ClassDef, stack: tuple[str, ...] = ()
    ) -> tuple[ClassDef, ...]:
        class_name = self._qualified_class_name(class_def)
        if class_name in stack:
            return (class_def,)
        result = [class_def]
        for base_name in class_def.bases:
            base = self._lookup_class(base_name)
            if base is not None:
                result.extend(self._class_mro(base, (*stack, class_name)))
        deduped: list[ClassDef] = []
        seen: set[str] = set()
        for item in result:
            key = self._qualified_class_name(item)
            if key in seen:
                continue
            deduped.append(item)
            seen.add(key)
        return tuple(deduped)

    def _interface_mro(
        self, interface: InterfaceDef, stack: tuple[str, ...] = ()
    ) -> tuple[InterfaceDef, ...]:
        interface_name = self._qualified_interface_name(interface)
        if interface_name in stack:
            return (interface,)
        result = [interface]
        for base_name in interface.bases:
            base = self._lookup_interface(base_name)
            if base is not None:
                result.extend(self._interface_mro(base, (*stack, interface_name)))
        deduped: list[InterfaceDef] = []
        seen: set[str] = set()
        for item in result:
            key = self._qualified_interface_name(item)
            if key in seen:
                continue
            deduped.append(item)
            seen.add(key)
        return tuple(deduped)

    def _interface_methods(self, interface: InterfaceDef) -> tuple[str, ...]:
        methods: list[str] = []
        seen: set[str] = set()
        for item in reversed(self._interface_mro(interface)):
            for method in item.methods:
                if method.name in seen:
                    continue
                methods.append(method.name)
                seen.add(method.name)
        return tuple(methods)

    def _soft_interface_methods(self, class_def: ClassDef) -> tuple[str, ...]:
        methods: list[str] = []
        seen: set[str] = set()
        for item in reversed(self._class_mro(class_def)):
            for method in item.methods:
                if (
                    not method.external
                    or method.name.startswith("__")
                    or method.name in seen
                ):
                    continue
                methods.append(method.name)
                seen.add(method.name)
        return tuple(methods)

    def _is_soft_interface_class(self, class_def: ClassDef) -> bool:
        if class_def.fields:
            return False
        return any(
            method.external and not method.name.startswith("__")
            for method in class_def.methods
        )

    def _class_method_names(self, class_def: ClassDef) -> set[str]:
        return {
            method.name
            for item in self._class_mro(class_def)
            for method in item.methods
            if not method.external
        }

    def _class_satisfies_interface(
        self, class_def: ClassDef, interface: InterfaceDef
    ) -> bool:
        class_methods = self._class_method_names(class_def)
        return all(
            method in class_methods for method in self._interface_methods(interface)
        )

    def _class_satisfies_soft_interface(
        self, class_def: ClassDef, interface_class: ClassDef
    ) -> bool:
        if self._same_class_name(
            self._qualified_class_name(class_def),
            self._qualified_class_name(interface_class),
        ):
            return False
        class_methods = self._class_method_names(class_def)
        return all(
            method in class_methods
            for method in self._soft_interface_methods(interface_class)
        )
