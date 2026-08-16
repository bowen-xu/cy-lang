"""实现 dict value boundary ownership 与逐 entry 复制。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Protocol

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.dict_container_contracts import (
    dict_value_storage_abi,
    projected_dict_value_metadata,
)
from cyc.codegen.dict_container_host import DictContainerHost
from cyc.hir.nodes import HirDictType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

if TYPE_CHECKING:
    class _DictContainerHostBase:
        pass
else:
    _DictContainerHostBase = DictContainerHost

__all__: list[str] = ["DictContainerRetainAndCopyMixin"]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class _DictRetainHost(Protocol):
    """声明 dict boundary retain 只消费的复制能力。"""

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
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...


class _DictCopyHost(Protocol):
    """声明 dict copy loop 实际消费的窄 IR 与 ownership 能力。"""

    _int64: object

    def _llvm_type(self, hir_type: HirType | None) -> object: ...
    def _llvm_dict_value_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
    ) -> object: ...
    def _hash_lifecycle_callbacks_for_type(
        self, hir_type: HirType
    ) -> tuple[object, object, object]: ...
    def _get_global(self, name: str, module: object | None = None) -> object: ...
    def _const_i64(self, value: int) -> ContainerIRValueLike: ...
    def _abi_sizeof(self, typ: object) -> int: ...
    def _hash_key_kind(self, hir_type: HirType) -> int: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _alloca(self, typ: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _store(self, value: object, pointer: object) -> object: ...
    def _current_function(self) -> object: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _branch(self, block: object) -> object: ...
    def _position_at_end(self, block: object) -> None: ...
    def _load(self, pointer: object, *, name: str = "") -> ContainerIRValueLike: ...
    def _icmp_unsigned(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _retain_value_for_container_boundary(
        self,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
        dict_value_list_elem_callable_abi: str | None = None,
        dict_value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...]
        | None = None,
        dict_value_tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        dict_value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...
    def _emit_dict_set(
        self,
        dict_pointer: ContainerIRValueLike,
        key: ContainerIRValueLike,
        value: ContainerIRValueLike,
        key_type: object,
        value_type: object,
    ) -> None: ...
    def _add(
        self,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...


class DictContainerRetainAndCopyMixin(_DictContainerHostBase):
    """转移 owned dict，或按 key/value lifecycle 创建 retained copy。"""

    def _retain_dict_for_value_boundary(
        self: _DictRetainHost,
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
        """转移 owned dict，或生成逐 entry retained copy。"""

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

    def _emit_dict_copy_value(
        self: _DictCopyHost,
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
        """遍历源 dict，retain 每个 key/value 并构造等价的新 dict。"""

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
        hash_function, equality_function, destructor_function = (
            self._hash_lifecycle_callbacks_for_type(dict_type.key)
        )
        copied = self._call(
            self._get_global("cy_dict_create"),
            [
                self._const_i64(self._abi_sizeof(key_type)),
                self._const_i64(self._abi_sizeof(value_type)),
                self._const_i64(self._hash_key_kind(dict_type.key)),
                hash_function,
                equality_function,
                destructor_function,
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
