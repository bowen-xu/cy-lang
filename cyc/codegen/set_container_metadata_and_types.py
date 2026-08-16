"""绑定 set callable metadata 并选择 set element LLVM layout。"""

from __future__ import annotations

from typing import Protocol

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.set_container_contracts import (
    SetContainerElementTypeMetadata,
    SetContainerMetadata,
    bind_set_element_variable_metadata,
    bind_set_variable_metadata,
    required_element_type,
    set_element_storage_abi,
)
from cyc.codegen.set_container_host import SetContainerHost
from cyc.hir.nodes import HirArrayType, HirFuncType, HirTupleType, HirType
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["SetContainerMetadataAndTypesMixin"]


class _SetElementTypeHost(Protocol):
    """声明 set element layout 选择所需的类型映射能力。"""

    def _callable_metadata_uses_clean_abi(
        self,
        *,
        callable_abi: str | None = None,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> bool: ...
    def _llvm_clean_callable_type(self, hir_type: HirFuncType) -> object: ...
    def _llvm_tuple_type_for_abi(
        self,
        hir_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        elem_callable_abis: tuple[str | None, ...] | None = None,
        elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
    ) -> object: ...
    def _llvm_type_for_callable_storage_abi(
        self,
        hir_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _llvm_type(self, hir_type: HirType | None) -> object: ...


class SetContainerMetadataAndTypesMixin:
    """维护 set MIR metadata 与 element backend 类型选择。"""

    def _bind_set_element_metadata_from_meta(
        self: _SetElementTypeHost,
        var: MirVar,
        metadata: SetContainerMetadata,
        element_storage_abi: CallableStorageAbi | None,
    ) -> None:
        """把 set element callable ABI metadata 绑定到 MIR value。"""

        bind_set_element_variable_metadata(var, metadata, element_storage_abi)

    def _bind_set_metadata_from_meta(
        self: SetContainerHost,
        var: MirVar,
        metadata: SetContainerMetadata,
    ) -> None:
        """把 set-level callable ABI metadata 绑定到 MIR value。"""

        bind_set_variable_metadata(var, metadata)

    def _llvm_set_elem_type(
        self: SetContainerHost,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
    ) -> object:
        """按 HIR type 与 recursive callable ABI 返回 set element LLVM 类型。"""

        if isinstance(hir_type, HirFuncType) and (
            clean_callable
            or self._callable_metadata_uses_clean_abi(
                callable_storage_abi=callable_storage_abi
            )
        ):
            return self._llvm_clean_callable_type(hir_type)
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or (
                callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
            )
        ):
            tuple_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None
            )
            return self._llvm_tuple_type_for_abi(
                hir_type,
                callable_storage_abi=tuple_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
            )
        if (
            isinstance(hir_type, HirArrayType)
            and callable_storage_abi is not None
            and callable_storage_abi.kind == "array"
        ):
            return self._llvm_type_for_callable_storage_abi(
                hir_type,
                callable_storage_abi,
            )
        return self._llvm_type(hir_type)

    def _set_element_type_metadata(
        self: SetContainerHost,
        metadata: SetContainerMetadata,
    ) -> SetContainerElementTypeMetadata:
        """返回 set element layout 所需的固定 metadata。"""

        return SetContainerElementTypeMetadata(
            callable_storage_abi=set_element_storage_abi(metadata),
            clean_callable=metadata.get("elem_callable_abi") == "clean",
            tuple_elem_callable_abis=metadata.get("elem_tuple_elem_callable_abis"),
            tuple_elem_tuple_elem_callable_abis=metadata.get(
                "elem_tuple_elem_tuple_elem_callable_abis"
            ),
        )

    def _llvm_set_elem_type_from_meta(
        self: SetContainerHost,
        metadata: SetContainerMetadata,
    ) -> object:
        """按 set MIR metadata 生成元素 LLVM 类型。"""

        return self._llvm_set_elem_type(
            required_element_type(metadata),
            **self._set_element_type_metadata(metadata),
        )

    def _emit_set_add(
        self: SetContainerHost,
        set_pointer: ContainerIRValueLike,
        value: ContainerIRValueLike,
        element_type: object,
    ) -> None:
        """把一个已经完成 boundary retain 的元素插入 set。"""

        value_pointer = self._emit_temp_ptr(value, element_type, "set_add_value")
        function = self._get_global("cy_set_add")
        _ = self._call(function, [set_pointer, value_pointer])
