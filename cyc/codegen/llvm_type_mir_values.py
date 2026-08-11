"""根据 MIR value metadata 选择 LLVM storage layout。"""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.llvm_type_contracts import (
    array_iterator_layout,
    tuple_iterator_layout,
)
from cyc.codegen.llvm_type_host import LLVMTypeCodegenHost
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["LLVMTypeCodegenMirValueTypesMixin"]


class LLVMTypeCodegenMirValueTypesMixin(LLVMTypeCodegenHost):
    """消费 MIR 已解析 metadata，选择 callable/container/iterator storage layout。"""

    def _llvm_type_for_mir_var(
        self: LLVMTypeCodegenHost,
        var: MirVar,
    ) -> object:
        """返回 MIR variable 在当前 callable ABI 下的 LLVM storage 类型。"""

        hir_type = cast(HirType | None, var.type)
        callable_storage_abi = cast(
            CallableStorageAbi | None,
            var.callable_storage_abi,
        )
        ref_inner_storage_abi = cast(
            CallableStorageAbi | None,
            var.ref_inner_callable_storage_abi,
        )
        if isinstance(hir_type, HirFuncType):
            if not self._callable_value_uses_clean_abi(var):
                self._reject_legacy_callable_value_generation(
                    "MIR callable value layout"
                )
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and isinstance(hir_type.inner, HirFuncType)
            and var.ref_inner_callable_abi == "clean"
        ):
            return self._ptr_to(self._llvm_clean_callable_type(hir_type.inner))
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and ref_inner_storage_abi is not None
        ):
            inner_type = self._llvm_type_for_callable_storage_abi(
                hir_type.inner,
                ref_inner_storage_abi,
            )
            if self._is_void_type(inner_type):
                inner_type = self._int8
            return self._ptr_to(inner_type)
        if callable_storage_abi is not None and not isinstance(
            hir_type,
            HirUnresolvedType,
        ):
            return self._llvm_type_for_callable_storage_abi(
                hir_type,
                callable_storage_abi,
            )
        if isinstance(hir_type, HirTupleType):
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=var.tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=var.tuple_elem_tuple_elem_callable_abis,
                elem_ref_inner_callable_abis=var.tuple_elem_ref_inner_callable_abis,
            )
        if is_variant_family_type(hir_type) and callable_storage_abi is not None:
            variant_type = cast(HirVariantType | HirUnionType, hir_type)
            return self._llvm_variant_type(
                variant_type,
                callable_storage_abi=callable_storage_abi,
            )
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {
            "tuple.iterator.storage",
            "tuple.iterator",
        }:
            layout = tuple_iterator_layout(hir_type)
            tuple_type = HirTupleType(elements=list(layout.element_types))
            storage_type = self._struct_type(
                [
                    self._ptr_to(
                        self._llvm_tuple_type_for_abi(
                            tuple_type,
                            callable_storage_abi=callable_storage_abi,
                            elem_callable_abis=var.tuple_elem_callable_abis,
                            elem_tuple_elem_callable_abis=(
                                var.tuple_elem_tuple_elem_callable_abis
                            ),
                            elem_ref_inner_callable_abis=(
                                var.tuple_elem_ref_inner_callable_abis
                            ),
                        )
                    ),
                    self._int64,
                ]
            )
            if hir_type.name == "tuple.iterator":
                return self._ptr_to(storage_type)
            return storage_type
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in {
            "array.iterator.storage",
            "array.iterator",
        }:
            layout = array_iterator_layout(hir_type)
            array_type = HirArrayType(inner=layout.element_type, size=layout.size)
            array_storage_type = self._llvm_type_for_callable_storage_abi(
                array_type,
                callable_storage_abi,
            )
            storage_type = self._struct_type(
                [self._ptr_to(array_storage_type), self._int64]
            )
            if hir_type.name == "array.iterator":
                return self._ptr_to(storage_type)
            return storage_type
        return self._llvm_type(hir_type)

    @override
    def _llvm_slice_type(self: LLVMTypeCodegenHost) -> object:
        return self._struct_type(
            [
                self._int64,
                self._int64,
                self._int64,
                self._int1,
                self._int1,
                self._int1,
            ]
        )

    def _llvm_param_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
    ) -> object:
        if isinstance(hir_type, HirFuncType):
            raise TypeError(
                "callable parameter type requires an explicit named callable ABI helper; "
                + "use _llvm_clean_callable_type(...) or _llvm_legacy_callable_type(...)"
            )
        llvm_type = self._llvm_type(hir_type)
        if self._is_void_type(llvm_type):
            return self._int8
        return llvm_type

    def _exception_state_zero_value(
        self: LLVMTypeCodegenHost,
        field_type: HirType | None,
    ) -> object:
        return self._zero_constant_for_type(field_type)
