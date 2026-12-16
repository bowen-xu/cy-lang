"""Recursive metadata for clean callable storage ABI.

This module describes where callable values inside a storage type use the
zero-cost clean callable layout using orthogonal type constructors
(``callable``, ``ref``, ``array``, ``tuple``, ``variant``, and ``fields``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from cyc.hir.class_layout import ordered_class_field_types
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirPtrType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.hir.type_normalization import is_variant_family_type

__all__: list[str] = [
    "CallableStorageAbi",
    "CanonicalTypeFn",
    "clean_callable_storage_abi_for_type",
]


CanonicalTypeFn = Callable[[HirType | None], HirType | None]


def _class_field_types(
    cls: HirClass,
    classes: Mapping[str, HirClass],
) -> list[tuple[str, HirType]]:
    """Return ordered ``(field_name, field_type)`` pairs for a class and its bases."""

    class_dict = classes if isinstance(classes, dict) else dict(classes)
    ordered = ordered_class_field_types(cls, class_dict)
    result: list[tuple[str, HirType]] = list(ordered.items())
    seen_names: set[str] = set(ordered.keys())
    for field_name, field_type in cls.field_types.items():
        if field_name not in seen_names:
            result.append((field_name, field_type))
            seen_names.add(field_name)
    for field_name, field_type in cls.direct_field_types.items():
        if field_name not in seen_names:
            result.append((field_name, field_type))
            seen_names.add(field_name)
    for member in cls.members:
        if not isinstance(member, HirVarDecl) or member.name in seen_names:
            continue
        member_type = member.resolved_type or member.type_annotation
        if member_type is not None:
            result.append((member.name, member_type))
            seen_names.add(member.name)
    return result


@dataclass(frozen=True)
class CallableStorageAbi:
    """Clean callable ABI metadata for one storage node."""

    kind: str
    children: tuple[CallableStorageAbi | None, ...] = ()
    field_entries: tuple[tuple[str, CallableStorageAbi], ...] = ()

    @classmethod
    def callable(cls) -> CallableStorageAbi:
        """Construct a direct clean callable ABI node."""

        return cls("callable")

    @classmethod
    def ref(cls, child: CallableStorageAbi) -> CallableStorageAbi:
        """Construct a callable ABI node for the referent of a reference or pointer."""

        return cls("ref", (child,))

    @classmethod
    def array(cls, child: CallableStorageAbi) -> CallableStorageAbi:
        """Construct a callable ABI node for fixed-size array elements."""

        return cls("array", (child,))

    @classmethod
    def tuple(
        cls, children: tuple[CallableStorageAbi | None, ...]
    ) -> CallableStorageAbi:
        """Construct callable ABI nodes for each tuple slot."""

        return cls("tuple", children)

    @classmethod
    def variant(
        cls, children: tuple[CallableStorageAbi | None, ...]
    ) -> CallableStorageAbi:
        """Construct callable ABI nodes for each variant member."""

        return cls("variant", children)

    @classmethod
    def fields(
        cls,
        entries: Mapping[str, CallableStorageAbi]
        | Sequence[tuple[str, CallableStorageAbi]],
    ) -> CallableStorageAbi:
        """Construct a callable ABI node mapping class field names to field ABIs."""

        items: tuple[tuple[str, CallableStorageAbi], ...]
        if isinstance(entries, Mapping):
            items = tuple(entries.items())
        else:
            items = tuple(entries)
        return cls("fields", (), items)

    def has_clean_callable(self) -> bool:
        """Return whether the current storage tree contains a clean callable."""

        if self.kind == "callable":
            return True
        if self.kind == "fields":
            return any(
                child.has_clean_callable() for _, child in self.field_entries
            )
        return any(
            child is not None and child.has_clean_callable() for child in self.children
        )

    def child(self, expected_kind: str) -> CallableStorageAbi | None:
        """Return the single storage child when this node has the expected kind."""

        if self.kind != expected_kind or not self.children:
            return None
        return self.children[0]

    def children_for(self, expected_kind: str) -> tuple[CallableStorageAbi | None, ...]:
        """Return children only when this node has the expected storage kind."""

        if self.kind != expected_kind:
            return ()
        return self.children

    def child_at(self, expected_kind: str, index: int) -> CallableStorageAbi | None:
        """Return an indexed child only when this node has the expected storage kind."""

        if index < 0:
            return None
        children = self.children_for(expected_kind)
        if index >= len(children):
            return None
        return children[index]

    def field(self, name: str) -> CallableStorageAbi | None:
        """Return the child ABI for ``name`` when this node has kind ``fields``."""

        if self.kind != "fields":
            return None
        for field_name, child in self.field_entries:
            if field_name == name:
                return child
        return None

    def fields_items(self) -> tuple[tuple[str, CallableStorageAbi], ...]:
        """Return ordered ``(field_name, child_abi)`` entries for a ``fields`` node."""

        if self.kind != "fields":
            return ()
        return self.field_entries

    def legacy_field_depth(self) -> int:
        """Return the maximum nested storage depth represented by this metadata."""

        if self.kind == "fields":
            if not self.field_entries:
                return 0
            return 1 + max(
                child.legacy_field_depth() for _, child in self.field_entries
            )
        if not self.children:
            return 0
        return 1 + max(
            (
                child.legacy_field_depth()
                for child in self.children
                if child is not None
            ),
            default=0,
        )

    def describe(self) -> str:
        """Return a recursive ABI description suitable for diagnostics and gate reports."""

        if self.kind == "callable":
            return "callable(clean)"
        if self.kind in {"array", "ref"}:
            child = self.children[0] if self.children else None
            child_text = child.describe() if child is not None else "none"
            return f"{self.kind}({child_text})"
        if self.kind == "tuple":
            return (
                "tuple("
                + ", ".join(
                    child.describe() if child is not None else "none"
                    for child in self.children
                )
                + ")"
            )
        if self.kind == "variant":
            return (
                "variant("
                + ", ".join(
                    child.describe() if child is not None else "none"
                    for child in self.children
                )
                + ")"
            )
        if self.kind == "fields":
            return (
                "fields("
                + ", ".join(
                    f"{field_name}={child.describe()}"
                    for field_name, child in self.field_entries
                )
                + ")"
            )
        return self.kind


def clean_callable_storage_abi_for_type(
    typ: HirType | None,
    *,
    canonical_type: CanonicalTypeFn | None = None,
    classes: Mapping[str, HirClass] | None = None,
    seen_classes: frozenset[str] = frozenset(),
) -> CallableStorageAbi | None:
    """Build recursive clean callable storage metadata for an HIR type.

    Resolves nominal classes through ``classes`` and traverses their fields with a
    ``seen_classes`` cycle guard so self-referential classes (e.g. ``Node`` holding
    ``ptr[Node]``) terminate without container-specific special cases.
    """

    canonical_type = canonical_type or (lambda value: value)
    typ = canonical_type(typ)
    while isinstance(typ, HirConstType):
        typ = canonical_type(typ.inner)
    if isinstance(typ, HirFuncType):
        return CallableStorageAbi.callable()
    if isinstance(typ, (HirPtrType, HirRefType, HirCrefType)):
        child = clean_callable_storage_abi_for_type(
            typ.inner,
            canonical_type=canonical_type,
            classes=classes,
            seen_classes=seen_classes,
        )
        return CallableStorageAbi.ref(child) if child is not None else None
    if isinstance(typ, HirArrayType):
        child = clean_callable_storage_abi_for_type(
            typ.inner,
            canonical_type=canonical_type,
            classes=classes,
            seen_classes=seen_classes,
        )
        return CallableStorageAbi.array(child) if child is not None else None
    if isinstance(typ, HirTupleType):
        children = tuple(
            clean_callable_storage_abi_for_type(
                element,
                canonical_type=canonical_type,
                classes=classes,
                seen_classes=seen_classes,
            )
            for element in typ.elements
        )
        return (
            CallableStorageAbi.tuple(children)
            if any(child is not None for child in children)
            else None
        )
    if is_variant_family_type(typ):
        children = tuple(
            clean_callable_storage_abi_for_type(
                member,
                canonical_type=canonical_type,
                classes=classes,
                seen_classes=seen_classes,
            )
            for member in typ.members
        )
        return (
            CallableStorageAbi.variant(children)
            if any(child is not None for child in children)
            else None
        )
    if isinstance(typ, HirUnresolvedType) and classes is not None:
        cls = classes.get(typ.name)
        if cls is None or cls.name in seen_classes:
            return None
        next_seen = seen_classes | {cls.name}
        entries: list[tuple[str, CallableStorageAbi]] = []
        for field_name, field_type in _class_field_types(cls, classes):
            field_abi = clean_callable_storage_abi_for_type(
                field_type,
                canonical_type=canonical_type,
                classes=classes,
                seen_classes=next_seen,
            )
            if field_abi is not None:
                entries.append((field_name, field_abi))
        return CallableStorageAbi.fields(entries) if entries else None
    return None
