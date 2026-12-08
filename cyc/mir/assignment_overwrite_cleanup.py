"""Assignment lowering 的覆盖写入前析构职责分片。"""

from __future__ import annotations

from typing import Literal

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
from cyc.mir.assignment_lowering_contract import (
    ArrayCleanupMetadata,
    AssignmentLoweringHost,
    CallableFreeMetadata,
    TupleDestroyMetadata,
    callable_storage_abi,
)
from cyc.mir.cleanup_contract import CleanupContainerKind, ContainerFreePayload
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["AssignmentOverwriteCleanupMixin"]


class AssignmentOverwriteCleanupMixin:
    """按目标 HIR 类型生成覆盖写入前的递归析构。"""

    def _emit_destructor_for_address(
        self: AssignmentLoweringHost, addr: MirVar, typ: HirType | None
    ) -> None:
        if typ is None:
            return
        canonical_type = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
        if self._variant_needs_cleanup(canonical_type):  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            if not isinstance(canonical_type, (HirVariantType, HirUnionType)):
                raise TypeError("variant cleanup requires resolved variant HIR type")
            self._emit_variant_destructor_for_addr(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                addr, canonical_type
            )
            return
        if self._tuple_needs_cleanup(canonical_type):  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            if not isinstance(canonical_type, HirTupleType):
                raise TypeError("tuple cleanup requires resolved tuple HIR type")
            self._emit_assignment_tuple_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                addr, canonical_type
            )
            return
        if isinstance(canonical_type, HirArrayType):
            self._emit_assignment_array_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                addr, canonical_type
            )
            return
        if isinstance(canonical_type, HirListType):
            self._emit_assignment_container_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                addr,
                typ,
                canonical_type,
                "list",
            )
            return
        if isinstance(canonical_type, HirDictType):
            self._emit_assignment_container_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                addr,
                typ,
                canonical_type,
                "dict",
            )
            return
        if isinstance(canonical_type, HirSetType):
            self._emit_assignment_container_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                addr,
                typ,
                canonical_type,
                "set",
            )
            return
        if isinstance(canonical_type, HirFuncType):
            self._emit_assignment_callable_destructor(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                addr, typ, canonical_type
            )
            return
        if isinstance(canonical_type, HirUnresolvedType) and canonical_type.name in {
            "list.iterator",
            "dict.iterator",
            "set.iterator",
            "dict.values.iterator",
            "dict.items.iterator",
        }:
            kind: CleanupContainerKind = (
                "list"
                if canonical_type.name == "list.iterator"
                else "set"
                if canonical_type.name == "set.iterator"
                else "dict"
            )
            callable_metadata = self._container_free_callable_metadata(addr, kind)  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            if self._owned_cleanup_may_unwind(canonical_type):  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                self._emit_container_destructor_for_addr(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                    addr,
                    ContainerFreePayload(
                        kind=kind,
                        container_type=canonical_type,
                        callable_metadata=callable_metadata,
                    ),
                )
                return
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                MirInstr(
                    opcode=Opcode.ITERATOR_FREE,
                    lhs=MirOperand(kind="var", value=addr),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "type": canonical_type,
                            **callable_metadata,
                        },
                    ),
                )
            )
            return

        class_name = self._class_name_from_type(canonical_type)  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
        if class_name is not None:
            self._emit_class_destructor_for_addr(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                addr, class_name
            )

    def _emit_assignment_tuple_destructor(
        self: AssignmentLoweringHost,
        addr: MirVar,
        tuple_type: HirTupleType,
    ) -> None:
        metadata = TupleDestroyMetadata(
            tuple_type=tuple_type,
            callable_storage_abi=callable_storage_abi(addr),
            tuple_elem_callable_abis=addr.tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=addr.tuple_elem_list_elem_callable_abis,
            tuple_elem_tuple_elem_callable_abis=(
                addr.tuple_elem_tuple_elem_callable_abis
            ),
            tuple_elem_dict_value_callable_abis=(
                addr.tuple_elem_dict_value_callable_abis
            ),
        )
        if self._owned_cleanup_may_unwind(tuple_type):  # pyright: ignore[reportPrivateUsage]  # 窄 assignment host
            self._emit_aggregate_destructor_for_addr(addr, metadata)  # pyright: ignore[reportPrivateUsage]  # 窄 assignment host
            return
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            MirInstr(
                opcode=Opcode.TUPLE_DESTROY,
                lhs=MirOperand(kind="var", value=addr),
                rhs=MirOperand(kind="const", value=metadata),
            )
        )

    def _emit_assignment_array_destructor(
        self: AssignmentLoweringHost,
        addr: MirVar,
        array_type: HirArrayType,
    ) -> None:
        metadata = ArrayCleanupMetadata(
            array_type=array_type,
            callable_storage_abi=(
                callable_storage_abi(addr)
                or self._callable_storage_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                    array_type
                )
            ),
            constructed_count=self._array_static_size_value(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
                array_type
            ),
            owns_storage=False,
        )
        if self._owned_cleanup_may_unwind(array_type):  # pyright: ignore[reportPrivateUsage]  # 窄 assignment host
            self._emit_aggregate_destructor_for_addr(addr, metadata)  # pyright: ignore[reportPrivateUsage]  # 窄 assignment host
            return
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            MirInstr(
                opcode=Opcode.ARRAY_CTOR_CLEANUP,
                lhs=MirOperand(kind="var", value=addr),
                rhs=MirOperand(kind="const", value=metadata),
            )
        )

    def _emit_assignment_container_destructor(
        self: AssignmentLoweringHost,
        addr: MirVar,
        storage_type: HirType,
        container_type: HirListType | HirDictType | HirSetType,
        kind: Literal["list", "dict", "set"],
    ) -> None:
        _ = storage_type  # cleanup 消费已规范化的 container_type。
        payload = ContainerFreePayload(
            kind=kind,
            container_type=container_type,
            callable_metadata=self._container_free_callable_metadata(addr, kind),  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        )
        self._emit_container_destructor_for_addr(addr, payload)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作

    def _emit_assignment_callable_destructor(
        self: AssignmentLoweringHost,
        addr: MirVar,
        storage_type: HirType,
        callable_type: HirFuncType,
    ) -> None:
        value_var = self._current_func.new_var("callable_cleanup")  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
        value_var.type = storage_type
        value_var.callable_abi = addr.callable_abi
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            )
        )
        metadata = CallableFreeMetadata(type=callable_type)
        if self._uses_zero_cost_exceptions() and (  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            self._emitting_zero_cost_cleanup_landing  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            or self._propagating_exception_cleanup  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
        ):
            # 字段 cleanup 也可能位于异常传播路径；二次异常必须终止。
            metadata["active_unwind"] = True
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 assignment cleanup host contract
            MirInstr(
                opcode=Opcode.CALLABLE_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value=metadata),
            )
        )
