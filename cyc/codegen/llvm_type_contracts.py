"""Define static collaboration contracts shared by LLVM type codegen fragments."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypedDict, cast

from cyc.hir.nodes import (
    HirArrayIteratorType,
    HirArrayType,
    HirLiteral,
    HirTupleIteratorType,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = [
    "ArrayIteratorLayout",
    "LLVMArrayTypeLike",
    "LLVMIntegerTypeLike",
    "LLVMLiteralStructTypeLike",
    "LLVMPointerTypeLike",
    "LLVMValueLike",
    "TupleChildCallableMetadata",
    "TupleIteratorLayout",
    "array_iterator_layout",
    "concrete_array_size",
    "tuple_iterator_layout",
]


class LLVMIntegerTypeLike(Protocol):
    """Declare integer type properties required for ABI size calculation."""

    width: int


class LLVMArrayTypeLike(Protocol):
    """Declare array type properties required for ABI size calculation."""

    element: object
    count: int


class LLVMLiteralStructTypeLike(Protocol):
    """Declare literal struct properties required for ABI size calculation."""

    elements: tuple[object, ...]


class LLVMPointerTypeLike(Protocol):
    """Declare pointee properties exposed when opaque pointer metadata is available."""

    @property
    def pointee(self) -> object:
        """Return the pointee metadata propagated by the Cy provider."""

        ...


class LLVMValueLike(Protocol):
    """Declare value type properties required for callable code pointer adaptation."""

    @property
    def type(self) -> LLVMPointerTypeLike:
        """Return the LLVM type of the value."""

        ...


class TupleChildCallableMetadata(TypedDict):
    """Describe resolved callable storage metadata for a tuple child."""

    callable_storage_abi: CallableStorageAbi | None
    callable_abi: str | None
    ref_inner_callable_abi: str | None


type _ArraySizeMetadata = int | str | HirLiteral | None


@dataclass(frozen=True, slots=True)
class ArrayIteratorLayout:
    """Store the resolved element type and fixed length for array iterator lowering."""

    element_type: HirType
    size: int


@dataclass(frozen=True, slots=True)
class TupleIteratorLayout:
    """Store the resolved element types for tuple iterator lowering."""

    element_types: tuple[HirType, ...]


def array_iterator_layout(hir_type: HirArrayIteratorType) -> ArrayIteratorLayout:
    """Read explicit layout metadata carried by a built-in array iterator type."""

    return ArrayIteratorLayout(hir_type.inner, hir_type.array_size)


def tuple_iterator_layout(hir_type: HirTupleIteratorType) -> TupleIteratorLayout:
    """Read explicit layout metadata carried by a built-in tuple iterator type."""

    return TupleIteratorLayout(hir_type.elements)


def concrete_array_size(hir_type: HirArrayType) -> int:
    """Return the semantically resolved fixed array length."""

    size = cast(_ArraySizeMetadata, hir_type.size)
    if isinstance(size, HirLiteral):
        size = size.value
    if size == "..." or size is None:
        raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
    if not isinstance(size, int):
        raise TypeError(f"Cannot lower array type without integer size: {hir_type}")
    return size
