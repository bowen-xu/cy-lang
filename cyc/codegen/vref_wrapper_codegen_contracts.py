"""Define witness slot and provider IR contracts for vref wrapper lowering."""

from __future__ import annotations

from typing import Protocol, cast

from cyc import vref_abi
from cyc.hir.nodes import HirParam, HirType

__all__: list[str] = [
    "VrefIRFunctionLike",
    "VrefIRValueLike",
    "VrefInterfaceSlotKey",
    "ir_literal_struct_element_types",
    "ir_pointer_pointee_type",
    "ir_value_type",
    "vref_parameter_declared_type",
    "vref_unimplemented_symbol",
    "vref_wrapper_symbol",
]

type VrefInterfaceSlotKey = tuple[str, str, tuple[str, ...], str]


class VrefIRValueLike(Protocol):
    """Declare the minimal backend value interface consumed by the vref wrapper emitter."""

    type: object
    name: str


class VrefIRFunctionLike(VrefIRValueLike, Protocol):
    """Declare a cacheable and callable backend function value."""


class _VrefIRLiteralStructTypeLike(Protocol):
    """Declare the literal struct element type read by tuple ABI conversion."""

    elements: tuple[object, ...]


class _VrefIRPointerTypeLike(Protocol):
    """Declare the pointee type read by non-opaque class pointer conversion."""

    pointee: object


class _VrefWrapperSymbolBuilder(Protocol):
    """Declare the type boundary for the shared vref ABI wrapper symbol builder."""

    def __call__(
        self,
        *,
        actual_name: str,
        owner_name: str,
        method_name: str,
        clean: bool,
        slot_key: VrefInterfaceSlotKey | None,
    ) -> str: ...


class _VrefUnimplementedSymbolBuilder(Protocol):
    """Declare the type boundary for the shared vref ABI missing-witness symbol builder."""

    def __call__(
        self,
        *,
        actual_name: str,
        owner_name: str,
        source_name: str,
        method_name: str,
        clean: bool,
        slot_key: VrefInterfaceSlotKey | None,
    ) -> str: ...


def ir_value_type(value: VrefIRValueLike) -> object:
    """Return the LLVM type handle of a backend value."""

    return value.type


def ir_literal_struct_element_types(typ: object) -> tuple[object, ...]:
    """Return the element types verified by the provider as a literal struct."""

    return cast(_VrefIRLiteralStructTypeLike, typ).elements


def ir_pointer_pointee_type(typ: object) -> object:
    """Return the pointee type verified by the provider as a pointer."""

    return cast(_VrefIRPointerTypeLike, typ).pointee


def vref_parameter_declared_type(parameter: HirParam) -> HirType | None:
    """Return the declared or resolved type of a vref interface parameter."""

    return parameter.type_annotation or parameter.resolved_type


def vref_wrapper_symbol(
    *,
    actual_name: str,
    owner_name: str,
    method_name: str,
    clean: bool,
    slot_key: VrefInterfaceSlotKey | None,
) -> str:
    """Build an overload-safe vref clean wrapper ABI symbol."""

    builder = cast(
        _VrefWrapperSymbolBuilder,
        cast(object, vref_abi.vref_wrapper_symbol),
    )
    return builder(
        actual_name=actual_name,
        owner_name=owner_name,
        method_name=method_name,
        clean=clean,
        slot_key=slot_key,
    )


def vref_unimplemented_symbol(
    *,
    actual_name: str,
    owner_name: str,
    source_name: str,
    method_name: str,
    clean: bool,
    slot_key: VrefInterfaceSlotKey | None,
) -> str:
    """Build an overload-safe missing vref witness ABI symbol."""

    builder = cast(
        _VrefUnimplementedSymbolBuilder,
        cast(object, vref_abi.vref_unimplemented_symbol),
    )
    return builder(
        actual_name=actual_name,
        owner_name=owner_name,
        source_name=source_name,
        method_name=method_name,
        clean=clean,
        slot_key=slot_key,
    )
