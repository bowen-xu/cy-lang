"""Shared helpers for class field layout derived from HIR class definitions.

The class value layout is intentionally independent from constructor execution:
base class fields are laid out first, followed by fields first introduced by
derived classes.  A derived ``__init__`` may assign an inherited field; that
updates the field type metadata but does not create a new storage slot.
"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAssociatedTypeDecl,
    HirAssign,
    HirAttr,
    HirClass,
    HirConstrainedProtocolType,
    HirFunction,
    HirNameRef,
    HirUnresolvedType,
    HirVarDecl,
)


def class_init_functions(cls: HirClass) -> list[HirFunction]:
    overloads = cls.scope.lookup_overloads("__init__") if getattr(cls, "scope", None) else None
    if overloads is not None:
        return list(overloads.funcs)
    return [
        member for member in cls.members
        if isinstance(member, HirFunction)
        and (member.name == "__init__" or member.name.endswith("__init__") or member.name.endswith("____init__"))
    ]


def direct_class_field_names(cls: HirClass) -> list[str]:
    fields: list[str] = []
    for member in cls.members:
        if isinstance(member, HirVarDecl) and member.name not in fields:
            fields.append(member.name)
    for member in class_init_functions(cls):
        for stmt in member.body:
            target = stmt.target if isinstance(stmt, HirAssign) else None
            if (
                isinstance(target, HirAttr)
                and isinstance(target.obj, HirNameRef)
                and target.obj.name == "self"
                and target.name not in fields
            ):
                fields.append(target.name)
    for name in getattr(cls, "_external_field_order", []) or []:
        if name not in fields:
            fields.append(name)
    return fields


def direct_nominal_base_types(cls: HirClass) -> list[HirUnresolvedType | HirConstrainedProtocolType]:
    base_types = getattr(cls, "base_types", None)
    if base_types is None:
        base_types = []
    if not base_types and getattr(cls, "base_type", None) is not None:
        base_types = [cls.base_type]
    return [
        base_type
        for base_type in base_types
        if isinstance(base_type, (HirUnresolvedType, HirConstrainedProtocolType))
    ]


def direct_nominal_base_names(cls: HirClass) -> list[str]:
    names: list[str] = []
    for base_type in direct_nominal_base_types(cls):
        if base_type.name not in names:
            names.append(base_type.name)
    return names


def is_interface_only_class(
    cls: HirClass,
    classes: dict[str, HirClass] | None = None,
    _seen: set[str] | None = None,
) -> bool:
    """Return whether ``cls`` contributes only interface surface, not storage."""
    if getattr(cls, "_is_hard_protocol", False):
        return True
    if direct_class_field_names(cls):
        return False

    seen = _seen or set()
    if cls.name in seen:
        return True
    seen.add(cls.name)
    classes = classes or {}
    for base_name in direct_nominal_base_names(cls):
        base = classes.get(base_name)
        if base is not None and not is_interface_only_class(base, classes, seen):
            return False

    for member in getattr(cls, "members", []):
        if isinstance(member, HirVarDecl):
            return False
        if isinstance(member, HirAssociatedTypeDecl):
            continue
        if not isinstance(member, HirFunction):
            continue
        source_name = member.source_name or member.name
        if source_name == "__init__":
            continue
        if not getattr(member, "is_interface_abi", False):
            return False
    return True


def class_linearization(cls: HirClass, classes: dict[str, HirClass]) -> list[HirClass]:
    """Return bases before subclass, preserving declared left-to-right order."""
    ordered: list[HirClass] = []
    visiting: set[str] = set()
    emitted: set[str] = set()

    def visit(current: HirClass) -> None:
        if current.name in emitted:
            return
        if current.name in visiting:
            return
        visiting.add(current.name)
        for base_name in direct_nominal_base_names(current):
            base = classes.get(base_name)
            if base is not None:
                visit(base)
        visiting.remove(current.name)
        emitted.add(current.name)
        ordered.append(current)

    visit(cls)
    return ordered


def class_base_field_offset(cls: HirClass, base_name: str, classes: dict[str, HirClass]) -> int | None:
    """Return the first field index for ``base_name`` inside ``cls``'s flat layout."""
    base = classes.get(base_name)
    if base is None:
        return None
    if is_interface_only_class(base, classes):
        return 0
    base_chain_names = {item.name for item in class_linearization(base, classes)}
    offset = 0
    fields: list[str] = []
    for scan_cls in class_linearization(cls, classes):
        if scan_cls.name in base_chain_names:
            return offset
        for field_name in direct_class_field_names(scan_cls):
            if field_name not in fields:
                fields.append(field_name)
                offset += 1
    return None


def class_inheritance_chain(cls: HirClass, classes: dict[str, HirClass]) -> list[HirClass]:
    return class_linearization(cls, classes)


def ordered_class_field_names(cls: HirClass, classes: dict[str, HirClass]) -> list[str]:
    fields: list[str] = []
    for scan_cls in class_inheritance_chain(cls, classes):
        for name in direct_class_field_names(scan_cls):
            if name not in fields:
                fields.append(name)
    return fields


def ordered_class_field_types(cls: HirClass, classes: dict[str, HirClass]) -> dict[str, object]:
    field_types: dict[str, object] = {}
    for scan_cls in class_inheritance_chain(cls, classes):
        field_types.update(getattr(scan_cls, "_direct_field_types", {}) or {})
    return {
        name: field_types.get(name)
        for name in ordered_class_field_names(cls, classes)
        if name in field_types
    }
