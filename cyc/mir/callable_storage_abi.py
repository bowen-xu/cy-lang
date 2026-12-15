"""Recursive metadata for clean callable storage ABI.

This module describes where callable values inside a storage type use the
zero-cost clean callable layout.  It is intentionally independent from the
older fixed-depth ``*_tuple_elem_*`` MIR fields so new nested cases can be
represented without adding another field per depth.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPtrType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_identity import std_container_legacy_type_view
from cyc.hir.type_normalization import is_variant_family_type

__all__: list[str] = [
    "CallableStorageAbi",
    "CanonicalTypeFn",
    "clean_callable_storage_abi_for_type",
    "project_callable_storage_fields_for_abi",
]


CanonicalTypeFn = Callable[[HirType | None], HirType | None]


@dataclass(frozen=True)
class CallableStorageAbi:
    """Clean callable ABI metadata for one storage node."""

    kind: str
    children: tuple[CallableStorageAbi | None, ...] = ()

    @classmethod
    def callable(cls) -> CallableStorageAbi:
        """Construct a direct clean callable ABI node."""

        return cls("callable")

    @classmethod
    def ref(cls, child: CallableStorageAbi) -> CallableStorageAbi:
        """Construct a callable ABI node for the referent of a reference."""

        return cls("ref", (child,))

    @classmethod
    def list(cls, child: CallableStorageAbi) -> CallableStorageAbi:
        """Construct a callable ABI node for list elements."""

        return cls("list", (child,))

    @classmethod
    def dict_value(cls, value_child: CallableStorageAbi) -> CallableStorageAbi:
        """Construct a callable ABI node for dict values."""

        return cls("dict_value", (value_child,))

    @classmethod
    def set(cls, child: CallableStorageAbi) -> CallableStorageAbi:
        """Construct a callable ABI node for set elements."""

        return cls("set", (child,))

    @classmethod
    def array(cls, child: CallableStorageAbi) -> CallableStorageAbi:
        """Construct a callable ABI node for array elements."""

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

    def has_clean_callable(self) -> bool:
        """Return whether the current storage tree contains a clean callable."""

        if self.kind == "callable":
            return True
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

    def legacy_field_depth(self) -> int:
        """Return the maximum nested storage depth represented by this metadata."""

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
        if self.kind in {"list", "set", "array", "dict_value", "ref"}:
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
        return self.kind


def clean_callable_storage_abi_for_type(
    typ: HirType | None,
    *,
    canonical_type: CanonicalTypeFn | None = None,
    classes: Mapping[str, HirClass] | None = None,
) -> CallableStorageAbi | None:
    """Build recursive clean callable storage metadata for a HIR type."""

    canonical_type = canonical_type or (lambda value: value)
    typ = canonical_type(typ)
    if classes is not None:
        typ = std_container_legacy_type_view(typ, classes)
    if isinstance(typ, HirFuncType):
        return CallableStorageAbi.callable()
    if isinstance(typ, (HirPtrType, HirRefType, HirCrefType)):
        child = clean_callable_storage_abi_for_type(
            typ.inner, canonical_type=canonical_type, classes=classes
        )
        return CallableStorageAbi.ref(child) if child is not None else None
    if isinstance(typ, HirArrayType):
        child = clean_callable_storage_abi_for_type(
            typ.inner, canonical_type=canonical_type, classes=classes
        )
        return CallableStorageAbi.array(child) if child is not None else None
    if isinstance(typ, HirListType):
        child = clean_callable_storage_abi_for_type(
            typ.inner, canonical_type=canonical_type, classes=classes
        )
        return CallableStorageAbi.list(child) if child is not None else None
    if isinstance(typ, HirDictType):
        value_child = clean_callable_storage_abi_for_type(
            typ.value, canonical_type=canonical_type, classes=classes
        )
        return (
            CallableStorageAbi.dict_value(value_child)
            if value_child is not None
            else None
        )
    if isinstance(typ, HirSetType):
        child = clean_callable_storage_abi_for_type(
            typ.inner, canonical_type=canonical_type, classes=classes
        )
        return CallableStorageAbi.set(child) if child is not None else None
    if isinstance(typ, HirTupleType):
        children = tuple(
            clean_callable_storage_abi_for_type(
                element, canonical_type=canonical_type, classes=classes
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
                member, canonical_type=canonical_type, classes=classes
            )
            for member in typ.members
        )
        return (
            CallableStorageAbi.variant(children)
            if any(child is not None for child in children)
            else None
        )
    return None


def project_callable_storage_fields_for_abi(
    abi: CallableStorageAbi | None,
) -> dict[str, object]:
    """Project recursive metadata onto the current fixed-depth MIR metadata.

    This is a migration adapter.  Codegen still consumes the old metadata
    fields in many places; new lowering paths should carry ``callable_storage_abi``
    and let this adapter populate the fields that the current backend can
    already represent.
    """

    if abi is None:
        return {}
    if abi.kind == "callable":
        return {"callable_abi": "clean"}
    if abi.kind == "ref":
        return _project_ref_fields(abi.child("ref"), prefix="ref_inner")
    if abi.kind == "list":
        return _project_list_fields(abi.child("list"), prefix="elem")
    if abi.kind == "set":
        return _project_value_fields(abi.child("set"), prefix="elem")
    if abi.kind == "dict_value":
        return _project_value_fields(abi.child("dict_value"), prefix="value")
    if abi.kind == "tuple":
        return _project_tuple_fields(abi, prefix="tuple_elem")
    return {}


def _direct_callable_abi(abi: CallableStorageAbi | None) -> str | None:
    return "clean" if abi is not None and abi.kind == "callable" else None


def _direct_list_elem_callable_abi(abi: CallableStorageAbi | None) -> str | None:
    if abi is None or abi.kind != "list" or not abi.children:
        return None
    return _direct_callable_abi(abi.child("list"))


def _direct_ref_inner_callable_abi(abi: CallableStorageAbi | None) -> str | None:
    if abi is None or abi.kind != "ref" or not abi.children:
        return None
    return _direct_callable_abi(abi.child("ref"))


def _tuple_direct_callable_abis(
    abi: CallableStorageAbi | None,
) -> tuple[str | None, ...] | None:
    if abi is None or abi.kind != "tuple":
        return None
    values = tuple(_direct_callable_abi(child) for child in abi.children)
    return values if any(value is not None for value in values) else None


def _tuple_list_elem_callable_abis(
    abi: CallableStorageAbi | None,
) -> tuple[str | None, ...] | None:
    if abi is None or abi.kind != "tuple":
        return None
    values = tuple(_direct_list_elem_callable_abi(child) for child in abi.children)
    return values if any(value is not None for value in values) else None


def _tuple_tuple_elem_callable_abis(
    abi: CallableStorageAbi | None,
) -> tuple[tuple[str | None, ...] | None, ...] | None:
    if abi is None or abi.kind != "tuple":
        return None
    values = tuple(
        _tuple_direct_callable_abis(child)
        if child is not None and child.kind == "tuple"
        else None
        for child in abi.children
    )
    return values if any(value is not None for value in values) else None


def _tuple_dict_value_callable_abis(
    abi: CallableStorageAbi | None,
) -> tuple[str | None, ...] | None:
    if abi is None or abi.kind != "tuple":
        return None
    values = tuple(
        _direct_callable_abi(child.child("dict_value")) if child is not None else None
        for child in abi.children
    )
    return values if any(value is not None for value in values) else None


def _tuple_ref_inner_callable_abis(
    abi: CallableStorageAbi | None,
) -> tuple[str | None, ...] | None:
    if abi is None or abi.kind != "tuple":
        return None
    values = tuple(_direct_ref_inner_callable_abi(child) for child in abi.children)
    return values if any(value is not None for value in values) else None


def _project_tuple_fields(
    abi: CallableStorageAbi | None, *, prefix: str
) -> dict[str, object]:
    direct = _tuple_direct_callable_abis(abi)
    list_elem = _tuple_list_elem_callable_abis(abi)
    tuple_elem = _tuple_tuple_elem_callable_abis(abi)
    dict_value = _tuple_dict_value_callable_abis(abi)
    ref_inner = _tuple_ref_inner_callable_abis(abi)
    fields: dict[str, object] = {}
    if direct is not None:
        fields[f"{prefix}_callable_abis"] = direct
    if list_elem is not None:
        fields[f"{prefix}_list_elem_callable_abis"] = list_elem
    if tuple_elem is not None:
        fields[f"{prefix}_tuple_elem_callable_abis"] = tuple_elem
    if dict_value is not None:
        fields[f"{prefix}_dict_value_callable_abis"] = dict_value
    if ref_inner is not None:
        fields[f"{prefix}_ref_inner_callable_abis"] = ref_inner
    return fields


def _project_ref_fields(
    abi: CallableStorageAbi | None, *, prefix: str
) -> dict[str, object]:
    direct = _direct_callable_abi(abi)
    fields: dict[str, object] = {}
    if direct is not None:
        fields[f"{prefix}_callable_abi"] = direct
    if abi is not None and abi.kind == "tuple":
        for key, value in _project_tuple_fields(
            abi, prefix=f"{prefix}_tuple_elem"
        ).items():
            fields[key] = value
    return fields


def _project_list_fields(
    abi: CallableStorageAbi | None, *, prefix: str
) -> dict[str, object]:
    fields: dict[str, object] = {}
    direct = _direct_callable_abi(abi)
    if direct is not None:
        fields[f"{prefix}_callable_abi"] = direct
    list_elem = _direct_list_elem_callable_abi(abi)
    if list_elem is not None:
        fields[f"{prefix}_list_elem_callable_abi"] = list_elem
    if abi is not None and abi.kind == "tuple":
        for key, value in _project_tuple_fields(
            abi, prefix=f"{prefix}_tuple_elem"
        ).items():
            fields[key] = value
    if abi is not None and abi.kind == "dict_value":
        for key, value in _project_value_fields(
            abi.child("dict_value"), prefix=f"{prefix}_dict_value"
        ).items():
            fields[key] = value
    if abi is not None and abi.kind == "ref":
        for key, value in _project_ref_fields(
            abi.child("ref"), prefix=f"{prefix}_ref_inner"
        ).items():
            fields[key] = value
    return fields


def _project_value_fields(
    abi: CallableStorageAbi | None, *, prefix: str
) -> dict[str, object]:
    fields: dict[str, object] = {}
    direct = _direct_callable_abi(abi)
    if direct is not None:
        fields[f"{prefix}_callable_abi"] = direct
    list_elem = _direct_list_elem_callable_abi(abi)
    if list_elem is not None:
        fields[f"{prefix}_list_elem_callable_abi"] = list_elem
    if abi is not None and abi.kind == "tuple":
        for key, value in _project_tuple_fields(
            abi, prefix=f"{prefix}_tuple_elem"
        ).items():
            fields[key] = value
    if abi is not None and abi.kind == "ref":
        for key, value in _project_ref_fields(
            abi.child("ref"), prefix=f"{prefix}_ref_inner"
        ).items():
            fields[key] = value
    return fields
