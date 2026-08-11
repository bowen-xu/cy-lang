"""分派 container free，并释放 runtime-backed container。"""

from __future__ import annotations

from typing import override

from cyc.codegen.container_cleanup_contracts import (
    ContainerCleanupMetadata,
    ContainerFreeKeywordArguments,
    container_child_callable_storage_abi,
    container_free_keyword_arguments,
    container_kind,
    container_type,
)
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupContainerKind
from cyc.mir.ir import MirOperand

__all__: list[str] = ["ContainerCleanupFreeDispatchMixin"]


class ContainerCleanupFreeDispatchMixin(ContainerCleanupHost):
    """分派 container cleanup，并在析构元素后释放 runtime storage。"""

    @override
    def _emit_container_free(
        self,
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

    @override
    def _container_free_kwargs_from_meta(
        self,
        metadata: ContainerCleanupMetadata,
    ) -> ContainerFreeKeywordArguments:
        """返回 free emitter 的完整强类型 callable metadata 参数。"""

        return container_free_keyword_arguments(metadata)

    @override
    def _emit_container_free_value(
        self,
        ptr: object,
        kind: CleanupContainerKind,
        container_type: HirType,
        *,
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

        fn_name = "cy_set_free"
        if kind == "list":
            elem_storage_abi = container_child_callable_storage_abi(
                callable_storage_abi,
                "list",
            )
            self._emit_list_element_dtors(
                ptr,
                container_type,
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
            fn_name = "cy_list_free"
        elif kind == "dict":
            value_storage_abi = container_child_callable_storage_abi(
                callable_storage_abi,
                "dict",
            )
            self._emit_dict_value_dtors(
                ptr,
                container_type,
                callable_storage_abi=value_storage_abi,
                value_callable_abi=value_callable_abi,
                value_list_elem_callable_abi=value_list_elem_callable_abi,
                value_tuple_elem_callable_abis=value_tuple_elem_callable_abis,
                value_tuple_elem_list_elem_callable_abis=value_tuple_elem_list_elem_callable_abis,
                value_tuple_elem_tuple_elem_callable_abis=value_tuple_elem_tuple_elem_callable_abis,
                value_tuple_elem_dict_value_callable_abis=value_tuple_elem_dict_value_callable_abis,
            )
            fn_name = "cy_dict_free"
        fn = self._get_global(fn_name)
        _ = self._call(
            fn,
            [self._coerce_value_to_type(ptr, self._ptr_to(self._int8))],
        )
