"""定义 LLVM type codegen fragment 共享的静态协作契约。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, TypedDict, cast

from cyc.hir.nodes import (
    HirArrayType,
    HirLiteral,
    HirType,
    HirUnresolvedType,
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
    """声明 ABI size 计算需要的整数类型属性。"""

    width: int


class LLVMArrayTypeLike(Protocol):
    """声明 ABI size 计算需要的 array 类型属性。"""

    element: object
    count: int


class LLVMLiteralStructTypeLike(Protocol):
    """声明 ABI size 计算需要的 literal struct 属性。"""

    elements: tuple[object, ...]


class LLVMPointerTypeLike(Protocol):
    """声明 opaque pointer metadata 可用时暴露的 pointee 属性。"""

    @property
    def pointee(self) -> object:
        """返回 Cy provider 传播的 pointee metadata。"""

        ...


class LLVMValueLike(Protocol):
    """声明 callable code pointer 适配所需的 value 类型属性。"""

    @property
    def type(self) -> LLVMPointerTypeLike:
        """返回 value 的 LLVM 类型。"""

        ...


class TupleChildCallableMetadata(TypedDict):
    """描述 tuple child 已解析的 callable storage metadata。"""

    callable_storage_abi: CallableStorageAbi | None
    callable_abi: str | None
    list_elem_callable_abi: str | None
    tuple_elem_callable_abis: tuple[str | None, ...] | None
    dict_value_callable_abi: str | None
    ref_inner_callable_abi: str | None


type _ArraySizeMetadata = int | str | HirLiteral | None


class _ArrayIteratorTypeLike(Protocol):
    inner: HirType
    size: _ArraySizeMetadata


class _TupleIteratorTypeLike(Protocol):
    elements: list[HirType]


@dataclass(frozen=True, slots=True)
class ArrayIteratorLayout:
    """保存 array iterator lowering 已解析的元素类型与固定长度。"""

    element_type: HirType
    size: _ArraySizeMetadata


@dataclass(frozen=True, slots=True)
class TupleIteratorLayout:
    """保存 tuple iterator lowering 已解析的元素类型。"""

    element_types: tuple[HirType, ...]


def array_iterator_layout(hir_type: HirUnresolvedType) -> ArrayIteratorLayout:
    """读取语义/MIR 阶段写入 array iterator 类型的显式布局 metadata。"""

    iterator_type = cast(_ArrayIteratorTypeLike, cast(object, hir_type))
    return ArrayIteratorLayout(iterator_type.inner, iterator_type.size)


def tuple_iterator_layout(hir_type: HirUnresolvedType) -> TupleIteratorLayout:
    """读取语义/MIR 阶段写入 tuple iterator 类型的显式布局 metadata。"""

    iterator_type = cast(_TupleIteratorTypeLike, cast(object, hir_type))
    return TupleIteratorLayout(tuple(iterator_type.elements))


def concrete_array_size(hir_type: HirArrayType) -> int:
    """返回已经完成语义解析的固定 array 长度。"""

    size = cast(_ArraySizeMetadata, hir_type.size)
    if isinstance(size, HirLiteral):
        size = size.value
    if size == "..." or size is None:
        raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
    if not isinstance(size, int):
        raise TypeError(f"Cannot lower array type without integer size: {hir_type}")
    return size
