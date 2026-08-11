"""定义 LLVM type codegen fragment 共享的静态协作契约。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol, TypedDict, cast

from cyc.hir.nodes import (
    HirArrayType,
    HirFuncType,
    HirLiteral,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = [
    "ArrayIteratorLayout",
    "LLVMArrayTypeLike",
    "LLVMIntegerTypeLike",
    "LLVMLiteralStructTypeLike",
    "LLVMPointerTypeLike",
    "LLVMTypeCodegenContext",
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

    iterator_type = cast(_ArrayIteratorTypeLike, hir_type)
    return ArrayIteratorLayout(iterator_type.inner, iterator_type.size)


def tuple_iterator_layout(hir_type: HirUnresolvedType) -> TupleIteratorLayout:
    """读取语义/MIR 阶段写入 tuple iterator 类型的显式布局 metadata。"""

    iterator_type = cast(_TupleIteratorTypeLike, hir_type)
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


class LLVMTypeCodegenContext(Protocol):
    """声明 type codegen fragments 依赖的 host capability，不参与运行时 MRO。"""

    _int64: object
    _int32: object
    _int16: object
    _int8: object
    _int1: object
    _float: object
    _double: object
    _void: object
    _str_type: object
    _vref_type: object
    _type_object_owned_result_type: object
    _class_types: dict[str, object]

    def _struct_type(self, element_types: Iterable[object]) -> object: ...

    def _ptr_to(self, typ: object) -> object: ...

    def _array_type(self, element_type: object, count: int) -> object: ...

    def _fn_type(
        self,
        ret_type: object,
        arg_types: Iterable[object] = (),
    ) -> object: ...

    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
        builder: object | None = None,
    ) -> object: ...

    def _is_void_type(self, llvm_type: object) -> bool: ...

    def _is_int_type(self, llvm_type: object) -> bool: ...

    def _is_float32_type(self, llvm_type: object) -> bool: ...

    def _is_float64_type(self, llvm_type: object) -> bool: ...

    def _is_function_type(self, llvm_type: object) -> bool: ...

    def _is_pointer_type(self, llvm_type: object) -> bool: ...

    def _is_array_type(self, llvm_type: object) -> bool: ...

    def _is_literal_struct_type(self, llvm_type: object) -> bool: ...

    def _llvm_type(self, hir_type: HirType | None) -> object: ...

    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
    ) -> object: ...

    def _llvm_variant_type(
        self,
        hir_type: HirVariantType | HirUnionType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> object: ...

    def _llvm_slice_type(self) -> object: ...

    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...

    def _llvm_legacy_callable_type(self, hir_type: HirFuncType) -> object: ...

    def _llvm_clean_signature_type(self, hir_type: HirType | None) -> object: ...

    def _llvm_legacy_signature_type(self, hir_type: HirType | None) -> object: ...

    def _llvm_legacy_variant_type(
        self,
        hir_type: HirVariantType | HirUnionType,
    ) -> object: ...

    def _llvm_legacy_exception_state_type(self) -> object: ...

    def _llvm_legacy_exception_state_param_type(self) -> object: ...

    def _llvm_legacy_callable_function_type(
        self,
        hir_type: HirFuncType,
    ) -> object: ...

    def _llvm_clean_function_type(self, hir_type: HirFuncType) -> object: ...

    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...

    def _abi_sizeof(self, typ: object) -> int: ...

    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...

    def _callable_value_uses_clean_abi(self, value: MirVar | None) -> bool: ...

    def _reject_legacy_callable_value_generation(self, context: str) -> None: ...

    def _zero_constant_for_type(self, hir_type: HirType | None) -> object: ...
