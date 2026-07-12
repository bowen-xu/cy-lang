"""Variant codegen 的 address_and_copy 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.codegen.variant import (
    CallableStorageAbi,
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    bind_storage_value_metadata_from_meta,
    clean_callable_storage_abi_for_type,
    is_variant_family_type,
    normalize_variant_family_type,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
    with_projected_callable_storage_fields,
)


class _VariantCodegenAddressAndCopy:
    """封装 variant value ABI 的 address_and_copy 阶段。"""

    def _emit_variant_member_addr(self, instr) -> None:
            variant_ptr = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            meta = with_projected_callable_storage_fields(meta)
            member_type = meta.get("member_type") or instr.dest.type
            llvm_member_type = self._llvm_variant_member_value_type_from_meta(member_type, meta)
            if not hasattr(variant_ptr.type, "pointee"):
                variant_type = meta.get("variant_type")
                member_callable_storage_abis = self._variant_member_callable_storage_abis_for_selected_member(
                    variant_type,
                    int(meta.get("member_index") or 0),
                    meta.get("callable_storage_abi"),
                )
                slot_type = (
                    self._llvm_variant_type(
                        variant_type,
                        member_callable_storage_abis=member_callable_storage_abis,
                    )
                    if variant_type is not None
                    else self._llvm_type(variant_type)
                )
                slot = self._alloca(slot_type, name="variant_member_addr_slot")
                self._store(variant_ptr, slot)
                variant_ptr = slot
            data_ptr = self._gep(
                variant_ptr,
                [self._const_i32(0), self._const_i32(1)],
                name="variant_member_addr_data_ptr",
            )
            typed_data_ptr = self._bitcast(
                data_ptr,
                self._ptr_to(llvm_member_type),
                name="variant_member_addr",
            )
            self._bind_mir_var(instr.dest, typed_data_ptr)
            bind_storage_value_metadata_from_meta(instr.dest, member_type, meta)

    def _emit_variant_destroy(self, instr) -> None:
            variant_ptr = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            variant_type = meta.get("variant_type")
            member_callable_storage_abis = meta.get("member_callable_storage_abis")
            if member_callable_storage_abis is None:
                member_callable_storage_abis = self._variant_member_callable_storage_abis(
                    variant_type,
                    callable_storage_abi=meta.get("callable_storage_abi"),
                )
            if not hasattr(variant_ptr.type, "pointee"):
                slot = self._alloca(
                    self._llvm_variant_type(
                        variant_type,
                        member_callable_storage_abis=member_callable_storage_abis,
                    ),
                    name="variant_destroy_slot",
                )
                self._store(variant_ptr, slot)
                variant_ptr = slot
            self._emit_variant_destroy_for_ptr(
                variant_ptr,
                variant_type,
                member_callable_storage_abis=member_callable_storage_abis,
            )

    def _emit_variant_copy(self, instr) -> None:
            variant_value = self._get_operand(instr.lhs)
            meta = instr.rhs.value if instr.rhs and isinstance(instr.rhs.value, dict) else {}
            meta = with_projected_callable_storage_fields(meta)
            variant_type = meta.get("variant_type") or meta.get("type") or instr.dest.type
            member_callable_storage_abis = meta.get("member_callable_storage_abis")
            if member_callable_storage_abis is None:
                member_callable_storage_abis = self._variant_member_callable_storage_abis(
                    variant_type,
                    callable_storage_abi=meta.get("callable_storage_abi"),
                )
            copied = self._emit_variant_copy_value(
                variant_value,
                variant_type,
                member_callable_storage_abis=member_callable_storage_abis,
            )
            self._bind_mir_var(instr.dest, copied)
            if meta.get("callable_storage_abi") is not None:
                instr.dest.callable_storage_abi = meta.get("callable_storage_abi")
            elif member_callable_storage_abis is not None:
                instr.dest.callable_storage_abi = CallableStorageAbi.variant(member_callable_storage_abis)

    def _retain_variant_for_value_boundary(
            self,
            variant_value,
            variant_type,
            source_var=None,
            *,
            callable_storage_abi: CallableStorageAbi | None = None,
        ):
            variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
            if hasattr(variant_value.type, "pointee"):
                variant_value = self._load(variant_value, name="variant_value")
            if bool(getattr(source_var, "_variant_owned", False)):
                source_var._variant_moved = True
                return variant_value
            member_callable_storage_abis = self._variant_member_callable_storage_abis(
                variant_type,
                callable_storage_abi=callable_storage_abi,
            )
            if self._variant_contains_runtime_callable_storage(variant_type) and member_callable_storage_abis is None:
                return variant_value
            if not self._variant_member_type_needs_cleanup(variant_type):
                return variant_value
            return self._emit_variant_copy_value(
                variant_value,
                variant_type,
                member_callable_storage_abis=member_callable_storage_abis,
            )

    def _variant_member_callable_storage_abis(
            self,
            variant_type,
            *,
            callable_storage_abi: CallableStorageAbi | None = None,
        ) -> tuple[CallableStorageAbi | None, ...] | None:
            if not is_variant_family_type(variant_type):
                return None
            variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
            member_abis = variant_member_callable_storage_abis(callable_storage_abi)
            if member_abis is None:
                member_abis = tuple(clean_callable_storage_abi_for_type(member) for member in variant_type.members)
            return member_abis if any(member_abi is not None for member_abi in member_abis) else None

    def _variant_member_callable_storage_abis_for_selected_member(
            self,
            variant_type,
            selected_index: int,
            member_storage_abi: CallableStorageAbi | None,
        ) -> tuple[CallableStorageAbi | None, ...] | None:
            if variant_type is None or member_storage_abi is None:
                return None
            members = tuple(getattr(variant_type, "members", ()) or ())
            member_abis: list[CallableStorageAbi | None] = [None] * len(members)
            if selected_index < len(member_abis):
                member_abis[selected_index] = member_storage_abi
            normalized = self._normalize_variant_member_callable_storage_abis(
                members,
                tuple(member_abis),
            )
            return normalized

    def _variant_contains_runtime_callable_storage(self, variant_type) -> bool:
            if isinstance(variant_type, HirFuncType):
                return True
            if isinstance(variant_type, (HirListType, HirSetType)):
                return self._variant_contains_runtime_callable_storage(variant_type.inner)
            if isinstance(variant_type, HirDictType):
                return (
                    self._variant_contains_runtime_callable_storage(variant_type.key)
                    or self._variant_contains_runtime_callable_storage(variant_type.value)
                )
            if isinstance(variant_type, HirTupleType):
                return any(self._variant_contains_runtime_callable_storage(element) for element in variant_type.elements)
            if is_variant_family_type(variant_type):
                variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
                return any(self._variant_contains_runtime_callable_storage(member) for member in variant_type.members)
            return False

    def _emit_variant_copy_value(
            self,
            variant_value,
            variant_type,
            *,
            member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
        ):
            original_members = tuple(getattr(variant_type, "members", ()) or ())
            variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
            member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
                original_members,
                member_callable_storage_abis,
            )
            cleanup_members = [
                (index, member)
                for index, member in enumerate(variant_type.members)
                if self._variant_member_type_needs_cleanup(member)
            ]
            if not cleanup_members:
                return variant_value

            llvm_variant_type = self._llvm_variant_type(
                variant_type,
                member_callable_storage_abis=member_callable_storage_abis,
            )
            slot = self._alloca(llvm_variant_type, name="variant_copy_slot")
            self._store(variant_value, slot)
            tag = self._extract_value(variant_value, 0, name="variant_copy_tag")
            end_block = self._append_basic_block(self._current_function(), "variant_copy_done")
            current_block = self._current_block()

            for member_index, member_type in cleanup_members:
                copy_block = self._append_basic_block(self._current_function(), f"variant_copy_member_{member_index}")
                next_block = self._append_basic_block(self._current_function(), f"variant_copy_next_{member_index}")
                self._position_at_end(current_block)
                is_member = self._icmp_signed(
                    "==",
                    tag,
                    self._const_i64(member_index),
                    name="variant_copy_is_member",
                )
                self._cbranch(is_member, copy_block, next_block)

                self._position_at_end(copy_block)
                data_ptr = self._gep(
                    slot,
                    [self._const_i32(0), self._const_i32(1)],
                    name="variant_copy_data_ptr",
                )
                member_storage_abi = variant_member_callable_storage_abi(member_callable_storage_abis, member_index)
                if self._variant_contains_runtime_callable_storage(member_type) and member_storage_abi is None:
                    if not self._block_is_terminated():
                        self._branch(end_block)
                    current_block = next_block
                    continue
                llvm_member_type = self._llvm_variant_member_value_type_from_storage_abi(
                    member_type,
                    member_storage_abi,
                )
                typed_data_ptr = self._bitcast(
                    data_ptr,
                    self._ptr_to(llvm_member_type),
                    name="variant_copy_member_ptr",
                )
                member_value = self._load(typed_data_ptr, name="variant_copy_member_value")
                copied = self._retain_value_for_container_boundary(
                    member_value,
                    member_type,
                    callable_storage_abi=member_storage_abi,
                )
                copied = self._coerce_value_to_type(copied, llvm_member_type)
                self._store(copied, typed_data_ptr)
                if not self._block_is_terminated():
                    self._branch(end_block)
                current_block = next_block

            self._position_at_end(current_block)
            if not self._block_is_terminated():
                self._branch(end_block)
            self._position_at_end(end_block)
            return self._load(slot, name="variant_copy_value")
