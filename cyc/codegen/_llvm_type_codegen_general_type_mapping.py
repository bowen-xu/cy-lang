"""LLVM type codegen 的 general_type_mapping 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.types import (
    EXCEPTION_OBJECT_FIELDS,
    EXCEPTION_OBJECT_TYPE_NAME,
    EXCEPTION_RECORD_FIELDS,
    EXCEPTION_RECORD_TYPE_NAME,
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
    HirTypeObjectType,
    HirUnresolvedType,
    HirUrefType,
    HirVrefType,
    PrimitiveKind,
    is_variant_family_type,
)


class _LLVMTypeCodegenGeneralTypeMapping:
    """封装 LLVM type codegen 的 general_type_mapping 能力。"""

    def _llvm_type(self, hir_type):
        """Map HIR type to LLVM type."""
        if hir_type is None:
            return self._int64
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "__cy_type_object_owned_result":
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
                "use _llvm_clean_callable_type(...) or _llvm_legacy_callable_type(...)"
            )
        if isinstance(hir_type, HirTupleType):
            return self._llvm_tuple_type_for_abi(hir_type)
        if is_variant_family_type(hir_type):
            return self._llvm_variant_type(hir_type)
        if isinstance(hir_type, HirArrayType):
            size = hir_type.size
            if size == "..." or size is None:
                raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
            if hasattr(size, "value"):
                size = size.value
            return self._array_type(self._llvm_type(hir_type.inner), int(size))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "slice":
            return self._llvm_slice_type()
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "list.iterator.storage":
            return self._struct_type([self._ptr_to(self._int8), self._int64, self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "list.iterator":
            return self._ptr_to(self._llvm_type(HirUnresolvedType(name="list.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "array.iterator.storage":
            array_type = HirArrayType(
                inner=getattr(hir_type, "inner", HirPrimitiveType(kind=PrimitiveKind.INT64)),
                size=getattr(hir_type, "size", 0),
            )
            return self._struct_type([self._ptr_to(self._llvm_type(array_type)), self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "array.iterator":
            storage_type = HirUnresolvedType(name="array.iterator.storage")
            storage_type.inner = getattr(hir_type, "inner", None)
            storage_type.size = getattr(hir_type, "size", None)
            return self._ptr_to(self._llvm_type(storage_type))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {"dict.iterator.storage", "set.iterator.storage"}:
            return self._struct_type([self._ptr_to(self._int8), self._int64, self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "dict.iterator":
            return self._ptr_to(self._llvm_type(HirUnresolvedType(name="dict.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "set.iterator":
            return self._ptr_to(self._llvm_type(HirUnresolvedType(name="set.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {"dict.values.iterator.storage", "dict.items.iterator.storage"}:
            return self._struct_type([self._ptr_to(self._int8), self._int64, self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "dict.values.iterator":
            return self._ptr_to(self._llvm_type(HirUnresolvedType(name="dict.values.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "dict.items.iterator":
            return self._ptr_to(self._llvm_type(HirUnresolvedType(name="dict.items.iterator.storage")))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {"dict.values.view.storage", "dict.items.view.storage"}:
            return self._struct_type([self._ptr_to(self._int8), self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == EXCEPTION_OBJECT_TYPE_NAME:
            return self._struct_type([self._llvm_type(field.type) for field in EXCEPTION_OBJECT_FIELDS])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == EXCEPTION_RECORD_TYPE_NAME:
            return self._struct_type([self._llvm_type(field.type) for field in EXCEPTION_RECORD_FIELDS])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "tuple.iterator.storage":
            tuple_type = HirTupleType(elements=list(getattr(hir_type, "elements", [])))
            return self._struct_type([self._ptr_to(self._llvm_type(tuple_type)), self._int64])
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name == "tuple.iterator":
            storage_type = HirUnresolvedType(name="tuple.iterator.storage")
            storage_type.elements = list(getattr(hir_type, "elements", []))
            return self._ptr_to(self._llvm_type(storage_type))
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return self._class_types[hir_type.name]
        return self._int64

    def _abi_sizeof(self, typ) -> int:
        if self._is_int_type(typ):
            return max(1, (typ.width + 7) // 8)
        if self._is_float32_type(typ):
            return 4
        if self._is_float64_type(typ):
            return 8
        if hasattr(typ, "pointee"):
            return 8
        if self._is_array_type(typ):
            return self._abi_sizeof(typ.element) * typ.count
        if self._is_literal_struct_type(typ):
            return sum(self._abi_sizeof(elem) for elem in typ.elements)
        return 8
