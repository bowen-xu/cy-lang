"""Copy callable, container, and variant elements in a tuple that require retain."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from cyc.codegen import callable_storage_meta
from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.memory_contracts import (
    IRValueLike,
    TupleChildCallableMetadata,
)
from cyc.codegen.memory_host import MemoryCodegenMixinBase
from cyc.hir.nodes import (
    HirArrayType,
    HirFuncType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["MemoryCodegenTupleCopyMixin"]


type _StorageAbiProjection = Callable[
    [CallableStorageAbi | None],
    CallableStorageAbi | None,
]

_dict_value_storage_abi = cast(
    _StorageAbiProjection,
    callable_storage_meta.dict_value_callable_storage_abi,
)
_list_element_storage_abi = cast(
    _StorageAbiProjection,
    callable_storage_meta.list_element_callable_storage_abi,
)
_set_element_storage_abi = cast(
    _StorageAbiProjection,
    callable_storage_meta.set_element_callable_storage_abi,
)


class MemoryCodegenTupleCopyMixin:
    """Handle recursive element copy/retain at a tuple value boundary."""

    def _emit_tuple_copy_value(
        self: MemoryCodegenMixinBase,
        tuple_value: IRValueLike,
        tuple_type: HirTupleType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None,
            ...,
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike:
        copied = tuple_value
        for index, element_type in enumerate(tuple_type.elements):
            element_metadata = cast(
                TupleChildCallableMetadata,
                cast(
                    object,
                    callable_storage_meta.tuple_child_callable_storage_metadata(
                        index,
                        callable_storage_abi=callable_storage_abi,
                        elem_callable_abis=tuple_elem_callable_abis,
                        elem_list_elem_callable_abis=(
                            tuple_elem_list_elem_callable_abis
                        ),
                        elem_tuple_elem_callable_abis=(
                            tuple_elem_tuple_elem_callable_abis
                        ),
                        elem_dict_value_callable_abis=(
                            tuple_elem_dict_value_callable_abis
                        ),
                    ),
                ),
            )
            child_storage_abi = element_metadata["callable_storage_abi"]
            if child_storage_abi is not None:
                # Recursive ABI is authoritative; do not propagate compatibility projection fields to children.
                copied = self._emit_tuple_element_copy(
                    copied,
                    index,
                    element_type,
                    callable_storage_abi=child_storage_abi,
                    callable_abi=element_metadata["callable_abi"],
                )
            else:
                copied = self._emit_tuple_element_copy(
                    copied,
                    index,
                    element_type,
                    callable_abi=element_metadata["callable_abi"],
                    list_elem_callable_abi=(element_metadata["list_elem_callable_abi"]),
                    tuple_elem_callable_abis=(
                        element_metadata["tuple_elem_callable_abis"]
                    ),
                    dict_value_callable_abi=(
                        element_metadata["dict_value_callable_abi"]
                    ),
                )
        return cast(ContainerIRValueLike, copied)

    def _emit_tuple_element_copy(
        self: MemoryCodegenMixinBase,
        tuple_value: IRValueLike,
        index: int,
        element_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> IRValueLike:
        _ = (list_elem_callable_abi, dict_value_callable_abi)
        if isinstance(element_type, HirFuncType):
            is_clean_callable = self._callable_metadata_uses_clean_abi(
                callable_abi=callable_abi,
                callable_storage_abi=callable_storage_abi,
            )
            if not is_clean_callable:
                reject_legacy_callable_value_generation("tuple callable element copy")
            element = self._extract_value(
                tuple_value,
                index,
                name="tuple_copy_callable",
            )
            copied = self._emit_callable_copy_value(
                element,
                element_type,
                clean=True,
            )
            return self._insert_value(
                tuple_value,
                copied,
                index,
                name="tuple_copy_value",
            )
        if isinstance(element_type, HirArrayType):
            element = self._extract_value(
                tuple_value,
                index,
                name="tuple_copy_array",
            )
            array_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "array"
                else None
            )
            copied = self._retain_array_for_value_boundary(
                element,
                element_type,
                callable_storage_abi=array_storage_abi,
            )
            return self._insert_value(
                tuple_value,
                copied,
                index,
                name="tuple_copy_value",
            )
        if is_variant_family_type(element_type):
            element = self._extract_value(
                tuple_value,
                index,
                name="tuple_copy_variant",
            )
            variant_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "variant"
                else None
            )
            copied = self._retain_variant_for_value_boundary(
                element,
                element_type,
                callable_storage_abi=variant_storage_abi,
            )
            return self._insert_value(
                tuple_value,
                copied,
                index,
                name="tuple_copy_value",
            )
        if isinstance(element_type, HirTupleType):
            element = self._extract_value(
                tuple_value,
                index,
                name="tuple_copy_nested",
            )
            tuple_storage_abi = (
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None
            )
            copied = self._emit_tuple_copy_value(
                element,
                element_type,
                callable_storage_abi=tuple_storage_abi,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
            )
            return self._insert_value(
                tuple_value,
                copied,
                index,
                name="tuple_copy_value",
            )
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        if cleanup_host._class_needs_owned_copy(element_type):
            element = self._extract_value(
                tuple_value,
                index,
                name="tuple_copy_class",
            )
            copied = cleanup_host._retain_class_for_value_boundary(
                element,
                element_type,
            )
            return self._insert_value(
                tuple_value,
                copied,
                index,
                name="tuple_copy_value",
            )
        return tuple_value
