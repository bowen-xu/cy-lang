"""Define strongly typed metadata contracts for container cleanup fragments."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict, cast

from cyc.hir.nodes import HirType, HirUnresolvedType
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirOperand, MirVar

__all__: list[str] = [
    "HEAP_ITERATOR_STORAGE_NAMES",
    "HEAP_ITERATOR_TYPE_NAMES",
    "ContainerCleanupCallableProjection",
    "ContainerCleanupIteratorType",
    "ContainerCleanupMetadata",
    "ContainerFreeKeywordArguments",
    "OwnedArrayDestructorMetadata",
    "container_child_callable_storage_abi",
    "container_cleanup_callable_projection",
    "container_free_keyword_arguments",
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


_NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class ContainerCleanupMetadata(TypedDict, total=False):
    """Describe the fixed fields consumed by codegen from a MIR cleanup payload."""

    kind: CleanupContainerKind
    type: HirType
    may_unwind: bool
    active_unwind: bool
    callable_storage_abi: CallableStorageAbi
    elem_callable_abi: str
    elem_tuple_elem_callable_abis: tuple[str | None, ...]
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    elem_list_elem_callable_abi: str
    elem_dict_value_callable_abi: str
    elem_dict_value_list_elem_callable_abi: str
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...]
    elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    value_callable_abi: str
    value_list_elem_callable_abi: str
    value_tuple_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]


class ContainerFreeKeywordArguments(TypedDict):
    """Describe the full keyword arguments for ``_emit_container_free_value``."""

    may_unwind: bool
    callable_storage_abi: CallableStorageAbi | None
    elem_callable_abi: str | None
    elem_tuple_elem_callable_abis: tuple[str | None, ...] | None
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None
    elem_list_elem_callable_abi: str | None
    elem_dict_value_callable_abi: str | None
    elem_dict_value_list_elem_callable_abi: str | None
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None
    elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None
    elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None
    value_callable_abi: str | None
    value_list_elem_callable_abi: str | None
    value_tuple_elem_callable_abis: tuple[str | None, ...] | None
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None


class OwnedArrayDestructorMetadata(TypedDict):
    """Describe the fields passed by an owned array destructor to the array layout emitter."""

    array_type: HirType
    callable_storage_abi: CallableStorageAbi | None


class _ProjectedContainerCallableFields(TypedDict, total=False):
    """Describe the existing fixed-depth projection of the recursive callable ABI."""

    elem_callable_abi: str
    elem_list_elem_callable_abi: str
    elem_tuple_elem_callable_abis: tuple[str | None, ...]
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    elem_dict_value_callable_abi: str
    elem_dict_value_list_elem_callable_abi: str
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...]
    elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
    value_callable_abi: str
    value_list_elem_callable_abi: str
    value_tuple_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]


@dataclass(frozen=True, slots=True)
class ContainerCleanupCallableProjection:
    """Hold the fixed callable ABI projection used by container cleanup."""

    elem_callable_abi: str | None = None
    elem_list_elem_callable_abi: str | None = None
    elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None
    elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None
    elem_dict_value_callable_abi: str | None = None
    elem_dict_value_list_elem_callable_abi: str | None = None
    elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    elem_dict_value_tuple_elem_list_elem_callable_abis: (
        tuple[str | None, ...] | None
    ) = None
    elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = (
        None
    )
    elem_dict_value_tuple_elem_dict_value_callable_abis: (
        tuple[str | None, ...] | None
    ) = None
    value_callable_abi: str | None = None
    value_list_elem_callable_abi: str | None = None
    value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None
    value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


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


def container_free_keyword_arguments(
    metadata: ContainerCleanupMetadata,
) -> ContainerFreeKeywordArguments:
    """Return the full strongly typed keyword arguments for the container free emitter."""

    return ContainerFreeKeywordArguments(
        may_unwind=metadata.get("may_unwind", True),
        callable_storage_abi=metadata.get("callable_storage_abi"),
        elem_callable_abi=metadata.get("elem_callable_abi"),
        elem_tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
        elem_tuple_elem_list_elem_callable_abis=metadata.get(
            "elem_tuple_elem_list_elem_callable_abis"
        ),
        elem_tuple_elem_tuple_elem_callable_abis=metadata.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_tuple_elem_dict_value_callable_abis=metadata.get(
            "elem_tuple_elem_dict_value_callable_abis"
        ),
        elem_list_elem_callable_abi=metadata.get("elem_list_elem_callable_abi"),
        elem_dict_value_callable_abi=metadata.get("elem_dict_value_callable_abi"),
        elem_dict_value_list_elem_callable_abi=metadata.get(
            "elem_dict_value_list_elem_callable_abi"
        ),
        elem_dict_value_tuple_elem_callable_abis=metadata.get(
            "elem_dict_value_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_list_elem_callable_abis=metadata.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_tuple_elem_callable_abis=metadata.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_dict_value_callable_abis=metadata.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        ),
        value_callable_abi=metadata.get("value_callable_abi"),
        value_list_elem_callable_abi=metadata.get("value_list_elem_callable_abi"),
        value_tuple_elem_callable_abis=metadata.get("value_tuple_elem_callable_abis"),
        value_tuple_elem_list_elem_callable_abis=metadata.get(
            "value_tuple_elem_list_elem_callable_abis"
        ),
        value_tuple_elem_tuple_elem_callable_abis=metadata.get(
            "value_tuple_elem_tuple_elem_callable_abis"
        ),
        value_tuple_elem_dict_value_callable_abis=metadata.get(
            "value_tuple_elem_dict_value_callable_abis"
        ),
    )


def container_child_callable_storage_abi(
    abi: CallableStorageAbi | None,
    kind: CleanupContainerKind,
) -> CallableStorageAbi | None:
    """Return the recursive child ABI for the specified container runtime storage."""

    if abi is None:
        return None
    expected_kind = "dict_value" if kind == "dict" else kind
    return abi.child(expected_kind)


def container_cleanup_callable_projection(
    abi: CallableStorageAbi | None,
) -> ContainerCleanupCallableProjection:
    """Project a recursive container ABI into the existing fixed cleanup arguments."""

    projected = cast(
        _ProjectedContainerCallableFields,
        cast(object, project_callable_storage_fields_for_abi(abi)),
    )
    return ContainerCleanupCallableProjection(
        elem_callable_abi=projected.get("elem_callable_abi"),
        elem_list_elem_callable_abi=projected.get("elem_list_elem_callable_abi"),
        elem_tuple_elem_callable_abis=projected.get("elem_tuple_elem_callable_abis"),
        elem_tuple_elem_list_elem_callable_abis=projected.get(
            "elem_tuple_elem_list_elem_callable_abis"
        ),
        elem_tuple_elem_tuple_elem_callable_abis=projected.get(
            "elem_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_tuple_elem_dict_value_callable_abis=projected.get(
            "elem_tuple_elem_dict_value_callable_abis"
        ),
        elem_dict_value_callable_abi=projected.get("elem_dict_value_callable_abi"),
        elem_dict_value_list_elem_callable_abi=projected.get(
            "elem_dict_value_list_elem_callable_abi"
        ),
        elem_dict_value_tuple_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_list_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_list_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_tuple_elem_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_tuple_elem_callable_abis"
        ),
        elem_dict_value_tuple_elem_dict_value_callable_abis=projected.get(
            "elem_dict_value_tuple_elem_dict_value_callable_abis"
        ),
        value_callable_abi=projected.get("value_callable_abi"),
        value_list_elem_callable_abi=projected.get("value_list_elem_callable_abi"),
        value_tuple_elem_callable_abis=projected.get("value_tuple_elem_callable_abis"),
        value_tuple_elem_list_elem_callable_abis=projected.get(
            "value_tuple_elem_list_elem_callable_abis"
        ),
        value_tuple_elem_tuple_elem_callable_abis=projected.get(
            "value_tuple_elem_tuple_elem_callable_abis"
        ),
        value_tuple_elem_dict_value_callable_abis=projected.get(
            "value_tuple_elem_dict_value_callable_abis"
        ),
    )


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
