"""Variant codegen 的 tuple_lifecycle 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.variant import (
    CallableStorageAbi,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirUnresolvedType,
    bind_tuple_metadata_from_meta,
    is_variant_family_type,
    tuple_child_callable_storage_metadata,
    with_projected_callable_storage_fields,
)


class _VariantCodegenTupleLifecycle:
    """封装 variant value ABI 的 tuple_lifecycle 阶段。"""

    def _emit_tuple_copy(self, instr) -> None:
            tuple_value = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            meta = with_projected_callable_storage_fields(meta)
            tuple_type = meta.get("type") or getattr(instr.dest, "type", None)
            if hasattr(tuple_value.type, "pointee"):
                tuple_value = self._load(tuple_value, name="tuple_copy_value")
            if isinstance(tuple_type, HirTupleType):
                tuple_value = self._emit_tuple_copy_value(
                    tuple_value,
                    tuple_type,
                    callable_storage_abi=meta.get("callable_storage_abi"),
                    tuple_elem_callable_abis=meta.get("tuple_elem_callable_abis"),
                    tuple_elem_list_elem_callable_abis=meta.get("tuple_elem_list_elem_callable_abis"),
                    tuple_elem_tuple_elem_callable_abis=meta.get("tuple_elem_tuple_elem_callable_abis"),
                    tuple_elem_dict_value_callable_abis=meta.get("tuple_elem_dict_value_callable_abis"),
                )
            self._bind_mir_var(instr.dest, tuple_value)
            instr.dest.mark_tuple_environment_owned(isinstance(tuple_type, HirTupleType))
            bind_tuple_metadata_from_meta(instr.dest, meta)

    def _emit_tuple_destroy(self, instr) -> None:
            tuple_ptr = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            meta = with_projected_callable_storage_fields(meta)
            tuple_type = meta.get("tuple_type")
            if not isinstance(tuple_type, HirTupleType):
                return
            if not hasattr(tuple_ptr.type, "pointee"):
                slot = self._alloca(
                    self._llvm_tuple_type_for_abi(
                        tuple_type,
                        callable_storage_abi=meta.get("callable_storage_abi"),
                        elem_callable_abis=meta.get("tuple_elem_callable_abis"),
                        elem_tuple_elem_callable_abis=meta.get("tuple_elem_tuple_elem_callable_abis"),
                    ),
                    name="tuple_destroy_slot",
                )
                self._store(tuple_ptr, slot)
                tuple_ptr = slot
            self._emit_tuple_destroy_for_ptr(
                tuple_ptr,
                tuple_type,
                callable_storage_abi=meta.get("callable_storage_abi"),
                tuple_elem_callable_abis=meta.get("tuple_elem_callable_abis"),
                tuple_elem_list_elem_callable_abis=meta.get("tuple_elem_list_elem_callable_abis"),
                tuple_elem_tuple_elem_callable_abis=meta.get("tuple_elem_tuple_elem_callable_abis"),
                tuple_elem_dict_value_callable_abis=meta.get("tuple_elem_dict_value_callable_abis"),
            )

    def _emit_tuple_destroy_for_ptr(
            self,
            tuple_ptr,
            tuple_type: HirTupleType,
            *,
            callable_only: bool = False,
            callable_storage_abi: CallableStorageAbi | None = None,
            tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
            tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
            tuple_elem_tuple_elem_callable_abis: tuple[tuple[str | None, ...] | None, ...] | None = None,
            tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
        ) -> None:
            for index, element_type in reversed(list(enumerate(tuple_type.elements))):
                elem_meta = tuple_child_callable_storage_metadata(
                    index,
                    callable_storage_abi=callable_storage_abi,
                    elem_callable_abis=tuple_elem_callable_abis,
                    elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                    elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                    elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
                )
                if callable_only:
                    needs_cleanup = self._tuple_member_needs_callable_cleanup(element_type)
                else:
                    needs_cleanup = self._variant_member_type_needs_cleanup(element_type)
                if not needs_cleanup:
                    continue
                elem_ptr = self._gep(
                    tuple_ptr,
                    [self._const_i32(0), self._const_i32(index)],
                    name="tuple_destroy_elem_ptr",
                )
                self._emit_owned_value_cleanup_from_ptr_with_meta(
                    elem_ptr,
                    element_type,
                    elem_meta,
                    callable_only=callable_only,
                )

    def _tuple_member_needs_callable_cleanup(self, member_type) -> bool:
            if isinstance(member_type, HirFuncType):
                return True
            if isinstance(member_type, HirTupleType):
                return any(self._tuple_member_needs_callable_cleanup(element) for element in member_type.elements)
            return False

    def _tuple_member_needs_owned_cleanup(self, member_type) -> bool:
            if isinstance(member_type, (HirFuncType, HirListType, HirDictType, HirSetType)):
                return True
            if isinstance(member_type, HirUnresolvedType) and member_type.name in self._class_types:
                return True
            if is_variant_family_type(member_type):
                return self._variant_member_type_needs_cleanup(member_type)
            if isinstance(member_type, HirTupleType):
                return any(self._tuple_member_needs_owned_cleanup(element) for element in member_type.elements)
            return False
