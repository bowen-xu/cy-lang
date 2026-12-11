"""Implement dict value boundary ownership and per-entry copying."""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.dict_container_contracts import (
    dict_value_storage_abi,
    projected_dict_value_metadata,
)
from cyc.codegen.dict_container_host import DictContainerHost
from cyc.codegen.target_layout import target_storage_size
from cyc.hir.nodes import HirDictType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["DictContainerRetainAndCopyMixin"]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class DictContainerRetainAndCopyMixin(  # pyright: ignore[reportImplicitAbstractClass]  # Host
    DictContainerHost,
):
    """Transfer an owned dict, or create a retained copy according to key/value lifecycle."""

    @override
    def _retain_dict_for_value_boundary(
        self,
        dict_pointer: ContainerIRValueLike,
        dict_type: HirDictType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike:
        """Transfer an owned dict, or produce a per-entry retained copy."""

        if source_var is not None and source_var.owns_cleanup_resource("dict"):
            source_var.mark_cleanup_ownership_moved("dict")
            return dict_pointer
        value_storage_abi = callable_storage_abi or dict_value_storage_abi(
            source_var.callable_storage_abi if source_var else None
        )
        projected = projected_dict_value_metadata(value_storage_abi, source_var)
        return self._emit_dict_copy_value(
            dict_pointer,
            dict_type,
            "dict_retain",
            callable_storage_abi=value_storage_abi,
            value_callable_abi=(projected.value_callable_abi or value_callable_abi),
            value_list_elem_callable_abi=(
                projected.value_list_elem_callable_abi or value_list_elem_callable_abi
            ),
            value_tuple_elem_callable_abis=(
                projected.value_tuple_elem_callable_abis
                or value_tuple_elem_callable_abis
            ),
            value_tuple_elem_list_elem_callable_abis=(
                projected.value_tuple_elem_list_elem_callable_abis
                or value_tuple_elem_list_elem_callable_abis
            ),
            value_tuple_elem_tuple_elem_callable_abis=(
                projected.value_tuple_elem_tuple_elem_callable_abis
                or value_tuple_elem_tuple_elem_callable_abis
            ),
            value_tuple_elem_dict_value_callable_abis=(
                projected.value_tuple_elem_dict_value_callable_abis
                or value_tuple_elem_dict_value_callable_abis
            ),
        )

    @override
    def _emit_dict_copy_value(
        self,
        dict_pointer: ContainerIRValueLike,
        dict_type: HirDictType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike:
        """Iterate over the source dict, retain each key/value, and construct an equivalent new dict."""

        projected = projected_dict_value_metadata(callable_storage_abi, None)
        value_callable_abi = projected.value_callable_abi or value_callable_abi
        value_list_elem_callable_abi = (
            projected.value_list_elem_callable_abi or value_list_elem_callable_abi
        )
        value_tuple_elem_callable_abis = (
            projected.value_tuple_elem_callable_abis or value_tuple_elem_callable_abis
        )
        value_tuple_elem_list_elem_callable_abis = (
            projected.value_tuple_elem_list_elem_callable_abis
            or value_tuple_elem_list_elem_callable_abis
        )
        value_tuple_elem_tuple_elem_callable_abis = (
            projected.value_tuple_elem_tuple_elem_callable_abis
            or value_tuple_elem_tuple_elem_callable_abis
        )
        value_tuple_elem_dict_value_callable_abis = (
            projected.value_tuple_elem_dict_value_callable_abis
            or value_tuple_elem_dict_value_callable_abis
        )
        key_type = self._llvm_type(dict_type.key)
        value_type = self._llvm_dict_value_type(
            dict_type.value,
            callable_storage_abi=callable_storage_abi,
            clean_callable=value_callable_abi == "clean",
            tuple_elem_callable_abis=value_tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=(
                value_tuple_elem_tuple_elem_callable_abis
            ),
        )
        def lifecycle_callbacks() -> tuple[
            ContainerIRFunctionLike, ContainerIRFunctionLike, ContainerIRFunctionLike
        ]:
            return (
                self._hash_lifecycle_callbacks_for_type(dict_type.key)
            )

        hash_function, equality_function, destructor_function = (
            lifecycle_callbacks()
        )
        # Active exception cleanup uses the destructor variant that skips sibling cleanup, selected by the runtime at free.
        active_destructor_function = cast(
            ContainerCleanupHost, cast(object, self)
        )._active_cleanup_variant(lambda: lifecycle_callbacks()[2])
        copied = self._call(
            self._get_global("cy_dict_create_ex"),
            [
                target_storage_size(self, key_type),
                target_storage_size(self, value_type),
                self._const_i64(self._hash_key_kind(dict_type.key)),
                hash_function,
                equality_function,
                destructor_function,
                active_destructor_function,
            ],
            name=name,
        )
        length = self._call(
            self._get_global("cy_dict_len"),
            [dict_pointer],
            name=f"{name}_len",
        )
        index_slot = self._alloca(self._int64, name=f"{name}_idx")
        _ = self._store(self._const_i64(0), index_slot)

        current_function = self._current_function()
        condition_block = self._append_basic_block(current_function, f"{name}_cond")
        body_block = self._append_basic_block(current_function, f"{name}_body")
        done_block = self._append_basic_block(current_function, f"{name}_done")
        _ = self._branch(condition_block)

        self._position_at_end(condition_block)
        index = self._load(index_slot, name=f"{name}_idx_value")
        has_next = self._icmp_unsigned("<", index, length, name=f"{name}_has_next")
        _ = self._cbranch(has_next, body_block, done_block)

        self._position_at_end(body_block)
        key_raw = self._call(
            self._get_global("cy_dict_key_ref"),
            [dict_pointer, index],
            name=f"{name}_key_raw",
        )
        value_raw = self._call(
            self._get_global("cy_dict_value_ref"),
            [dict_pointer, index],
            name=f"{name}_value_raw",
        )
        key_pointer = self._bitcast(
            key_raw,
            self._ptr_to(key_type),
            name=f"{name}_key",
        )
        value_pointer = self._bitcast(
            value_raw,
            self._ptr_to(value_type),
            name=f"{name}_value",
        )
        key = self._retain_value_for_container_boundary(
            self._load(key_pointer, name=f"{name}_key_value"),
            dict_type.key,
        )
        value = self._retain_value_for_container_boundary(
            self._load(value_pointer, name=f"{name}_value"),
            dict_type.value,
            callable_storage_abi=callable_storage_abi,
            clean_callable=value_callable_abi == "clean",
            list_elem_callable_abi=value_list_elem_callable_abi,
            tuple_elem_callable_abis=value_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=(
                value_tuple_elem_list_elem_callable_abis
            ),
            tuple_elem_tuple_elem_callable_abis=(
                value_tuple_elem_tuple_elem_callable_abis
            ),
            tuple_elem_dict_value_callable_abis=(
                value_tuple_elem_dict_value_callable_abis
            ),
        )
        self._emit_dict_set(copied, key, value, key_type, value_type)
        next_index = self._add(index, self._const_i64(1), name=f"{name}_next_idx")
        _ = self._store(next_index, index_slot)
        _ = self._branch(condition_block)

        self._position_at_end(done_block)
        return copied
