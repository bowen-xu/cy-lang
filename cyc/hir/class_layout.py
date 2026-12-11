"""Provide public queries for deriving field layouts from HIR class definitions."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirAssign,
    HirAssociatedTypeDecl,
    HirAttr,
    HirClass,
    HirConstrainedProtocolType,
    HirFunction,
    HirNameRef,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)

__all__: list[str] = [
    "class_base_field_offset",
    "class_inheritance_chain",
    "class_init_functions",
    "class_linearization",
    "direct_class_field_names",
    "direct_nominal_base_names",
    "direct_nominal_base_types",
    "is_interface_only_class",
    "ordered_class_field_names",
    "ordered_class_field_types",
]


def class_init_functions(cls: HirClass) -> list[HirFunction]:
    """Return all ``__init__`` overloads of the class."""

    scope = cls.scope
    overloads = scope.lookup_overloads("__init__") if scope is not None else None
    if overloads is not None:
        return list(overloads.funcs)
    return [
        member for member in cls.members
        if isinstance(member, HirFunction)
        and member.symbol_identity.source_name == "__init__"
    ]


def direct_class_field_names(cls: HirClass) -> list[str]:
    """Return field names first declared on the class itself in source order."""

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
    for name in cls.external_field_order:
        if name not in fields:
            fields.append(name)
    return fields


def direct_nominal_base_types(
    cls: HirClass,
) -> list[HirUnresolvedType | HirConstrainedProtocolType]:
    """Return the directly declared nominal base types of the class."""

    base_types = list(cls.base_types)
    if not base_types and cls.base_type is not None:
        base_types = [cls.base_type]
    return [
        base_type
        for base_type in base_types
        if isinstance(base_type, (HirUnresolvedType, HirConstrainedProtocolType))
    ]


def direct_nominal_base_names(cls: HirClass) -> list[str]:
    """Return the directly declared nominal base names of the class."""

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
    if cls.is_hard_protocol:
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

    for member in cls.members:
        if isinstance(member, HirVarDecl):
            return False
        if isinstance(member, HirAssociatedTypeDecl):
            continue
        if not isinstance(member, HirFunction):
            continue
        source_name = member.source_name or member.name
        if source_name == "__init__":
            continue
        if not member.is_interface_abi:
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


def class_base_field_offset(
    cls: HirClass,
    base_name: str,
    classes: dict[str, HirClass],
) -> int | None:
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
    """Return the inheritance chain ordered from base classes to the current class."""

    return class_linearization(cls, classes)


def ordered_class_field_names(
    cls: HirClass,
    classes: dict[str, HirClass],
) -> list[str]:
    """Return field names ordered by the flattened class value layout."""

    fields: list[str] = []
    for scan_cls in class_inheritance_chain(cls, classes):
        for name in direct_class_field_names(scan_cls):
            if name not in fields:
                fields.append(name)
    return fields


def ordered_class_field_types(
    cls: HirClass,
    classes: dict[str, HirClass],
) -> dict[str, HirType]:
    """Return field types ordered by the flattened class value layout."""

    field_types: dict[str, HirType] = {}
    for scan_cls in class_inheritance_chain(cls, classes):
        field_types.update(scan_cls.direct_field_types)
    return {
        name: field_types[name]
        for name in ordered_class_field_names(cls, classes)
        if name in field_types
    }
