"""Emit a store and perform any required retain or move at the value boundary."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from cyc.codegen import callable_storage_meta
from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.memory_contracts import (
    IRValueLike,
    ir_pointer_pointee,
    ir_value_type,
    mir_var_from_operand,
    required_lhs,
    required_rhs,
)
from cyc.codegen.memory_host import MemoryCodegenMixinBase
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUrefType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirVar

__all__: list[str] = ["MemoryCodegenStoreAndRetainMixin"]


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


def _callable_storage_abi(variable: MirVar | None) -> CallableStorageAbi | None:
    """Read the resolved recursive callable storage ABI of a MIR value."""

    if variable is None:
        return None
    return variable.callable_storage_abi


def _preferred_storage_abi(
    source: MirVar | None,
    destination: MirVar | None,
) -> CallableStorageAbi | None:
    """Select storage ABI metadata following the existing source-first order."""

    return _callable_storage_abi(source) or _callable_storage_abi(destination)


class MemoryCodegenStoreAndRetainMixin:
    """Handle store coercion, ownership transfer, and aggregate retain."""

    def _emit_store(
        self: MemoryCodegenMixinBase,
        instruction: MirInstr,
    ) -> None:
        left_operand = required_lhs(instruction)
        right_operand = required_rhs(instruction)
        source = self._get_operand(left_operand)
        destination = self._get_operand(right_operand)
        destination_type = ir_value_type(destination)
        if self._is_int_type(destination_type):
            self._trap_if_null(destination, "null_ref_store")
            destination = self._inttoptr(
                destination,
                self._ptr_to(self._int64),
            )
            destination_type = ir_value_type(destination)
        elif self._is_nullable_ref_value(destination):
            self._trap_if_null(destination, "null_ref_store")

        if self._is_pointer_type(destination_type):
            source_variable = mir_var_from_operand(left_operand)
            destination_variable = mir_var_from_operand(right_operand)
            destination_pointee = ir_pointer_pointee(destination_type)
            destination_hir_type = (
                cast(HirType | None, destination_variable.type)
                if destination_variable is not None
                else None
            )
            if destination_variable is not None and isinstance(
                destination_hir_type,
                (HirRefType, HirCrefType, HirUrefType),
            ):
                reference_layout = self._llvm_type_for_mir_var(destination_variable)
                # A ref slot's pointee has ref layout; a through-ref write's pointee
                # has referent layout; adopt metadata layout only when structures match.
                if self._llvm_types_equivalent(
                    destination_pointee,
                    reference_layout,
                ):
                    destination_pointee = reference_layout
            source = self._coerce_store_value(
                source,
                destination_pointee,
                destination_hir_type,
            )
            if source_variable is not None:
                source = self._retain_store_source(
                    source,
                    destination,
                    source_variable,
                    destination_variable,
                    destination_hir_type,
                )
        _ = self._store(source, destination)

    def _retain_store_source(
        self: MemoryCodegenMixinBase,
        source: IRValueLike,
        destination: IRValueLike,
        source_variable: MirVar,
        destination_variable: MirVar | None,
        destination_hir_type: HirType | None,
    ) -> IRValueLike:
        """Perform retain/move at the store value boundary by source HIR type."""

        source_hir_type = cast(HirType | None, source_variable.type)
        is_borrowed_container_slot = (
            destination_variable is not None
            and destination_variable.borrowed_container_slot
        )
        is_reference_destination = isinstance(
            destination_hir_type,
            (HirRefType, HirCrefType, HirUrefType),
        )
        if isinstance(source_hir_type, HirFuncType):
            is_clean_callable = self._callable_value_uses_clean_abi(
                source_variable
            ) or self._callable_value_uses_clean_abi(destination_variable)
            if not is_clean_callable:
                reject_legacy_callable_value_generation("callable store value")
            if source_variable.consume_callable_environment_ownership():
                return source
            return self._emit_callable_copy_value(
                source,
                source_hir_type,
                clean=True,
            )
        if isinstance(source_hir_type, HirListType) and not is_borrowed_container_slot:
            source_storage = _list_element_storage_abi(
                _callable_storage_abi(source_variable)
            )
            destination_storage = _list_element_storage_abi(
                _callable_storage_abi(destination_variable)
            )
            return self._retain_list_for_value_boundary(
                source,
                source_hir_type,
                source_variable,
                callable_storage_abi=source_storage or destination_storage,
            )
        if isinstance(source_hir_type, HirDictType) and not is_borrowed_container_slot:
            source_storage = _dict_value_storage_abi(
                _callable_storage_abi(source_variable)
            )
            destination_storage = _dict_value_storage_abi(
                _callable_storage_abi(destination_variable)
            )
            return self._retain_dict_for_value_boundary(
                source,
                source_hir_type,
                source_variable,
                callable_storage_abi=source_storage or destination_storage,
            )
        if isinstance(source_hir_type, HirSetType) and not is_borrowed_container_slot:
            return self._retain_set_for_value_boundary(
                source,
                source_hir_type,
                source_variable,
                callable_storage_abi=_preferred_storage_abi(
                    source_variable,
                    destination_variable,
                ),
            )
        if (
            isinstance(source_hir_type, HirArrayType)
            and not is_reference_destination
            and not source_variable.is_address_value
            and not self._store_is_pointer_value(source, destination)
        ):
            # Owned temporary arrays are moved into this STORE; borrowed or reused values still copy.
            if (
                source_variable.owns_cleanup_resource("array")
                and not source_variable.cleanup_ownership_was_moved("array")
            ):
                source_variable.mark_cleanup_ownership_moved("array")
                return source
            return self._retain_array_for_value_boundary(
                source,
                source_hir_type,
                source_variable,
                callable_storage_abi=_preferred_storage_abi(
                    source_variable,
                    destination_variable,
                ),
            )
        if (
            isinstance(source_hir_type, HirTupleType)
            and not is_reference_destination
            and not source_variable.is_address_value
            and not self._store_is_pointer_value(source, destination)
        ):
            return self._retain_tuple_for_value_boundary(
                source,
                source_hir_type,
                source_variable,
                callable_storage_abi=_preferred_storage_abi(
                    source_variable,
                    destination_variable,
                ),
            )
        if is_variant_family_type(source_hir_type):
            return self._retain_variant_for_value_boundary(
                source,
                source_hir_type,
                source_variable,
                callable_storage_abi=_preferred_storage_abi(
                    source_variable,
                    destination_variable,
                ),
            )
        if source_hir_type is not None and not is_reference_destination:
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            if cleanup_host._is_heap_iterator_type(source_hir_type):
                return cleanup_host._retain_iterator_for_value_boundary(
                    source,
                    source_hir_type,
                    source_variable,
                )
            if (
                not source_variable.is_address_value
                and not self._store_is_pointer_value(source, destination)
                and cleanup_host._class_needs_owned_copy(source_hir_type)
            ):
                return cleanup_host._retain_class_for_value_boundary(
                    source,
                    source_hir_type,
                    source_variable,
                )
        return source

    def _retain_tuple_for_value_boundary(
        self: MemoryCodegenMixinBase,
        tuple_value: IRValueLike,
        tuple_type: HirTupleType,
        source_var: MirVar | None = None,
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
    ) -> IRValueLike:
        """Transfer ownership or copy recursive resources at a tuple value boundary."""

        if self._is_pointer_type(ir_value_type(tuple_value)):
            tuple_value = self._load(tuple_value, name="tuple_value")
        if source_var is not None and source_var.consume_tuple_environment_ownership():
            return tuple_value
        return self._emit_tuple_copy_value(
            tuple_value,
            tuple_type,
            callable_storage_abi=(
                callable_storage_abi or _callable_storage_abi(source_var)
            ),
            tuple_elem_callable_abis=(
                tuple_elem_callable_abis
                or (
                    source_var.tuple_elem_callable_abis
                    if source_var is not None
                    else None
                )
            ),
            tuple_elem_list_elem_callable_abis=(
                tuple_elem_list_elem_callable_abis
                or (
                    source_var.tuple_elem_list_elem_callable_abis
                    if source_var is not None
                    else None
                )
            ),
            tuple_elem_tuple_elem_callable_abis=(
                tuple_elem_tuple_elem_callable_abis
                or (
                    source_var.tuple_elem_tuple_elem_callable_abis
                    if source_var is not None
                    else None
                )
            ),
            tuple_elem_dict_value_callable_abis=(
                tuple_elem_dict_value_callable_abis
                or (
                    source_var.tuple_elem_dict_value_callable_abis
                    if source_var is not None
                    else None
                )
            ),
        )

    def _store_is_pointer_value(
        self: MemoryCodegenMixinBase,
        source: IRValueLike,
        destination: IRValueLike,
    ) -> bool:
        source_type = ir_value_type(source)
        destination_type = ir_value_type(destination)
        if not (
            self._is_pointer_type(source_type)
            and self._is_pointer_type(destination_type)
        ):
            return False
        destination_pointee = ir_pointer_pointee(destination_type)
        return (
            self._is_pointer_type(destination_pointee)
            and source_type == destination_pointee
        )
