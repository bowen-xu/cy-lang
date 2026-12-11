"""Emit the loop that clones the source list into the destination list."""

from __future__ import annotations

from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.list_container_host import ListContainerHost
from cyc.hir.nodes import (
    HirCrefType,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUrefType,
    HirVrefType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["ListContainerCloneLoopMixin"]


class ListContainerCloneLoopMixin:
    """Load elements from the source list, retain them, and append to the clone."""

    def _emit_list_clone_loop(
        self: ListContainerHost,
        clone: ContainerIRValueLike,
        source: ContainerIRValueLike,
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
        """Emit the retained element copy loop from source to clone."""

        current_func = self._current_function()
        cond_block = self._append_basic_block(current_func, f"{name}_cond")
        body_block = self._append_basic_block(current_func, f"{name}_body")
        done_block = self._append_basic_block(current_func, f"{name}_done")
        track_state = not isinstance(
            elem_hir_type,
            (HirPrimitiveType, HirRefType, HirCrefType, HirUrefType, HirVrefType),
        )
        idx_slot = self._alloca(self._int64, name=f"{name}_idx")
        _ = self._store(self._const_i64(0), idx_slot)
        _ = self._branch(cond_block)

        self._position_at_end(cond_block)
        idx = self._load(idx_slot, name=f"{name}_idx_value")
        has_next = self._icmp_unsigned("<", idx, length, name=f"{name}_has_next")
        _ = self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        raw = self._call(get_fn, [source, idx], name=f"{name}_elem_raw")
        uninit_block: object | None = None
        step_block: object | None = None
        if track_state:
            init_block = self._append_basic_block(current_func, f"{name}_init")
            uninit_block = self._append_basic_block(current_func, f"{name}_uninit")
            step_block = self._append_basic_block(current_func, f"{name}_step")
            is_init_fn = self._get_global("cy_list_elem_is_initialized")
            state_i64 = self._call(
                is_init_fn, [source, idx], name=f"{name}_elem_state"
            )
            is_init = self._icmp_unsigned(
                "!=", state_i64, self._const_i64(0), name=f"{name}_elem_init"
            )
            _ = self._cbranch(is_init, init_block, uninit_block)
            self._position_at_end(init_block)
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
        self._emit_list_append(clone, retained, elem_type)
        if track_state and uninit_block is not None and step_block is not None:
            _ = self._branch(step_block)
            self._position_at_end(uninit_block)
            # Move only raw bytes for incomplete slots and keep them uninitialized to avoid retaining or destroying invalid members.
            len_fn = self._get_global("cy_list_len")
            append_fn = self._get_global("cy_list_append")
            set_init_fn = self._get_global("cy_list_elem_set_initialized")
            clone_idx = self._call(len_fn, [clone], name=f"{name}_uninit_idx")
            _ = self._call(append_fn, [clone, raw])
            _ = self._call(set_init_fn, [clone, clone_idx, self._const_i64(0)])
            _ = self._branch(step_block)
            self._position_at_end(step_block)
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        _ = self._store(next_idx, idx_slot)
        _ = self._branch(cond_block)

        self._position_at_end(done_block)
