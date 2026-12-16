"""Define static IR and metadata contracts for container runtime fragments."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol, TypedDict, cast

from cyc.hir.nodes import HirArrayType, HirFunction, HirLiteral, HirType
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
    project_callable_storage_fields_for_abi,
)

__all__: list[str] = [
    "ContainerIRFunctionLike",
    "ContainerIRIntegerTypeLike",
    "ContainerIRPhiLike",
    "ContainerIRValueLike",
    "ContainerLifecycleCallableMetadata",
    "array_element_llvm_type",
    "array_element_storage_abi",
    "container_lifecycle_callable_metadata",
    "ir_integer_width",
    "ir_value_type",
    "optional_ir_pointer_pointee",
    "resolve_class_callback_overload",
    "resolved_array_size",
    "variant_member_callable_storage_abi",
    "variant_member_callable_storage_abis",
]


class ContainerIRValueLike(Protocol):
    """Declare the minimal backend value interface consumed by container runtime emitters."""

    type: object
    name: str


class ContainerIRFunctionLike(ContainerIRValueLike, Protocol):
    """Declare the backend interface for container runtime callback functions."""


class ContainerIRPhiLike(ContainerIRValueLike, Protocol):
    """Declare the backend interface for container runtime control-flow merge nodes."""

    def add_incoming(self, value: object, block: object) -> None:
        """Register a predecessor block and its value."""

        ...


class ContainerIRIntegerTypeLike(Protocol):
    """Declare the ABI width interface for an integer LLVM type."""

    width: int


class _ContainerIRPointerTypeLike(Protocol):
    """Declare optional pointee metadata propagated by a provider."""

    pointee: object


class _ArrayLLVMTypeLike(Protocol):
    """Declare element metadata on an LLVM array type handle."""

    element: object


class _ClassCallbackOverloadsLike(Protocol):
    """Declare the minimal overload interface used for class callback resolution."""

    def resolve(
        self,
        arg_types: list[HirType],
        kwargs: dict[str, HirType],
        *,
        resolve_type: Callable[[HirType], HirType],
        check_assignable: Callable[[HirType, HirType], None],
        skip_self: bool,
    ) -> HirFunction | None:
        """Resolve the callback overload matching the parameter types."""

        ...


class _ProjectedCallableStorageFields(TypedDict, total=False):
    """Describe the compatibility projection from recursive ABI to fixed cleanup parameters."""

    callable_abi: str
    tuple_elem_callable_abis: tuple[str | None, ...]
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
    tuple_elem_tuple_elem_callable_abis: tuple[
        tuple[str | None, ...] | None,
        ...,
    ]
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...]


@dataclass(frozen=True, slots=True)
class ContainerLifecycleCallableMetadata:
    """Store fixed callable metadata used by container lifecycle callbacks."""

    callable_abi: str | None = None
    tuple_elem_callable_abis: tuple[str | None, ...] | None = None
    tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None
    tuple_elem_tuple_elem_callable_abis: (
        tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None
    ) = None
    tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None


def ir_value_type(value: ContainerIRValueLike) -> object:
    """Return the LLVM type handle of a backend value."""

    return value.type


def ir_integer_width(typ: object) -> int:
    """Return the bit width already confirmed by the provider as an integer type."""

    return cast(ContainerIRIntegerTypeLike, typ).width


def optional_ir_pointer_pointee(typ: object) -> object | None:
    """Read optional Cy pointee metadata from an opaque pointer.

    Valid opaque pointers from a native provider signal unpropagated metadata
    via ``AttributeError``; callers continue using the resolved HIR layout.
    """

    try:
        return cast(_ContainerIRPointerTypeLike, typ).pointee
    except AttributeError:
        return None


def resolve_class_callback_overload(
    overloads: object,
    arg_types: list[HirType],
    check_assignable: Callable[[HirType, HirType], None],
) -> HirFunction | None:
    """Resolve a class callback overload and fix its zero-cost callback call shape."""

    resolver = cast(_ClassCallbackOverloadsLike, overloads)
    return resolver.resolve(
        arg_types,
        {},
        resolve_type=lambda typ: typ,
        check_assignable=check_assignable,
        skip_self=True,
    )


def container_lifecycle_callable_metadata(
    abi: CallableStorageAbi,
) -> ContainerLifecycleCallableMetadata:
    """Project a recursive callable ABI to fixed parameters for a cleanup callback."""

    projected = cast(
        _ProjectedCallableStorageFields,
        cast(object, project_callable_storage_fields_for_abi(abi)),
    )
    return ContainerLifecycleCallableMetadata(
        callable_abi=projected.get("callable_abi"),
        tuple_elem_callable_abis=projected.get("tuple_elem_callable_abis"),
        tuple_elem_list_elem_callable_abis=projected.get(
            "tuple_elem_list_elem_callable_abis"
        ),
        tuple_elem_tuple_elem_callable_abis=projected.get(
            "tuple_elem_tuple_elem_callable_abis"
        ),
        tuple_elem_dict_value_callable_abis=projected.get(
            "tuple_elem_dict_value_callable_abis"
        ),
    )


def variant_member_callable_storage_abis(
    abi: CallableStorageAbi | None,
) -> tuple[CallableStorageAbi | None, ...] | None:
    """Return the callable storage ABI for each variant-family member."""

    if abi is None or abi.kind != "variant":
        return None
    return abi.children_for("variant")


def variant_member_callable_storage_abi(
    member_abis: tuple[CallableStorageAbi | None, ...] | None,
    index: int,
) -> CallableStorageAbi | None:
    """Return the callable storage ABI for the specified variant member."""

    if member_abis is None or index < 0 or index >= len(member_abis):
        return None
    return member_abis[index]


def resolved_array_size(array_type: HirArrayType) -> int:
    """Return the concrete length of a fixed-size HIR array type."""

    size = array_type.size
    if isinstance(size, int):
        return size
    if isinstance(size, HirLiteral) and isinstance(size.value, int):
        return size.value
    raise TypeError(f"Cannot copy array value without concrete size: {array_type}")


def array_element_llvm_type(array_type: object) -> object:
    """Return the element LLVM type of a provider array type handle."""

    return cast(_ArrayLLVMTypeLike, array_type).element


def array_element_storage_abi(
    array_type: HirArrayType,
    storage_abi: CallableStorageAbi | None,
) -> CallableStorageAbi | None:
    """Return the element callable ABI of fixed-size array storage."""

    resolved_abi = storage_abi or clean_callable_storage_abi_for_type(array_type)
    return resolved_abi.child("array") if resolved_abi is not None else None
