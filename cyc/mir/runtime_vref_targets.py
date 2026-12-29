"""Runtime vref targets reachable from a storage type.

A ``vref[T]`` value dispatches through the runtime tables of ``T``. Lowering must know
every target a module can mention so those tables are emitted even when the mention is
only reachable through a field of a nested generic instantiation.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field

from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirConstrainedProtocolType,
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.hir.type_identity import structural_type_key
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CanonicalTypeFn
from cyc.mir.walk_class_entries import ClassWalkEntries

__all__: list[str] = ["RuntimeVrefTargetResolver", "runtime_vref_targets_of_type"]

ProtocolRuntimeKeyFn = Callable[[HirType | None], str | None]

# What a walk answers for one type: the targets it mentions, every class the walk came to
# below it, and those of them it stopped at because they were on the path.
type _VrefAnswer = tuple[frozenset[str], frozenset[str], frozenset[str]]
# A part of a type to walk, and the classes already entered on the way to it.
type _VrefPart = tuple[HirType | None, frozenset[str]]
type _VrefKey = tuple[int, frozenset[str]]


def runtime_vref_targets_of_type(
    typ: HirType,
    *,
    classes: Mapping[str, HirClass],
    protocol_runtime_key: ProtocolRuntimeKeyFn,
    canonical_type: CanonicalTypeFn,
    seen_classes: Collection[str] = (),
) -> frozenset[str]:
    """Return the vref targets a type mentions, directly or through what it contains.

    Args:
        typ: Canonical type to inspect.
        classes: Class table used to descend into nominal types.
        protocol_runtime_key: Resolves a constrained protocol type to its table key.
        canonical_type: Normalization applied to the referent of a ``vref`` type.
        seen_classes: Names of the classes already expanded on the path to ``typ``. A
            class is never expanded twice on one path, which stops a recursive class.

    Returns:
        The names of the classes and protocols that are vref targets.
    """

    walk = _VrefWalk(
        classes=classes,
        protocol_runtime_key=protocol_runtime_key,
        canonical_type=canonical_type,
    )
    return walk.targets_of(typ, frozenset(seen_classes))[0]


class RuntimeVrefTargetResolver:
    """Resolve and memoize the vref targets of types against one class table.

    Module preparation asks for the targets of every declared type and of the
    resolved type of every expression, and the plain walk explores a nested generic
    instantiation from the root each time. A program nested ``d`` container levels
    deep therefore pays one full walk per expression. This resolver walks each
    distinct type once.

    An entry is keyed by the structure of the type. Together with ``classes``,
    ``protocol_runtime_key``, and ``canonical_type``, which stay fixed for the
    lifetime of a resolver, that is everything the walk reads, so a reused entry is
    the answer the plain walk would return.

    The walks of one resolver also share what they came to. Each type is walked once
    per set of classes already entered, and a class is entered once: the answer of
    that walk is used again on every path that reaches none of the classes the walk
    came to. A level of a nested instantiation is therefore not walked again for
    each level above it, which made lowering grow faster than linearly with the
    depth.

    Attributes:
        classes: Class table every entry of this resolver was resolved against.
        protocol_runtime_key: Resolves constrained protocol types to table keys.
        canonical_type: Normalization applied to the referent of a ``vref`` type.
    """

    classes: Mapping[str, HirClass]
    protocol_runtime_key: ProtocolRuntimeKeyFn
    canonical_type: CanonicalTypeFn
    _targets: dict[tuple[object, ...], frozenset[str]]
    _walk: _VrefWalk

    def __init__(
        self,
        *,
        classes: Mapping[str, HirClass],
        protocol_runtime_key: ProtocolRuntimeKeyFn,
        canonical_type: CanonicalTypeFn,
    ) -> None:
        self.classes = classes
        self.protocol_runtime_key = protocol_runtime_key
        self.canonical_type = canonical_type
        self._targets = {}
        self._walk = _VrefWalk(
            classes=classes,
            protocol_runtime_key=protocol_runtime_key,
            canonical_type=canonical_type,
        )

    def for_type(self, typ: HirType) -> frozenset[str]:
        """Return the vref targets ``typ`` mentions, computing them at most once.

        Args:
            typ: Canonical type to inspect.

        Returns:
            The names of the classes and protocols that are vref targets.
        """

        key = structural_type_key(typ)
        targets = self._targets.get(key)
        if targets is None:
            targets = self._walk.targets_of(typ, frozenset())[0]
            self._targets[key] = targets
        return targets


def _vref_class_parts(cls: HirClass, entered: frozenset[str]) -> list[_VrefPart]:
    """Return the type arguments and field types of a class that was entered."""

    fields = cls.field_types or cls.direct_field_types
    parts: list[_VrefPart] = [(type_arg, entered) for type_arg in cls.generic_type_args]
    parts.extend((field_type, entered) for field_type in fields.values())
    return parts


@dataclass(slots=True)
class _VrefEntry:
    """A type that was walked on a path, and the answer of that walk.

    The entry holds the type, which keeps its id taken while the entry lives.
    """

    typ: HirType
    answer: _VrefAnswer


@dataclass(slots=True)
class _VrefFrame:
    """One walked type, open until each of its parts has been walked.

    Attributes:
        typ: The type.
        path: Classes already entered on the way to it.
        key: Identity of the type and the path, under which the walk remembers it.
        parts: The types inside it that are not walked yet.
        names: The vref targets it mentions.
        reached: The classes the walk came to below it.
        blocked: Those it stopped at because they were on the path.
        class_name: Name of the class it entered, if it entered one.
    """

    typ: HirType
    path: frozenset[str]
    key: _VrefKey
    parts: list[_VrefPart] = field(default_factory=list)
    names: set[str] = field(default_factory=set)
    reached: set[str] = field(default_factory=set)
    blocked: set[str] = field(default_factory=set)
    class_name: str | None = None

    def take(self, answer: _VrefAnswer) -> None:
        """Add what the walk of one part of the type came up with."""

        self.names |= answer[0]
        self.reached |= answer[1]
        self.blocked |= answer[2]

    def answer(self) -> _VrefAnswer:
        """Return what the walk came up with for the type."""

        return frozenset(self.names), frozenset(self.reached), frozenset(self.blocked)


@dataclass(slots=True)
class _VrefWalk:
    """The vref target walks over one class table, and what they remember.

    Attributes:
        classes: Class table used to descend into nominal types.
        protocol_runtime_key: Resolves constrained protocol types to table keys.
        canonical_type: Normalization applied to the referent of a ``vref`` type.
        answers: The answer for each type walked, by identity and by the classes already
            entered on the way to it.
        open: The types being walked. A part of such a type does not reach it again.
        kept: The answer kept for each class entered, for the paths it holds on.
    """

    classes: Mapping[str, HirClass]
    protocol_runtime_key: ProtocolRuntimeKeyFn
    canonical_type: CanonicalTypeFn
    answers: dict[_VrefKey, _VrefEntry] = field(default_factory=dict)
    open: set[_VrefKey] = field(default_factory=set)
    kept: ClassWalkEntries[frozenset[str]] = field(default_factory=ClassWalkEntries)

    def targets_of(self, typ: HirType, path: frozenset[str]) -> _VrefAnswer:
        """Walk a type once per path, and return its answer with what the walk came to.

        Args:
            typ: Type to inspect.
            path: Classes already entered on the way to it.

        Returns:
            The targets the type mentions, every class the walk came to below it, and
            those of them it stopped at because they were on the path.
        """

        # Every level that nests a generic class reaches its type argument again
        # through each field that stores it, so the same type is reached once per path.
        # Each type is walked once per set of classes already entered instead.
        root_key = (id(typ), path)
        known = self.answers.get(root_key)
        if known is not None:
            return known.answer
        root = self._start(typ, path)
        # The walk keeps one frame per nesting level on a list, not on the interpreter
        # stack, so a deeply nested type is not walked recursively.
        stack = [root]
        try:
            self.open.add(root.key)
            while True:
                frame = stack[-1]
                if frame.parts:
                    part, part_path = frame.parts.pop()
                    if part is not None:
                        part_key = (id(part), part_path)
                        entry = self.answers.get(part_key)
                        if entry is not None:
                            frame.take(entry.answer)
                        elif part_key not in self.open:
                            opened = self._start(part, part_path)
                            self.open.add(part_key)
                            stack.append(opened)
                    continue
                answer = frame.answer()
                self.answers[frame.key] = _VrefEntry(frame.typ, answer)
                self.open.discard(frame.key)
                if frame.class_name is not None:
                    self.kept.keep(
                        frame.class_name, answer[0], answer[1], answer[2], frame.path
                    )
                del stack[-1]
                if not stack:
                    return answer
                stack[-1].take(answer)
        finally:
            # Only a finished walk is remembered. One that an exception leaves behind is
            # not, and its frames stop being open.
            for frame in stack:
                self.open.discard(frame.key)

    def _start(self, typ: HirType, path: frozenset[str]) -> _VrefFrame:
        """Start the walk of a type: what it mentions, and the parts of it left to walk."""

        frame = _VrefFrame(typ, path, (id(typ), path))
        if isinstance(typ, HirVrefType):
            inner = self.canonical_type(typ.inner)
            if inner is None:
                return frame
            if isinstance(inner, HirUnresolvedType):
                frame.names.add(inner.name)
            elif isinstance(inner, HirConstrainedProtocolType):
                key = self.protocol_runtime_key(inner)
                if key is not None:
                    frame.names.add(key)
            frame.parts.append((inner, path))
        elif isinstance(
            typ, (HirTypeObjectType, HirRefType, HirCrefType, HirArrayType)
        ):
            frame.parts.append((typ.inner, path))
        elif isinstance(typ, HirTupleType):
            frame.parts.extend((element, path) for element in typ.elements)
        elif is_variant_family_type(typ):
            frame.parts.extend((member, path) for member in typ.members)
        elif isinstance(typ, HirFuncType):
            frame.parts.append((typ.return_type, path))
            frame.parts.extend((param, path) for param in typ.params)
        elif isinstance(typ, HirUnresolvedType):
            if typ.name in path:
                frame.reached.add(typ.name)
                frame.blocked.add(typ.name)
                return frame
            cls = self.classes.get(typ.name)
            if cls is None:
                return frame
            kept = self.kept.answer(typ.name, path)
            if kept is not None:
                # The kept walk came to no class of this path, so this walk would
                # stop nowhere the kept one did not.
                frame.names.update(kept[0])
                frame.reached |= kept[1]
                return frame
            frame.class_name = typ.name
            frame.reached.update((typ.name, cls.name))
            frame.parts.extend(_vref_class_parts(cls, path | {cls.name}))
        return frame
