"""Implement set value boundary ownership and element-wise copying."""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
)
from cyc.codegen.set_container_contracts import (
    projected_set_element_metadata,
    set_element_storage_abi,
)
from cyc.codegen.set_container_host import SetContainerHost
from cyc.codegen.target_layout import target_storage_size
from cyc.hir.nodes import HirSetType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["SetContainerRetainAndCopyMixin"]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class SetContainerRetainAndCopyMixin(  # pyright: ignore[reportImplicitAbstractClass]  # host
    SetContainerHost,
):
    """Transfer an owned set, or create a retained copy via element lifecycle callbacks."""

    @override
    def _retain_set_for_value_boundary(
        self,
        set_pointer: ContainerIRValueLike,
        set_type: HirSetType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike:
        """Transfer an owned set, or generate an element-wise retained copy."""

        if source_var is not None and source_var.owns_cleanup_resource("set"):
            source_var.mark_cleanup_ownership_moved("set")
            return set_pointer
        set_storage_abi = callable_storage_abi or (
            source_var.callable_storage_abi if source_var else None
        )
        element_storage_abi = set_element_storage_abi(set_storage_abi)
        projected = projected_set_element_metadata(element_storage_abi, source_var)
        return self._emit_set_copy_value(
            set_pointer,
            set_type,
            "set_retain",
            callable_storage_abi=element_storage_abi,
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

    @override
    def _emit_set_copy_value(
        self,
        set_pointer: ContainerIRValueLike,
        set_type: HirSetType,
        name: str,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abi: str | None = None,
        elem_list_elem_callable_abi: str | None = None,
        elem_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        elem_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_callable_abi: str | None = None,
        elem_dict_value_list_elem_callable_abi: str | None = None,
        elem_dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        elem_dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis
        | None = None,
        elem_dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike:
        """Iterate over the source set, retain each element, and construct an equivalent new set."""

        projected = projected_set_element_metadata(callable_storage_abi, None)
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
        clean_callable = elem_callable_abi == "clean"
        element_type = self._llvm_set_elem_type(
            set_type.inner,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=(
                elem_tuple_elem_tuple_elem_callable_abis
            ),
        )
        create = self._get_global("cy_set_create_ex")

        def lifecycle_callbacks() -> tuple[
            ContainerIRFunctionLike, ContainerIRFunctionLike, ContainerIRFunctionLike
        ]:
            return self._hash_lifecycle_callbacks_for_type(
                set_type.inner,
                callable_storage_abi=callable_storage_abi,
                callable_abi=elem_callable_abi,
                tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=(
                    elem_tuple_elem_list_elem_callable_abis
                ),
                tuple_elem_tuple_elem_callable_abis=(
                    elem_tuple_elem_tuple_elem_callable_abis
                ),
                tuple_elem_dict_value_callable_abis=(
                    elem_tuple_elem_dict_value_callable_abis
                ),
            )

        hash_function, equality_function, destructor_function = (
            lifecycle_callbacks()
        )
        # Copied set shares the same plain/active element destructor pair as the source set.
        active_destructor_function = cast(
            ContainerCleanupHost, cast(object, self)
        )._active_cleanup_variant(lambda: lifecycle_callbacks()[2])
        copied = self._call(
            create,
            [
                target_storage_size(self, element_type),
                self._const_i64(self._hash_key_kind(set_type.inner)),
                hash_function,
                equality_function,
                destructor_function,
                active_destructor_function,
            ],
            name=name,
        )
        length = self._call(
            self._get_global("cy_set_len"),
            [set_pointer],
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
        raw = self._call(
            self._get_global("cy_set_elem_ref"),
            [set_pointer, index],
            name=f"{name}_elem_raw",
        )
        element_pointer = self._bitcast(
            raw,
            self._ptr_to(element_type),
            name=f"{name}_elem",
        )
        value = self._load(element_pointer, name=f"{name}_value")
        value = self._retain_value_for_container_boundary(
            value,
            set_type.inner,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            list_elem_callable_abi=elem_list_elem_callable_abi,
            tuple_elem_callable_abis=elem_tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=(
                elem_tuple_elem_list_elem_callable_abis
            ),
            tuple_elem_tuple_elem_callable_abis=(
                elem_tuple_elem_tuple_elem_callable_abis
            ),
            tuple_elem_dict_value_callable_abis=(
                elem_tuple_elem_dict_value_callable_abis
            ),
            dict_value_callable_abi=elem_dict_value_callable_abi,
            dict_value_list_elem_callable_abi=elem_dict_value_list_elem_callable_abi,
            dict_value_tuple_elem_callable_abis=(
                elem_dict_value_tuple_elem_callable_abis
            ),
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
        self._emit_set_add(copied, value, element_type)
        next_index = self._add(index, self._const_i64(1), name=f"{name}_next_idx")
        _ = self._store(next_index, index_slot)
        _ = self._branch(condition_block)

        self._position_at_end(done_block)
        return copied
