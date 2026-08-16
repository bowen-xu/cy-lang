"""生成 variant 成员地址、复制与 value-boundary retain 的 LLVM IR。"""

from __future__ import annotations

from typing import Protocol

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.variant_codegen_contracts import (
    bind_variant_storage_metadata,
    ir_value_type,
    mir_var_hir_type,
    normalize_variant_member_callable_storage_abis,
    normalize_variant_type,
    required_destination,
    required_lhs,
    variant_instruction_metadata,
    variant_member_callable_storage_abi,
    variant_member_callable_storage_abis,
    variant_members,
)
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.hir.nodes import (
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    clean_callable_storage_abi_for_type,
)
from cyc.mir.ir import MirInstr, MirVar

__all__: list[str] = ["VariantCodegenAddressAndCopyMixin"]


class _VariantRetainHost(Protocol):
    """声明 variant value-boundary retain 所需的最小能力。"""

    def _is_pointer_type(self, typ: object) -> bool: ...
    def _load(
        self,
        pointer: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _variant_member_callable_storage_abis(
        self,
        variant_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[CallableStorageAbi | None, ...] | None: ...
    def _variant_contains_runtime_callable_storage(
        self,
        variant_type: HirType,
    ) -> bool: ...
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool: ...
    def _emit_variant_copy_value(
        self,
        variant_value: ContainerIRValueLike,
        variant_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRValueLike: ...


class _VariantCallableStorageQueryHost(Protocol):
    """声明递归 callable-storage 查询的自递归入口。"""

    def _variant_contains_runtime_callable_storage(
        self,
        variant_type: HirType,
    ) -> bool: ...


class VariantCodegenAddressAndCopyMixin:
    """实现 variant 成员地址、深复制与 value-boundary retain。"""

    def _emit_variant_member_addr(self: VariantCodegenHost, instr: MirInstr) -> None:
        """生成指向 variant payload 中指定成员 layout 的地址。"""

        destination = required_destination(instr)
        variant_ptr = self._get_operand(required_lhs(instr))
        metadata = variant_instruction_metadata(instr)
        member_type = metadata.get("member_type") or mir_var_hir_type(destination)
        if not isinstance(member_type, HirType):
            raise TypeError("variant.member_addr requires member_type metadata")
        llvm_member_type = self._llvm_variant_member_value_type_from_meta(
            member_type,
            metadata,
        )
        if not self._is_pointer_type(ir_value_type(variant_ptr)):
            variant_type = metadata.get("variant_type")
            if variant_type is None:
                raise TypeError("variant.member_addr requires variant_type metadata")
            member_callable_storage_abis = (
                self._variant_member_callable_storage_abis_for_selected_member(
                    variant_type,
                    metadata.get("member_index", 0),
                    metadata.get("callable_storage_abi"),
                )
            )
            slot_type = self._llvm_variant_type(
                variant_type,
                member_callable_storage_abis=member_callable_storage_abis,
            )
            slot = self._alloca(slot_type, name="variant_member_addr_slot")
            _ = self._store(variant_ptr, slot)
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
        _ = self._bind_mir_var(destination, typed_data_ptr)
        bind_variant_storage_metadata(destination, member_type, metadata)

    def _emit_variant_destroy(self: VariantCodegenHost, instr: MirInstr) -> None:
        """销毁可能以值或地址形式传入的 variant。"""

        variant_ptr = self._get_operand(required_lhs(instr))
        metadata = variant_instruction_metadata(instr)
        variant_type = metadata.get("variant_type")
        if variant_type is None:
            raise TypeError("variant.destroy requires variant_type metadata")
        member_callable_storage_abis = metadata.get("member_callable_storage_abis")
        if member_callable_storage_abis is None:
            member_callable_storage_abis = self._variant_member_callable_storage_abis(
                variant_type,
                callable_storage_abi=metadata.get("callable_storage_abi"),
            )
        if not self._is_pointer_type(ir_value_type(variant_ptr)):
            slot = self._alloca(
                self._llvm_variant_type(
                    variant_type,
                    member_callable_storage_abis=member_callable_storage_abis,
                ),
                name="variant_destroy_slot",
            )
            _ = self._store(variant_ptr, slot)
            variant_ptr = slot
        self._emit_variant_destroy_for_ptr(
            variant_ptr,
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )

    def _emit_variant_copy(self: VariantCodegenHost, instr: MirInstr) -> None:
        """复制 variant 并传播 recursive callable storage ABI。"""

        lhs = required_lhs(instr)
        destination = required_destination(instr)
        variant_value = self._get_operand(lhs)
        metadata = variant_instruction_metadata(instr)
        variant_type = (
            metadata.get("variant_type")
            or metadata.get("type")
            or mir_var_hir_type(destination)
        )
        if not isinstance(variant_type, HirType):
            raise TypeError("variant.copy requires variant_type metadata")
        member_callable_storage_abis = metadata.get("member_callable_storage_abis")
        if member_callable_storage_abis is None:
            member_callable_storage_abis = self._variant_member_callable_storage_abis(
                variant_type,
                callable_storage_abi=metadata.get("callable_storage_abi"),
            )
        copied = self._emit_variant_copy_value(
            variant_value,
            variant_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        _ = self._bind_mir_var(destination, copied)
        callable_storage_abi = metadata.get("callable_storage_abi")
        if callable_storage_abi is not None:
            destination.callable_storage_abi = callable_storage_abi
        elif member_callable_storage_abis is not None:
            destination.callable_storage_abi = CallableStorageAbi.variant(
                member_callable_storage_abis
            )

    def _retain_variant_for_value_boundary(
        self: _VariantRetainHost,
        variant_value: ContainerIRValueLike,
        variant_type: HirType,
        source_var: MirVar | None = None,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
        **metadata: object,
    ) -> ContainerIRValueLike:
        """在容器或返回值边界转移或复制 variant ownership。"""

        del metadata
        normalized_type = normalize_variant_type(variant_type)
        if self._is_pointer_type(ir_value_type(variant_value)):
            variant_value = self._load(variant_value, name="variant_value")
        if source_var is not None and source_var.owns_cleanup_resource("variant"):
            source_var.mark_cleanup_ownership_moved("variant")
            return variant_value
        member_callable_storage_abis = self._variant_member_callable_storage_abis(
            normalized_type,
            callable_storage_abi=callable_storage_abi,
        )
        if (
            self._variant_contains_runtime_callable_storage(normalized_type)
            and member_callable_storage_abis is None
        ):
            return variant_value
        if not self._variant_member_type_needs_cleanup(normalized_type):
            return variant_value
        return self._emit_variant_copy_value(
            variant_value,
            normalized_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )

    def _variant_member_callable_storage_abis(
        self: object,
        variant_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> tuple[CallableStorageAbi | None, ...] | None:
        """解析 variant 每个规范化成员的 recursive callable ABI。"""

        if not is_variant_family_type(variant_type):
            return None
        normalized_type = normalize_variant_type(variant_type)
        member_abis = variant_member_callable_storage_abis(callable_storage_abi)
        if member_abis is None:
            member_abis = tuple(
                clean_callable_storage_abi_for_type(member)
                for member in normalized_type.members
            )
        return member_abis if any(abi is not None for abi in member_abis) else None

    def _variant_member_callable_storage_abis_for_selected_member(
        self: VariantCodegenHost,
        variant_type: HirType,
        selected_index: int,
        member_storage_abi: CallableStorageAbi | None,
    ) -> tuple[CallableStorageAbi | None, ...] | None:
        """构造仅选中成员携带 ABI 的 variant 成员 ABI 序列。"""

        if member_storage_abi is None:
            return None
        members = variant_members(variant_type)
        member_abis: list[CallableStorageAbi | None] = [None] * len(members)
        if selected_index < len(member_abis):
            member_abis[selected_index] = member_storage_abi
        return normalize_variant_member_callable_storage_abis(
            members,
            tuple(member_abis),
        )

    def _variant_contains_runtime_callable_storage(
        self: _VariantCallableStorageQueryHost, variant_type: HirType
    ) -> bool:
        """判断类型是否递归包含 callable runtime storage。"""

        if isinstance(variant_type, HirFuncType):
            return True
        if isinstance(variant_type, (HirListType, HirSetType)):
            return self._variant_contains_runtime_callable_storage(variant_type.inner)
        if isinstance(variant_type, HirDictType):
            return self._variant_contains_runtime_callable_storage(
                variant_type.key
            ) or self._variant_contains_runtime_callable_storage(variant_type.value)
        if isinstance(variant_type, HirTupleType):
            return any(
                self._variant_contains_runtime_callable_storage(element)
                for element in variant_type.elements
            )
        if is_variant_family_type(variant_type):
            normalized_type = normalize_variant_type(variant_type)
            return any(
                self._variant_contains_runtime_callable_storage(member)
                for member in normalized_type.members
            )
        return False

    def _emit_variant_copy_value(
        self: VariantCodegenHost,
        variant_value: ContainerIRValueLike,
        variant_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> ContainerIRValueLike:
        """按 runtime tag 深复制需要 ownership cleanup 的 variant 成员。"""

        original_members = variant_members(variant_type)
        normalized_type = normalize_variant_type(variant_type)
        member_callable_storage_abis = normalize_variant_member_callable_storage_abis(
            original_members,
            member_callable_storage_abis,
        )
        cleanup_members = [
            (index, member)
            for index, member in enumerate(normalized_type.members)
            if self._variant_member_type_needs_cleanup(member)
        ]
        if not cleanup_members:
            return variant_value

        llvm_variant_type = self._llvm_variant_type(
            normalized_type,
            member_callable_storage_abis=member_callable_storage_abis,
        )
        slot = self._alloca(llvm_variant_type, name="variant_copy_slot")
        _ = self._store(variant_value, slot)
        tag = self._extract_value(variant_value, 0, name="variant_copy_tag")
        end_block = self._append_basic_block(
            self._current_function(),
            "variant_copy_done",
        )
        current_block = self._current_block()

        for member_index, member_type in cleanup_members:
            copy_block = self._append_basic_block(
                self._current_function(),
                f"variant_copy_member_{member_index}",
            )
            next_block = self._append_basic_block(
                self._current_function(),
                f"variant_copy_next_{member_index}",
            )
            self._position_at_end(current_block)
            is_member = self._icmp_signed(
                "==",
                tag,
                self._const_i64(member_index),
                name="variant_copy_is_member",
            )
            _ = self._cbranch(is_member, copy_block, next_block)

            self._position_at_end(copy_block)
            data_ptr = self._gep(
                slot,
                [self._const_i32(0), self._const_i32(1)],
                name="variant_copy_data_ptr",
            )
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
            llvm_member_type = self._llvm_variant_member_value_type_from_storage_abi(
                member_type,
                member_storage_abi,
            )
            typed_data_ptr = self._bitcast(
                data_ptr,
                self._ptr_to(llvm_member_type),
                name="variant_copy_member_ptr",
            )
            member_value = self._load(
                typed_data_ptr,
                name="variant_copy_member_value",
            )
            copied = self._retain_value_for_container_boundary(
                member_value,
                member_type,
                callable_storage_abi=member_storage_abi,
            )
            copied = self._coerce_value_to_type(copied, llvm_member_type)
            _ = self._store(copied, typed_data_ptr)
            if not self._block_is_terminated():
                _ = self._branch(end_block)
            current_block = next_block

        self._position_at_end(current_block)
        if not self._block_is_terminated():
            _ = self._branch(end_block)
        self._position_at_end(end_block)
        return self._load(slot, name="variant_copy_value")
