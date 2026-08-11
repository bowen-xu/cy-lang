"""将 HIR 类型映射为稳定的 LLVM/native provider layout。"""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.llvm_type_contracts import (
    LLVMArrayTypeLike,
    LLVMIntegerTypeLike,
    LLVMLiteralStructTypeLike,
    array_iterator_layout,
    concrete_array_size,
    tuple_iterator_layout,
)
from cyc.codegen.llvm_type_host import LLVMTypeCodegenHost
from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.exception_abi import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_OBJECT_TYPE_NAME,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_RECORD_TYPE_NAME,
)

__all__: list[str] = ["LLVMTypeCodegenGeneralTypeMappingMixin"]


class LLVMTypeCodegenGeneralTypeMappingMixin(LLVMTypeCodegenHost):
    """维护 HIR 类型到 LLVM provider 类型的 ABI 映射。"""

    @override
    def _llvm_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
    ) -> object:
        """按照 Cy ABI 将 HIR 类型映射为当前 provider 的 LLVM 类型。"""

        if hir_type is None:
            return self._int64
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name == "__cy_type_object_owned_result"
        ):
            return self._type_object_owned_result_type
        if isinstance(hir_type, HirPrimitiveType):
            kind = hir_type.kind
            if kind in (PrimitiveKind.INT64, PrimitiveKind.UINT64):
                return self._int64
            if kind in (PrimitiveKind.INT32, PrimitiveKind.UINT32):
                return self._int32
            if kind in (PrimitiveKind.INT16, PrimitiveKind.UINT16):
                return self._int16
            if kind in (PrimitiveKind.INT8, PrimitiveKind.UINT8):
                return self._int8
            if kind == PrimitiveKind.BOOL:
                return self._int1
            if kind == PrimitiveKind.FLOAT32:
                return self._float
            if kind == PrimitiveKind.FLOAT64:
                return self._double
            if kind == PrimitiveKind.STR:
                return self._str_type
            if kind == PrimitiveKind.NONETYPE:
                return self._void
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner = self._llvm_type(hir_type.inner)
            if self._is_void_type(inner):
                inner = self._int8
            return self._ptr_to(inner)
        if isinstance(hir_type, HirUrefType):
            return self._ptr_to(self._int8)
        if isinstance(hir_type, HirVrefType):
            return self._vref_type
        if isinstance(hir_type, HirListType):
            return self._ptr_to(self._int8)
        if isinstance(hir_type, (HirDictType, HirSetType)):
            return self._ptr_to(self._int8)
        if isinstance(hir_type, HirConstType):
            return self._llvm_type(hir_type.inner)
        if isinstance(hir_type, HirTypeObjectType):
            return self._int64
        if isinstance(hir_type, HirFuncType):
            raise TypeError(
                "callable type requires explicit callable ABI; "
                + "use _llvm_clean_callable_type(...) or _llvm_legacy_callable_type(...)"
            )
        if isinstance(hir_type, HirTupleType):
            return self._llvm_tuple_type_for_abi(hir_type)
        if is_variant_family_type(hir_type):
            variant_type = cast(HirVariantType | HirUnionType, hir_type)
            return self._llvm_variant_type(variant_type)
        if isinstance(hir_type, HirArrayType):
            return self._array_type(
                self._llvm_type(hir_type.inner),
                concrete_array_size(hir_type),
            )
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "slice":
            return self._llvm_slice_type()
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name == "list.iterator.storage"
        ):
            return self._struct_type(
                [self._ptr_to(self._int8), self._int64, self._int64]
            )
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "list.iterator":
            storage_type = self._struct_type(
                [self._ptr_to(self._int8), self._int64, self._int64]
            )
            return self._ptr_to(storage_type)
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name == "array.iterator.storage"
        ):
            layout = array_iterator_layout(hir_type)
            array_type = HirArrayType(inner=layout.element_type, size=layout.size)
            return self._struct_type(
                [self._ptr_to(self._llvm_type(array_type)), self._int64]
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name == "array.iterator"
        ):
            layout = array_iterator_layout(hir_type)
            array_type = HirArrayType(inner=layout.element_type, size=layout.size)
            storage_type = self._struct_type(
                [self._ptr_to(self._llvm_type(array_type)), self._int64]
            )
            return self._ptr_to(storage_type)
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {
            "dict.iterator.storage",
            "set.iterator.storage",
        }:
            return self._struct_type(
                [self._ptr_to(self._int8), self._int64, self._int64]
            )
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "dict.iterator":
            storage_type = self._struct_type(
                [self._ptr_to(self._int8), self._int64, self._int64]
            )
            return self._ptr_to(storage_type)
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "set.iterator":
            storage_type = self._struct_type(
                [self._ptr_to(self._int8), self._int64, self._int64]
            )
            return self._ptr_to(storage_type)
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {
            "dict.values.iterator.storage",
            "dict.items.iterator.storage",
        }:
            return self._struct_type(
                [self._ptr_to(self._int8), self._int64, self._int64]
            )
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {
            "dict.values.iterator",
            "dict.items.iterator",
        }:
            storage_type = self._struct_type(
                [self._ptr_to(self._int8), self._int64, self._int64]
            )
            return self._ptr_to(storage_type)
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {
            "dict.values.view.storage",
            "dict.items.view.storage",
        }:
            return self._struct_type([self._ptr_to(self._int8), self._int64])
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name == EXCEPTION_OBJECT_TYPE_NAME
        ):
            return self._struct_type(
                [self._llvm_type(field.type) for field in EXCEPTION_OBJECT_FIELDS]
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name == EXCEPTION_RECORD_TYPE_NAME
        ):
            return self._struct_type(
                [self._llvm_type(field.type) for field in EXCEPTION_RECORD_FIELDS]
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name == "tuple.iterator.storage"
        ):
            layout = tuple_iterator_layout(hir_type)
            tuple_type = HirTupleType(elements=list(layout.element_types))
            return self._struct_type(
                [self._ptr_to(self._llvm_type(tuple_type)), self._int64]
            )
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name == "tuple.iterator"
        ):
            layout = tuple_iterator_layout(hir_type)
            tuple_type = HirTupleType(elements=list(layout.element_types))
            storage_type = self._struct_type(
                [self._ptr_to(self._llvm_type(tuple_type)), self._int64]
            )
            return self._ptr_to(storage_type)
        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
        ):
            return self._class_types[hir_type.name]
        return self._int64

    @override
    def _abi_sizeof(self: LLVMTypeCodegenHost, typ: object) -> int:
        """计算当前 Cy ABI 下 LLVM type 的存储字节数。"""

        if self._is_int_type(typ):
            integer_type = cast(LLVMIntegerTypeLike, typ)
            return max(1, (integer_type.width + 7) // 8)
        if self._is_float32_type(typ):
            return 4
        if self._is_float64_type(typ):
            return 8
        if self._is_pointer_type(typ):
            # Cy 当前 native ABI 固定为 64-bit opaque pointer；
            # 不能按 pointee 递归计数。
            return 8
        if self._is_array_type(typ):
            array_type = cast(LLVMArrayTypeLike, typ)
            return self._abi_sizeof(array_type.element) * array_type.count
        if self._is_literal_struct_type(typ):
            struct_type = cast(LLVMLiteralStructTypeLike, typ)
            return sum(self._abi_sizeof(element) for element in struct_type.elements)
        return 8
