"""Variant codegen 的 variant_destruction 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_type_key

from cyc.codegen.variant import (
    CallableStorageAbi,
    HirUnresolvedType,
    is_variant_family_type,
    normalize_variant_family_type,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
)


class _VariantCodegenVariantDestruction:
    """封装 variant value ABI 的 variant_destruction 阶段。"""

    def _emit_variant_destroy_for_ptr(
            self,
            variant_ptr,
            variant_type,
            *,
            member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
        ) -> None:
            original_members = tuple(getattr(variant_type, "members", ()) or ())
            variant_type = normalize_variant_family_type(variant_type, lambda typ: typ)
            member_callable_storage_abis = self._normalize_variant_member_callable_storage_abis(
                original_members,
                member_callable_storage_abis,
            )
            if self._variant_contains_runtime_callable_storage(variant_type) and member_callable_storage_abis is None:
                return
            class_members = [
                (index, member.name)
                for index, member in enumerate(variant_type.members)
                if isinstance(member, HirUnresolvedType) and member.name in self._class_types
            ]
            cleanup_members = [
                (index, member)
                for index, member in enumerate(variant_type.members)
                if not (isinstance(member, HirUnresolvedType) and member.name in self._class_types)
                and self._variant_member_type_needs_cleanup(member)
            ]
            if not class_members and not cleanup_members:
                return

            tag_ptr = self._gep(
                variant_ptr,
                [self._const_i32(0), self._const_i32(0)],
                name="variant_destroy_tag_ptr",
            )
            tag = self._load(tag_ptr, name="variant_destroy_tag")
            end_block = self._append_basic_block(self._current_function(), "variant_destroy_done")
            current_block = self._current_block()

            for member_index, class_name in class_members:
                call_block = self._append_basic_block(self._current_function(), f"variant_destroy_{class_name}")
                next_block = self._append_basic_block(self._current_function(), f"variant_destroy_next_{member_index}")
                self._position_at_end(current_block)
                is_member = self._icmp_signed(
                    "==",
                    tag,
                    self._const_i64(member_index),
                    name="variant_destroy_is_member",
                )
                self._cbranch(is_member, call_block, next_block)

                self._position_at_end(call_block)
                self._emit_variant_member_destructor(variant_ptr, class_name)
                if not self._block_is_terminated():
                    self._branch(end_block)
                current_block = next_block

            for member_index, member_type in cleanup_members:
                call_block = self._append_basic_block(self._current_function(), f"variant_destroy_member_{member_index}")
                next_block = self._append_basic_block(self._current_function(), f"variant_destroy_next_{member_index}")
                self._position_at_end(current_block)
                is_member = self._icmp_signed(
                    "==",
                    tag,
                    self._const_i64(member_index),
                    name="variant_destroy_is_member",
                )
                self._cbranch(is_member, call_block, next_block)

                self._position_at_end(call_block)
                member_storage_abi = variant_member_callable_storage_abi(member_callable_storage_abis, member_index)
                if self._variant_contains_runtime_callable_storage(member_type) and member_storage_abi is None:
                    if not self._block_is_terminated():
                        self._branch(end_block)
                    current_block = next_block
                    continue
                self._emit_variant_owned_member_cleanup(
                    variant_ptr,
                    member_type,
                    callable_storage_abi=member_storage_abi,
                )
                if not self._block_is_terminated():
                    self._branch(end_block)
                current_block = next_block

            self._position_at_end(current_block)
            if not self._block_is_terminated():
                self._branch(end_block)
            self._position_at_end(end_block)

    def _normalize_variant_member_callable_storage_abis(
            self,
            members: tuple[object, ...],
            member_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None,
        ) -> tuple[CallableStorageAbi | None, ...] | None:
            if member_callable_storage_abis is None:
                return None
            pending_abis: list[CallableStorageAbi | None] = list(member_callable_storage_abis)
            normalized_abis: list[CallableStorageAbi | None] = []
            seen: set[str] = set()

            def pop_abi_for(member) -> CallableStorageAbi | None:
                abi = pending_abis.pop(0) if pending_abis else None
                while (
                    abi is not None
                    and abi.kind == "variant"
                    and not is_variant_family_type(member)
                ):
                    children = list(variant_member_callable_storage_abis(abi) or ())
                    abi = variant_member_callable_storage_abi(tuple(children), 0)
                    pending_abis[0:0] = children[1:]
                return abi

            def add(member, abi: CallableStorageAbi | None) -> None:
                if is_variant_family_type(member):
                    nested_abis = variant_member_callable_storage_abis(abi) or ()
                    for index, nested in enumerate(member.members):
                        add(
                            nested,
                            nested_abis[index] if index < len(nested_abis) else None,
                        )
                    return
                key = semantic_type_key(member)
                if key in seen:
                    return
                seen.add(key)
                normalized_abis.append(abi)

            for index, member in enumerate(members):
                add(member, pop_abi_for(member))
            return tuple(normalized_abis) if any(abi is not None for abi in normalized_abis) else None

    def _emit_variant_member_destructor(self, variant_ptr, class_name: str) -> None:
            dtor = self._class_destructor_function(class_name)
            if dtor is None:
                return
            data_ptr = self._gep(
                variant_ptr,
                [self._const_i32(0), self._const_i32(1)],
                name="variant_destroy_data_ptr",
            )
            class_ptr = self._bitcast(
                data_ptr,
                self._ptr_to(self._class_types[class_name]),
                name="variant_destroy_obj",
            )
            self._call(dtor, [class_ptr])

    def _emit_variant_owned_member_cleanup(
            self,
            variant_ptr,
            member_type,
            *,
            callable_storage_abi: CallableStorageAbi | None = None,
        ) -> None:
            data_ptr = self._gep(
                variant_ptr,
                [self._const_i32(0), self._const_i32(1)],
                name="variant_destroy_owned_data_ptr",
            )
            llvm_member_type = self._llvm_variant_member_value_type_from_storage_abi(
                member_type,
                callable_storage_abi,
            )
            typed_data_ptr = self._bitcast(
                data_ptr,
                self._ptr_to(llvm_member_type),
                name="variant_destroy_owned_ptr",
            )
            self._emit_owned_value_cleanup_from_ptr_with_meta(
                typed_data_ptr,
                member_type,
                {"callable_storage_abi": callable_storage_abi},
            )
