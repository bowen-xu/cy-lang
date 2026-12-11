"""Recursively retain a value at a list element value boundary."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.codegen.list_container_contracts import (
    ListContainerMetadata,
    array_element_llvm_type,
    array_element_storage_abi,
    dict_value_storage_abi,
    list_element_storage_abi,
    projected_list_container_metadata,
    resolved_array_size,
)
from cyc.codegen.list_container_host import ListContainerHost
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirVar

__all__: list[str] = ["ListContainerValueRetainMixin"]


class ListContainerValueRetainMixin:
    """Retain an owned value at a container value boundary based on its HIR type."""

    def _retain_value_for_container_boundary(
        self: ListContainerHost,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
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
    ) -> ContainerIRValueLike:
        """Retain an owned value across a container boundary based on the element HIR type."""

        callable_storage_abi = callable_storage_abi or (
            source_var.callable_storage_abi if source_var else None
        )
        projected = (
            projected_list_container_metadata(
                ListContainerMetadata(callable_storage_abi=callable_storage_abi)
            )
            if callable_storage_abi is not None
            else ListContainerMetadata()
        )
        if isinstance(hir_type, HirFuncType):
            clean = clean_callable or self._callable_metadata_uses_clean_abi(
                callable_abi=projected.get("callable_abi"),
                callable_storage_abi=callable_storage_abi,
            )
            if not clean:
                reject_legacy_callable_value_generation("list callable element retain")
            if (
                source_var is not None
                and source_var.consume_callable_environment_ownership()
            ):
                return value
            return self._emit_callable_copy_value(
                value,
                hir_type,
                clean=True,
            )
        if isinstance(hir_type, HirListType):
            nested_elem_callable_abi = None
            nested_elem_list_elem_callable_abi = None
            if isinstance(hir_type.inner, HirFuncType):
                nested_elem_callable_abi = (
                    projected.get("elem_callable_abi") or list_elem_callable_abi
                )
            elif isinstance(hir_type.inner, HirListType):
                nested_elem_list_elem_callable_abi = (
                    projected.get("elem_list_elem_callable_abi")
                    or list_elem_callable_abi
                )
            nested_elem_dict_value_callable_abi = None
            nested_elem_dict_value_list_elem_callable_abi = None
            nested_elem_dict_value_tuple_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_list_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis = None
            nested_elem_dict_value_tuple_elem_dict_value_callable_abis = None
            if isinstance(hir_type.inner, HirDictType):
                dict_value_type = hir_type.inner.value
                nested_elem_dict_value_callable_abi = (
                    projected.get("elem_dict_value_callable_abi")
                    or dict_value_callable_abi
                    or (
                        list_elem_callable_abi
                        if isinstance(dict_value_type, HirFuncType)
                        else None
                    )
                )
                nested_elem_dict_value_list_elem_callable_abi = (
                    projected.get("elem_dict_value_list_elem_callable_abi")
                    or dict_value_list_elem_callable_abi
                    or (
                        list_elem_callable_abi
                        if isinstance(dict_value_type, (HirListType, HirDictType))
                        else None
                    )
                )
                nested_elem_dict_value_tuple_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_list_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_list_elem_callable_abis")
                    or dict_value_tuple_elem_list_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_tuple_elem_callable_abis
                )
                nested_elem_dict_value_tuple_elem_dict_value_callable_abis = (
                    projected.get("elem_dict_value_tuple_elem_dict_value_callable_abis")
                    or dict_value_tuple_elem_dict_value_callable_abis
                )
            return self._retain_list_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=list_element_storage_abi(callable_storage_abi),
                elem_callable_abi=nested_elem_callable_abi,
                elem_list_elem_callable_abi=nested_elem_list_elem_callable_abi,
                elem_tuple_elem_callable_abis=projected.get(
                    "elem_tuple_elem_callable_abis"
                )
                or tuple_elem_callable_abis,
                elem_tuple_elem_list_elem_callable_abis=(
                    projected.get("elem_tuple_elem_list_elem_callable_abis")
                    or tuple_elem_list_elem_callable_abis
                ),
                elem_tuple_elem_tuple_elem_callable_abis=(
                    projected.get("elem_tuple_elem_tuple_elem_callable_abis")
                    or tuple_elem_tuple_elem_callable_abis
                ),
                elem_tuple_elem_dict_value_callable_abis=(
                    projected.get("elem_tuple_elem_dict_value_callable_abis")
                    or tuple_elem_dict_value_callable_abis
                ),
                elem_dict_value_callable_abi=nested_elem_dict_value_callable_abi,
                elem_dict_value_list_elem_callable_abi=(
                    nested_elem_dict_value_list_elem_callable_abi
                ),
                elem_dict_value_tuple_elem_callable_abis=(
                    nested_elem_dict_value_tuple_elem_callable_abis
                ),
                elem_dict_value_tuple_elem_list_elem_callable_abis=(
                    nested_elem_dict_value_tuple_elem_list_elem_callable_abis
                ),
                elem_dict_value_tuple_elem_tuple_elem_callable_abis=(
                    nested_elem_dict_value_tuple_elem_tuple_elem_callable_abis
                ),
                elem_dict_value_tuple_elem_dict_value_callable_abis=(
                    nested_elem_dict_value_tuple_elem_dict_value_callable_abis
                ),
            )
        if isinstance(hir_type, HirDictType):
            value_type = hir_type.value
            return self._retain_dict_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=dict_value_storage_abi(callable_storage_abi),
                value_callable_abi=(
                    projected.get("value_callable_abi")
                    or dict_value_callable_abi
                    or (
                        list_elem_callable_abi
                        if isinstance(value_type, HirFuncType)
                        else None
                    )
                    or (source_var.dict_value_callable_abi if source_var else None)
                ),
                value_list_elem_callable_abi=(
                    projected.get("value_list_elem_callable_abi")
                    or dict_value_list_elem_callable_abi
                    or (
                        list_elem_callable_abi
                        if isinstance(value_type, (HirListType, HirDictType))
                        else None
                    )
                    or (
                        source_var.dict_value_list_elem_callable_abi
                        if source_var
                        else None
                    )
                ),
                value_tuple_elem_callable_abis=(
                    projected.get("value_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_callable_abis
                    or tuple_elem_callable_abis
                ),
                value_tuple_elem_list_elem_callable_abis=(
                    projected.get("value_tuple_elem_list_elem_callable_abis")
                    or dict_value_tuple_elem_list_elem_callable_abis
                    or tuple_elem_list_elem_callable_abis
                ),
                value_tuple_elem_tuple_elem_callable_abis=(
                    projected.get("value_tuple_elem_tuple_elem_callable_abis")
                    or dict_value_tuple_elem_tuple_elem_callable_abis
                    or tuple_elem_tuple_elem_callable_abis
                ),
                value_tuple_elem_dict_value_callable_abis=(
                    projected.get("value_tuple_elem_dict_value_callable_abis")
                    or dict_value_tuple_elem_dict_value_callable_abis
                    or tuple_elem_dict_value_callable_abis
                ),
            )
        if isinstance(hir_type, HirSetType):
            return self._retain_set_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "set"
                    else None
                ),
            )
        if isinstance(hir_type, HirArrayType):
            return self._retain_array_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "array"
                    else None
                ),
            )
        if is_variant_family_type(hir_type):
            return self._retain_variant_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "variant"
                else None,
            )
        if isinstance(
            hir_type, HirTupleType
        ) and self._tuple_member_needs_owned_cleanup(hir_type):
            return self._retain_tuple_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "tuple"
                else None,
                tuple_elem_callable_abis=projected.get("tuple_elem_callable_abis")
                or tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=(
                    projected.get("tuple_elem_list_elem_callable_abis")
                    or tuple_elem_list_elem_callable_abis
                ),
                tuple_elem_tuple_elem_callable_abis=(
                    projected.get("tuple_elem_tuple_elem_callable_abis")
                    or tuple_elem_tuple_elem_callable_abis
                ),
                tuple_elem_dict_value_callable_abis=(
                    projected.get("tuple_elem_dict_value_callable_abis")
                    or tuple_elem_dict_value_callable_abis
                ),
            )
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        if cleanup_host._is_heap_iterator_type(hir_type):
            return cleanup_host._retain_iterator_for_value_boundary(
                value, hir_type, source_var
            )
        if cleanup_host._class_needs_owned_copy(hir_type):
            return cleanup_host._retain_class_for_value_boundary(
                value, hir_type, source_var
            )
        return value

    def _retain_array_for_value_boundary(
        self: ListContainerHost,
        value: ContainerIRValueLike,
        array_type: HirArrayType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> ContainerIRValueLike:
        """Retain a fixed-size array value element by element."""

        size = resolved_array_size(array_type)
        child_abi = array_element_storage_abi(array_type, callable_storage_abi)
        llvm_array_type = (
            self._llvm_type_for_callable_storage_abi(array_type, callable_storage_abi)
            if callable_storage_abi is not None
            else self._llvm_type(array_type)
        )
        if self._is_pointer_type(ir_value_type(value)):
            value_pointee = optional_ir_pointer_pointee(ir_value_type(value))
            if value_pointee is None or value_pointee != llvm_array_type:
                value = self._bitcast(
                    value, self._ptr_to(llvm_array_type), name="array_retain_typed"
                )
            value = self._load(value, name="array_retain_load")
        result = self._null(llvm_array_type)
        for index in range(size):
            element = self._extract_value(
                value, index, name=f"array_retain_elem_{index}"
            )
            retained = self._retain_value_for_container_boundary(
                element,
                array_type.inner,
                source_var,
                callable_storage_abi=child_abi,
            )
            retained = self._coerce_value_to_type(
                retained,
                array_element_llvm_type(llvm_array_type),
            )
            result = self._insert_value(
                result, retained, index, name=f"array_retain_value_{index}"
            )
        return result

    def _list_element_needs_value_retain(
        self: ListContainerHost, hir_type: HirType
    ) -> bool:
        """Check whether a list element owns resources that require explicit retaining."""

        if isinstance(hir_type, HirTupleType):
            return self._tuple_member_needs_owned_cleanup(hir_type)
        if isinstance(hir_type, HirArrayType):
            return self._list_element_needs_value_retain(hir_type.inner)
        if is_variant_family_type(hir_type):
            return True
        if isinstance(
            hir_type,
            (HirFuncType, HirListType, HirDictType, HirSetType),
        ):
            return True
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        if cleanup_host._is_heap_iterator_type(hir_type):
            return True
        return cleanup_host._class_needs_owned_copy(hir_type)
