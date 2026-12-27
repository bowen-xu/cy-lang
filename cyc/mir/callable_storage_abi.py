"""Recursive metadata for clean callable storage ABI.

This module describes where callable values inside a storage type use the
zero-cost clean callable layout using orthogonal type constructors
(``callable``, ``ref``, ``array``, ``tuple``, ``variant``, and ``fields``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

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
from cyc.hir.type_identity import structural_type_key
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.class_walk_entries import ClassWalkEntries

__all__: list[str] = [
    "CallableStorageAbi",
    "CallableStorageAbiResolver",
    "CanonicalTypeFn",
    "clean_callable_storage_abi_for_type",
]


CanonicalTypeFn = Callable[[HirType | None], HirType | None]

# Structural identity of a type for the storage walk, paired with the cycle-guard path the
# entry was computed under.
type _AbiEntryKey = tuple[tuple[object, ...], frozenset[str]]
type _FieldTypes = tuple[tuple[str, HirType], ...]
# What a storage walk answers for one type: its ABI, every class the walk came to below it,
# and those of them it stopped at because they were on the path.
type _AbiAnswer = tuple[CallableStorageAbi | None, frozenset[str], frozenset[str]]

_NO_CLASSES: Final[frozenset[str]] = frozenset()
_NOTHING: Final[_AbiAnswer] = (None, _NO_CLASSES, _NO_CLASSES)


def _keep_type(typ: HirType | None) -> HirType | None:
    return typ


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


@dataclass(slots=True)
class _StorageWalkMemo:
    """What the storage walks that share it remember.

    Attributes:
        entries: The answer for each type walked, by its structure and the classes expanded
            on the path to it.
        field_types: The ordered field types of each class entered, by identity. They were
            read again every time a walk entered the class; they do not change while the
            class table of the walk does not.
        classes: The answer kept for each class entered, for the paths it holds on.
    """

    entries: dict[_AbiEntryKey, _AbiAnswer] = field(default_factory=dict)
    field_types: dict[int, _FieldTypes] = field(default_factory=dict)
    classes: ClassWalkEntries[CallableStorageAbi | None] = field(
        default_factory=ClassWalkEntries
    )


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


class CallableStorageAbiResolver:
    """Resolve the clean callable storage ABI of types against one class table.

    Lowering and codegen ask for the ABI of a type once per MIR value and once per
    LLVM type, and the plain walk restarts from the root every time. A value nested
    ``d`` container levels deep therefore costs ``O(d)`` per query, which made
    lowering quadratic in the nesting depth. This resolver computes each query once.

    An entry is keyed by the structure of the canonical type together with the
    cycle-guard path. Those are exactly the inputs the walk reads besides ``classes``
    and ``canonical_type``, which stay fixed for the lifetime of a resolver, so a
    reused entry is the same answer the plain walk would return. The same holds for
    the ordered field types of a class the walk enters.

    The walks of one resolver also share what they came to. Each class is entered
    once; the answer of that walk is kept and used on every later path that reaches
    none of the classes the walk came to, where the walk would stop nowhere it did
    not. A level of a nested instantiation is therefore not entered again for each
    level above it.

    Attributes:
        classes: Class table every entry of this resolver was resolved against.
        canonical_type: Normalization applied to a type before it is walked.
    """

    classes: Mapping[str, HirClass]
    canonical_type: CanonicalTypeFn
    _memo: _StorageWalkMemo

    def __init__(
        self,
        *,
        classes: Mapping[str, HirClass],
        canonical_type: CanonicalTypeFn | None = None,
    ) -> None:
        self.classes = classes
        self.canonical_type = canonical_type or _keep_type
        self._memo = _StorageWalkMemo()

    def for_type(self, typ: HirType | None) -> CallableStorageAbi | None:
        """Return the clean callable storage ABI of ``typ``, computing it at most once.

        Args:
            typ: Type to inspect; may be unresolved.

        Returns:
            The storage ABI node, or ``None`` when the type holds no clean callable.
        """

        return _resolve_clean_callable_storage_abi(
            typ,
            canonical_type=self.canonical_type,
            classes=self.classes,
            seen_classes=frozenset(),
            memo=self._memo,
        )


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

    Every call starts with an empty memo. Code that resolves many types against one
    class table should keep a ``CallableStorageAbiResolver`` instead, so repeated
    queries, shared sub-types and the field types of a class are not walked again.

    Args:
        typ: Type to inspect; may be unresolved.
        canonical_type: Normalization applied to each visited type; identity by default.
        classes: Class table used to resolve nominal types; they hold no clean
            callable when omitted.
        seen_classes: Classes already expanded on the path to ``typ``.

    Returns:
        The storage ABI node, or ``None`` when the type holds no clean callable.
    """

    return _resolve_clean_callable_storage_abi(
        typ,
        canonical_type=canonical_type or _keep_type,
        classes=classes,
        seen_classes=seen_classes,
        memo=_StorageWalkMemo(),
    )


def _resolve_clean_callable_storage_abi(
    typ: HirType | None,
    *,
    canonical_type: CanonicalTypeFn,
    classes: Mapping[str, HirClass] | None,
    seen_classes: frozenset[str],
    memo: _StorageWalkMemo,
) -> CallableStorageAbi | None:
    """Return the ABI of a type, walking it once per type and guard path."""

    return _ask_clean_callable_storage_abi(
        typ,
        canonical_type=canonical_type,
        classes=classes,
        seen_classes=seen_classes,
        memo=memo,
    )[0]


def _ask_clean_callable_storage_abi(
    typ: HirType | None,
    *,
    canonical_type: CanonicalTypeFn,
    classes: Mapping[str, HirClass] | None,
    seen_classes: frozenset[str],
    memo: _StorageWalkMemo,
) -> _AbiAnswer:
    """Memoized entry point of the storage walk; one entry per type and guard path."""

    typ = canonical_type(typ)
    while isinstance(typ, HirConstType):
        typ = canonical_type(typ.inner)
    key = (structural_type_key(typ), seen_classes)
    answer = memo.entries.get(key)
    if answer is None:
        answer = _walk_clean_callable_storage_abi(
            typ,
            canonical_type=canonical_type,
            classes=classes,
            seen_classes=seen_classes,
            memo=memo,
        )
        memo.entries[key] = answer
    return answer


def _class_field_types_once(
    cls: HirClass,
    classes: Mapping[str, HirClass],
    field_types: dict[int, _FieldTypes],
) -> _FieldTypes:
    """Return the ordered field types of a class, reading them once for the walks of a memo."""

    known = field_types.get(id(cls))
    if known is None:
        known = tuple(_class_field_types(cls, classes))
        field_types[id(cls)] = known
    return known


def _below(children: Sequence[_AbiAnswer]) -> tuple[frozenset[str], frozenset[str]]:
    """Return the classes the walks of ``children`` came to, and those they stopped at."""

    reached: set[str] = set()
    blocked: set[str] = set()
    for _, child_reached, child_blocked in children:
        reached |= child_reached
        blocked |= child_blocked
    return frozenset(reached), frozenset(blocked)


def _storage_members(
    build: Callable[[tuple[CallableStorageAbi | None, ...]], CallableStorageAbi],
    children: Sequence[_AbiAnswer],
) -> _AbiAnswer:
    """Return the answer for a tuple or variant, which holds the ABI of each member."""

    abis = tuple(child[0] for child in children)
    reached, blocked = _below(children)
    return (
        (build(abis) if any(abi is not None for abi in abis) else None),
        reached,
        blocked,
    )


def _walk_clean_callable_storage_abi(
    typ: HirType | None,
    *,
    canonical_type: CanonicalTypeFn,
    classes: Mapping[str, HirClass] | None,
    seen_classes: frozenset[str],
    memo: _StorageWalkMemo,
) -> _AbiAnswer:
    """Build the ABI node of one canonical, ``const``-stripped type.

    Returns:
        The ABI, the classes the walk came to below the type, and those of them it stopped
        at because they were on the path.
    """

    def child(inner: HirType | None) -> _AbiAnswer:
        return _ask_clean_callable_storage_abi(
            inner,
            canonical_type=canonical_type,
            classes=classes,
            seen_classes=seen_classes,
            memo=memo,
        )

    if isinstance(typ, HirFuncType):
        return CallableStorageAbi.callable(), _NO_CLASSES, _NO_CLASSES
    if isinstance(typ, (HirPtrType, HirRefType, HirCrefType)):
        abi, reached, blocked = child(typ.inner)
        return (
            (CallableStorageAbi.ref(abi) if abi is not None else None),
            reached,
            blocked,
        )
    if isinstance(typ, HirArrayType):
        abi, reached, blocked = child(typ.inner)
        return (
            (CallableStorageAbi.array(abi) if abi is not None else None),
            reached,
            blocked,
        )
    if isinstance(typ, HirTupleType):
        return _storage_members(
            CallableStorageAbi.tuple, [child(element) for element in typ.elements]
        )
    if is_variant_family_type(typ):
        return _storage_members(
            CallableStorageAbi.variant, [child(member) for member in typ.members]
        )
    if isinstance(typ, HirUnresolvedType) and classes is not None:
        cls = classes.get(typ.name)
        if cls is None:
            return _NOTHING
        if cls.name in seen_classes:
            return None, frozenset({cls.name}), frozenset({cls.name})
        kept = memo.classes.answer(cls.name, seen_classes)
        if kept is not None:
            # The kept walk came to no class of this path, so this walk would stop
            # nowhere it did not.
            return kept[0], kept[1], _NO_CLASSES
        return _walk_storage_class(
            cls,
            canonical_type=canonical_type,
            classes=classes,
            seen_classes=seen_classes,
            memo=memo,
        )
    return _NOTHING


def _walk_storage_class(
    cls: HirClass,
    *,
    canonical_type: CanonicalTypeFn,
    classes: Mapping[str, HirClass],
    seen_classes: frozenset[str],
    memo: _StorageWalkMemo,
) -> _AbiAnswer:
    """Walk the fields of a class that is not on the path, and keep the answer for other paths."""

    entered = seen_classes | {cls.name}
    field_entries: list[tuple[str, CallableStorageAbi]] = []
    fields: list[_AbiAnswer] = []
    for field_name, field_type in _class_field_types_once(
        cls, classes, memo.field_types
    ):
        answer = _ask_clean_callable_storage_abi(
            field_type,
            canonical_type=canonical_type,
            classes=classes,
            seen_classes=entered,
            memo=memo,
        )
        field_abi = answer[0]
        fields.append(answer)
        if field_abi is not None:
            field_entries.append((field_name, field_abi))
    reached, blocked = _below(fields)
    answer = (
        CallableStorageAbi.fields(field_entries) if field_entries else None,
        reached | {cls.name},
        blocked,
    )
    memo.classes.keep(cls.name, answer[0], answer[1], answer[2], seen_classes)
    return answer
