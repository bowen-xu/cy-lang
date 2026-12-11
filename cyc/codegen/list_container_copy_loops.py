"""Emit the list copy and element retain loop."""

from __future__ import annotations

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.list_container_contracts import projected_list_element_metadata
from cyc.codegen.list_container_host import ListContainerHost
from cyc.codegen.target_layout import target_storage_size
from cyc.hir.nodes import HirListType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["ListContainerCopyLoopsMixin"]


class ListContainerCopyLoopsMixin:
    """Emit the list clone, in-place retain, and element retain loop."""

    def _emit_list_copy_value(
        self: ListContainerHost,
        list_ptr: ContainerIRValueLike,
        list_type: HirListType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
        """Clone the list and retain each element owned by the new list."""

        projected = projected_list_element_metadata(callable_storage_abi, None)
        elem_callable_abi = projected.elem_callable_abi or elem_callable_abi
        elem_list_elem_callable_abi = (
            projected.elem_list_elem_callable_abi or elem_list_elem_callable_abi
        )
        elem_tuple_elem_callable_abis = (
            projected.elem_tuple_elem_callable_abis or elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_list_elem_callable_abis = (
            projected.elem_tuple_elem_list_elem_callable_abis
            or elem_tuple_elem_list_elem_callable_abis
        )
        elem_tuple_elem_tuple_elem_callable_abis = (
            projected.elem_tuple_elem_tuple_elem_callable_abis
            or elem_tuple_elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_dict_value_callable_abis = (
            projected.elem_tuple_elem_dict_value_callable_abis
            or elem_tuple_elem_dict_value_callable_abis
        )
        elem_dict_value_callable_abi = (
            projected.elem_dict_value_callable_abi or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            projected.elem_dict_value_list_elem_callable_abi
            or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_list_elem_callable_abis
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            projected.elem_dict_value_tuple_elem_dict_value_callable_abis
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        return self._clone_list_with_retained_values(
            list_ptr,
            list_type.inner,
            name,
            callable_storage_abi=callable_storage_abi,
            elem_callable_abi=elem_callable_abi,
            elem_tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            elem_tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            elem_tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            elem_tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            elem_list_elem_callable_abi=elem_list_elem_callable_abi,
            elem_dict_value_callable_abi=elem_dict_value_callable_abi,
            elem_dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            elem_dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            elem_dict_value_tuple_elem_list_elem_callable_abis=(
                elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_tuple_elem_callable_abis=(
                elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            elem_dict_value_tuple_elem_dict_value_callable_abis=(
                elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
        )

    def _retain_list_elements_in_place(
        self: ListContainerHost,
        list_ptr: ContainerIRValueLike,
        elem_hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
    ) -> None:
        """Retain in-place each element in the list that owns recursive resources."""

        projected = projected_list_element_metadata(callable_storage_abi, None)
        elem_callable_abi = projected.elem_callable_abi or elem_callable_abi
        elem_list_elem_callable_abi = (
            projected.elem_list_elem_callable_abi or elem_list_elem_callable_abi
        )
        elem_tuple_elem_callable_abis = (
            projected.elem_tuple_elem_callable_abis or elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_list_elem_callable_abis = (
            projected.elem_tuple_elem_list_elem_callable_abis
            or elem_tuple_elem_list_elem_callable_abis
        )
        elem_tuple_elem_tuple_elem_callable_abis = (
            projected.elem_tuple_elem_tuple_elem_callable_abis
            or elem_tuple_elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_dict_value_callable_abis = (
            projected.elem_tuple_elem_dict_value_callable_abis
            or elem_tuple_elem_dict_value_callable_abis
        )
        elem_dict_value_callable_abi = (
            projected.elem_dict_value_callable_abi or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            projected.elem_dict_value_list_elem_callable_abi
            or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_list_elem_callable_abis
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            projected.elem_dict_value_tuple_elem_dict_value_callable_abis
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        if not self._list_element_needs_value_retain(elem_hir_type):
            return
        elem_callable_clean = elem_callable_abi == "clean"
        len_fn = self._get_global("cy_list_len")
        get_fn = self._get_global("cy_list_get_ref")
        length = self._call(len_fn, [list_ptr], name=f"{name}_len")
        self._emit_list_retain_loop(
            list_ptr,
            length,
            get_fn,
            elem_hir_type,
            self._llvm_list_elem_type(
                elem_hir_type,
                callable_storage_abi=callable_storage_abi,
                clean_callable=elem_callable_clean,
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            ),
            name,
            callable_storage_abi=callable_storage_abi,
            clean_callable=elem_callable_clean,
            list_elem_callable_abi=elem_list_elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=elem_dict_value_callable_abi,
            dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=(
                elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            dict_value_tuple_elem_tuple_elem_callable_abis=(
                elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            dict_value_tuple_elem_dict_value_callable_abis=(
                elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
        )

    def _clone_list_with_retained_values(
        self: ListContainerHost,
        list_ptr: ContainerIRValueLike,
        elem_hir_type: HirType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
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
        """Create a list clone and establish independent element-wise ownership."""

        projected = projected_list_element_metadata(callable_storage_abi, None)
        elem_callable_abi = projected.elem_callable_abi or elem_callable_abi
        elem_list_elem_callable_abi = (
            projected.elem_list_elem_callable_abi or elem_list_elem_callable_abi
        )
        elem_tuple_elem_callable_abis = (
            projected.elem_tuple_elem_callable_abis or elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_list_elem_callable_abis = (
            projected.elem_tuple_elem_list_elem_callable_abis
            or elem_tuple_elem_list_elem_callable_abis
        )
        elem_tuple_elem_tuple_elem_callable_abis = (
            projected.elem_tuple_elem_tuple_elem_callable_abis
            or elem_tuple_elem_tuple_elem_callable_abis
        )
        elem_tuple_elem_dict_value_callable_abis = (
            projected.elem_tuple_elem_dict_value_callable_abis
            or elem_tuple_elem_dict_value_callable_abis
        )
        elem_dict_value_callable_abi = (
            projected.elem_dict_value_callable_abi or elem_dict_value_callable_abi
        )
        elem_dict_value_list_elem_callable_abi = (
            projected.elem_dict_value_list_elem_callable_abi
            or elem_dict_value_list_elem_callable_abi
        )
        elem_dict_value_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_list_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_list_elem_callable_abis
            or elem_dict_value_tuple_elem_list_elem_callable_abis
        )
        elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
            projected.elem_dict_value_tuple_elem_tuple_elem_callable_abis
            or elem_dict_value_tuple_elem_tuple_elem_callable_abis
        )
        elem_dict_value_tuple_elem_dict_value_callable_abis = (
            projected.elem_dict_value_tuple_elem_dict_value_callable_abis
            or elem_dict_value_tuple_elem_dict_value_callable_abis
        )
        elem_callable_clean = elem_callable_abi == "clean"
        elem_type = self._llvm_list_elem_type(
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=elem_callable_clean,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
        )
        create = self._get_global("cy_list_create")
        clone = self._call(
            create,
            [
                target_storage_size(self, elem_type),
            ],
            name=name,
        )
        len_fn = self._get_global("cy_list_len")
        get_fn = self._get_global("cy_list_get_ref")
        length = self._call(len_fn, [list_ptr], name=f"{name}_len")
        self._emit_list_clone_loop(
            clone,
            list_ptr,
            length,
            get_fn,
            elem_hir_type,
            elem_type,
            name,
            callable_storage_abi=callable_storage_abi,
            clean_callable=elem_callable_clean,
            list_elem_callable_abi=elem_list_elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=elem_tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=elem_tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=elem_tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=elem_dict_value_callable_abi,
            dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=elem_dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=(
                elem_dict_value_tuple_elem_list_elem_callable_abis
            ),
            dict_value_tuple_elem_tuple_elem_callable_abis=(
                elem_dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            dict_value_tuple_elem_dict_value_callable_abis=(
                elem_dict_value_tuple_elem_dict_value_callable_abis
            ),
        )
        return clone

    def _emit_list_retain_loop(
        self: ListContainerHost,
        list_ptr: ContainerIRValueLike,
        length: ContainerIRValueLike,
        get_fn: ContainerIRFunctionLike,
        elem_hir_type: HirType,
        elem_type: object,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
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
    ) -> None:
        """Emit the loop that retains elements in-place on the original list storage."""

        current_func = self._current_function()
        cond_block = self._append_basic_block(current_func, f"{name}_cond")
        body_block = self._append_basic_block(current_func, f"{name}_body")
        retain_block = self._append_basic_block(current_func, f"{name}_retain")
        step_block = self._append_basic_block(current_func, f"{name}_step")
        done_block = self._append_basic_block(current_func, f"{name}_done")
        is_init_fn = self._get_global("cy_list_elem_is_initialized")
        idx_slot = self._alloca(self._int64, name=f"{name}_idx")
        _ = self._store(self._const_i64(0), idx_slot)
        _ = self._branch(cond_block)

        self._position_at_end(cond_block)
        idx = self._load(idx_slot, name=f"{name}_idx_value")
        has_next = self._icmp_unsigned("<", idx, length, name=f"{name}_has_next")
        _ = self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        state_i64 = self._call(
            is_init_fn, [list_ptr, idx], name=f"{name}_elem_state"
        )
        is_init = self._icmp_unsigned(
            "!=", state_i64, self._const_i64(0), name=f"{name}_elem_init"
        )
        _ = self._cbranch(is_init, retain_block, step_block)

        self._position_at_end(retain_block)
        raw = self._call(get_fn, [list_ptr, idx], name=f"{name}_elem_raw")
        elem_ptr = self._bitcast(raw, self._ptr_to(elem_type), name=f"{name}_elem")
        elem = self._load(elem_ptr, name=f"{name}_value")
        retained = self._retain_value_for_container_boundary(
            elem,
            elem_hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            list_elem_callable_abi=list_elem_callable_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            dict_value_callable_abi=dict_value_callable_abi,
            dict_value_list_elem_callable_abi=dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=dict_value_tuple_elem_callable_abis,
            dict_value_tuple_elem_list_elem_callable_abis=(
                dict_value_tuple_elem_list_elem_callable_abis
            ),
            dict_value_tuple_elem_tuple_elem_callable_abis=(
                dict_value_tuple_elem_tuple_elem_callable_abis
            ),
            dict_value_tuple_elem_dict_value_callable_abis=(
                dict_value_tuple_elem_dict_value_callable_abis
            ),
        )
        _ = self._store(retained, elem_ptr)
        _ = self._branch(step_block)

        self._position_at_end(step_block)
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        _ = self._store(next_idx, idx_slot)
        _ = self._branch(cond_block)

        self._position_at_end(done_block)
