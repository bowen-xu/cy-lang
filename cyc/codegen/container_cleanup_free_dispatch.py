"""分派 container free，并释放 runtime-backed container。"""

from __future__ import annotations

from typing import cast

from cyc.codegen.container_cleanup_contracts import (
    ContainerCleanupMetadata,
    ContainerFreeKeywordArguments,
    container_child_callable_storage_abi,
    container_free_keyword_arguments,
    container_kind,
    container_type,
)
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRFunctionLike
from cyc.hir.nodes import HirType
from cyc.hir.type_identity import storage_abi_type_key
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirOperand
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerCleanupFreeDispatchMixin"]


class ContainerCleanupFreeDispatchMixin:
    """分派 container cleanup，并在析构元素后释放 runtime storage。"""

    def _container_free_slot_wrapper(
        self: ContainerCleanupHost, metadata: ContainerCleanupMetadata
    ) -> ContainerIRFunctionLike:
        """取得撤销槽所有权后释放容器的专用清理函数。"""
        hir_type = container_type(metadata)
        if self._is_heap_iterator_type(hir_type):
            with self._cleanup_unwind_mode(metadata.get("active_unwind", False)):
                return self._iterator_dtor_for_type(hir_type, metadata=metadata)
        metadata_key = tuple(
            sorted(
                (key, repr(value)) for key, value in metadata.items() if key != "type"
            )
        )
        identity = storage_abi_type_key(hir_type).stable_text() + repr(metadata_key)
        name = f"__cy_container_owner_dtor_{abi_identity_hash(identity):016x}"
        wrapper = self._func_cache.get(name)
        if wrapper is not None:
            return cast(ContainerIRFunctionLike, wrapper)
        wrapper = self._create_function(name, self._void, [self._ptr_to(self._int8)])
        self._set_linkage(wrapper, "internal")
        self._func_cache[name] = wrapper
        saved_builder = self._builder
        entry = self._append_basic_block(wrapper, "entry")
        self._set_codegen_builder(self._ir_builder_at(entry))
        raw_slot = self._function_args(wrapper)[0]
        slot = self._bitcast(
            raw_slot, self._ptr_to(self._llvm_type(hir_type)), name="container_slot"
        )
        ptr = self._load(slot, name="container_owned")
        active = self._icmp_unsigned(
            "!=", ptr, self._null(self._llvm_type(hir_type)), name="container_is_live"
        )
        cleanup_block = self._append_basic_block(wrapper, "cleanup")
        done_block = self._append_basic_block(wrapper, "done")
        _ = self._cbranch(active, cleanup_block, done_block)
        self._position_at_end(cleanup_block)
        # 一旦开始析构，外围 unwind 不能再次取得同一容器的所有权。
        _ = self._store(self._null(self._llvm_type(hir_type)), slot)
        # metadata 中的清理模式已参与 wrapper 身份；body 必须按该模式发射。
        with self._cleanup_unwind_mode(metadata.get("active_unwind", False)):
            self._emit_container_free_value(
                ptr,
                container_kind(metadata),
                hir_type,
                **self._container_free_kwargs_from_meta(metadata),
            )
        _ = self._branch(done_block)
        self._position_at_end(done_block)
        _ = self._ret_void()
        self._set_codegen_builder(saved_builder)
        return wrapper

    def _emit_container_free_slot(
        self: ContainerCleanupHost,
        operand: MirOperand,
        metadata: ContainerCleanupMetadata,
    ) -> None:
        wrapper = self._container_free_slot_wrapper(metadata)
        slot = self._get_operand(operand)
        _ = self._call(
            wrapper, [self._coerce_value_to_type(slot, self._ptr_to(self._int8))]
        )

    def _emit_container_free(
        self: ContainerCleanupHost,
        operand: MirOperand,
        metadata: ContainerCleanupMetadata,
    ) -> None:
        """降低一个 MIR ``CONTAINER_FREE`` instruction。"""

        kind = container_kind(metadata)
        hir_type = container_type(metadata)
        ptr = self._get_operand(operand)
        self._emit_container_free_value(
            ptr,
            kind,
            hir_type,
            **self._container_free_kwargs_from_meta(metadata),
        )

    def _container_free_kwargs_from_meta(
        self: ContainerCleanupHost,
        metadata: ContainerCleanupMetadata,
    ) -> ContainerFreeKeywordArguments:
        """返回 free emitter 的完整强类型 callable metadata 参数。"""

        return container_free_keyword_arguments(metadata)

    def _emit_container_free_value(
        self: ContainerCleanupHost,
        ptr: object,
        kind: CleanupContainerKind,
        container_type: HirType,
        *,
        may_unwind: bool = True,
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
        value_callable_abi: str | None = None,
        value_list_elem_callable_abi: str | None = None,
        value_tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        value_tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        value_tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        """先析构 container 拥有的元素，再释放 runtime storage。"""

        if kind == "list":
            elem_storage_abi = container_child_callable_storage_abi(
                callable_storage_abi,
                "list",
            )
            self._emit_list_element_dtors(
                ptr,
                container_type,
                may_unwind=may_unwind,
                callable_storage_abi=elem_storage_abi,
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
            self._release_list_storage(ptr)
            return
        if kind == "dict":
            value_storage_abi = container_child_callable_storage_abi(
                callable_storage_abi,
                "dict",
            )
            self._emit_dict_value_dtors(
                ptr,
                container_type,
                may_unwind=may_unwind,
                callable_storage_abi=value_storage_abi,
                value_callable_abi=value_callable_abi,
                value_list_elem_callable_abi=value_list_elem_callable_abi,
                value_tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                value_tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                value_tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                value_tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
            )
        # key/元素析构由 runtime 执行；活动模式下 runtime 对二次异常直接终止。
        self._release_hash_storage(ptr, kind, active=self._cleanup_active_unwind)
