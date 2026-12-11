"""Transfer ownership or create a retained copy at a list value boundary."""

from __future__ import annotations

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.list_container_contracts import (
    list_element_storage_abi,
    projected_list_element_metadata,
)
from cyc.codegen.list_container_host import ListContainerHost
from cyc.hir.nodes import HirListType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["ListContainerListRetainMixin"]


class ListContainerListRetainMixin:
    """Handle move-once ownership and retained copying for a list itself."""

    def _retain_list_for_value_boundary(
        self: ListContainerHost,
        list_ptr: ContainerIRValueLike,
        list_type: HirListType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike:
        """Transfer an owned list or produce an element-wise retained copy."""

        if source_var is not None and source_var.owns_cleanup_resource("list"):
            source_var.mark_cleanup_ownership_moved("list")
            return list_ptr
        elem_storage_abi = callable_storage_abi or list_element_storage_abi(
            source_var.callable_storage_abi if source_var else None
        )
        projected = projected_list_element_metadata(elem_storage_abi, source_var)

        return self._emit_list_copy_value(
            list_ptr,
            list_type,
            "list_retain",
            callable_storage_abi=elem_storage_abi,
            elem_callable_abi=projected.elem_callable_abi or elem_callable_abi,
            elem_list_elem_callable_abi=(
                projected.elem_list_elem_callable_abi or elem_list_elem_callable_abi
            ),
            elem_tuple_elem_callable_abis=(
                projected.elem_tuple_elem_callable_abis or elem_tuple_elem_callable_abis
            ),
            elem_tuple_elem_list_elem_callable_abis=(
                projected.elem_tuple_elem_list_elem_callable_abis
                or elem_tuple_elem_list_elem_callable_abis
            ),
            elem_tuple_elem_tuple_elem_callable_abis=(
                projected.elem_tuple_elem_tuple_elem_callable_abis
                or elem_tuple_elem_tuple_elem_callable_abis
            ),
            elem_tuple_elem_dict_value_callable_abis=(
                projected.elem_tuple_elem_dict_value_callable_abis
                or elem_tuple_elem_dict_value_callable_abis
            ),
            elem_dict_value_callable_abi=(
                projected.elem_dict_value_callable_abi or elem_dict_value_callable_abi
            ),
            elem_dict_value_list_elem_callable_abi=(
                projected.elem_dict_value_list_elem_callable_abi
                or elem_dict_value_list_elem_callable_abi
            ),
            elem_dict_value_tuple_elem_callable_abis=(
                projected.elem_dict_value_tuple_elem_callable_abis
                or elem_dict_value_tuple_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_list_elem_callable_abis=(
                projected.elem_dict_value_tuple_elem_list_elem_callable_abis
                or elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=(
                projected.elem_dict_value_tuple_elem_tuple_elem_callable_abis
                or elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=(
                projected.elem_dict_value_tuple_elem_dict_value_callable_abis
                or elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
        )
