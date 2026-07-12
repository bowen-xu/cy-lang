"""Container cleanup codegen 的 dtor_factory 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_cleanup import (
    CallableStorageAbi,
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    is_variant_family_type,
)

class _ContainerCleanupCodegenDtorFactory01:
    """封装 dtor_factory 相关的 cleanup 与析构生成。"""

    def _cleanup_fn_for_type(
        self,
        hir_type,
        *,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ):
        if isinstance(hir_type, HirFuncType):
            return self._callable_dtor_for_type(
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if isinstance(hir_type, (HirListType, HirDictType, HirSetType)):
            return self._container_dtor_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abi=callable_abi,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
                elem_dict_value_callable_abi=dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
                elem_dict_value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_list_elem_callable_abis=dict_value_tuple_elem_list_elem_callable_abis,
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=dict_value_tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_tuple_elem_dict_value_callable_abis=dict_value_tuple_elem_dict_value_callable_abis,
            )
        if isinstance(hir_type, HirTupleType) and self._tuple_member_needs_owned_cleanup(hir_type):
            return self._tuple_owned_dtor_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
        if isinstance(hir_type, HirArrayType) and self._array_element_needs_cleanup(hir_type):
            return self._array_owned_dtor_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "array" else None,
            )
        if is_variant_family_type(hir_type) and self._variant_member_type_needs_cleanup(hir_type):
            return self._dtor_wrapper_for_variant(
                hir_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    hir_type,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        return self._class_dtor_for_type(hir_type)
