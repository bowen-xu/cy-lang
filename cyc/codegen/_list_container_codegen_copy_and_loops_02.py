"""List container codegen 的 copy_and_loops 职责分片 2。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.container_list import (
    CallableStorageAbi,
)

class _ListContainerCodegenCopyAndLoops02:
    """封装 copy_and_loops 相关的 list/array LLVM 生成。"""

    def _emit_list_clone_loop(
        self,
        clone,
        source,
        length,
        get_fn,
        elem_hir_type,
        elem_type,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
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
    ) -> None:
        current_func = self._current_function()
        cond_block = self._append_basic_block(current_func, f"{name}_cond")
        body_block = self._append_basic_block(current_func, f"{name}_body")
        done_block = self._append_basic_block(current_func, f"{name}_done")
        idx_slot = self._alloca(self._int64, name=f"{name}_idx")
        self._store(self._const_i64(0), idx_slot)
        self._branch(cond_block)

        self._position_at_end(cond_block)
        idx = self._load(idx_slot, name=f"{name}_idx_value")
        has_next = self._icmp_unsigned("<", idx, length, name=f"{name}_has_next")
        self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        raw = self._call(get_fn, [source, idx], name=f"{name}_elem_raw")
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
            dict_value_tuple_elem_list_elem_callable_abis=dict_value_tuple_elem_list_elem_callable_abis,
            dict_value_tuple_elem_tuple_elem_callable_abis=dict_value_tuple_elem_tuple_elem_callable_abis,
            dict_value_tuple_elem_dict_value_callable_abis=dict_value_tuple_elem_dict_value_callable_abis,
        )
        self._emit_list_append(clone, retained, elem_type)
        next_idx = self._add(idx, self._const_i64(1), name=f"{name}_next_idx")
        self._store(next_idx, idx_slot)
        self._branch(cond_block)

        self._position_at_end(done_block)
