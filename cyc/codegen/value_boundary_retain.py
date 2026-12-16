"""Retain owned aggregate, callable, array, variant, and class values at value boundaries."""

from __future__ import annotations

from typing import cast

from cyc.codegen.call_codegen_contracts import reject_legacy_callable_value_generation
from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    array_element_llvm_type,
    array_element_storage_abi,
    container_lifecycle_callable_metadata,
    ir_value_type,
    optional_ir_pointer_pointee,
    resolved_array_size,
)
from cyc.codegen.value_boundary_retain_host import ValueBoundaryRetainHost
from cyc.hir.nodes import HirArrayType, HirFuncType, HirTupleType, HirType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr, MirVar

__all__: list[str] = ["ValueBoundaryRetainHost", "ValueBoundaryRetainMixin"]


class ValueBoundaryRetainMixin:
    """Retain owned values across aggregate, class, variant, and array boundaries."""

    def _emit_array_copy(self: ValueBoundaryRetainHost, instr: MirInstr) -> None:
        """Copy an owned fixed-size array value element by element."""

        if instr.lhs is None:
            raise TypeError("ARRAY_COPY requires a left operand")
        if instr.dest is None:
            raise TypeError("ARRAY_COPY requires a destination")
        meta = (
            cast(dict[str, object], instr.rhs.value)
            if instr.rhs is not None and isinstance(instr.rhs.value, dict)
            else {}
        )
        source = self._get_operand(instr.lhs)
        array_type = meta.get("type") or cast(object, instr.dest.type)
        if not isinstance(array_type, HirArrayType):
            _ = self._bind_mir_var(instr.dest, source)
            return
        source_var = (
            instr.lhs.value
            if instr.lhs.kind == "var" and isinstance(instr.lhs.value, MirVar)
            else None
        )
        raw_abi = meta.get("callable_storage_abi")
        storage_abi = raw_abi if isinstance(raw_abi, CallableStorageAbi) else None
        copied = self._retain_array_for_value_boundary(
            source,
            array_type,
            source_var,
            callable_storage_abi=storage_abi,
        )
        _ = self._bind_mir_var(instr.dest, copied)

    def _retain_value_for_container_boundary(
        self: ValueBoundaryRetainHost,
        value: ContainerIRValueLike,
        hir_type: HirType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[
            tuple[str | None, ...] | None, ...
        ]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> ContainerIRValueLike:
        """Retain an owned value across a value boundary based on its HIR type."""

        callable_storage_abi = callable_storage_abi or (
            source_var.callable_storage_abi if source_var else None
        )
        projected = (
            container_lifecycle_callable_metadata(callable_storage_abi)
            if callable_storage_abi is not None
            else None
        )
        if isinstance(hir_type, HirFuncType):
            clean = clean_callable or self._callable_metadata_uses_clean_abi(
                callable_abi=projected.callable_abi if projected is not None else None,
                callable_storage_abi=callable_storage_abi,
            )
            if not clean:
                reject_legacy_callable_value_generation("callable value boundary retain")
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
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "variant"
                    else None
                ),
            )
        if isinstance(
            hir_type, HirTupleType
        ) and self._tuple_member_needs_owned_cleanup(hir_type):
            return self._retain_tuple_for_value_boundary(
                value,
                hir_type,
                source_var,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "tuple"
                    else None
                ),
                tuple_elem_callable_abis=(
                    (projected.tuple_elem_callable_abis if projected is not None else None)
                    or tuple_elem_callable_abis
                ),
                tuple_elem_list_elem_callable_abis=(
                    (
                        projected.tuple_elem_list_elem_callable_abis
                        if projected is not None
                        else None
                    )
                    or tuple_elem_list_elem_callable_abis
                ),
                tuple_elem_tuple_elem_callable_abis=(
                    (
                        projected.tuple_elem_tuple_elem_callable_abis
                        if projected is not None
                        else None
                    )
                    or tuple_elem_tuple_elem_callable_abis
                ),
                tuple_elem_dict_value_callable_abis=(
                    (
                        projected.tuple_elem_dict_value_callable_abis
                        if projected is not None
                        else None
                    )
                    or tuple_elem_dict_value_callable_abis
                ),
            )
        if self._class_needs_owned_copy(hir_type):
            return self._retain_class_for_value_boundary(
                value, hir_type, source_var
            )
        return value

    def _retain_array_for_value_boundary(
        self: ValueBoundaryRetainHost,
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
