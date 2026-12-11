"""Emit cleanup LLVM IR for recursive values owned by a variant member."""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.container_cleanup_contracts import is_heap_iterator_type
from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.variant_codegen_contracts import (
    VariantCleanupMetadata,
    VariantInstructionMetadata,
)
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.hir.nodes import (
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["VariantCodegenOwnedValueCleanupMixin"]


class VariantCodegenOwnedValueCleanupMixin(  # pyright: ignore[reportImplicitAbstractClass]  # host
    VariantCodegenHost,
):
    """Implement recursive ownership cleanup for variant/tuple members."""

    @override
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool:
        """Check whether a member type owns runtime resources requiring destruction."""

        if isinstance(member_type, HirUnresolvedType) and (
            member_type.name in self._class_types
            or member_type.name in self._external_dependency_value_type_origins
        ):
            return True
        if is_heap_iterator_type(member_type):
            return True
        if isinstance(member_type, (HirListType, HirDictType, HirSetType, HirFuncType)):
            return True
        if isinstance(member_type, (HirVariantType, HirUnionType)):
            return any(
                self._variant_member_type_needs_cleanup(member)
                for member in member_type.members
            )
        if isinstance(member_type, HirTupleType):
            return any(
                self._variant_member_type_needs_cleanup(element)
                for element in member_type.elements
            )
        if isinstance(member_type, HirArrayType):
            return self._variant_member_type_needs_cleanup(member_type.inner)
        return False

    @override
    def _emit_owned_value_cleanup_from_ptr(
        self,
        typed_ptr: ContainerIRValueLike,
        member_type: HirType,
        *,
        callable_only: bool = False,
        callable_storage_abi: CallableStorageAbi | None = None,
        callable_abi: str | None = None,
        list_elem_callable_abi: str | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        dict_value_callable_abi: str | None = None,
    ) -> None:
        """Emit ownership cleanup for a member address according to its HIR type."""

        if callable_only and not self._tuple_member_needs_callable_cleanup(member_type):
            return
        if isinstance(member_type, HirUnresolvedType) and (
            member_type.name in self._class_types
            or member_type.name in self._external_dependency_value_type_origins
        ):
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            destructor = cleanup_host._class_dtor_for_type(member_type)
            if destructor is not None:
                destructor_arg = self._coerce_value_to_type(
                    typed_ptr, self._function_arg_types(destructor)[0]
                )
                cleanup_host._call_cleanup(destructor, [destructor_arg])
            return

        if is_heap_iterator_type(member_type) and not callable_only:
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            destructor = cleanup_host._iterator_dtor_for_type(
                member_type,
                callable_storage_abi=callable_storage_abi,
            )
            destructor_arg = self._coerce_value_to_type(
                typed_ptr, self._function_arg_types(destructor)[0]
            )
            cleanup_host._call_cleanup(destructor, [destructor_arg])
            return

        if isinstance(member_type, (HirTupleType, HirArrayType)) and not callable_only:
            cleanup_host = cast(ContainerCleanupHost, cast(object, self))
            destructor = cleanup_host._cleanup_fn_for_type(
                member_type,
                callable_storage_abi=callable_storage_abi,
                tuple_elem_callable_abis=tuple_elem_callable_abis,
            )
            if destructor is not None:
                destructor_arg = self._coerce_value_to_type(
                    typed_ptr, self._function_arg_types(destructor)[0]
                )
                cleanup_host._call_cleanup(destructor, [destructor_arg])
            return

        value = self._load(typed_ptr, name="variant_destroy_owned_value")
        if isinstance(member_type, HirListType):
            self._emit_container_free_value(
                value,
                "list",
                member_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "list"
                    else None
                ),
                elem_callable_abi=list_elem_callable_abi,
            )
        elif isinstance(member_type, HirDictType):
            self._emit_dict_cleanup(
                value,
                member_type,
                callable_storage_abi=callable_storage_abi,
                dict_value_callable_abi=dict_value_callable_abi,
            )
        elif isinstance(member_type, HirSetType):
            self._emit_container_free_value(
                value,
                "set",
                member_type,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "set"
                    else None
                ),
            )
        elif isinstance(member_type, HirFuncType):
            self._emit_callable_free_value(
                value,
                member_type,
                clean=self._callable_metadata_uses_clean_abi(
                    callable_abi=callable_abi,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        elif is_variant_family_type(member_type):
            self._emit_variant_destroy_for_ptr(
                typed_ptr,
                member_type,
                member_callable_storage_abis=self._variant_member_callable_storage_abis(
                    member_type,
                    callable_storage_abi=callable_storage_abi,
                ),
            )
        elif isinstance(member_type, HirTupleType):
            self._emit_tuple_destroy_for_ptr(
                typed_ptr,
                member_type,
                callable_only=callable_only,
                callable_storage_abi=(
                    callable_storage_abi
                    if callable_storage_abi is not None
                    and callable_storage_abi.kind == "tuple"
                    else None
                ),
                tuple_elem_callable_abis=tuple_elem_callable_abis,
            )
        elif isinstance(member_type, HirArrayType):
            array_metadata = VariantInstructionMetadata(array_type=member_type)
            if callable_storage_abi is not None:
                array_metadata["callable_storage_abi"] = callable_storage_abi
            self._emit_array_element_dtors_prefix(
                typed_ptr,
                member_type,
                self._array_static_size(member_type),
                array_metadata,
            )

    @override
    def _emit_dict_cleanup(
        self,
        value: ContainerIRValueLike,
        member_type: HirDictType,
        *,
        callable_storage_abi: CallableStorageAbi | None,
        dict_value_callable_abi: str | None,
    ) -> None:
        """Generate recursive value cleanup metadata for a dict variant member."""

        value_type = member_type.value
        self._emit_container_free_value(
            value,
            "dict",
            member_type,
            callable_storage_abi=(
                callable_storage_abi
                if callable_storage_abi is not None
                and callable_storage_abi.kind == "dict_value"
                else None
            ),
            value_callable_abi=(
                dict_value_callable_abi if isinstance(value_type, HirFuncType) else None
            ),
            value_list_elem_callable_abi=(
                dict_value_callable_abi
                if isinstance(value_type, (HirListType, HirDictType))
                else None
            ),
            value_tuple_elem_callable_abis=(
                self._dict_value_tuple_callable_abis_for_clean_signature(member_type)
                if dict_value_callable_abi == "clean"
                and isinstance(value_type, HirTupleType)
                else None
            ),
            value_tuple_elem_list_elem_callable_abis=(
                self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                    member_type
                )
                if dict_value_callable_abi == "clean"
                and isinstance(value_type, HirTupleType)
                else None
            ),
            value_tuple_elem_tuple_elem_callable_abis=(
                self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                    member_type
                )
                if dict_value_callable_abi == "clean"
                and isinstance(value_type, HirTupleType)
                else None
            ),
            value_tuple_elem_dict_value_callable_abis=(
                self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                    member_type
                )
                if dict_value_callable_abi == "clean"
                and isinstance(value_type, HirTupleType)
                else None
            ),
        )

    @override
    def _owned_value_cleanup_metadata(
        self,
        metadata: VariantInstructionMetadata,
    ) -> VariantCleanupMetadata:
        """Trim the fixed metadata fields consumed by owned-value cleanup."""

        return VariantCleanupMetadata(
            callable_storage_abi=metadata.get("callable_storage_abi"),
            callable_abi=metadata.get("callable_abi"),
            list_elem_callable_abi=metadata.get("list_elem_callable_abi"),
            tuple_elem_callable_abis=metadata.get("tuple_elem_callable_abis"),
            dict_value_callable_abi=metadata.get("dict_value_callable_abi"),
        )

    @override
    def _emit_owned_value_cleanup_from_ptr_with_meta(
        self,
        typed_ptr: ContainerIRValueLike,
        member_type: HirType,
        metadata: VariantInstructionMetadata,
        *,
        callable_only: bool = False,
    ) -> None:
        """Generate member-address cleanup from fixed metadata."""

        cleanup = self._owned_value_cleanup_metadata(metadata)
        self._emit_owned_value_cleanup_from_ptr(
            typed_ptr,
            member_type,
            callable_only=callable_only,
            callable_storage_abi=cleanup["callable_storage_abi"],
            callable_abi=cleanup["callable_abi"],
            list_elem_callable_abi=cleanup["list_elem_callable_abi"],
            tuple_elem_callable_abis=cleanup["tuple_elem_callable_abis"],
            dict_value_callable_abi=cleanup["dict_value_callable_abi"],
        )
