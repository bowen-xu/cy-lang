"""Select a cleanup destructor by HIR storage type."""

from __future__ import annotations

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRFunctionLike
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["ContainerCleanupDestructorSelectionMixin"]


class ContainerCleanupDestructorSelectionMixin:
    """Select the unique cleanup destructor for a resolved HIR storage type."""

    def _cleanup_fn_for_type(
        self: ContainerCleanupHost,
        hir_type: HirType,
        *,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRFunctionLike | None:
        """Return a destructor matching the HIR storage layout and callable ABI."""

        if isinstance(hir_type, HirFuncType):
            return self._callable_dtor_for_type(
                hir_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        if self._is_heap_iterator_type(hir_type):
            return self._iterator_dtor_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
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
                elem_dict_value_tuple_elem_list_elem_callable_abis=(
                    dict_value_tuple_elem_list_elem_callable_abis
                ),
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=(
                    dict_value_tuple_elem_tuple_elem_callable_abis
                ),
                elem_dict_value_tuple_elem_dict_value_callable_abis=(
                    dict_value_tuple_elem_dict_value_callable_abis
                ),
            )
        if isinstance(
            hir_type,
            HirTupleType,
        ) and self._tuple_member_needs_owned_cleanup(hir_type):
            return self._tuple_owned_dtor_for_type(
                hir_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "tuple"
                    else None
                ),
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
        if isinstance(hir_type, HirArrayType) and self._array_element_needs_cleanup(
            hir_type
        ):
            return self._array_owned_dtor_for_type(
                hir_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "array"
                    else None
                ),
            )
        if is_variant_family_type(hir_type) and self._variant_member_type_needs_cleanup(
            hir_type
        ):
            variant_type = hir_type
            return self._dtor_wrapper_for_variant(
                variant_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    variant_type,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        return self._class_dtor_for_type(hir_type)
