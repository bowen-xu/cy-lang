"""Assignment lowering 的目标存储职责分片。"""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, cast, override

from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirDictType,
    HirExpression,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirSlice,
    HirSubscript,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.mir.assignment_lowering_contract import (
    AssignmentLoweringHost,
    DictSetPayload,
    callable_storage_abi,
    resolved_sequence_setitem,
)
from cyc.mir.assignment_value_staging import (
    OwnedAssignmentStagingHost,
    replace_throwing_owned_value,
    staged_owned_assignment,
)
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    _AssignmentTargetStorageHostBase = AssignmentLoweringHost
else:

    class _AssignmentTargetStorageHostBase:
        pass

__all__: list[str] = ["AssignmentTargetStorageMixin"]


def _list_elem_origin(
    block: MirBasicBlock,
    addr: MirVar,
) -> tuple[MirVar, MirVar] | None:
    """从最近生成的 LIST_GET_ADDR 指令提取所属 list 与索引变量。"""

    for instr in reversed(block.instructions):
        if not isinstance(instr, MirInstr):
            continue
        if instr.dest is not addr or instr.opcode != Opcode.LIST_GET_ADDR:
            continue
        if instr.lhs is None or not isinstance(instr.lhs.value, MirVar):
            return None
        if instr.rhs is None or not isinstance(instr.rhs.value, dict):
            return None
        index_var = cast(dict[str, object], instr.rhs.value).get("index")
        if not isinstance(index_var, MirVar):
            return None
        return instr.lhs.value, index_var
    return None


def _emit_list_elem_begin_destroy(
    host: AssignmentLoweringHost,
    list_var: MirVar,
    index_var: MirVar,
) -> MirVar:
    """将 list 元素槽位原子标记为退出完整态，返回此前是否已初始化。"""

    was_init = host._current_func.new_var("list_elem_was_init")
    was_init.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LIST_ELEM_BEGIN_DESTROY,
            dest=was_init,
            lhs=MirOperand(kind="var", value=list_var),
            rhs=MirOperand(kind="const", value={"index": index_var}),
        )
    )
    return was_init


def _emit_list_elem_set_initialized(
    host: AssignmentLoweringHost,
    list_var: MirVar,
    index_var: MirVar,
    initialized: bool,
) -> None:
    """在当前块未终结时更新 list 元素槽位的初始化状态。"""

    if host._current_block.terminator is not None:
        return
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LIST_ELEM_SET_INITIALIZED,
            lhs=MirOperand(kind="var", value=list_var),
            rhs=MirOperand(
                kind="const",
                value={"index": index_var, "initialized": initialized},
            ),
        )
    )


def _emit_list_elem_guarded_destroy(
    host: AssignmentLoweringHost,
    list_var: MirVar,
    index_var: MirVar,
    elem_addr: MirVar,
    elem_type: HirType,
) -> None:
    """仅当 list 元素槽位处于完整态时先标记失效再调用旧析构器。"""

    was_init = _emit_list_elem_begin_destroy(host, list_var, index_var)
    destroy_block = host._current_func.new_block("list_elem_destroy_old")
    next_block = host._current_func.new_block("list_elem_after_destroy")
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=was_init),
        rhs=MirOperand(
            kind="const",
            value=(destroy_block.label, next_block.label),
        ),
    )
    host._set_current_block(destroy_block)
    host._emit_destructor_for_address(elem_addr, elem_type)
    if host._current_block.terminator is None:
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
    host._set_current_block(next_block)


def _store_to_list_elem_addr(
    host: AssignmentLoweringHost,
    list_var: MirVar,
    index_var: MirVar,
    addr: MirVar,
    val: MirVar,
    target_type: HirType,
) -> None:
    """带 list 槽位初始化状态保护的元素覆盖写入。"""

    staging_host = cast(OwnedAssignmentStagingHost, cast(object, host))
    retired: MirVar | None = None
    was_init: MirVar | None = None
    with staged_owned_assignment(staging_host, val, target_type) as staged:
        was_init = _emit_list_elem_begin_destroy(host, list_var, index_var)
        destroy_block = host._current_func.new_block("list_store_destroy_old")
        uninit_block = host._current_func.new_block("list_store_uninit")
        after_store_block = host._current_func.new_block("list_store_done")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=was_init),
            rhs=MirOperand(
                kind="const",
                value=(destroy_block.label, uninit_block.label),
            ),
        )
        host._set_current_block(destroy_block)
        retired = replace_throwing_owned_value(
            staging_host, addr, staged, target_type
        )
        if retired is not None:
            _emit_list_elem_set_initialized(host, list_var, index_var, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(uninit_block)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=staged),
                    rhs=MirOperand(kind="var", value=addr),
                )
            )
            _emit_list_elem_set_initialized(host, list_var, index_var, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(after_store_block)
        else:
            host._emit_destructor_for_address(addr, target_type)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=uninit_block.label),
                )
            host._set_current_block(uninit_block)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=staged),
                    rhs=MirOperand(kind="var", value=addr),
                )
            )
            _emit_list_elem_set_initialized(host, list_var, index_var, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(after_store_block)

    if retired is not None and was_init is not None:
        destroy_retired = host._current_func.new_block("list_store_destroy_retired")
        final_block = host._current_func.new_block("list_store_final")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=was_init),
            rhs=MirOperand(
                kind="const",
                value=(destroy_retired.label, final_block.label),
            ),
        )
        host._set_current_block(destroy_retired)
        host._emit_destructor_for_address(retired, target_type)
        if host._current_block.terminator is None:
            host._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=final_block.label),
            )
        host._set_current_block(final_block)


def _array_elem_origin(
    block: MirBasicBlock,
    addr: MirVar,
) -> tuple[MirVar, MirOperand] | None:
    """从最近生成的 GEP 指令提取所属固定数组与下标操作数。"""

    for instr in reversed(block.instructions):
        if not isinstance(instr, MirInstr):
            continue
        if instr.dest is not addr or instr.opcode != Opcode.GEP:
            continue
        if instr.lhs is None or not isinstance(instr.lhs.value, MirVar):
            return None
        if instr.rhs is None:
            return None
        return instr.lhs.value, instr.rhs
    return None


def _emit_array_elem_flag_ptr(
    host: AssignmentLoweringHost,
    flags_alloc: MirVar,
    index_operand: MirOperand,
) -> MirVar:
    """生成固定数组元素初始化标记的地址。"""

    flag_ptr = host._current_func.new_var("arr_elem_flag_ptr")
    flag_ptr.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.GEP,
            dest=flag_ptr,
            lhs=MirOperand(kind="var", value=flags_alloc),
            rhs=index_operand,
        )
    )
    return flag_ptr


def _emit_array_elem_guarded_destroy(
    host: AssignmentLoweringHost,
    flag_ptr: MirVar,
    elem_addr: MirVar,
    elem_type: HirType,
) -> None:
    """仅当数组元素处于完整态时先清除标记再调用旧析构器。"""

    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    was_init = host._current_func.new_var("arr_elem_was_init")
    was_init.type = bool_type
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.LOAD,
            dest=was_init,
            lhs=MirOperand(kind="var", value=flag_ptr),
        )
    )
    destroy_block = host._current_func.new_block("arr_elem_destroy_old")
    next_block = host._current_func.new_block("arr_elem_after_destroy")
    host._current_block.terminator = MirInstr(
        opcode=Opcode.BR_COND,
        lhs=MirOperand(kind="var", value=was_init),
        rhs=MirOperand(
            kind="const",
            value=(destroy_block.label, next_block.label),
        ),
    )
    host._set_current_block(destroy_block)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="const", value=False, type=bool_type),
            rhs=MirOperand(kind="var", value=flag_ptr),
        )
    )
    host._emit_destructor_for_address(elem_addr, elem_type)
    if host._current_block.terminator is None:
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
    host._set_current_block(next_block)


def _emit_array_elem_set_initialized(
    host: AssignmentLoweringHost,
    flag_ptr: MirVar,
    initialized: bool,
) -> None:
    """在当前块未终结时更新数组元素的初始化标记。"""

    if host._current_block.terminator is not None:
        return
    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    host._current_block.instructions.append(
        MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="const", value=initialized, type=bool_type),
            rhs=MirOperand(kind="var", value=flag_ptr),
        )
    )


def _store_to_guarded_array_elem_addr(
    host: AssignmentLoweringHost,
    flags_alloc: MirVar,
    index_operand: MirOperand,
    addr: MirVar,
    val: MirVar,
    target_type: HirType,
) -> None:
    """带逐元素初始化标记保护的局部数组元素覆盖写入。"""

    bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
    staging_host = cast(OwnedAssignmentStagingHost, cast(object, host))
    retired: MirVar | None = None
    was_init: MirVar | None = None
    flag_ptr = _emit_array_elem_flag_ptr(host, flags_alloc, index_operand)
    with staged_owned_assignment(staging_host, val, target_type) as staged:
        was_init = host._current_func.new_var("arr_store_was_init")
        was_init.type = bool_type
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=was_init,
                lhs=MirOperand(kind="var", value=flag_ptr),
            )
        )
        destroy_block = host._current_func.new_block("arr_store_destroy_old")
        uninit_block = host._current_func.new_block("arr_store_uninit")
        after_store_block = host._current_func.new_block("arr_store_done")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=was_init),
            rhs=MirOperand(
                kind="const",
                value=(destroy_block.label, uninit_block.label),
            ),
        )
        host._set_current_block(destroy_block)
        host._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=bool_type),
                rhs=MirOperand(kind="var", value=flag_ptr),
            )
        )
        retired = replace_throwing_owned_value(
            staging_host, addr, staged, target_type
        )
        if retired is not None:
            _emit_array_elem_set_initialized(host, flag_ptr, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(uninit_block)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=staged),
                    rhs=MirOperand(kind="var", value=addr),
                )
            )
            _emit_array_elem_set_initialized(host, flag_ptr, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(after_store_block)
        else:
            host._emit_destructor_for_address(addr, target_type)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=uninit_block.label),
                )
            host._set_current_block(uninit_block)
            host._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=staged),
                    rhs=MirOperand(kind="var", value=addr),
                )
            )
            _emit_array_elem_set_initialized(host, flag_ptr, True)
            if host._current_block.terminator is None:
                host._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=after_store_block.label),
                )
            host._set_current_block(after_store_block)

    if retired is not None and was_init is not None:
        destroy_retired = host._current_func.new_block("arr_store_destroy_retired")
        final_block = host._current_func.new_block("arr_store_final")
        host._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=was_init),
            rhs=MirOperand(
                kind="const",
                value=(destroy_retired.label, final_block.label),
            ),
        )
        host._set_current_block(destroy_retired)
        host._emit_destructor_for_address(retired, target_type)
        if host._current_block.terminator is None:
            host._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=final_block.label),
            )
        host._set_current_block(final_block)


class AssignmentTargetStorageMixin(_AssignmentTargetStorageHostBase, ABC):
    """降低 assignment 目标定址、覆盖清理与写入。"""

    @override
    def _emit_constructor_assignment_to_target(
        self: AssignmentLoweringHost,
        stmt: HirAssign,
        *,
        is_constructor_field_initializer: bool,
        target_type_hint: HirType | None = None,
    ) -> bool:
        if not isinstance(stmt.value, HirCall):
            return False
        ctor_class = self._constructor_class_for_call(stmt.value)
        if ctor_class is None:
            return False

        target_hint = target_type_hint or stmt.target.resolved_type
        if self._class_name_from_type(target_hint) is None and isinstance(
            stmt.target,
            HirAttr,
        ):
            target_hint = self._class_field_type_for_attr(stmt.target)
        target_type = self._canonical_type(target_hint)
        if not isinstance(target_type, HirUnresolvedType):
            return False
        if target_type.name != ctor_class.name:
            return False

        target_addr = self._assignment_target_addr(stmt.target)
        if target_addr is None:
            return False
        list_elem_origin = (
            _list_elem_origin(self._current_block, target_addr)
            if isinstance(stmt.target, HirSubscript)
            and self._class_has_cleanup_effect(ctor_class.name)
            else None
        )
        array_elem_guard: tuple[MirVar, MirOperand] | None = None
        if (
            list_elem_origin is None
            and isinstance(stmt.target, HirSubscript)
            and self._class_has_cleanup_effect(ctor_class.name)
        ):
            arr_origin = _array_elem_origin(self._current_block, target_addr)
            if arr_origin is not None:
                guard_pair = self._array_elem_guard_state.get(arr_origin[0].name)
                if guard_pair is not None:
                    array_elem_guard = (guard_pair[0], arr_origin[1])

        ctor = self._resolved_constructor_for_call(stmt.value)
        ctor_args = self._lower_constructor_arg_exprs(ctor, stmt.value)
        target_initialized_flag: MirVar | None = None
        dynamic_slot_var: MirVar | None = None
        array_elem_flag_ptr: MirVar | None = None
        if is_constructor_field_initializer or self._is_constructor_self_field_assign(
            stmt
        ):
            self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)
        else:
            if (
                isinstance(stmt.target, HirNameRef)
                and self._dynamic_cleanup_stack is not None
                and self._class_has_cleanup_effect(ctor_class.name)
            ):
                dynamic_slot_var = self._dynamic_slot_var_for_alloc(target_addr)
                self._emit_dynamic_cleanup_destroy_slot(
                    dynamic_slot_var, active_unwind=False
                )
            elif list_elem_origin is not None:
                _emit_list_elem_guarded_destroy(
                    self,
                    list_elem_origin[0],
                    list_elem_origin[1],
                    target_addr,
                    target_type
                    if target_type_hint is not None
                    else self._required_target_type(stmt.target),
                )
            elif array_elem_guard is not None:
                array_elem_flag_ptr = _emit_array_elem_flag_ptr(
                    self, array_elem_guard[0], array_elem_guard[1]
                )
                _emit_array_elem_guarded_destroy(
                    self,
                    array_elem_flag_ptr,
                    target_addr,
                    target_type
                    if target_type_hint is not None
                    else self._required_target_type(stmt.target),
                )
            else:
                if isinstance(stmt.target, HirNameRef):
                    target_initialized_flag = self._guard_class_cleanup_for_name(
                        stmt.target.name
                    )
                if (
                    isinstance(stmt.target, HirNameRef)
                    and target_initialized_flag is not None
                ):
                    self._emit_guarded_class_destructor(
                        stmt.target.name, ctor_class.name, target_initialized_flag
                    )
                else:
                    self._emit_destructor_for_address(
                        target_addr,
                        target_type
                        if target_type_hint is not None
                        else self._required_target_type(stmt.target),
                    )

        self._emit_constructor_call(
            class_name=ctor_class.name,
            self_var=target_addr,
            ctor=ctor,
            args=ctor_args,
        )
        if list_elem_origin is not None:
            _emit_list_elem_set_initialized(
                self, list_elem_origin[0], list_elem_origin[1], True
            )
        if array_elem_flag_ptr is not None:
            _emit_array_elem_set_initialized(self, array_elem_flag_ptr, True)
        if dynamic_slot_var is not None and self._current_block.terminator is None:
            self._emit_dynamic_cleanup_push(
                ptr_var=target_addr,
                kind="class",
                hir_type=target_type,
                class_name=ctor_class.name,
                owns_heap=False,
                slot_var=dynamic_slot_var,
            )
        self._store_class_cleanup_initialized_flag(target_initialized_flag, True)
        self._mark_constructor_self_field_runtime_initialized(stmt)
        return True

    @override
    def _assignment_target_addr(
        self, target: HirExpression
    ) -> MirVar | None:
        if isinstance(target, HirNameRef):
            return self._assign_target_alloc(target)
        if isinstance(target, HirAttr):
            return self._lower_lvalue_addr(target, use_narrowing=False)
        if isinstance(target, HirCall) and not target.args:
            ref_var, _ = self._lower_expr(target.callee)
            return ref_var
        if isinstance(target, HirSubscript) and not isinstance(
            target.index,
            HirSlice,
        ):
            return self._lower_subscript_addr(target)
        return None

    @override
    def _store_to_existing_target(
        self: AssignmentLoweringHost,
        target: HirExpression,
        val: MirVar,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        if isinstance(target, HirNameRef):
            alloc = self._assign_target_alloc(target)
            if alloc is None:
                raise NameError(f"Unknown assignment target: {target.name}")
            self._sync_assignment_callable_storage_metadata(alloc, val)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=val),
                    rhs=MirOperand(kind="var", value=alloc),
                )
            )
            self._invalidate_match_narrowing_for_assignment_target(target, alloc)
            return

        if isinstance(target, HirAttr):
            addr = self._lower_lvalue_addr(target, use_narrowing=False)
            self._store_to_addr(
                addr,
                val,
                self._required_target_type(target),
                cleanup_existing=cleanup_existing,
            )
            self._invalidate_match_narrowing_for_assignment_target(target, addr)
            return

        if isinstance(target, HirCall) and not target.args:
            ref_var, _ = self._lower_expr(target.callee)
            self._store_to_addr(
                ref_var,
                val,
                self._required_target_type(target),
                cleanup_existing=cleanup_existing,
            )
            self._invalidate_match_narrowing_for_assignment_target(target, ref_var)
            return

        if isinstance(target, HirSubscript):
            self._store_to_subscript_target(
                target,
                val,
                cleanup_existing=cleanup_existing,
            )
            return

        raise TypeError(f"unsupported assignment target: {type(target).__name__}")

    @override
    def _store_to_subscript_target(
        self: AssignmentLoweringHost,
        target: HirSubscript,
        val: MirVar,
        *,
        cleanup_existing: bool,
    ) -> None:
        if resolved_sequence_setitem(target) is not None:
            self._emit_sequence_protocol_setitem(target, val)
            return
        if self._is_slice_assignment_target(target):
            if self._lower_slice_assign(target, val):
                return
            raise TypeError(
                "slice assignment requires list[T] or resolved __setitem__(slice, value)"
            )

        obj_type = self._canonical_type(self._expr_storage_type_hint(target.obj))
        if isinstance(obj_type, HirDictType):
            self._emit_dict_set(target, val, obj_type)
            return

        addr = self._lower_subscript_addr(target)
        if addr is None:
            raise TypeError("subscript assignment target is not addressable")
        list_elem_origin = _list_elem_origin(self._current_block, addr)
        array_elem_guard: tuple[MirVar, MirOperand] | None = None
        if list_elem_origin is None:
            arr_origin = _array_elem_origin(self._current_block, addr)
            if arr_origin is not None:
                guard_pair = self._array_elem_guard_state.get(arr_origin[0].name)
                if guard_pair is not None:
                    array_elem_guard = (guard_pair[0], arr_origin[1])
        target_type = self._required_target_type(target)
        if (
            list_elem_origin is not None
            and cleanup_existing
            and self._type_needs_cleanup(target_type)
        ):
            _store_to_list_elem_addr(
                self,
                list_elem_origin[0],
                list_elem_origin[1],
                addr,
                val,
                target_type,
            )
        elif (
            array_elem_guard is not None
            and cleanup_existing
            and self._type_needs_cleanup(target_type)
        ):
            _store_to_guarded_array_elem_addr(
                self,
                array_elem_guard[0],
                array_elem_guard[1],
                addr,
                val,
                target_type,
            )
        else:
            self._store_to_addr(
                addr,
                val,
                target_type,
                cleanup_existing=cleanup_existing,
            )
        self._invalidate_match_narrowing_for_assignment_target(target, addr)

    @override
    def _emit_dict_set(
        self: AssignmentLoweringHost,
        target: HirSubscript,
        val: MirVar,
        dict_type: HirDictType,
    ) -> None:
        dict_var, _ = self._lower_expr(target.obj)
        key_var, _ = self._lower_expr(target.index)
        storage_abi = callable_storage_abi(dict_var)
        value_metadata = self._project_dict_value_callable_metadata(
            dict_var,
            storage_abi,
        )
        payload = DictSetPayload(
            key_type=dict_type.key,
            value_type=dict_type.value,
            key=key_var,
            value=val,
            callable_storage_abi=storage_abi,
            callable_metadata=value_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_SET,
                lhs=MirOperand(kind="var", value=dict_var),
                rhs=MirOperand(kind="const", value=payload.as_metadata()),
            )
        )

    @override
    def _sync_assignment_callable_storage_metadata(
        self: AssignmentLoweringHost,
        alloc: MirVar,
        value: MirVar,
    ) -> None:
        self._copy_callable_storage_abi(alloc, value)

    @override
    def _is_slice_assignment_target(self: AssignmentLoweringHost, target: HirSubscript) -> bool:
        if isinstance(target.index, HirSlice):
            return True
        index_type = self._canonical_type(target.index.resolved_type)
        return isinstance(index_type, HirUnresolvedType) and index_type.name == "slice"

    @override
    def _emit_sequence_protocol_setitem(
        self: AssignmentLoweringHost,
        target: HirSubscript,
        value: MirVar,
    ) -> None:
        setitem = resolved_sequence_setitem(target)
        if setitem is None:
            raise TypeError("sequence assignment requires resolved __setitem__ metadata")
        obj_var, _ = self._lower_expr(target.obj)
        index_var, _ = self._lower_expr(target.index)
        result = self._current_func.new_var("seq_setitem")
        result.type = setitem.return_type or HirPrimitiveType(
            kind=PrimitiveKind.NONETYPE
        )
        self._emit_sequence_protocol_method_call(
            obj_var,
            setitem,
            [index_var, value],
            result,
        )

    @override
    def _store_to_addr(
        self: AssignmentLoweringHost,
        addr: MirVar,
        val: MirVar,
        target_type: HirType,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        staged_type = target_type if cleanup_existing else None
        staging_host = cast(OwnedAssignmentStagingHost, cast(object, self))
        retired = None
        with staged_owned_assignment(staging_host, val, staged_type) as staged:
            retired = replace_throwing_owned_value(
                staging_host, addr, staged, staged_type
            )
            if retired is None:
                if cleanup_existing:
                    self._emit_destructor_for_address(addr, target_type)
                self._current_block.instructions.append(
                    MirInstr(
                        opcode=Opcode.STORE,
                        lhs=MirOperand(kind="var", value=staged),
                        rhs=MirOperand(kind="var", value=addr),
                    )
                )
        if retired is not None:
            self._emit_destructor_for_address(retired, target_type)

    @override
    def _assign_target_alloc(self: AssignmentLoweringHost, target: HirNameRef) -> MirVar | None:
        alloc = self._var_map.get(target.name)
        if alloc is not None:
            return alloc
        resolved = target.resolved_def
        if isinstance(resolved, HirVarDecl) and resolved.is_global:
            return self._module_global_for_decl(resolved)
        return None

    @override
    def _required_target_type(self: AssignmentLoweringHost, target: HirExpression) -> HirType:
        target_type = self._canonical_type(
            target.resolved_type or self._expr_storage_type_hint(target)
        )
        if target_type is None and isinstance(target, HirCall) and not target.args:
            callee_type = self._canonical_type(target.callee.resolved_type)
            if isinstance(callee_type, HirRefType):
                target_type = self._canonical_type(callee_type.inner)
        if target_type is None:
            raise TypeError("assignment target requires resolved HIR type metadata")
        return target_type
