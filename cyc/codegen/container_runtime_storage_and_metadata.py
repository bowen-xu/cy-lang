"""Resolve aggregate LLVM storage layout and runtime callback metadata."""

from __future__ import annotations

import re
from typing import override

from cyc.codegen.container_runtime_contracts import (
    ContainerIRValueLike,
    ir_value_type,
    optional_ir_pointer_pointee,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirRefType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_identity import format_cy_source_type, semantic_type_spelling
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerRuntimeStorageAndMetadataMixin"]


class ContainerRuntimeStorageAndMetadataMixin(  # pyright: ignore[reportImplicitAbstractClass]  # Host
    ContainerRuntimeHost,
):
    """Resolve aggregate storage layout and runtime helper keys."""

    @override
    def _llvm_container_storage_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        clean_callable: bool = False,
        ref_inner_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
    ) -> object:
        """Resolve the LLVM storage type of an element using the callable-storage ABI."""

        ref_child_abi = (
            callable_storage_abi.child("ref")
            if callable_storage_abi is not None
            else None
        )
        if isinstance(hir_type, HirFuncType) and (
            clean_callable
            or self._callable_metadata_uses_clean_abi(
                callable_storage_abi=callable_storage_abi
            )
        ):
            return self._llvm_clean_callable_type(hir_type)
        if (
            isinstance(hir_type, (HirRefType, HirCrefType))
            and isinstance(hir_type.inner, HirFuncType)
            and (
                ref_inner_callable_abi == "clean"
                or (ref_child_abi is not None and ref_child_abi.kind == "callable")
            )
        ):
            return self._ptr_to(self._llvm_clean_callable_type(hir_type.inner))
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
                hir_type, callable_storage_abi
            )
        return self._llvm_type(hir_type)

    @override
    def _emit_temp_ptr(
        self,
        value: ContainerIRValueLike,
        target_type: object,
        name: str,
    ) -> ContainerIRValueLike:
        """Normalize value into a temporary slot and return an ``i8*`` callback argument."""

        value_type = ir_value_type(value)
        pointee = optional_ir_pointer_pointee(value_type)
        if pointee is not None and self._llvm_types_equivalent(pointee, target_type):
            value = self._load(value, name=name + "_value")
        if ir_value_type(value) != target_type:
            value = self._coerce_value_to_type(value, target_type)
        if self._is_pointer_type(ir_value_type(value)) and (
            self._is_array_type(target_type)
            or self._is_literal_struct_type(target_type)
        ):
            value = self._coerce_store_value(value, target_type)
        slot = self._alloca(target_type, name=name + "_tmp")
        _ = self._store(value, slot)
        return self._bitcast(slot, self._ptr_to(self._int8), name=name)

    @override
    def _bool_from_i64(
        self,
        value: ContainerIRValueLike,
        name: str,
    ) -> ContainerIRValueLike:
        """Normalize a runtime ``i64`` truth value to an LLVM boolean."""

        return self._icmp_unsigned(
            "!=", value, self._const_i64(0), name=name.strip("%") + "_bool"
        )

    @override
    def _hash_type_key(self, hir_type: HirType) -> str:
        """Return the stable ABI type key used by callback symbols."""

        raw_text = semantic_type_spelling(hir_type)
        display_text = format_cy_source_type(hir_type)
        text = re.sub(r"[^0-9A-Za-z_]+", "_", display_text).strip("_")
        text = text.removeprefix("variant_")
        prefix = text or "value"
        return f"{prefix}_{abi_identity_hash(raw_text):016x}"

    @override
    def _variant_member_abi_suffix(
        self,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
    ) -> str:
        """Return a stable symbol suffix distinguishing variant callable storage layouts."""

        if member_callable_storage_abis is None:
            return ""
        key = tuple(
            abi.describe() if abi is not None else None
            for abi in member_callable_storage_abis
        )
        return f"_clean_{abi_identity_hash(repr(key)):016x}"
