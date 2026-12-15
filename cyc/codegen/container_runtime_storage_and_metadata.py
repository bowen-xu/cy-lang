"""Resolve container LLVM storage layout and runtime callback metadata."""

from __future__ import annotations

import re
from typing import cast, override

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import (
    ContainerIRFunctionLike,
    ContainerIRValueLike,
    container_lifecycle_callable_metadata,
    ir_integer_width,
    ir_value_type,
    optional_ir_pointer_pointee,
    variant_member_callable_storage_abis,
)
from cyc.codegen.container_runtime_host import ContainerRuntimeHost
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirFuncType,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    PrimitiveKind,
)
from cyc.hir.type_identity import format_cy_source_type, semantic_type_spelling
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.vref_abi import abi_identity_hash

__all__: list[str] = ["ContainerRuntimeStorageAndMetadataMixin"]


class ContainerRuntimeStorageAndMetadataMixin(  # pyright: ignore[reportImplicitAbstractClass]  # Host
    ContainerRuntimeHost,
):
    """Resolve container storage layout and select hash, equality, and cleanup callbacks."""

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
        """Resolve the LLVM storage type of a container element using the callable-storage ABI.

        Both list elements and dict values must follow the same recursive ABI rules.
        Centralizing the rules in the container collaboration mixin prevents the two
        lowering paths from diverging as the ABI evolves.
        """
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
    def _coerce_index_to_i64(
        self,
        value: ContainerIRValueLike,
    ) -> ContainerIRValueLike:
        """Normalize an integer container index to ``i64`` for the runtime ABI."""

        value_type = ir_value_type(value)
        if self._is_int_type(value_type) and ir_integer_width(
            value_type
        ) != ir_integer_width(self._int64):
            return self._coerce_value_to_type(value, self._int64)
        return value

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
    def _hash_key_kind(self, hir_type: HirType) -> int:
        """Return the key kind encoding specified by the builtin runtime convention."""

        if (
            isinstance(hir_type, HirPrimitiveType)
            and hir_type.kind == PrimitiveKind.STR
        ):
            return 1
        return 0

    @override
    def _hash_callbacks_for_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[ContainerIRFunctionLike, ContainerIRFunctionLike]:
        """Return the hash and equality callbacks for the specified key type."""

        hash_fn_type = self._ptr_to(
            self._fn_type(self._int64, [self._ptr_to(self._int8)])
        )
        eq_fn_type = self._ptr_to(
            self._fn_type(
                self._int64, [self._ptr_to(self._int8), self._ptr_to(self._int8)]
            )
        )
        if is_variant_family_type(hir_type):
            return (
                self._hash_wrapper_for_variant(
                    hir_type,
                    callable_storage_abi=callable_storage_abi,
                ),
                self._eq_wrapper_for_variant(
                    hir_type,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return self._null(hash_fn_type), self._null(eq_fn_type)
        return self._hash_wrapper_for_class(cls_name), self._eq_wrapper_for_class(
            cls_name
        )

    @override
    def _hash_lifecycle_callbacks_for_type(
        self,
        hir_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...]
        | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> tuple[
        ContainerIRFunctionLike,
        ContainerIRFunctionLike,
        ContainerIRFunctionLike,
    ]:
        """Return the hash, equality, and destructor callbacks for a container element."""

        if callable_storage_abi is not None:
            projected = container_lifecycle_callable_metadata(callable_storage_abi)
            callable_abi = projected.callable_abi or callable_abi
            tuple_elem_callable_abis = (
                projected.tuple_elem_callable_abis or tuple_elem_callable_abis
            )
            tuple_elem_list_elem_callable_abis = (
                projected.tuple_elem_list_elem_callable_abis
                or tuple_elem_list_elem_callable_abis
            )
            tuple_elem_tuple_elem_callable_abis = (
                projected.tuple_elem_tuple_elem_callable_abis
                or tuple_elem_tuple_elem_callable_abis
            )
            tuple_elem_dict_value_callable_abis = (
                projected.tuple_elem_dict_value_callable_abis
                or tuple_elem_dict_value_callable_abis
            )
        hash_fn, eq_fn = self._hash_callbacks_for_type(
            hir_type,
            callable_storage_abi=callable_storage_abi,
        )
        dtor_fn_type = self._ptr_to(
            self._fn_type(self._void, [self._ptr_to(self._int8)])
        )
        if callable_storage_abi is not None:
            dtor = self._cleanup_fn_for_type(
                hir_type,
                callable_storage_abi=callable_storage_abi,
                callable_abi=callable_abi,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if dtor is not None:
                return hash_fn, eq_fn, dtor
        if isinstance(hir_type, HirTupleType) and (
            tuple_elem_callable_abis is not None
            or tuple_elem_list_elem_callable_abis is not None
            or tuple_elem_tuple_elem_callable_abis is not None
            or tuple_elem_dict_value_callable_abis is not None
        ):
            dtor = self._tuple_owned_dtor_for_type(
                hir_type,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
                tuple_elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                tuple_elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                tuple_elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            if dtor is not None:
                return hash_fn, eq_fn, dtor
        if isinstance(hir_type, HirFuncType):
            return (
                hash_fn,
                eq_fn,
                self._callable_dtor_for_type(
                    hir_type,
                    clean=self._callable_metadata_uses_clean_abi(
                        callable_abi=callable_abi,
                        callable_storage_abi=callable_storage_abi,
                    ),
                ),
            )
        if is_variant_family_type(hir_type):
            if self._variant_member_type_needs_cleanup(hir_type):
                return (
                    hash_fn,
                    eq_fn,
                    self._dtor_wrapper_for_variant(
                        hir_type,
                        member_callable_storage_abis=variant_member_callable_storage_abis(
                            callable_storage_abi
                        ),
                    ),
                )
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        cls_name = self._hashable_class_name(hir_type)
        if cls_name is None:
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        dtor = cleanup_host._class_dtor_for_type(hir_type)
        if dtor is None:
            return hash_fn, eq_fn, self._null(dtor_fn_type)
        return hash_fn, eq_fn, self._dtor_wrapper_for_class(cls_name, dtor)

    @override
    def _hashable_class_name(
        self, hir_type: HirType
    ) -> str | None:
        """Return the unresolved class name eligible for class callback generation."""

        if (
            isinstance(hir_type, HirUnresolvedType)
            and hir_type.name in self._class_types
        ):
            return hir_type.name
        return None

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
