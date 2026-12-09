"""MIR owned container、callable 与 aggregate cleanup lowering。"""

from __future__ import annotations

from cyc.hir.class_layout import ordered_class_field_types
from cyc.hir.nodes import (
    HirArrayType,
    HirCrefType,
    HirDictType,
    HirFuncType,
    HirListType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantType,
    HirVrefType,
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


def _iterator_underlying_container_type(
    iterator_type: HirUnresolvedType,
) -> HirType | None:
    """返回堆分配保存迭代器底层可能拥有的容器类型。"""

    meta = iterator_type.iterator_metadata
    if iterator_type.name == "list.iterator" and meta.inner is not None:
        return HirListType(inner=meta.inner)
    if iterator_type.name == "set.iterator" and meta.inner is not None:
        return HirSetType(inner=meta.inner)
    if (
        iterator_type.name
        in {"dict.iterator", "dict.values.iterator", "dict.items.iterator"}
        and meta.key is not None
        and meta.value is not None
    ):
        return HirDictType(key=meta.key, value=meta.value)
    return None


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
        payload = ContainerFreePayload(
            kind=kind,
            container_type=container_type,
            callable_metadata=self._container_free_callable_metadata(allocation, kind),  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        )
        self._emit_container_destructor_for_addr(allocation, payload)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作

    def _owned_cleanup_may_unwind(
        self: CleanupLoweringContext, typ: HirType, visiting: set[str] | None = None
    ) -> bool:
        """报告 owned 值的析构是否可能传播异常。

        所有用户 ``__del__`` 均在自身边界捕获并报告未捕获异常，因此任何拥有
        值（容器、聚合、callable、迭代器与 class）的析构对外均不传播异常。
        """
        _ = (typ, visiting)
        return False

    def _owned_cleanup_has_user_destructor(
        self: CleanupLoweringContext, typ: HirType, visiting: set[str] | None = None
    ) -> bool:
        """递归判定 owned 值的清理是否可能执行用户析构回调。

        即使 ``__del__`` 对外不传播异常，其主体仍可观察或重入修改全局/别名目标，
        因此切片替换和整体覆盖赋值必须据此先提交新值再销毁退休旧值。
        """
        typ = self._canonical_type(typ)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        if isinstance(typ, (HirRefType, HirCrefType, HirUrefType, HirVrefType)):
            return False
        if isinstance(typ, (HirListType, HirSetType, HirArrayType)):
            return self._owned_cleanup_has_user_destructor(typ.inner, visiting)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        if isinstance(typ, HirDictType):
            return self._owned_cleanup_has_user_destructor(  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
                typ.key, visiting
            ) or self._owned_cleanup_has_user_destructor(typ.value, visiting)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        if isinstance(typ, HirTupleType):
            return any(
                self._owned_cleanup_has_user_destructor(member, visiting)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
                for member in typ.elements
            )
        if isinstance(typ, (HirVariantType, HirUnionType)):
            return any(
                self._owned_cleanup_has_user_destructor(member, visiting)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
                for member in typ.members
            )
        if isinstance(typ, HirFuncType):
            return True
        if isinstance(typ, HirUnresolvedType):
            underlying = _iterator_underlying_container_type(typ)
            if underlying is not None:
                return self._owned_cleanup_has_user_destructor(underlying, visiting)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        class_name = self._class_name_from_type(typ)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        if class_name is None:
            return self._type_needs_cleanup(typ)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        if visiting is None:
            visiting = set()
        if class_name in visiting:
            return False
        visiting.add(class_name)
        try:
            destructor = self._class_destructor_function(class_name)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
            if destructor is not None:
                return True
            declaration = self._classes.get(class_name)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
            if declaration is None:
                return True
            return any(
                self._owned_cleanup_has_user_destructor(field, visiting)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
                for field in ordered_class_field_types(
                    declaration,
                    self._classes,  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
                ).values()
            )
        finally:
            visiting.remove(class_name)

    def _emit_container_destructor_for_addr(
        self: CleanupLoweringContext, allocation: MirVar, payload: ContainerFreePayload
    ) -> None:
        """发射不传播异常的容器释放指令。"""
        current_function = required_current_function(self._current_func)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        current_block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # cleanup 通过窄宿主契约协作
        value = current_function.new_var(f"{payload.kind}_cleanup")
        value.type = payload.container_type
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=allocation),
            )
        )
        metadata = payload.as_metadata()
        metadata["may_unwind"] = False
        current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CONTAINER_FREE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="const", value=metadata),
            )
        )

    def _emit_aggregate_destructor_for_addr(
        self: CleanupLoweringContext,
        allocation: MirVar,
        payload: TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload,
    ) -> None:
        """发射不传播异常的聚合槽位析构指令。"""
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block.instructions.append(
            MirInstr(
                opcode=Opcode.AGGREGATE_FREE_SLOT,
                lhs=MirOperand(kind="var", value=allocation),
                rhs=MirOperand(kind="const", value=payload),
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
        callable_payload = CallableCleanupPayload(type=callable_type)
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
                        value=callable_payload,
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
        if self._owned_cleanup_may_unwind(variant_type):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            self._emit_aggregate_destructor_for_addr(address, payload)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            return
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
        guard = self._array_elem_guard_state.get(allocation.name)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        if guard is not None:
            _, desc_alloc = guard
            payload["guarded_elements"] = True
            self._emit_aggregate_destructor_for_addr(desc_alloc, payload)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            return
        if self._owned_cleanup_may_unwind(array_type):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            self._emit_aggregate_destructor_for_addr(allocation, payload)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            return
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
        if allocation is None:
            return
        block = required_current_block(self._current_block)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
        block.instructions.append(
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
        if self._owned_cleanup_may_unwind(tuple_type):  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            self._emit_aggregate_destructor_for_addr(allocation, payload)  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup 宿主
            return
        required_current_block(self._current_block).instructions.append(  # pyright: ignore[reportPrivateUsage]  # 窄 cleanup ownership host contract
            MirInstr(
                opcode=Opcode.TUPLE_DESTROY,
                lhs=MirOperand(kind="var", value=allocation),
                rhs=MirOperand(kind="const", value=payload),
            )
        )
