"""Emit runtime tag-dispatched destructor LLVM IR for a variant."""

from __future__ import annotations

from typing import cast, override

from cyc.codegen.container_cleanup_host import ContainerCleanupHost
from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.variant_codegen_contracts import (
    VariantInstructionMetadata,
    normalize_variant_member_callable_storage_abis,
    normalize_variant_type,
    variant_member_callable_storage_abi,
    variant_members,
)
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.hir.nodes import HirType, HirUnresolvedType
from cyc.mir.callable_storage_abi import CallableStorageAbi

__all__: list[str] = ["VariantCodegenDestructionMixin"]


class VariantCodegenDestructionMixin(  # pyright: ignore[reportImplicitAbstractClass]  # host
    VariantCodegenHost,
):
    """Implement tag-based dispatch between class and recursive resource destruction for variants."""

    @override
    def _emit_variant_destroy_for_ptr(
        self,
        variant_ptr: ContainerIRValueLike,
        variant_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> None:
        """Destroy the active variant member at the given address."""

        original_members = variant_members(variant_type)
        normalized_type = normalize_variant_type(variant_type)
        member_callable_storage_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        if (
            self._variant_contains_runtime_callable_storage(normalized_type)
            and member_callable_storage_abis is None
        ):
            return
        class_members = [
            (index, member.name)
            for index, member in enumerate(normalized_type.members)
            if isinstance(member, HirUnresolvedType)
            and member.name in self._class_types
        ]
        cleanup_members = [
            (index, member)
            for index, member in enumerate(normalized_type.members)
            if not (
                isinstance(member, HirUnresolvedType)
                and member.name in self._class_types
            )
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
        end_block = self._append_basic_block(
            self._current_function(),
            "variant_destroy_done",
        )
        current_block = self._current_block()

        for member_index, class_name in class_members:
            call_block = self._append_basic_block(
                self._current_function(),
                f"variant_destroy_{class_name}",
            )
            next_block = self._append_basic_block(
                self._current_function(),
                f"variant_destroy_next_{member_index}",
            )
            self._position_at_end(current_block)
            is_member = self._icmp_signed(
                "==",
                tag,
                self._const_i64(member_index),
                name="variant_destroy_is_member",
            )
            _ = self._cbranch(is_member, call_block, next_block)
            self._position_at_end(call_block)
            self._emit_variant_member_destructor(variant_ptr, class_name)
            if not self._block_is_terminated():
                _ = self._branch(end_block)
            current_block = next_block

        for member_index, member_type in cleanup_members:
            call_block = self._append_basic_block(
                self._current_function(),
                f"variant_destroy_member_{member_index}",
            )
            next_block = self._append_basic_block(
                self._current_function(),
                f"variant_destroy_next_{member_index}",
            )
            self._position_at_end(current_block)
            is_member = self._icmp_signed(
                "==",
                tag,
                self._const_i64(member_index),
                name="variant_destroy_is_member",
            )
            _ = self._cbranch(is_member, call_block, next_block)
            self._position_at_end(call_block)
            member_storage_abi = variant_member_callable_storage_abi(
                member_callable_storage_abis,
                member_index,
            )
            if (
                self._variant_contains_runtime_callable_storage(member_type)
                and member_storage_abi is None
            ):
                if not self._block_is_terminated():
                    _ = self._branch(end_block)
                current_block = next_block
                continue
            self._emit_variant_owned_member_cleanup(
                variant_ptr,
                member_type,
                callable_storage_abi=member_storage_abi,
            )
            if not self._block_is_terminated():
                _ = self._branch(end_block)
            current_block = next_block

        self._position_at_end(current_block)
        if not self._block_is_terminated():
            _ = self._branch(end_block)
        self._position_at_end(end_block)

    @override
    def _emit_variant_member_destructor(
        self,
        variant_ptr: ContainerIRValueLike,
        class_name: str,
    ) -> None:
        """Invoke the destructor of the active class member."""

        cleanup_host = cast(ContainerCleanupHost, cast(object, self))
        destructor = cleanup_host._class_dtor_for_type(
            HirUnresolvedType(name=class_name)
        )
        if destructor is None:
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
        arg = self._coerce_value_to_type(
            class_ptr, self._function_arg_types(destructor)[0]
        )
        cleanup_host._call_cleanup(destructor, [arg])

    @override
    def _emit_variant_owned_member_cleanup(
        self,
        variant_ptr: ContainerIRValueLike,
        member_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        """Clean up recursive resources owned by an active non-class member."""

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
        metadata = VariantInstructionMetadata()
        if callable_storage_abi is not None:
            metadata["callable_storage_abi"] = callable_storage_abi
        self._emit_owned_value_cleanup_from_ptr_with_meta(
            typed_data_ptr,
            member_type,
            metadata,
        )
