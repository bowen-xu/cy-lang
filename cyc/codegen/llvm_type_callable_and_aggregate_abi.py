"""构造 callable、tuple、variant 与 exception state 的 LLVM ABI layout。"""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.callable_storage_meta import (
    array_element_callable_storage_abi,
    child_callable_storage_abi,
    tuple_child_callable_storage_metadata,
)
from cyc.codegen.llvm_type_contracts import (
    LLVMValueLike,
    TupleChildCallableMetadata,
    concrete_array_size,
)
from cyc.codegen.llvm_type_host import LLVMTypeCodegenHost
from cyc.hir.nodes import (
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.type_normalization import (
    is_variant_family_type,
    normalize_variant_family_type,
)
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.exception_abi import EXCEPTION_OBJECT_TYPE_NAME
from cyc.mir.ir import MirVar

__all__: list[str] = ["LLVMTypeCodegenCallableAndAggregateAbiMixin"]


class LLVMTypeCodegenCallableAndAggregateAbiMixin(LLVMTypeCodegenHost):
    """维护 callable 与 aggregate 在 legacy/clean ABI 下的 LLVM layout。"""

    @override
    def _llvm_legacy_exception_state_type(
        self: LLVMTypeCodegenHost,
    ) -> object:
        return self._struct_type(
            [
                self._int64,
                self._llvm_type(HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)),
            ]
        )

    @override
    def _llvm_legacy_exception_state_param_type(
        self: LLVMTypeCodegenHost,
    ) -> object:
        return self._ptr_to(self._llvm_legacy_exception_state_type())

    @override
    def _llvm_legacy_callable_function_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        ret_type = self._llvm_legacy_signature_type(hir_type.return_type)
        if self._is_void_type(ret_type):
            ret_type = self._void
        arg_types: list[object] = [self._ptr_to(self._int8)]
        arg_types.extend(
            self._llvm_legacy_signature_type(param) for param in hir_type.params
        )
        arg_types.append(self._llvm_legacy_exception_state_param_type())
        return self._fn_type(ret_type, arg_types)

    @override
    def _llvm_clean_function_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        ret_type = self._llvm_clean_signature_type(hir_type.return_type)
        if self._is_void_type(ret_type):
            ret_type = self._void
        arg_types: list[object] = [self._ptr_to(self._int8)]
        arg_types.extend(
            self._llvm_clean_signature_type(param) for param in hir_type.params
        )
        return self._fn_type(ret_type, arg_types)

    @override
    def _llvm_legacy_signature_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
    ) -> object:
        if isinstance(hir_type, HirFuncType):
            return self._llvm_legacy_callable_type(hir_type)
        if isinstance(hir_type, (HirRefType, HirCrefType)):
            inner = self._llvm_legacy_signature_type(hir_type.inner)
            if self._is_void_type(inner):
                inner = self._int8
            return self._ptr_to(inner)
        if isinstance(hir_type, HirConstType):
            return self._llvm_legacy_signature_type(hir_type.inner)
        if isinstance(hir_type, HirTupleType):
            element_types = [
                self._llvm_legacy_signature_type(element)
                for element in hir_type.elements
            ]
            return self._struct_type(element_types or [self._int64])
        if isinstance(hir_type, HirArrayType):
            return self._array_type(
                self._llvm_legacy_signature_type(hir_type.inner),
                concrete_array_size(hir_type),
            )
        if is_variant_family_type(hir_type):
            variant_type = cast(HirVariantType | HirUnionType, hir_type)
            return self._llvm_legacy_variant_type(variant_type)
        return self._llvm_type(hir_type)

    @override
    def _llvm_legacy_variant_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirVariantType | HirUnionType,
    ) -> object:
        normalized_type = normalize_variant_family_type(hir_type, lambda typ: typ)
        max_size = max(
            (
                self._abi_sizeof(self._llvm_legacy_signature_type(member))
                for member in normalized_type.members
            ),
            default=1,
        )
        return self._struct_type([self._int64, self._array_type(self._int8, max_size)])

    @override
    def _llvm_legacy_callable_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        code_pointer = self._ptr_to(self._llvm_legacy_callable_function_type(hir_type))
        return self._struct_type([code_pointer, self._ptr_to(self._int8)])

    @override
    def _llvm_clean_callable_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirFuncType,
    ) -> object:
        code_pointer = self._ptr_to(self._llvm_clean_function_type(hir_type))
        return self._struct_type([code_pointer, self._ptr_to(self._int8)])

    @override
    def _callable_metadata_uses_clean_abi(
        self: LLVMTypeCodegenHost,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool:
        return callable_abi == "clean" or (
            callable_storage_abi is not None and callable_storage_abi.kind == "callable"
        )

    @override
    def _callable_value_uses_clean_abi(
        self: LLVMTypeCodegenHost,
        value: MirVar | None,
    ) -> bool:
        if value is None:
            return False
        return self._callable_metadata_uses_clean_abi(
            callable_abi=value.callable_abi,
            callable_storage_abi=cast(
                CallableStorageAbi | None,
                value.callable_storage_abi,
            ),
        )

    @override
    def _llvm_type_for_callable_storage_abi(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object:
        # iterator 等派生 MIR value 可能只保留完整 HIR type；此时从类型恢复
        # clean ABI，不能退回已经删除的 legacy callable layout。
        if callable_storage_abi is None:
            callable_storage_abi = clean_callable_storage_abi_for_type(hir_type)
            if callable_storage_abi is None:
                return self._llvm_type(hir_type)
        if (
            isinstance(hir_type, HirFuncType)
            and callable_storage_abi.kind == "callable"
        ):
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and callable_storage_abi.kind != "ref"
        ):
            # 某些 MIR ref value 直接携带 inner container ABI。
            inner_type = self._llvm_type_for_callable_storage_abi(
                hir_type.inner,
                callable_storage_abi,
            )
            if self._is_void_type(inner_type):
                inner_type = self._int8
            return self._ptr_to(inner_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and callable_storage_abi.kind == "ref"
        ):
            child_abi = child_callable_storage_abi(callable_storage_abi, "ref")
            if child_abi is None:
                return self._llvm_type(hir_type)
            inner_type = self._llvm_type_for_callable_storage_abi(
                hir_type.inner,
                child_abi,
            )
            if self._is_void_type(inner_type):
                inner_type = self._int8
            return self._ptr_to(inner_type)
        if isinstance(hir_type, HirArrayType) and callable_storage_abi.kind == "array":
            child_abi = array_element_callable_storage_abi(
                hir_type,
                callable_storage_abi,
            )
            if child_abi is None:
                return self._llvm_type(hir_type)
            return self._array_type(
                self._llvm_type_for_callable_storage_abi(hir_type.inner, child_abi),
                concrete_array_size(hir_type),
            )
        if isinstance(hir_type, HirTupleType) and callable_storage_abi.kind == "tuple":
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=callable_storage_abi,
            )
        if is_variant_family_type(hir_type) and callable_storage_abi.kind == "variant":
            variant_type = cast(HirVariantType | HirUnionType, hir_type)
            return self._llvm_variant_type(
                variant_type,
                callable_storage_abi=callable_storage_abi,
            )
        return self._llvm_type(hir_type)

    def _attach_clean_callable_function_type(
        self: LLVMTypeCodegenHost,
        code_pointer: LLVMValueLike,
        hir_type: HirFuncType,
        *,
        name: str,
    ) -> tuple[object, object]:
        """为 opaque callable code pointer 恢复间接调用所需的函数类型。"""

        function_type = self._llvm_clean_function_type(hir_type)
        try:
            pointee = code_pointer.type.pointee
        except AttributeError:
            # Native opaque pointer 可能合法地没有 pointee metadata；此时按已解析
            # HIR callable signature 在 provider 边界补回类型，
            # 不猜测 LLVM 内部状态。
            pointee = None
        if pointee is not None and self._is_function_type(pointee):
            return code_pointer, pointee
        typed_pointer = self._bitcast(
            code_pointer,
            self._ptr_to(function_type),
            name=name,
        )
        return typed_pointer, function_type

    @override
    def _llvm_clean_signature_type(
        self: LLVMTypeCodegenHost,
        hir_type: HirType | None,
    ) -> object:
        return self._llvm_type_for_callable_storage_abi(
            hir_type,
            clean_callable_storage_abi_for_type(hir_type),
        )

    @override
    def _llvm_tuple_type_for_abi(
        self: LLVMTypeCodegenHost,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
    ) -> object:
        element_types: list[object] = []
        for index, element_type in enumerate(hir_type.elements):
            element_metadata = cast(
                TupleChildCallableMetadata,
                cast(
                    object,
                    tuple_child_callable_storage_metadata(
                        index,
                        callable_storage_abi=callable_storage_abi,
                        elem_callable_abis=elem_callable_abis,
                        elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                        elem_ref_inner_callable_abis=elem_ref_inner_callable_abis,
                    ),
                ),
            )
            element_storage_abi = element_metadata["callable_storage_abi"]
            element_abi = element_metadata["callable_abi"]
            element_tuple_abis = element_metadata["tuple_elem_callable_abis"]
            element_ref_inner_abi = element_metadata["ref_inner_callable_abi"]
            if isinstance(element_type, HirFuncType) and (
                element_abi == "clean"
                or (
                    element_storage_abi is not None
                    and element_storage_abi.kind == "callable"
                )
            ):
                element_types.append(self._llvm_clean_callable_type(element_type))
            elif (
                isinstance(element_type, (HirRefType, HirCrefType))
                and element_storage_abi is not None
                and element_storage_abi.kind == "ref"
            ):
                element_types.append(
                    self._llvm_type_for_callable_storage_abi(
                        element_type,
                        element_storage_abi,
                    )
                )
            elif (
                isinstance(element_type, (HirRefType, HirCrefType))
                and isinstance(element_type.inner, HirFuncType)
                and element_ref_inner_abi == "clean"
            ):
                element_types.append(
                    self._ptr_to(self._llvm_clean_callable_type(element_type.inner))
                )
            elif isinstance(element_type, HirTupleType) and (
                element_tuple_abis is not None
                or (
                    element_storage_abi is not None
                    and element_storage_abi.kind == "tuple"
                )
            ):
                tuple_storage_abi = (
                    element_storage_abi
                    if (
                        element_storage_abi is not None
                        and element_storage_abi.kind == "tuple"
                    )
                    else None
                )
                element_types.append(
                    self._llvm_tuple_type_for_abi(
                        element_type,
                        callable_storage_abi=tuple_storage_abi,
                        elem_callable_abis=element_tuple_abis,
                    )
                )
            elif (
                is_variant_family_type(element_type)
                and element_storage_abi is not None
                and element_storage_abi.kind == "variant"
            ):
                variant_type = cast(HirVariantType | HirUnionType, element_type)
                element_types.append(
                    self._llvm_variant_type(
                        variant_type,
                        callable_storage_abi=element_storage_abi,
                    )
                )
            elif element_storage_abi is not None:
                element_types.append(
                    self._llvm_type_for_callable_storage_abi(
                        element_type,
                        element_storage_abi,
                    )
                )
            else:
                element_types.append(self._llvm_legacy_signature_type(element_type))
        return self._struct_type(element_types or [self._int64])
