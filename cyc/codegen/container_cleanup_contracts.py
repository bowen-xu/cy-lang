"""Define strongly typed metadata contracts for container cleanup fragments."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict, cast

from cyc.hir.nodes import HirType, HirUnresolvedType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = [
    "HEAP_ITERATOR_STORAGE_NAMES",
    "HEAP_ITERATOR_TYPE_NAMES",
    "ContainerCleanupIteratorType",
    "ContainerCleanupMetadata",
    "OwnedArrayDestructorMetadata",
    "container_kind",
    "container_type",
    "is_heap_iterator_type",
    "iterator_type_layout",
    "mir_var_from_operand",
    "optional_container_cleanup_metadata",
    "required_cleanup_operand",
]

HEAP_ITERATOR_TYPE_NAMES: frozenset[str] = frozenset({
    "list.iterator",
    "dict.iterator",
    "set.iterator",
    "dict.values.iterator",
    "dict.items.iterator",
})
HEAP_ITERATOR_STORAGE_NAMES: frozenset[str] = frozenset(
    f"{name}.storage" for name in HEAP_ITERATOR_TYPE_NAMES
)


def is_heap_iterator_type(hir_type: HirType | None) -> bool:
    """Return whether the type is a heap-allocated, reference-counted saved iterator."""

    return isinstance(hir_type, HirUnresolvedType) and (
        hir_type.name in HEAP_ITERATOR_TYPE_NAMES
        or hir_type.name in HEAP_ITERATOR_STORAGE_NAMES
    )


class ContainerCleanupMetadata(TypedDict, total=False):
    """Describe the fixed fields consumed by codegen from a MIR cleanup payload."""

    kind: CleanupContainerKind
    type: HirType
    may_unwind: bool
    active_unwind: bool
    callable_storage_abi: CallableStorageAbi


class OwnedArrayDestructorMetadata(TypedDict):
    """Describe the fields passed by an owned array destructor to the array layout emitter."""

    array_type: HirType
    callable_storage_abi: CallableStorageAbi | None


@dataclass
class ContainerCleanupIteratorType(HirUnresolvedType):
    """Declare the complete HIR layout metadata required for iterator/view storage lowering."""

    inner: HirType | None = None
    key: HirType | None = None
    value: HirType | None = None


def optional_container_cleanup_metadata(raw: object) -> ContainerCleanupMetadata:
    """Narrow a MIR-compatible dictionary into container cleanup metadata."""

    if not isinstance(raw, dict):
        return ContainerCleanupMetadata()
    return cast(ContainerCleanupMetadata, cast(object, raw))


def required_cleanup_operand(operand: MirOperand | None) -> MirOperand:
    """Return the required MIR operand for a cleanup instruction."""

    if operand is None:
        raise TypeError("container cleanup requires an operand")
    return operand


def mir_var_from_operand(operand: MirOperand | None) -> MirVar | None:
    """Return the MIR variable carried by the ``var`` operand."""

    if operand is None or operand.kind != "var":
        return None
    value = operand.value
    if not isinstance(value, MirVar):
        raise TypeError("var operand must carry MirVar")
    return value


def container_kind(metadata: ContainerCleanupMetadata) -> CleanupContainerKind:
    """Return the required runtime kind from a container free payload."""

    kind = metadata.get("kind")
    if kind is None:
        raise TypeError("container cleanup metadata requires kind")
    return kind


def container_type(metadata: ContainerCleanupMetadata) -> HirType:
    """Return the required HIR storage type from a container free payload."""

    hir_type = metadata.get("type")
    if hir_type is None:
        raise TypeError("container cleanup metadata requires type")
    return hir_type


def iterator_type_layout(hir_type: HirType) -> ContainerCleanupIteratorType:
    """Narrow the iterator/view HIR type and copy producer-declared layout metadata."""

    if not isinstance(hir_type, HirUnresolvedType):
        raise TypeError(f"Unsupported iterator cleanup type: {hir_type}")
    if hir_type.name.startswith(("list.", "set.", "array.")):
        inner = hir_type.iterator_metadata.inner
        if inner is None:
            raise TypeError(f"{hir_type} is missing its iterator element type")
        return ContainerCleanupIteratorType(name=hir_type.name, inner=inner)
    if hir_type.name.startswith("dict."):
        if ".iterator" in hir_type.name:
            key = hir_type.iterator_metadata.key
            value = hir_type.iterator_metadata.value
        else:
            key = hir_type.dict_view_metadata.key
            value = hir_type.dict_view_metadata.value
        if key is None or value is None:
            raise TypeError(f"{hir_type} is missing its key/value type")
        return ContainerCleanupIteratorType(
            name=hir_type.name,
            key=key,
            value=value,
        )
    return ContainerCleanupIteratorType(name=hir_type.name)
