"""MIR owned container、callable 与 aggregate cleanup lowering。"""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirFuncType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirVariantType,
)
from cyc.mir.cleanup_contract import (
    ArrayCleanupPayload,
    CallableCleanupPayload,
    CleanupContainerKind,
    CleanupLoweringContext,
    ContainerFreePayload,
    IteratorFreePayload,
    TupleCleanupPayload,
    VariantCleanupPayload,
    mir_callable_storage_abi,
    required_current_block,
    required_current_function,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["CleanupOwnedValueDestructorLoweringMixin"]


class CleanupOwnedValueDestructorLoweringMixin:
    """降低容器、callable、iterator、variant、array 与 tuple cleanup。"""

    def _emit_container_free(
        self: CleanupLoweringContext,
        variable_name: str,
        kind: CleanupContainerKind,
        container_type: HirType,
    ) -> None:
        allocation = self._alloc_for_cleanup_name(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            variable_name, container_type
        )
        if allocation is None:
            return
        current_function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
        current_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
        value = current_function.new_var(f"{kind}_cleanup")
        value.type = container_type
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=allocation),
            )
        )
        payload = ContainerFreePayload(
            kind=kind,
            container_type=container_type,
            callable_metadata=self._container_free_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
                allocation,
                kind,
            ),
        )
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CONTAINER_FREE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="const", value=payload.as_metadata()),
            )
        )

    def _emit_callable_free(
        self: CleanupLoweringContext,
        variable_name: str,
        callable_type: HirFuncType,
    ) -> None:
        allocation = self._alloc_for_cleanup_name(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            variable_name, callable_type
        )
        if allocation is None:
            return
        current_function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
        current_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
        value = current_function.new_var("callable_cleanup")
        value.type = callable_type
        value.callable_abi = allocation.callable_abi
        current_block.instructions.extend(
            (
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=value,
                    lhs=MirOperand(kind="var", value=allocation),
                ),
                MirInstr(
                    opcode=Opcode.CALLABLE_FREE,
                    lhs=MirOperand(kind="var", value=value),
                    rhs=MirOperand(
                        kind="const",
                        value=CallableCleanupPayload(type=callable_type),
                    ),
                ),
            )
        )

    def _emit_iterator_free(
        self: CleanupLoweringContext,
        variable_name: str,
        iterator_type: HirType,
    ) -> None:
        allocation = self._alloc_for_cleanup_name(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            variable_name, iterator_type
        )
        if allocation is None:
            return
        payload = IteratorFreePayload(
            value_type=iterator_type,
            callable_metadata=self._iterator_container_free_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
                allocation,
                iterator_type,
            ),
        )
        required_current_block(self._current_block).instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            MirInstr(
                opcode=Opcode.ITERATOR_FREE,
                lhs=MirOperand(kind="var", value=allocation),
                rhs=MirOperand(kind="const", value=payload.as_metadata()),
            )
        )

    def _emit_dict_view_free(
        self: CleanupLoweringContext,
        variable_name: str,
        view_type: HirType,
    ) -> None:
        allocation = self._alloc_for_cleanup_name(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            variable_name, view_type
        )
        if allocation is None:
            return
        payload = IteratorFreePayload(
            value_type=view_type,
            callable_metadata=self._container_free_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
                allocation,
                "dict",
            ),
        )
        required_current_block(self._current_block).instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            MirInstr(
                opcode=Opcode.DICT_VIEW_FREE,
                lhs=MirOperand(kind="var", value=allocation),
                rhs=MirOperand(kind="const", value=payload.as_metadata()),
            )
        )

    def _iterator_container_free_callable_metadata(
        self: CleanupLoweringContext,
        iterator_variable: MirVar,
        iterator_type: HirType,
    ) -> dict[str, object]:
        kind = self._iterator_container_cleanup_kind(iterator_type)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
        if kind is None:
            return {}
        return self._container_free_callable_metadata(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            iterator_variable, kind
        )

    def _iterator_container_cleanup_kind(
        self: CleanupLoweringContext,
        iterator_type: HirType,
    ) -> CleanupContainerKind | None:
        if self._is_list_iterator_type(iterator_type):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            return "list"
        if self._is_dict_iterator_type(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            iterator_type
        ) or self._is_dict_view_iterator_type(iterator_type):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            return "dict"
        if self._is_set_iterator_type(iterator_type):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            return "set"
        return None

    def _emit_variant_destructor(
        self: CleanupLoweringContext,
        variable_name: str,
        variant_type: HirVariantType | HirUnionType,
    ) -> None:
        allocation = self._alloc_for_cleanup_name(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            variable_name, variant_type
        )
        if allocation is not None:
            self._emit_variant_destructor_for_addr(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
                allocation, variant_type
            )

    def _emit_variant_destructor_for_addr(
        self: CleanupLoweringContext,
        address: MirVar,
        variant_type: HirType | None,
    ) -> None:
        if not isinstance(variant_type, (HirVariantType, HirUnionType)):
            raise TypeError("variant destructor requires a resolved variant type")
        payload = VariantCleanupPayload(
            variant_type=variant_type,
            member_callable_storage_abis=tuple(
                self._callable_storage_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
                    member
                )
                for member in variant_type.members
            ),
        )
        required_current_block(self._current_block).instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            MirInstr(
                opcode=Opcode.VARIANT_DESTROY,
                lhs=MirOperand(kind="var", value=address),
                rhs=MirOperand(kind="const", value=payload),
            )
        )

    def _emit_array_destructor(
        self: CleanupLoweringContext,
        variable_name: str,
        array_type: HirArrayType,
    ) -> None:
        allocation = self._alloc_for_cleanup_name(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            variable_name, array_type
        )
        if allocation is None:
            return
        payload = ArrayCleanupPayload(
            array_type=array_type,
            callable_storage_abi=(
                mir_callable_storage_abi(allocation)
                or self._callable_storage_abi_for_clean_signature(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
                    array_type
                )
            ),
            constructed_count=self._array_static_size_value(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
                array_type
            ),
            owns_storage=False,
        )
        required_current_block(self._current_block).instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            MirInstr(
                opcode=Opcode.ARRAY_CTOR_CLEANUP,
                lhs=MirOperand(kind="var", value=allocation),
                rhs=MirOperand(kind="const", value=payload),
            )
        )

    def _emit_type_object_owned_result_free(
        self: CleanupLoweringContext, variable_name: str
    ) -> None:
        allocation = self._alloc_for_name(variable_name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
        if allocation is not None:
            required_current_block(self._current_block).instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
                MirInstr(
                    opcode=Opcode.TYPE_OBJECT_OWNED_RESULT_DESTROY,
                    lhs=MirOperand(kind="var", value=allocation),
                )
            )

    def _emit_tuple_destructor(
        self: CleanupLoweringContext,
        variable_name: str,
        tuple_type: HirTupleType,
    ) -> None:
        allocation = self._alloc_for_cleanup_name(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            variable_name, tuple_type
        )
        if allocation is None:
            return
        payload = TupleCleanupPayload(
            tuple_type=tuple_type,
            callable_storage_abi=mir_callable_storage_abi(allocation),
            tuple_elem_callable_abis=allocation.tuple_elem_callable_abis,
            tuple_elem_list_elem_callable_abis=(
                allocation.tuple_elem_list_elem_callable_abis
            ),
            tuple_elem_tuple_elem_callable_abis=(
                allocation.tuple_elem_tuple_elem_callable_abis
            ),
            tuple_elem_dict_value_callable_abis=(
                allocation.tuple_elem_dict_value_callable_abis
            ),
        )
        required_current_block(self._current_block).instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            MirInstr(
                opcode=Opcode.TUPLE_DESTROY,
                lhs=MirOperand(kind="var", value=allocation),
                rhs=MirOperand(kind="const", value=payload),
            )
        )
