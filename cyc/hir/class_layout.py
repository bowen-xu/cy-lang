"""Shared helpers for class field layout derived from HIR class definitions.

The class value layout is intentionally independent from constructor execution:
base class fields are laid out first, followed by fields first introduced by
derived classes.  A derived ``__init__`` may assign an inherited field; that
updates the field type metadata but does not create a new storage slot.
"""

from __future__ import annotations

from cyc.hir.nodes import HirAssign, HirAttr, HirClass, HirFunction, HirNameRef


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
    return fields


def class_inheritance_chain(cls: HirClass, classes: dict[str, HirClass]) -> list[HirClass]:
    chain: list[HirClass] = []
    seen: set[str] = set()
    current = cls
    while current is not None and current.name not in seen:
        chain.append(current)
        seen.add(current.name)
        base_type = getattr(current, "base_type", None)
        base_name = getattr(base_type, "name", None)
        current = classes.get(base_name) if base_name else None
    return list(reversed(chain))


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
