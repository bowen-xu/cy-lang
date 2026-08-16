"""生成 variant 按运行时 tag 分派的析构 LLVM IR。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Protocol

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

if TYPE_CHECKING:
    class _VariantCodegenHostBase:
        pass
else:
    _VariantCodegenHostBase = VariantCodegenHost

__all__: list[str] = ["VariantCodegenDestructionMixin"]


class _VariantDestroyHost(Protocol):
    """声明 variant tag 分派析构所需的最小控制流能力。"""

    _class_types: dict[str, object]

    def _variant_contains_runtime_callable_storage(
        self,
        variant_type: HirType,
    ) -> bool: ...
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool: ...
    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _const_i64(self, value: int) -> ContainerIRValueLike: ...
    def _load(
        self,
        pointer: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _append_basic_block(self, function: object, name: str) -> object: ...
    def _current_function(self) -> object: ...
    def _current_block(self) -> object: ...
    def _position_at_end(self, block: object) -> None: ...
    def _icmp_signed(
        self,
        operator: str,
        left: object,
        right: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _cbranch(
        self,
        condition: object,
        true_block: object,
        false_block: object,
    ) -> object: ...
    def _emit_variant_member_destructor(
        self,
        variant_ptr: ContainerIRValueLike,
        class_name: str,
    ) -> None: ...
    def _block_is_terminated(self, block: object | None = None) -> bool: ...
    def _branch(self, block: object) -> object: ...
    def _emit_variant_owned_member_cleanup(
        self,
        variant_ptr: ContainerIRValueLike,
        member_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None: ...


class _VariantMemberDestructorHost(Protocol):
    """声明 class variant member destructor 调用所需的地址与 call 能力。"""

    _class_types: dict[str, object]

    def _class_destructor_function(self, class_name: str) -> object | None: ...
    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _call(
        self,
        function: object,
        args: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...


class _VariantOwnedCleanupHost(Protocol):
    """声明非 class variant member cleanup 所需的 storage 能力。"""

    def _gep(
        self,
        pointer: object,
        indices: Iterable[object],
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _const_i32(self, value: int) -> ContainerIRValueLike: ...
    def _llvm_variant_member_value_type_from_storage_abi(
        self,
        value_type: HirType,
        callable_storage_abi: CallableStorageAbi | None,
    ) -> object: ...
    def _bitcast(
        self,
        value: object,
        target_type: object,
        *,
        name: str = "",
    ) -> ContainerIRValueLike: ...
    def _ptr_to(self, typ: object) -> object: ...
    def _emit_owned_value_cleanup_from_ptr_with_meta(
        self,
        typed_ptr: ContainerIRValueLike,
        member_type: HirType,
        metadata: VariantInstructionMetadata,
    ) -> None: ...


class VariantCodegenDestructionMixin(_VariantCodegenHostBase):
    """实现 variant 按 tag 选择 class 或递归资源析构分支。"""

    def _emit_variant_destroy_for_ptr(
        self: _VariantDestroyHost,
        variant_ptr: ContainerIRValueLike,
        variant_type: HirType,
        *,
        member_callable_storage_abis: tuple[CallableStorageAbi | None, ...]
        | None = None,
    ) -> None:
        """销毁地址中的 active variant 成员。"""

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

    def _emit_variant_member_destructor(
        self: _VariantMemberDestructorHost,
        variant_ptr: ContainerIRValueLike,
        class_name: str,
    ) -> None:
        """调用 active class member 的析构函数。"""

        destructor = self._class_destructor_function(class_name)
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
        _ = self._call(destructor, [class_ptr])

    def _emit_variant_owned_member_cleanup(
        self: _VariantOwnedCleanupHost,
        variant_ptr: ContainerIRValueLike,
        member_type: HirType,
        *,
        callable_storage_abi: CallableStorageAbi | None = None,
    ) -> None:
        """清理 active 非 class member 所拥有的递归资源。"""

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
