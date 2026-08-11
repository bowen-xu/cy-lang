"""绑定 dict callable metadata 并选择 dict value LLVM layout。"""

from __future__ import annotations

from typing import override

from cyc.codegen.dict_container_contracts import (
    DictContainerMetadata,
    DictValueTypeMetadata,
    bind_dict_value_variable_metadata,
    bind_dict_variable_metadata,
    dict_value_storage_abi,
    required_value_type,
)
from cyc.codegen.dict_container_host import DictContainerHost
from cyc.hir.nodes import HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["DictContainerMetadataAndTypesMixin"]

type _NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class DictContainerMetadataAndTypesMixin(DictContainerHost):
    """维护 dict MIR metadata 与 value backend 类型选择。"""

    @override
    def _bind_dict_value_metadata_from_meta(
        self,
        var: MirVar,
        metadata: DictContainerMetadata,
    ) -> None:
        """把 dict value callable ABI metadata 绑定到 MIR value。"""

        bind_dict_value_variable_metadata(var, metadata)

    @override
    def _bind_dict_metadata_from_meta(
        self,
        var: MirVar,
        metadata: DictContainerMetadata,
    ) -> None:
        """把 dict-level callable ABI metadata 绑定到 MIR value。"""

        bind_dict_variable_metadata(var, metadata)

    @override
    def _llvm_dict_value_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
    ) -> object:
        """按 HIR type 与 recursive callable ABI 返回 dict value LLVM 类型。"""

        return self._llvm_container_storage_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
            clean_callable=clean_callable,
            ref_inner_callable_abi=ref_inner_callable_abi,
            tuple_elem_callable_abis=tuple_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
        )

    @override
    def _dict_value_type_metadata(
        self,
        metadata: DictContainerMetadata,
    ) -> DictValueTypeMetadata:
        """返回 dict value layout 所需的固定 metadata。"""

        return DictValueTypeMetadata(
            callable_storage_abi=dict_value_storage_abi(metadata),
            clean_callable=metadata.get("value_callable_abi") == "clean",
            ref_inner_callable_abi=metadata.get("value_ref_inner_callable_abi"),
            tuple_elem_callable_abis=metadata.get("value_tuple_elem_callable_abis"),
            tuple_elem_tuple_elem_callable_abis=metadata.get(
                "value_tuple_elem_tuple_elem_callable_abis"
            ),
        )

    @override
    def _llvm_dict_value_type_from_meta(
        self,
        metadata: DictContainerMetadata,
    ) -> object:
        """按 dict MIR metadata 生成 value LLVM 类型。"""

        return self._llvm_dict_value_type(
            required_value_type(metadata),
            **self._dict_value_type_metadata(metadata),
        )
