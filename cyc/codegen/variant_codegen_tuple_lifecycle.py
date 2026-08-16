"""生成 variant 共享的 tuple 复制与销毁 LLVM IR。"""

from __future__ import annotations

from typing import Protocol

from cyc.codegen.container_runtime_contracts import ContainerIRValueLike
from cyc.codegen.variant_codegen_contracts import (
    bind_variant_tuple_metadata,
    ir_value_type,
    mir_var_hir_type,
    required_destination,
    required_lhs,
    tuple_child_cleanup_metadata,
    variant_instruction_metadata,
)
from cyc.codegen.variant_codegen_host import VariantCodegenHost
from cyc.hir.nodes import (
    HirDictType,
    HirFuncType,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.ir import MirInstr

__all__: list[str] = ["VariantCodegenTupleLifecycleMixin"]

_NestedCallableAbis = tuple[tuple[str | None, ...] | None, ...]


class _TupleCleanupQueryHost(Protocol):
    """声明 tuple cleanup 递归查询所需的最小类型能力。"""

    _class_types: dict[str, object]

    def _tuple_member_needs_callable_cleanup(self, member_type: HirType) -> bool: ...
    def _tuple_member_needs_owned_cleanup(self, member_type: HirType) -> bool: ...
    def _variant_member_type_needs_cleanup(self, member_type: HirType) -> bool: ...


class VariantCodegenTupleLifecycleMixin:
    """实现 variant cleanup 路径共享的 tuple 生命周期。"""

    def _emit_tuple_copy(self: VariantCodegenHost, instr: MirInstr) -> None:
        """复制 tuple value 并传播 recursive callable metadata。"""

        destination = required_destination(instr)
        tuple_value = self._get_operand(required_lhs(instr))
        metadata = variant_instruction_metadata(instr)
        tuple_type = metadata.get("type") or mir_var_hir_type(destination)
        if self._is_pointer_type(ir_value_type(tuple_value)):
            tuple_value = self._load(tuple_value, name="tuple_copy_value")
        if isinstance(tuple_type, HirTupleType):
            tuple_value = self._emit_tuple_copy_value(
                tuple_value,
                tuple_type,
                callable_storage_abi=metadata.get("callable_storage_abi"),
                tuple_elem_callable_abis=metadata.get("tuple_elem_callable_abis"),
                tuple_elem_list_elem_callable_abis=metadata.get(
                    "tuple_elem_list_elem_callable_abis"
                ),
                tuple_elem_tuple_elem_callable_abis=metadata.get(
                    "tuple_elem_tuple_elem_callable_abis"
                ),
                tuple_elem_dict_value_callable_abis=metadata.get(
                    "tuple_elem_dict_value_callable_abis"
                ),
            )
        _ = self._bind_mir_var(destination, tuple_value)
        destination.mark_tuple_environment_owned(isinstance(tuple_type, HirTupleType))
        bind_variant_tuple_metadata(destination, metadata)

    def _emit_tuple_destroy(self: VariantCodegenHost, instr: MirInstr) -> None:
        """销毁可能以值或地址形式传入的 tuple。"""

        tuple_ptr = self._get_operand(required_lhs(instr))
        metadata = variant_instruction_metadata(instr)
        tuple_type = metadata.get("tuple_type")
        if tuple_type is None:
            return
        if not self._is_pointer_type(ir_value_type(tuple_ptr)):
            slot = self._alloca(
                self._llvm_tuple_type_for_abi(
                    tuple_type,
                    callable_storage_abi=metadata.get("callable_storage_abi"),
                    elem_callable_abis=metadata.get("tuple_elem_callable_abis"),
                    elem_tuple_elem_callable_abis=metadata.get(
                        "tuple_elem_tuple_elem_callable_abis"
                    ),
                ),
                name="tuple_destroy_slot",
            )
            _ = self._store(tuple_ptr, slot)
            tuple_ptr = slot
        self._emit_tuple_destroy_for_ptr(
            tuple_ptr,
            tuple_type,
            callable_storage_abi=metadata.get("callable_storage_abi"),
            tuple_elem_callable_abis=metadata.get("tuple_elem_callable_abis"),
            tuple_elem_list_elem_callable_abis=metadata.get(
                "tuple_elem_list_elem_callable_abis"
            ),
            tuple_elem_tuple_elem_callable_abis=metadata.get(
                "tuple_elem_tuple_elem_callable_abis"
            ),
            tuple_elem_dict_value_callable_abis=metadata.get(
                "tuple_elem_dict_value_callable_abis"
            ),
        )

    def _emit_tuple_destroy_for_ptr(
        self: VariantCodegenHost,
        tuple_ptr: ContainerIRValueLike,
        tuple_type: HirTupleType,
        *,
        callable_only: bool = False,
        callable_storage_abi: CallableStorageAbi | None = None,
        tuple_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_list_elem_callable_abis: tuple[str | None, ...] | None = None,
        tuple_elem_tuple_elem_callable_abis: _NestedCallableAbis | None = None,
        tuple_elem_dict_value_callable_abis: tuple[str | None, ...] | None = None,
    ) -> None:
        """按逆序销毁 tuple 中需要 cleanup 的成员。"""

        for index, element_type in reversed(list(enumerate(tuple_type.elements))):
            element_metadata = tuple_child_cleanup_metadata(
                index,
                callable_storage_abi=callable_storage_abi,
                elem_callable_abis=tuple_elem_callable_abis,
                elem_list_elem_callable_abis=tuple_elem_list_elem_callable_abis,
                elem_tuple_elem_callable_abis=tuple_elem_tuple_elem_callable_abis,
                elem_dict_value_callable_abis=tuple_elem_dict_value_callable_abis,
            )
            needs_cleanup = (
                self._tuple_member_needs_callable_cleanup(element_type)
                if callable_only
                else self._variant_member_type_needs_cleanup(element_type)
            )
            if not needs_cleanup:
                continue
            element_ptr = self._gep(
                tuple_ptr,
                [self._const_i32(0), self._const_i32(index)],
                name="tuple_destroy_elem_ptr",
            )
            self._emit_owned_value_cleanup_from_ptr_with_meta(
                element_ptr,
                element_type,
                element_metadata,
                callable_only=callable_only,
            )

    def _tuple_member_needs_callable_cleanup(
        self: _TupleCleanupQueryHost, member_type: HirType
    ) -> bool:
        """判断 tuple 成员是否递归包含 callable cleanup。"""

        if isinstance(member_type, HirFuncType):
            return True
        if isinstance(member_type, HirTupleType):
            return any(
                self._tuple_member_needs_callable_cleanup(element)
                for element in member_type.elements
            )
        return False

    def _tuple_member_needs_owned_cleanup(
        self: _TupleCleanupQueryHost, member_type: HirType
    ) -> bool:
        """判断 tuple 成员是否拥有需要销毁的递归资源。"""

        if isinstance(member_type, (HirFuncType, HirListType, HirDictType, HirSetType)):
            return True
        if (
            isinstance(member_type, HirUnresolvedType)
            and member_type.name in self._class_types
        ):
            return True
        if is_variant_family_type(member_type):
            return self._variant_member_type_needs_cleanup(member_type)
        if isinstance(member_type, HirTupleType):
            return any(
                self._tuple_member_needs_owned_cleanup(element)
                for element in member_type.elements
            )
        return False
