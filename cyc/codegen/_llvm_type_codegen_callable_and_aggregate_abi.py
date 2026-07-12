"""LLVM type codegen 的 callable_and_aggregate_abi 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.types import (
    CallableStorageAbi,
    EXCEPTION_OBJECT_TYPE_NAME,
    HirArrayType,
    HirConstType,
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
    array_element_callable_storage_abi,
    clean_callable_storage_abi_for_type,
    is_variant_family_type,
    normalize_variant_family_type,
    ref_inner_callable_storage_abi,
    tuple_child_callable_storage_metadata,
)


class _LLVMTypeCodegenCallableAndAggregateAbi:
    """封装 LLVM type codegen 的 callable_and_aggregate_abi 能力。"""

    def _llvm_legacy_exception_state_type(self):
        return self._struct_type([
            self._int64,
            self._llvm_type(HirUnresolvedType(name=EXCEPTION_OBJECT_TYPE_NAME)),
        ])

    def _llvm_legacy_exception_state_param_type(self):
        return self._ptr_to(self._llvm_legacy_exception_state_type())

    def _llvm_legacy_callable_function_type(self, hir_type: HirFuncType):
        ret_type = self._llvm_legacy_signature_type(hir_type.return_type)
        if self._is_void_type(ret_type):
            ret_type = self._void
        arg_types = [self._ptr_to(self._int8)]
        arg_types.extend(self._llvm_legacy_signature_type(param) for param in hir_type.params)
        arg_types.append(self._llvm_legacy_exception_state_param_type())
        return self._fn_type(ret_type, arg_types)

    def _llvm_clean_function_type(self, hir_type: HirFuncType):
        ret_type = self._llvm_clean_signature_type(hir_type.return_type)
        if self._is_void_type(ret_type):
            ret_type = self._void
        arg_types = [self._ptr_to(self._int8)]
        arg_types.extend(self._llvm_clean_signature_type(param) for param in hir_type.params)
        return self._fn_type(ret_type, arg_types)

    def _llvm_legacy_signature_type(self, hir_type):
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
            elem_types = [self._llvm_legacy_signature_type(elem) for elem in hir_type.elements]
            return self._struct_type(elem_types or [self._int64])
        if isinstance(hir_type, HirArrayType):
            size = hir_type.size
            if size == "..." or size is None:
                raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
            if hasattr(size, "value"):
                size = size.value
            return self._array_type(self._llvm_legacy_signature_type(hir_type.inner), int(size))
        if is_variant_family_type(hir_type):
            return self._llvm_legacy_variant_type(hir_type)
        return self._llvm_type(hir_type)

    def _llvm_legacy_variant_type(self, hir_type):
        hir_type = normalize_variant_family_type(hir_type, lambda typ: typ)
        max_size = max(
            (self._abi_sizeof(self._llvm_legacy_signature_type(member)) for member in hir_type.members),
            default=1,
        )
        return self._struct_type([self._int64, self._array_type(self._int8, max_size)])

    def _llvm_legacy_callable_type(self, hir_type: HirFuncType):
        code_ptr = self._ptr_to(self._llvm_legacy_callable_function_type(hir_type))
        return self._struct_type([code_ptr, self._ptr_to(self._int8)])

    def _llvm_clean_callable_type(self, hir_type: HirFuncType):
        code_ptr = self._ptr_to(self._llvm_clean_function_type(hir_type))
        return self._struct_type([code_ptr, self._ptr_to(self._int8)])

    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool:
        return (
            callable_abi == "clean"
            or (callable_storage_abi is not None and callable_storage_abi.kind == "callable")
        )

    def _callable_value_uses_clean_abi(self, value) -> bool:
        return self._callable_metadata_uses_clean_abi(
            callable_abi=getattr(value, "callable_abi", None),
            callable_storage_abi=getattr(value, "callable_storage_abi", None),
        )

    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type,
        callable_storage_abi: CallableStorageAbi | None,
    ):
        # Step 1: iterator 等派生 MIR value 可能只保留完整 HIR type，而没有复制
        # storage metadata。此时从类型恢复 clean ABI，不能退回已删除的 legacy layout。
        if callable_storage_abi is None:
            callable_storage_abi = clean_callable_storage_abi_for_type(hir_type)
            if callable_storage_abi is None:
                return self._llvm_type(hir_type)
        if isinstance(hir_type, HirFuncType) and callable_storage_abi.kind == "callable":
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and callable_storage_abi.kind != "ref"
        ):
            # 某些 MIR ref value 把 metadata 直接记录为 inner container ABI。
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
            child_abi = ref_inner_callable_storage_abi(callable_storage_abi)
            if child_abi is None:
                return self._llvm_type(hir_type)
            inner_type = self._llvm_type_for_callable_storage_abi(
                hir_type.inner,
                child_abi,
            )
            if self._is_void_type(inner_type):
                inner_type = self._int8
            return self._ptr_to(inner_type)
        if (
            isinstance(hir_type, HirArrayType)
            and callable_storage_abi.kind == "array"
        ):
            child_abi = array_element_callable_storage_abi(hir_type, callable_storage_abi)
            if child_abi is None:
                return self._llvm_type(hir_type)
            size = hir_type.size
            if size == "..." or size is None:
                raise TypeError(f"Cannot lower array type without concrete size: {hir_type}")
            if hasattr(size, "value"):
                size = size.value
            return self._array_type(
                self._llvm_type_for_callable_storage_abi(hir_type.inner, child_abi),
                int(size),
            )
        if isinstance(hir_type, HirTupleType) and callable_storage_abi.kind == "tuple":
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=callable_storage_abi,
            )
        if is_variant_family_type(hir_type) and callable_storage_abi.kind == "variant":
            return self._llvm_variant_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
            )
        return self._llvm_type(hir_type)

    def _attach_clean_callable_function_type(
        self,
        code_pointer: object,
        hir_type: HirFuncType,
        *,
        name: str,
    ) -> tuple[object, object]:
        """为 opaque callable code pointer 恢复间接调用所需的函数类型。"""

        function_type = self._llvm_clean_function_type(hir_type)
        pointee = getattr(code_pointer.type, "pointee", None)
        if self._is_function_type(pointee):
            return code_pointer, pointee
        # Step 2: native LLVM 使用 opaque ptr；显式 bitcast 不改变地址，只把
        # Cy 已解析的 callable signature 传播到 provider 的 call/invoke 边界。
        typed_pointer = self._bitcast(
            code_pointer,
            self._ptr_to(function_type),
            name=name,
        )
        return typed_pointer, function_type

    def _llvm_clean_signature_type(self, hir_type):
        return self._llvm_type_for_callable_storage_abi(
            hir_type,
            clean_callable_storage_abi_for_type(hir_type),
        )

    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        elem_ref_inner_callable_abis: tuple[str | None, ...] | None = None,
    ):
        elem_types = []
        for index, elem_type in enumerate(hir_type.elements):
            elem_meta = tuple_child_callable_storage_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=elem_callable_abis,
                elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                elem_ref_inner_callable_abis=elem_ref_inner_callable_abis,
            )
            elem_storage_abi = elem_meta.get("callable_storage_abi")
            elem_abi = elem_meta.get("callable_abi")
            elem_tuple_abis = elem_meta.get("tuple_elem_callable_abis")
            elem_ref_inner_abi = elem_meta.get("ref_inner_callable_abi")
            if isinstance(elem_type, HirFuncType) and (
                elem_abi == "clean"
                or (elem_storage_abi is not None and elem_storage_abi.kind == "callable")
            ):
                elem_types.append(self._llvm_clean_callable_type(elem_type))
            elif (
                isinstance(elem_type, (HirRefType, HirCrefType))
                and elem_storage_abi is not None
                and elem_storage_abi.kind == "ref"
            ):
                elem_types.append(self._llvm_type_for_callable_storage_abi(elem_type, elem_storage_abi))
            elif (
                isinstance(elem_type, (HirRefType, HirCrefType))
                and isinstance(getattr(elem_type, "inner", None), HirFuncType)
                and elem_ref_inner_abi == "clean"
            ):
                elem_types.append(self._ptr_to(self._llvm_clean_callable_type(elem_type.inner)))
            elif isinstance(elem_type, HirTupleType) and (
                elem_tuple_abis is not None
                or (elem_storage_abi is not None and elem_storage_abi.kind == "tuple")
            ):
                elem_types.append(self._llvm_tuple_type_for_abi(
                    elem_type,
                    callable_storage_abi=elem_storage_abi if elem_storage_abi is not None and elem_storage_abi.kind == "tuple" else None,
                    elem_callable_abis=elem_tuple_abis,
                ))
            elif (
                is_variant_family_type(elem_type)
                and elem_storage_abi is not None
                and elem_storage_abi.kind == "variant"
            ):
                elem_types.append(self._llvm_variant_type(
                    elem_type,
                    callable_storage_abi=elem_storage_abi,
                ))
            elif elem_storage_abi is not None:
                elem_types.append(self._llvm_type_for_callable_storage_abi(elem_type, elem_storage_abi))
            else:
                elem_types.append(self._llvm_legacy_signature_type(elem_type))
        return self._struct_type(elem_types or [self._int64])
