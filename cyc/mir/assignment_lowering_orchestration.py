"""Assignment lowering 的赋值编排与构造状态职责分片。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, cast

from cyc.hir.class_assignment import resolved_class_assign_function
from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirPrimitiveType,
    HirSetType,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    PrimitiveKind,
)
from cyc.mir.assignment_destructure_and_refs import (
    AssignmentDestructureAndReferenceMixin,
)
from cyc.mir.assignment_lowering_contract import (
    AssignmentLoweringHost,
    resolved_sequence_setitem,
)
from cyc.mir.assignment_overwrite_cleanup import AssignmentOverwriteCleanupMixin
from cyc.mir.assignment_target_storage import AssignmentTargetStorageMixin
from cyc.mir.assignment_value_staging import (
    DynamicSlotOwnedReplacementHost,
    OwnedAssignmentStagingHost,
    emit_conditional_retired_destructor,
    replace_dynamic_slot_throwing_owned_value,
    replace_throwing_owned_value,
    staged_owned_assignment,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.ref_owner_tracking import RefOwnerTrackingHost, sync_ref_var_owner

__all__: list[str] = [
    "AssignmentLoweringOrchestrator",
    "AssignmentOrchestrationMixin",
]


@dataclass(slots=True)
class AssignmentLoweringOrchestrator:
    """拥有赋值语法单元入口，并隔离 assignment host contract。"""

    host: AssignmentLoweringHost

    @property
    def _orchestration_host(self) -> AssignmentOrchestrationMixin:
        """返回 assignment 编排 mixin 使用的显式 host 视图。"""

        return cast(AssignmentOrchestrationMixin, cast(object, self.host))

    @property
    def _target_storage_host(self) -> AssignmentTargetStorageMixin:
        """返回 assignment target-storage mixin 使用的显式 host 视图。"""

        return cast(AssignmentTargetStorageMixin, cast(object, self.host))

    @property
    def _overwrite_cleanup_host(self) -> AssignmentOverwriteCleanupMixin:
        """返回 assignment overwrite-cleanup mixin 使用的显式 host 视图。"""

        return cast(AssignmentOverwriteCleanupMixin, cast(object, self.host))

    @property
    def _destructure_host(self) -> AssignmentDestructureAndReferenceMixin:
        """返回 assignment destructure mixin 使用的显式 host 视图。"""

        return cast(AssignmentDestructureAndReferenceMixin, cast(object, self.host))

    def lower_assign(self, stmt: HirAssign) -> None:
        """降低赋值并保留目标存储、覆盖析构与解构语义。"""

        AssignmentOrchestrationMixin._lower_assign(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 assignment mixin 的窄 host contract
            self._orchestration_host, stmt
        )

    def lower_assignment_value(
        self, stmt: HirAssign
    ) -> tuple[MirVar, HirType | None]:
        """降低赋值右值并保留目标类型与 callable ABI 上下文。"""

        return AssignmentOrchestrationMixin._lower_assignment_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, stmt
        )

    def assignment_storage_type(
        self, target: HirExpression, target_alloc: MirVar | None
    ) -> HirType | None:
        """返回赋值目标的 canonical 存储类型。"""

        return AssignmentOrchestrationMixin._assignment_storage_type(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, target, target_alloc
        )

    def store_constructor_member_target(
        self,
        stmt: HirAssign,
        val: MirVar,
        *,
        is_constructor_field_initializer: bool,
    ) -> None:
        """写入构造函数成员目标并同步 cleanup 标记。"""

        AssignmentOrchestrationMixin._store_constructor_member_target(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._orchestration_host,
            stmt,
            val,
            is_constructor_field_initializer=is_constructor_field_initializer,
        )

    def store_name_target(self, stmt: HirAssign, val: MirVar) -> None:
        """写入名称目标并同步 callable/cleanup metadata。"""

        AssignmentOrchestrationMixin._store_name_target(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, stmt, val
        )

    def invalidate_match_narrowing_for_name_assignment(
        self, target: HirNameRef, alloc: MirVar
    ) -> None:
        """清理名称重定义后的 match narrowing。"""

        AssignmentOrchestrationMixin._invalidate_match_narrowing_for_name_assignment(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, target, alloc
        )

    def invalidate_match_narrowing_for_assignment_target(
        self, target: HirExpression, addr: MirVar
    ) -> None:
        """清理目标写入后的 match narrowing。"""

        AssignmentOrchestrationMixin._invalidate_match_narrowing_for_assignment_target(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, target, addr
        )

    def mark_constructor_self_field_initializer(self, stmt: HirAssign) -> bool:
        """登记构造函数 self 字段的初始化状态。"""

        return AssignmentOrchestrationMixin._mark_constructor_self_field_initializer(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, stmt
        )

    def mark_constructor_self_field_runtime_initialized(
        self, stmt: HirAssign
    ) -> None:
        """登记构造函数 self 字段已经完成运行时初始化。"""

        AssignmentOrchestrationMixin._mark_constructor_self_field_runtime_initialized(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, stmt
        )

    def emit_constructor_self_field_overwrite_cleanup_if_needed(
        self, stmt: HirAssign
    ) -> None:
        """在构造函数字段覆盖前发射必要的字段 cleanup。"""

        AssignmentOrchestrationMixin._emit_constructor_self_field_overwrite_cleanup_if_needed(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, stmt
        )

    def is_constructor_self_field_assign(self, stmt: HirAssign) -> bool:
        """判断赋值是否为构造函数 self 字段赋值。"""

        return AssignmentOrchestrationMixin._is_constructor_self_field_assign(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # 将显式 host 绑定到保留实现
            self._orchestration_host, stmt
        )

    def emit_constructor_assignment_to_target(
        self,
        stmt: HirAssign,
        *,
        is_constructor_field_initializer: bool,
        target_type_hint: HirType | None = None,
    ) -> bool:
        """将构造函数结果直接写入 class/局部目标。"""

        return AssignmentTargetStorageMixin._emit_constructor_assignment_to_target(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host,
            stmt,
            is_constructor_field_initializer=is_constructor_field_initializer,
            target_type_hint=target_type_hint,
        )

    def assignment_target_addr(self, target: HirExpression) -> MirVar | None:
        """获取赋值目标的可写地址。"""

        return AssignmentTargetStorageMixin._assignment_target_addr(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target
        )

    def store_to_existing_target(
        self,
        target: HirExpression,
        val: MirVar,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        """写入已有目标并按目标类型执行覆盖 cleanup。"""

        AssignmentTargetStorageMixin._store_to_existing_target(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target, val, cleanup_existing=cleanup_existing
        )

    def store_to_subscript_target(
        self,
        target: HirSubscript,
        val: MirVar,
        *,
        cleanup_existing: bool,
    ) -> None:
        """写入下标目标并选择 sequence/dict/address 路径。"""

        AssignmentTargetStorageMixin._store_to_subscript_target(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target, val, cleanup_existing=cleanup_existing
        )

    def emit_dict_set(
        self, target: HirSubscript, val: MirVar, dict_type: HirDictType
    ) -> None:
        """发射 dict 下标写入。"""

        AssignmentTargetStorageMixin._emit_dict_set(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target, val, dict_type
        )

    def sync_assignment_callable_storage_metadata(
        self, target: MirVar, value: MirVar
    ) -> None:
        """同步赋值目标与值的 callable storage metadata。"""

        AssignmentTargetStorageMixin._sync_assignment_callable_storage_metadata(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target, value
        )

    def is_slice_assignment_target(self, target: HirSubscript) -> bool:
        """判断下标目标是否为 slice assignment。"""

        return AssignmentTargetStorageMixin._is_slice_assignment_target(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target
        )

    def emit_sequence_protocol_setitem(
        self, target: HirSubscript, val: MirVar
    ) -> None:
        """发射解析后的 sequence protocol setitem 调用。"""

        AssignmentTargetStorageMixin._emit_sequence_protocol_setitem(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target, val
        )

    def store_to_addr(
        self,
        address: MirVar,
        val: MirVar,
        target_type: HirType,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        """按目标类型向地址写入并执行旧值 cleanup。"""

        AssignmentTargetStorageMixin._store_to_addr(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host,
            address,
            val,
            target_type,
            cleanup_existing=cleanup_existing,
        )

    def assign_target_alloc(self, target: HirNameRef) -> MirVar | None:
        """读取名称目标的已分配 MIR 槽位。"""

        return AssignmentTargetStorageMixin._assign_target_alloc(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target
        )

    def required_target_type(self, target: HirExpression) -> HirType:
        """返回赋值目标要求的非空类型。"""

        return AssignmentTargetStorageMixin._required_target_type(  # pyright: ignore[reportPrivateUsage]  # 将显式 host 绑定到保留实现
            self._target_storage_host, target
        )

    def emit_destructor_for_address(
        self, addr: MirVar, typ: HirType | None
    ) -> None:
        """按 HIR 类型发射覆盖写入前析构。"""

        AssignmentOverwriteCleanupMixin._emit_destructor_for_address(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._overwrite_cleanup_host, addr, typ
        )

    def emit_assignment_tuple_destructor(
        self, addr: MirVar, tuple_type: HirTupleType
    ) -> None:
        """发射 tuple 覆盖析构。"""

        AssignmentOverwriteCleanupMixin._emit_assignment_tuple_destructor(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._overwrite_cleanup_host, addr, tuple_type
        )

    def emit_assignment_array_destructor(
        self, addr: MirVar, array_type: HirArrayType
    ) -> None:
        """发射 array 覆盖析构。"""

        AssignmentOverwriteCleanupMixin._emit_assignment_array_destructor(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._overwrite_cleanup_host, addr, array_type
        )

    def emit_assignment_container_destructor(
        self,
        addr: MirVar,
        storage_type: HirType,
        container_type: HirListType | HirDictType | HirSetType,
        kind: Literal["list", "dict", "set"],
    ) -> None:
        """发射 list/dict/set 覆盖析构。"""

        AssignmentOverwriteCleanupMixin._emit_assignment_container_destructor(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._overwrite_cleanup_host, addr, storage_type, container_type, kind
        )

    def emit_assignment_callable_destructor(
        self,
        addr: MirVar,
        storage_type: HirType,
        callable_type: HirFuncType,
    ) -> None:
        """发射 callable 覆盖析构。"""

        AssignmentOverwriteCleanupMixin._emit_assignment_callable_destructor(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._overwrite_cleanup_host, addr, storage_type, callable_type
        )

    def lower_tuple_destructure(
        self, stmt: HirAssign, val: MirVar, val_type: HirType | None
    ) -> None:
        """降低 tuple 解构赋值。"""

        AssignmentDestructureAndReferenceMixin._lower_tuple_destructure(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._destructure_host, stmt, val, val_type
        )

    def ensure_destructure_target_storage(
        self, target: HirExpression, elem_type: HirType
    ) -> None:
        """为隐式解构目标建立局部存储槽。"""

        AssignmentDestructureAndReferenceMixin._ensure_destructure_target_storage(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._destructure_host, target, elem_type
        )

    def store_destructured_value(self, target: HirExpression, val: MirVar) -> None:
        """将解构出的元素写入目标。"""

        AssignmentDestructureAndReferenceMixin._store_destructured_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._destructure_host, target, val
        )

    def lower_ref_ptr_arith(
        self, stmt: HirAssign, alloc: MirVar, val: MirVar
    ) -> None:
        """降低 ref 指针算术并写回原槽位。"""

        AssignmentDestructureAndReferenceMixin._lower_ref_ptr_arith(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # 将显式 host 绑定到保留实现
            self._destructure_host, stmt, alloc, val
        )


class AssignmentOrchestrationMixin:
    """编排 assignment 降低，并维护构造函数字段清理状态。"""

    def _lower_assign(self: AssignmentLoweringHost, stmt: HirAssign) -> None:
        is_constructor_field_initializer = (
            # 跨职责 host contract。
            self._mark_constructor_self_field_initializer(  # pyright: ignore[reportPrivateUsage]
                stmt
            )
        )
        if not (
            isinstance(stmt.target, HirSubscript)
            and resolved_sequence_setitem(stmt.target) is not None
        ) and resolved_class_assign_function(stmt) is not None:
            # 跨职责 host contract。
            target_addr = self._assignment_target_addr(  # pyright: ignore[reportPrivateUsage]
                stmt.target
            )
            # 跨职责 host contract。
            if target_addr is not None:
                # 跨职责 host contract。
                emit_class_assign = self._emit_class_assign  # pyright: ignore[reportPrivateUsage]
                if emit_class_assign(stmt, target_addr):
                    return

        if self._emit_constructor_assignment_to_target(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            stmt,
            is_constructor_field_initializer=is_constructor_field_initializer,
        ):
            return

        val, val_type = self._lower_assignment_value(stmt)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        if isinstance(stmt.target, HirTupleLiteral):
            self._lower_tuple_destructure(stmt, val, val_type)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            return
        if isinstance(stmt.target, HirSubscript):
            self._store_to_existing_target(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
                stmt.target,
                val,
                cleanup_existing=not is_constructor_field_initializer,
            )
            return
        if isinstance(stmt.target, (HirAttr, HirCall)):
            self._store_constructor_member_target(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
                stmt,
                val,
                is_constructor_field_initializer=is_constructor_field_initializer,
            )
            return
        if isinstance(stmt.target, HirNameRef):
            self._store_name_target(stmt, val)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力

    def _lower_assignment_value(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
    ) -> tuple[MirVar, HirType | None]:
        value_expected_type: HirType | None = None
        value_allow_clean_callable = True
        if isinstance(stmt.target, HirSubscript) and not (
            self._is_slice_assignment_target(stmt.target)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        ):
            target_obj_type = self._canonical_type(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
                self._expr_storage_type_hint(stmt.target.obj)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            )
            if isinstance(target_obj_type, (HirListType, HirArrayType)):
                value_expected_type = target_obj_type.inner
            elif isinstance(target_obj_type, HirDictType):
                value_expected_type = target_obj_type.value
            if value_expected_type is not None:
                value_allow_clean_callable = (
                    self._type_can_use_clean_callable_storage_context(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
                        value_expected_type
                    )
                )

        if value_expected_type is not None:
            return self._lower_expr_with_callable_abi_context(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
                stmt.value,
                expected_type=value_expected_type,
                allow_clean_callable=value_allow_clean_callable,
            )

        target_alloc = (
            self._assign_target_alloc(stmt.target)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            if isinstance(stmt.target, HirNameRef)
            else None
        )
        target_type = self._assignment_storage_type(stmt.target, target_alloc)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        if (
            target_alloc is not None
            and isinstance(target_type, HirFuncType)
            and target_alloc.callable_abi != "clean"
        ):
            return self._lower_expr_with_callable_abi_context(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
                stmt.value,
                expected_type=target_type,
                allow_clean_callable=False,
            )
        return self._lower_expr(stmt.value)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力

    def _assignment_storage_type(
        self: AssignmentLoweringHost,
        target: HirExpression,
        target_alloc: MirVar | None,
    ) -> HirType | None:
        target_type = target.resolved_type
        if target_type is None and target_alloc is not None:
            alloc_type = cast(object, target_alloc.type)
            if isinstance(alloc_type, HirType):
                target_type = alloc_type
        return self._canonical_type(target_type)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力

    def _store_constructor_member_target(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
        val: MirVar,
        *,
        is_constructor_field_initializer: bool,
    ) -> None:
        target = stmt.target
        if isinstance(target, HirCall) and target.args:
            return
        if is_constructor_field_initializer:
            self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        self._store_to_existing_target(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            target,
            val,
            cleanup_existing=not is_constructor_field_initializer,
        )
        self._mark_constructor_self_field_runtime_initialized(stmt)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力

    def _store_name_target(
        self: AssignmentLoweringHost, stmt: HirAssign, val: MirVar
    ) -> None:
        target = cast(HirNameRef, stmt.target)
        alloc = self._assign_target_alloc(target)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        if alloc is None:
            return

        if (
            isinstance(stmt.value, HirBinOp)
            and stmt.value.op in ("+", "-")
            and alloc.type_hint == "ref"
        ):
            self._lower_ref_ptr_arith(stmt, alloc, val)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            return

        stored_value = self._reject_clean_callable_to_legacy_slot_if_needed(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            alloc,
            val,
            stmt.value,
            force_legacy_slot=self._has_registered_cleanup_owner(target.name),  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        )
        target_type = (
            self._assignment_storage_type(target, alloc)  # pyright: ignore[reportPrivateUsage]  # 窄 assignment host contract
            if self._has_registered_cleanup_owner(target.name)  # pyright: ignore[reportPrivateUsage]  # 窄 assignment host contract
            else None
        )
        staging_host = cast(OwnedAssignmentStagingHost, cast(object, self))
        dynamic_host = cast(DynamicSlotOwnedReplacementHost, cast(object, self))
        uses_dynamic_slot = (
            self._dynamic_cleanup_stack is not None  # pyright: ignore[reportPrivateUsage]  # 窄 assignment host contract
            and alloc.name in self._dynamic_slot_vars  # pyright: ignore[reportPrivateUsage]  # 窄 assignment host contract
        )
        retired = None
        dynamic_retired: tuple[MirVar, MirVar] | None = None
        initialized_flag = None
        with staged_owned_assignment(
            staging_host, stored_value, target_type
        ) as stored_value:
            if uses_dynamic_slot and self._has_registered_cleanup_owner(target.name):  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
                dynamic_retired = replace_dynamic_slot_throwing_owned_value(
                    dynamic_host, target.name, alloc, stored_value, target_type
                )
            else:
                retired = replace_throwing_owned_value(
                    staging_host, alloc, stored_value, target_type
                )
            if dynamic_retired is None and retired is None:
                initialized_flag = self._emit_registered_cleanup_before_store(  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
                    target.name
                )
            if dynamic_retired is None:
                self._sync_assignment_callable_storage_metadata(alloc, stored_value)  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
            if dynamic_retired is None and retired is None:
                self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=stored_value),
                        rhs=MirOperand(kind="var", value=alloc),
                    )
                )
        if dynamic_retired is None:
            self._mark_cleanup_owner_reinitialized(target.name)  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
        self._store_class_cleanup_initialized_flag(initialized_flag, True)  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
        if dynamic_retired is not None:
            retired_slot, was_active = dynamic_retired
            emit_conditional_retired_destructor(
                dynamic_host, retired_slot, was_active, target_type
            )
        elif retired is not None:
            self._emit_destructor_for_address(retired, target_type)  # pyright: ignore[reportPrivateUsage]  # 赋值通过窄宿主契约协作
        sync_ref_var_owner(
            cast(RefOwnerTrackingHost, cast(object, self)),
            alloc,
            stmt.value,
            stored_value,
        )
        self._invalidate_match_narrowing_for_name_assignment(target, alloc)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力

    def _invalidate_match_narrowing_for_name_assignment(
        self: AssignmentLoweringHost,
        target: HirNameRef,
        alloc: MirVar,
    ) -> None:
        key = match_expr_key(target)
        if key is not None:
            self._match_narrowing_stack.append({key: alloc})  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力

    def _invalidate_match_narrowing_for_assignment_target(
        self: AssignmentLoweringHost,
        target: HirExpression,
        _addr: MirVar,
    ) -> None:
        key = match_expr_key(target)
        if key is not None:
            self._match_narrowing_stack.append({key: None})  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力

    def _mark_constructor_self_field_initializer(
        self: AssignmentLoweringHost, stmt: HirAssign
    ) -> bool:
        initialized_stack = self._constructor_initialized_fields_stack  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        if not initialized_stack or not self._is_constructor_self_field_assign(stmt):  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            return False
        target = cast(HirAttr, stmt.target)
        initialized_stack[-1].add(target.name)
        return True

    def _mark_constructor_self_field_runtime_initialized(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
    ) -> None:
        context_stack = self._constructor_cleanup_context_stack  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        if not context_stack or not self._is_constructor_self_field_assign(stmt):  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            return
        context = context_stack[-1]
        target = cast(HirAttr, stmt.target)
        flag = context["field_flags"].get(target.name)
        if flag is None:
            return

        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=True, type=bool_type),
                rhs=MirOperand(kind="var", value=flag),
            )
        )
        context["initialized_fields"].add(target.name)

    def _emit_constructor_self_field_overwrite_cleanup_if_needed(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
    ) -> None:
        context_stack = self._constructor_cleanup_context_stack  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        if not context_stack or not self._is_constructor_self_field_assign(stmt):  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            return
        context = context_stack[-1]
        target = cast(HirAttr, stmt.target)
        field_name = target.name
        if field_name not in context["initialized_fields"]:
            return
        flag = context["field_flags"].get(field_name)
        self_var = context["self_var"]
        if flag is None or self_var is None:
            return

        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        flag_value = self._current_func.new_var(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            f"{field_name}_overwrite_initialized"
        )
        flag_value.type = bool_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            MirInstr(
                opcode=Opcode.LOAD,
                dest=flag_value,
                lhs=MirOperand(kind="var", value=flag),
            )
        )
        cleanup_block = self._current_func.new_block(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            f"{field_name}_overwrite_cleanup"
        )
        next_block = self._current_func.new_block("constructor_overwrite_next")  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(
                kind="const",
                value=(cleanup_block.label, next_block.label),
            ),
        )
        self._set_current_block(cleanup_block)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
        # 析构开始后旧字段即不再拥有；异常 cleanup 不得再次析构该槽。
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=bool_type),
                rhs=MirOperand(kind="var", value=flag),
            )
        )
        self._emit_class_fields_cleanup_for_addr(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            self_var,
            context["class_name"],
            [field_name],
        )
        # cleanup 可能通过 invoke 切换到正常后继块，不能覆盖原块的 unwind 边。
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
        self._set_current_block(next_block)  # pyright: ignore[reportPrivateUsage]  # assignment lowering fragment 通过窄 host contract 调用共享 lowering 能力

    def _is_constructor_self_field_assign(self: AssignmentLoweringHost, stmt: HirAssign) -> bool:
        target = stmt.target
        return (
            isinstance(target, HirAttr)
            and isinstance(target.obj, HirNameRef)
            and target.obj.name == "self"
        )
