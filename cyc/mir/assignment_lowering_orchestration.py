"""Assignment lowering 的赋值编排与构造状态职责分片。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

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
    HirSubscript,
    HirTupleLiteral,
    HirType,
    PrimitiveKind,
)
from cyc.mir.assignment_lowering_contract import (
    AssignmentLoweringHost,
    resolved_sequence_setitem,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "AssignmentLoweringOrchestrator",
    "AssignmentOrchestrationMixin",
]


@dataclass(slots=True)
class AssignmentLoweringOrchestrator:
    """拥有赋值语法单元入口，并隔离 assignment host contract。"""

    host: AssignmentLoweringHost

    def lower_assign(self, stmt: HirAssign) -> None:
        """降低赋值并保留目标存储、覆盖析构与解构语义。"""

        AssignmentOrchestrationMixin._lower_assign(  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportPrivateUsage]  # 兼容 assignment mixin 的窄 host contract
            self.host, stmt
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

        if self._emit_constructor_assignment_to_target(
            stmt,
            is_constructor_field_initializer=is_constructor_field_initializer,
        ):
            return

        val, val_type = self._lower_assignment_value(stmt)
        if isinstance(stmt.target, HirTupleLiteral):
            self._lower_tuple_destructure(stmt, val, val_type)
            return
        if isinstance(stmt.target, HirSubscript):
            self._store_to_existing_target(
                stmt.target,
                val,
                cleanup_existing=not is_constructor_field_initializer,
            )
            return
        if isinstance(stmt.target, (HirAttr, HirCall)):
            self._store_constructor_member_target(
                stmt,
                val,
                is_constructor_field_initializer=is_constructor_field_initializer,
            )
            return
        if isinstance(stmt.target, HirNameRef):
            self._store_name_target(stmt, val)

    def _lower_assignment_value(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
    ) -> tuple[MirVar, HirType | None]:
        value_expected_type: HirType | None = None
        value_allow_clean_callable = True
        if isinstance(stmt.target, HirSubscript) and not (
            self._is_slice_assignment_target(stmt.target)
        ):
            target_obj_type = self._canonical_type(
                self._expr_storage_type_hint(stmt.target.obj)
            )
            if isinstance(target_obj_type, (HirListType, HirArrayType)):
                value_expected_type = target_obj_type.inner
            elif isinstance(target_obj_type, HirDictType):
                value_expected_type = target_obj_type.value
            if value_expected_type is not None:
                value_allow_clean_callable = (
                    self._type_can_use_clean_callable_storage_context(
                        value_expected_type
                    )
                )

        if value_expected_type is not None:
            return self._lower_expr_with_callable_abi_context(
                stmt.value,
                expected_type=value_expected_type,
                allow_clean_callable=value_allow_clean_callable,
            )

        target_alloc = (
            self._assign_target_alloc(stmt.target)
            if isinstance(stmt.target, HirNameRef)
            else None
        )
        target_type = self._assignment_storage_type(stmt.target, target_alloc)
        if (
            target_alloc is not None
            and isinstance(target_type, HirFuncType)
            and target_alloc.callable_abi != "clean"
        ):
            return self._lower_expr_with_callable_abi_context(
                stmt.value,
                expected_type=target_type,
                allow_clean_callable=False,
            )
        return self._lower_expr(stmt.value)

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
        return self._canonical_type(target_type)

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
            self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)
        self._store_to_existing_target(
            target,
            val,
            cleanup_existing=not is_constructor_field_initializer,
        )
        self._mark_constructor_self_field_runtime_initialized(stmt)

    def _store_name_target(self: AssignmentLoweringHost, stmt: HirAssign, val: MirVar) -> None:
        target = cast(HirNameRef, stmt.target)
        alloc = self._assign_target_alloc(target)
        if alloc is None:
            return

        if (
            isinstance(stmt.value, HirBinOp)
            and stmt.value.op in ("+", "-")
            and alloc.type_hint == "ref"
        ):
            self._lower_ref_ptr_arith(stmt, alloc, val)
            return

        stored_value = self._reject_clean_callable_to_legacy_slot_if_needed(
            alloc,
            val,
            stmt.value,
            force_legacy_slot=self._has_registered_cleanup_owner(target.name),
        )
        initialized_flag = self._emit_registered_cleanup_before_store(target.name)
        self._sync_assignment_callable_storage_metadata(alloc, stored_value)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=stored_value),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
        self._mark_cleanup_owner_reinitialized(target.name)
        self._store_class_cleanup_initialized_flag(initialized_flag, True)
        self._invalidate_match_narrowing_for_name_assignment(target, alloc)

    def _invalidate_match_narrowing_for_name_assignment(
        self: AssignmentLoweringHost,
        target: HirNameRef,
        alloc: MirVar,
    ) -> None:
        key = match_expr_key(target)
        if key is not None:
            self._match_narrowing_stack.append({key: alloc})

    def _invalidate_match_narrowing_for_assignment_target(
        self: AssignmentLoweringHost,
        target: HirExpression,
        _addr: MirVar,
    ) -> None:
        key = match_expr_key(target)
        if key is not None:
            self._match_narrowing_stack.append({key: None})

    def _mark_constructor_self_field_initializer(
        self: AssignmentLoweringHost, stmt: HirAssign
    ) -> bool:
        initialized_stack = self._constructor_initialized_fields_stack
        if not initialized_stack or not self._is_constructor_self_field_assign(stmt):
            return False
        target = cast(HirAttr, stmt.target)
        initialized_stack[-1].add(target.name)
        return True

    def _mark_constructor_self_field_runtime_initialized(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
    ) -> None:
        context_stack = self._constructor_cleanup_context_stack
        if not context_stack or not self._is_constructor_self_field_assign(stmt):
            return
        context = context_stack[-1]
        target = cast(HirAttr, stmt.target)
        flag = context["field_flags"].get(target.name)
        if flag is None:
            return

        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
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
        context_stack = self._constructor_cleanup_context_stack
        if not context_stack or not self._is_constructor_self_field_assign(stmt):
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
        flag_value = self._current_func.new_var(
            f"{field_name}_overwrite_initialized"
        )
        flag_value.type = bool_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=flag_value,
                lhs=MirOperand(kind="var", value=flag),
            )
        )
        cleanup_block = self._current_func.new_block(
            f"{field_name}_overwrite_cleanup"
        )
        next_block = self._current_func.new_block("constructor_overwrite_next")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(
                kind="const",
                value=(cleanup_block.label, next_block.label),
            ),
        )
        self._set_current_block(cleanup_block)
        self._emit_class_fields_cleanup_for_addr(
            self_var,
            context["class_name"],
            [field_name],
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=bool_type),
                rhs=MirOperand(kind="var", value=flag),
            )
        )
        cleanup_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
        self._set_current_block(next_block)

    def _is_constructor_self_field_assign(self: AssignmentLoweringHost, stmt: HirAssign) -> bool:
        target = stmt.target
        return (
            isinstance(target, HirAttr)
            and isinstance(target.obj, HirNameRef)
            and target.obj.name == "self"
        )
