"""LLVM type codegen 的 mir_value_types 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.types import (
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
    PrimitiveKind,
    is_variant_family_type,
)


class _LLVMTypeCodegenMirValueTypes:
    """封装 LLVM type codegen 的 mir_value_types 能力。"""

    def _llvm_type_for_mir_var(self, var):
        if isinstance(getattr(var, "type", None), HirFuncType):
            if not self._callable_value_uses_clean_abi(var):
                self._reject_legacy_callable_value_generation("MIR callable value layout")
            return self._llvm_clean_callable_type(var.type)
        if (
            isinstance(getattr(var, "type", None), (HirRefType, HirCrefType))
            and isinstance(getattr(var.type, "inner", None), HirFuncType)
            and getattr(var, "ref_inner_callable_abi", None) == "clean"
        ):
            return self._ptr_to(self._llvm_clean_callable_type(var.type.inner))
        if (
            isinstance(getattr(var, "type", None), (HirRefType, HirCrefType))
            and getattr(var, "ref_inner_callable_storage_abi", None) is not None
        ):
            inner_type = self._llvm_type_for_callable_storage_abi(
                var.type.inner,
                getattr(var, "ref_inner_callable_storage_abi", None),
            )
            if self._is_void_type(inner_type):
                inner_type = self._int8
            return self._ptr_to(inner_type)
        if (
            getattr(var, "callable_storage_abi", None) is not None
            and not isinstance(getattr(var, "type", None), HirUnresolvedType)
        ):
            return self._llvm_type_for_callable_storage_abi(
                var.type,
                getattr(var, "callable_storage_abi", None),
            )
        if isinstance(getattr(var, "type", None), HirTupleType):
            return self._llvm_tuple_type_for_abi(
                var.type,
                callable_storage_abi=getattr(var, "callable_storage_abi", None),
                elem_callable_abis=getattr(var, "tuple_elem_callable_abis", None),
                elem_tuple_elem_callable_abis=getattr(var, "tuple_elem_tuple_elem_callable_abis", None),
                elem_ref_inner_callable_abis=getattr(var, "tuple_elem_ref_inner_callable_abis", None),
            )
        if (
            is_variant_family_type(getattr(var, "type", None))
            and getattr(var, "callable_storage_abi", None) is not None
        ):
            return self._llvm_variant_type(
                var.type,
                callable_storage_abi=getattr(var, "callable_storage_abi", None),
            )
        if isinstance(getattr(var, "type", None), HirUnresolvedType) and var.type.name == "tuple.iterator.storage":
            tuple_type = HirTupleType(elements=list(getattr(var.type, "elements", [])))
            return self._struct_type([
                self._ptr_to(self._llvm_tuple_type_for_abi(
                    tuple_type,
                    callable_storage_abi=getattr(var, "callable_storage_abi", None),
                    elem_callable_abis=getattr(var, "tuple_elem_callable_abis", None),
                    elem_tuple_elem_callable_abis=getattr(var, "tuple_elem_tuple_elem_callable_abis", None),
                    elem_ref_inner_callable_abis=getattr(var, "tuple_elem_ref_inner_callable_abis", None),
                )),
                self._int64,
            ])
        if isinstance(getattr(var, "type", None), HirUnresolvedType) and var.type.name == "tuple.iterator":
            tuple_type = HirTupleType(elements=list(getattr(var.type, "elements", [])))
            storage_type = self._struct_type([
                self._ptr_to(self._llvm_tuple_type_for_abi(
                    tuple_type,
                    callable_storage_abi=getattr(var, "callable_storage_abi", None),
                    elem_callable_abis=getattr(var, "tuple_elem_callable_abis", None),
                    elem_tuple_elem_callable_abis=getattr(var, "tuple_elem_tuple_elem_callable_abis", None),
                    elem_ref_inner_callable_abis=getattr(var, "tuple_elem_ref_inner_callable_abis", None),
                )),
                self._int64,
            ])
            return self._ptr_to(storage_type)
        if isinstance(getattr(var, "type", None), HirUnresolvedType) and var.type.name == "array.iterator.storage":
            array_type = HirArrayType(
                inner=getattr(var.type, "inner", HirPrimitiveType(kind=PrimitiveKind.INT64)),
                size=getattr(var.type, "size", 0),
            )
            array_storage_type = self._llvm_type_for_callable_storage_abi(
                array_type,
                getattr(var, "callable_storage_abi", None),
            )
            return self._struct_type([self._ptr_to(array_storage_type), self._int64])
        if isinstance(getattr(var, "type", None), HirUnresolvedType) and var.type.name == "array.iterator":
            array_type = HirArrayType(
                inner=getattr(var.type, "inner", HirPrimitiveType(kind=PrimitiveKind.INT64)),
                size=getattr(var.type, "size", 0),
            )
            array_storage_type = self._llvm_type_for_callable_storage_abi(
                array_type,
                getattr(var, "callable_storage_abi", None),
            )
            return self._ptr_to(self._struct_type([self._ptr_to(array_storage_type), self._int64]))
        return self._llvm_type(var.type)

    def _llvm_slice_type(self):
        return self._struct_type([
            self._int64,
            self._int64,
            self._int64,
            self._int1,
            self._int1,
            self._int1,
        ])

    def _llvm_param_type(self, hir_type):
        if isinstance(hir_type, HirFuncType):
            raise TypeError(
                "callable parameter type requires an explicit named callable ABI helper; "
                "use _llvm_clean_callable_type(...) or _llvm_legacy_callable_type(...)"
            )
        else:
            llvm_type = self._llvm_type(hir_type)
        if self._is_void_type(llvm_type):
            return self._int8
        return llvm_type

    def _exception_state_zero_value(self, field_type):
        return self._zero_constant_for_type(field_type)
