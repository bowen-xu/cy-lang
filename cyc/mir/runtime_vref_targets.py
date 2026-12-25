"""Runtime vref targets reachable from a storage type.

A ``vref[T]`` value dispatches through the runtime tables of ``T``. Lowering must know
every target a module can mention so those tables are emitted even when the mention is
only reachable through a field of a nested generic instantiation.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping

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

__all__: list[str] = ["RuntimeVrefTargetResolver", "runtime_vref_targets_of_type"]

ProtocolRuntimeKeyFn = Callable[[HirType | None], str | None]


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
        seen_classes: Names of the classes already expanded on the way to ``typ``. A
            class is never expanded twice on one path, which stops a recursive class.

    Returns:
        The names of the classes and protocols that are vref targets.
    """

    names: set[str] = set()
    # Every level that nests a generic class reaches its type argument again through
    # each field that stores it, so the same type is reached once per path. Each type
    # is visited once per set of classes already expanded instead.
    pending: list[tuple[HirType | None, frozenset[str]]] = [
        (typ, frozenset(seen_classes))
    ]
    # The value keeps the type alive, so that a later type cannot reuse its id.
    visited: dict[tuple[int, frozenset[str]], HirType] = {}
    while pending:
        current, expanded = pending.pop()
        if current is None or (id(current), expanded) in visited:
            continue
        visited[(id(current), expanded)] = current
        if isinstance(current, HirVrefType):
            inner = canonical_type(current.inner)
            if inner is None:
                continue
            if isinstance(inner, HirUnresolvedType):
                names.add(inner.name)
            elif isinstance(inner, HirConstrainedProtocolType):
                key = protocol_runtime_key(inner)
                if key is not None:
                    names.add(key)
            pending.append((inner, expanded))
        elif isinstance(
            current, (HirTypeObjectType, HirRefType, HirCrefType, HirArrayType)
        ):
            pending.append((current.inner, expanded))
        elif isinstance(current, HirTupleType):
            pending.extend((element, expanded) for element in current.elements)
        elif is_variant_family_type(current):
            pending.extend((member, expanded) for member in current.members)
        elif isinstance(current, HirFuncType):
            pending.append((current.return_type, expanded))
            pending.extend((param, expanded) for param in current.params)
        elif isinstance(current, HirUnresolvedType) and current.name not in expanded:
            cls = classes.get(current.name)
            if cls is None:
                continue
            next_seen = expanded | {cls.name}
            pending.extend((type_arg, next_seen) for type_arg in cls.generic_type_args)
            fields = cls.field_types or cls.direct_field_types
            pending.extend((field_type, next_seen) for field_type in fields.values())
    return frozenset(names)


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

    Attributes:
        classes: Class table every entry of this resolver was resolved against.
        protocol_runtime_key: Resolves constrained protocol types to table keys.
        canonical_type: Normalization applied to the referent of a ``vref`` type.
    """

    classes: Mapping[str, HirClass]
    protocol_runtime_key: ProtocolRuntimeKeyFn
    canonical_type: CanonicalTypeFn
    _targets: dict[tuple[object, ...], frozenset[str]]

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
            targets = runtime_vref_targets_of_type(
                typ,
                classes=self.classes,
                protocol_runtime_key=self.protocol_runtime_key,
                canonical_type=self.canonical_type,
            )
            self._targets[key] = targets
        return targets
