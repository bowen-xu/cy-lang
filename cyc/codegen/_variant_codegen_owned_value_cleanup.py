"""Variant codegen 的 owned_value_cleanup 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.variant import (
    CallableStorageAbi,
    HirArrayType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirUnresolvedType,
    is_variant_family_type,
    normalize_variant_family_type,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
)


class _VariantCodegenOwnedValueCleanup:
    """封装 variant value ABI 的 owned_value_cleanup 阶段。"""

    def _variant_member_type_needs_cleanup(self, member_type) -> bool:
            if isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_types:
                return True
            if (
                isinstance(member_type, HirUnresolvedType)
                and member_type.name in getattr(self, "_external_dependency_value_type_origins", {})
            ):
                return True
            if isinstance(member_type, (HirListType, HirDictType, HirSetType, HirFuncType)):
                return True
            if is_variant_family_type(member_type):
                return any(self._variant_member_type_needs_cleanup(member) for member in member_type.members)
            if isinstance(member_type, HirTupleType):
                return any(self._variant_member_type_needs_cleanup(element) for element in member_type.elements)
            if isinstance(member_type, HirArrayType):
                return self._variant_member_type_needs_cleanup(member_type.inner)
            return False

    def _emit_owned_value_cleanup_from_ptr(
            self,
            typed_ptr,
            member_type,
            *,
            callable_only: bool = False,
            callable_storage_abi: CallableStorageAbi | None = None,
            callable_abi: str | None = None,
            list_elem_callable_abi: str | None = None,
            tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
            dict_value_callable_abi: str | None = None,
        ) -> None:
            if callable_only and not self._tuple_member_needs_callable_cleanup(member_type):
                return
            if isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_types:
                dtor = self._class_destructor_function(member_type.name)
                if dtor is not None:
                    self._call(dtor, [typed_ptr])
                return
            if (
                isinstance(member_type, HirUnresolvedType)
                and member_type.name in getattr(self, "_external_dependency_value_type_origins", {})
            ):
                dtor = self._external_dependency_class_destructor_function(member_type.name, member_type)
                if dtor is not None:
                    dtor_arg = typed_ptr
                    if dtor_arg.type != self._function_arg_types(dtor)[0]:
                        dtor_arg = self._coerce_value_to_type(dtor_arg, self._function_arg_types(dtor)[0])
                    self._call(dtor, [dtor_arg])
                return
            value = self._load(typed_ptr, name="variant_destroy_owned_value")
            if isinstance(member_type, HirListType):
                self._emit_container_free_value(
                    value,
                    "list",
                    member_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "list" else None,
                    elem_callable_abi=list_elem_callable_abi,
                )
            elif isinstance(member_type, HirDictType):
                dict_value_type = member_type.value
                self._emit_container_free_value(
                    value,
                    "dict",
                    member_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "dict_value" else None,
                    value_callable_abi=(
                        dict_value_callable_abi if isinstance(dict_value_type, HirFuncType) else None
                    ),
                    value_list_elem_callable_abi=(
                        dict_value_callable_abi if isinstance(dict_value_type, (HirListType, HirDictType)) else None
                    ),
                    value_tuple_elem_callable_abis=(
                        self._dict_value_tuple_callable_abis_for_clean_signature(member_type)
                        if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                        else None
                    ),
                    value_tuple_elem_list_elem_callable_abis=(
                        self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(member_type)
                        if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                        else None
                    ),
                    value_tuple_elem_tuple_elem_callable_abis=(
                        self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(member_type)
                        if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                        else None
                    ),
                    value_tuple_elem_dict_value_callable_abis=(
                        self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(member_type)
                        if dict_value_callable_abi == "clean" and isinstance(dict_value_type, HirTupleType)
                        else None
                    ),
                )
            elif isinstance(member_type, HirSetType):
                self._emit_container_free_value(
                    value,
                    "set",
                    member_type,
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "set" else None,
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
                    callable_storage_abi=callable_storage_abi if callable_storage_abi is not None and callable_storage_abi.kind == "tuple" else None,
                    tuple_elem_callable_abis=tuple_elem_callable_abis,
                )
            elif isinstance(member_type, HirArrayType):
                self._emit_array_element_dtors_prefix(
                    typed_ptr,
                    member_type,
                    self._array_static_size(member_type),
                    {"array_type": member_type, "callable_storage_abi": callable_storage_abi},
                )

    def _owned_value_cleanup_metadata(self, meta: dict) -> dict[str, object]:
            return {
                "callable_storage_abi": meta.get("callable_storage_abi"),
                "callable_abi": meta.get("callable_abi"),
                "list_elem_callable_abi": meta.get("list_elem_callable_abi"),
                "tuple_elem_callable_abis": meta.get("tuple_elem_callable_abis"),
                "dict_value_callable_abi": meta.get("dict_value_callable_abi"),
            }

    def _emit_owned_value_cleanup_from_ptr_with_meta(
            self,
            typed_ptr,
            member_type,
            meta: dict,
            *,
            callable_only: bool = False,
        ) -> None:
            self._emit_owned_value_cleanup_from_ptr(
                typed_ptr,
                member_type,
                callable_only=callable_only,
                **self._owned_value_cleanup_metadata(meta),
            )

    def _llvm_variant_type(
            self,
            hir_type,
            *,
            callable_storage_abi: CallableStorageAbi | None = None,
            member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
        ):
            original_members = tuple(getattr(hir_type, "members", ()) or ())
            hir_type = normalize_variant_family_type(hir_type, lambda typ: typ)
            if member_callable_storage_abis is None:
                member_callable_storage_abis = variant_member_callable_storage_abis(callable_storage_abi)
            member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
                original_members,
                member_callable_storage_abis,
            )

            def member_llvm_type(index: int, member):
                member_storage_abi = variant_member_callable_storage_abi(member_callable_storage_abis, index)
                return self._llvm_variant_member_value_type_from_storage_abi(
                    member,
                    member_storage_abi,
                )

            max_size = max(
                (self._abi_sizeof(member_llvm_type(index, member)) for index, member in enumerate(hir_type.members)),
                default=1,
            )
            return self._struct_type([self._int64, self._array_type(self._int8, max_size)])
