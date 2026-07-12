"""Container runtime utils 的 storage_and_callback_metadata 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_type_spelling

from cyc.codegen.container_utils import (
    CallableStorageAbi,
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
    abi_identity_hash,
    is_variant_family_type,
    re,
    ref_inner_callable_storage_abi,
    variant_member_callable_storage_abis,
    with_projected_callable_storage_fields,
)


class _ContainerRuntimeStorageAndCallbackMetadata:
    """封装 container runtime 的 storage_and_callback_metadata 协作能力。"""

    def _llvm_container_storage_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
    ) -> object:
        """按 callable-storage ABI 解析容器元素的 LLVM 存储类型。

        list 元素和 dict value 必须遵守同一套递归 ABI 规则。将规则集中在
        容器协作 mixin 中，可避免两条 lowering 路径随 ABI 演进而产生偏差。
        """
        ref_child_abi = ref_inner_callable_storage_abi(callable_storage_abi)
        if isinstance(hir_type, HirFuncType) and (
            clean_callable
            or self._callable_metadata_uses_clean_abi(callable_storage_abi=callable_storage_abi)
        ):
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and isinstance(getattr(hir_type, "inner", None), HirFuncType)
            and (
                ref_inner_callable_abi == "clean"
                or (ref_child_abi is not None and ref_child_abi.kind == "callable")
            )
        ):
            return self._ptr_to(self._llvm_clean_callable_type(hir_type.inner))
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or (callable_storage_abi is not None and callable_storage_abi.kind == "tuple")
        ):
            tuple_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None and callable_storage_abi.kind == "tuple"
                else None
            )
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=tuple_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            )
        if (
            isinstance(hir_type, HirArrayType)
            and callable_storage_abi is not None
            and callable_storage_abi.kind == "array"
        ):
            return self._llvm_type_for_callable_storage_abi(hir_type, callable_storage_abi)
        return self._llvm_type(hir_type)

    def _emit_temp_ptr(self, value, target_type, name: str):
        if (
            hasattr(value.type, "pointee")
            and self._llvm_types_equivalent(value.type.pointee, target_type)
        ):
            value = self._load(value, name=name + "_value")
        if value.type != target_type:
            value = self._coerce_value_to_type(value, target_type)
        if (
            self._is_pointer_type(value.type)
            and (self._is_array_type(target_type) or self._is_literal_struct_type(target_type))
        ):
            value = self._coerce_store_value(value, target_type)
        slot = self._alloca(target_type, name=name + "_tmp")
        self._store(value, slot)
        return self._bitcast(slot, self._ptr_to(self._int8), name=name)

    def _coerce_index_to_i64(self, value):
        if self._is_int_type(value.type) and value.type.width != self._int64.width:
            return self._coerce_value_to_type(value, self._int64)
        return value

    def _bool_from_i64(self, value, name: str):
        return self._icmp_unsigned("!=", value, self._const_i64(0), name=name.strip("%") + "_bool")

    def _hash_key_kind(self, hir_type) -> int:
        if isinstance(hir_type, HirPrimitiveType) and hir_type.kind == PrimitiveKind.STR:
            return 1
        return 0

    def _hash_callbacks_for_type(
        self,
        hir_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        hash_fn_type = self._ptr_to(self._fn_type(self._int64, [self._ptr_to(self._int8)]))
        eq_fn_type = self._ptr_to(self._fn_type(self._int64, [self._ptr_to(self._int8), self._ptr_to(self._int8)]))
        if is_variant_family_type(hir_type):
            return (
                self._hash_wrapper_for_variant(hir_type, callable_storage_abi=callable_storage_abi),
                self._eq_wrapper_for_variant(hir_type, callable_storage_abi=callable_storage_abi),
            )
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return self._null(hash_fn_type), self._null(eq_fn_type)
        return self._hash_wrapper_for_class(cls_name), self._eq_wrapper_for_class(cls_name)

    def _hash_lifecycle_callbacks_for_type(
        self,
        hir_type,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ):
        if callable_storage_abi is not None:
            projected = with_projected_callable_storage_fields({"callable_storage_abi": callable_storage_abi})
            callable_abi = projected.get("callable_abi") or callable_abi
            tuple_elem_callable_abis = projected.get("tuple_elem_callable_abis") or tuple_elem_callable_abis
            tuple_elem_list_elem_callable_abis = (
                projected.get("tuple_elem_list_elem_callable_abis")
                or tuple_elem_list_elem_callable_abis
            )
            tuple_elem_tuple_elem_callable_abis = (
                projected.get("tuple_elem_tuple_elem_callable_abis")
                or tuple_elem_tuple_elem_callable_abis
            )
            tuple_elem_dict_value_callable_abis = (
                projected.get("tuple_elem_dict_value_callable_abis")
                or tuple_elem_dict_value_callable_abis
            )
        hash_fn, eq_fn = self._hash_callbacks_for_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        dtor_fn_type = self._ptr_to(self._fn_type(self._void, [self._ptr_to(self._int8)]))
        if callable_storage_abi is not None:
            dtor = self._cleanup_fn_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
                callable_abi=callable_abi,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if dtor is not None:
                return hash_fn, eq_fn, dtor
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_list_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or tuple_elem_dict_value_callable_abis is not None
        ):
            dtor = self._tuple_owned_dtor_for_type(
                hir_type,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if dtor is not None:
                return hash_fn, eq_fn, dtor
        if isinstance(hir_type, HirFuncType):
            return hash_fn, eq_fn, self._callable_dtor_for_type(
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if is_variant_family_type(hir_type):
            if self._variant_member_type_needs_cleanup(hir_type):
                return hash_fn, eq_fn, self._dtor_wrapper_for_variant(
                    hir_type,
                    member_callable_storage_abis=variant_member_callable_storage_abis(callable_storage_abi),
                )
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        dtor = self._class_destructor_function(cls_name)
        if dtor is None:
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        return hash_fn, eq_fn, self._dtor_wrapper_for_class(cls_name, dtor)

    def _hashable_class_name(self, hir_type) -> str | None:
        if isinstance(hir_type, HirUnresolvedType) and hir_type.name in self._class_types:
            return hir_type.name
        return None

    def _hash_type_key(self, hir_type) -> str:
        raw_text = semantic_type_spelling(hir_type)
        text = re.sub(r"[^0-9A-Za-z_]+", "_", raw_text).strip("_")
        if text.startswith("variant_"):
            text = text[len("variant_"):]
        prefix = text or "value"
        return f"{prefix}_{abi_identity_hash(raw_text):016x}"

    def _variant_member_abi_suffix(
        self,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    ) -> str:
        if member_callable_storage_abis is None:
            return ""
        key = tuple(abi.describe() if abi is not None else None for abi in member_callable_storage_abis)
        return f"_clean_{abi_identity_hash(repr(key)):016x}"
