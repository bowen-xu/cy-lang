"""Assignment lowering 的 assignment_and_constructor_state 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.assignments import (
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
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    PrimitiveKind,
    match_expr_key,
)


class _AssignmentLoweringAssignmentAndConstructorState:
    """封装 assignment lowering 的 assignment_and_constructor_state 阶段。"""

    def _lower_assign(self, stmt: HirAssign):
        self._mark_constructor_self_field_initializer(stmt)
        if (
            getattr(stmt, "_assign_func", None) is not None
            and getattr(stmt.target, "resolved_setitem", None) is None
        ):
            target_addr = self._assignment_target_addr(stmt.target)
            if target_addr is not None and self._emit_class_assign(stmt, target_addr):
                return

        direct_ctor = self._emit_constructor_assignment_to_target(stmt)
        if direct_ctor:
            return

        value_expected_type = None
        value_allow_clean_callable = True
        if isinstance(stmt.target, HirSubscript) and not self._is_slice_assignment_target(stmt.target):
            target_obj_type = self._canonical_type(self._expr_storage_type_hint(stmt.target.obj))
            if isinstance(target_obj_type, HirListType):
                value_expected_type = target_obj_type.inner
                value_allow_clean_callable = self._type_can_use_clean_callable_storage_context(target_obj_type.inner)
            elif isinstance(target_obj_type, HirDictType):
                value_expected_type = target_obj_type.value
                value_allow_clean_callable = self._type_can_use_clean_callable_storage_context(target_obj_type.value)
            elif isinstance(target_obj_type, HirArrayType):
                value_expected_type = target_obj_type.inner
                value_allow_clean_callable = self._type_can_use_clean_callable_storage_context(target_obj_type.inner)
        if value_expected_type is not None:
            val, val_type = self._lower_expr_with_callable_abi_context(
                stmt.value,
                expected_type=value_expected_type,
                allow_clean_callable=value_allow_clean_callable,
            )
        else:
            target_alloc = (
                self._assign_target_alloc(stmt.target)
                if isinstance(stmt.target, HirNameRef)
                else None
            )
            target_type = self._canonical_type(
                getattr(stmt.target, "resolved_type", None)
                or (getattr(target_alloc, "type", None) if target_alloc is not None else None)
            )
            if (
                target_alloc is not None
                and isinstance(target_type, HirFuncType)
                and getattr(target_alloc, "callable_abi", None) != "clean"
            ):
                val, val_type = self._lower_expr_with_callable_abi_context(
                    stmt.value,
                    expected_type=target_type,
                    allow_clean_callable=False,
                )
            else:
                val, val_type = self._lower_expr(stmt.value)
        if isinstance(stmt.target, HirTupleLiteral):
            self._lower_tuple_destructure(stmt, val, val_type)
            return
        if isinstance(stmt.target, HirSubscript):
            if getattr(stmt.target, "resolved_setitem", None) is not None:
                self._emit_sequence_protocol_setitem(stmt.target, val)
                return
            if self._is_slice_assignment_target(stmt.target):
                if self._lower_slice_assign(stmt.target, val):
                    return
                raise TypeError("slice assignment currently requires list[T] or a resolved __setitem__(slice, value)")
            target_obj_type = self._canonical_type(self._expr_storage_type_hint(stmt.target.obj))
            if isinstance(target_obj_type, HirDictType):
                dict_var, _ = self._lower_expr(stmt.target.obj)
                key_var, _ = self._lower_expr(stmt.target.index)
                dict_callable_storage_abi = getattr(dict_var, "callable_storage_abi", None)
                value_metadata = self._project_dict_value_callable_metadata(dict_var, dict_callable_storage_abi)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.DICT_SET,
                    lhs=MirOperand(kind='var', value=dict_var),
                    rhs=MirOperand(kind='const', value={
                        "key_type": target_obj_type.key,
                        "value_type": target_obj_type.value,
                        "key": key_var,
                        "value": val,
                        **value_metadata,
                        "callable_storage_abi": dict_callable_storage_abi,
                    }),
                ))
                return
            elem_addr = self._lower_subscript_addr(stmt.target)
            if elem_addr is not None:
                self._store_to_addr(
                    elem_addr,
                    val,
                    stmt.target.resolved_type,
                    cleanup_existing=not getattr(stmt, "_class_field_initializer", False),
                )
                self._invalidate_match_narrowing_for_assignment_target(stmt.target, elem_addr)
                return
            raise TypeError("subscript assignment target is not addressable")
        if isinstance(stmt.target, HirAttr):
            if getattr(stmt, "_class_field_initializer", False):
                self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)
            self._store_to_existing_target(
                stmt.target,
                val,
                cleanup_existing=not getattr(stmt, "_class_field_initializer", False),
            )
            self._mark_constructor_self_field_runtime_initialized(stmt)
            return
        if isinstance(stmt.target, HirCall) and len(stmt.target.args) == 0:
            if getattr(stmt, "_class_field_initializer", False):
                self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)
            self._store_to_existing_target(
                stmt.target,
                val,
                cleanup_existing=not getattr(stmt, "_class_field_initializer", False),
            )
            self._mark_constructor_self_field_runtime_initialized(stmt)
            return
        if isinstance(stmt.target, HirNameRef):
            alloc = self._assign_target_alloc(stmt.target)
            if alloc:
                # If lhs is ref (pointer), do pointer arithmetic for ref + int
                if isinstance(stmt.value, HirBinOp) and stmt.value.op in ('+', '-') and hasattr(alloc, 'type_hint') and alloc.type_hint == 'ref':
                    self._lower_ref_ptr_arith(stmt, alloc, val)
                    return
                val = self._reject_clean_callable_to_legacy_slot_if_needed(
                    alloc,
                    val,
                    stmt.value,
                    force_legacy_slot=self._has_registered_cleanup_owner(stmt.target.name),
                )
                target_initialized_flag = self._emit_registered_cleanup_before_store(stmt.target.name)
                self._sync_assignment_callable_storage_metadata(alloc, val)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=val),
                    rhs=MirOperand(kind='var', value=alloc),
                ))
                self._mark_cleanup_owner_reinitialized(stmt.target.name)
                self._store_class_cleanup_initialized_flag(target_initialized_flag, True)
                self._invalidate_match_narrowing_for_name_assignment(stmt.target, alloc)

    def _invalidate_match_narrowing_for_name_assignment(self, target: HirNameRef, alloc: MirVar) -> None:
        key = match_expr_key(target)
        if key is None:
            return
        self._match_narrowing_stack.append({key: alloc})

    def _invalidate_match_narrowing_for_assignment_target(self, target: HirExpression, addr: MirVar) -> None:
        key = match_expr_key(target)
        if key is None:
            return
        self._match_narrowing_stack.append({key: None})

    def _mark_constructor_self_field_initializer(self, stmt: HirAssign) -> None:
        initialized_stack = getattr(self, "_constructor_initialized_fields_stack", None)
        if not initialized_stack:
            return
        if not self._is_constructor_self_field_assign(stmt):
            return
        stmt._class_field_initializer = True
        initialized = initialized_stack[-1]
        field_name = stmt.target.name
        if field_name in initialized:
            return
        initialized.add(field_name)

    def _remember_constructor_initialized_field(self, stmt: HirAssign) -> None:
        initialized_stack = getattr(self, "_constructor_initialized_fields_stack", None)
        if not initialized_stack or not self._is_constructor_self_field_assign(stmt):
            return
        initialized_stack[-1].add(stmt.target.name)

    def _mark_constructor_self_field_runtime_initialized(self, stmt: HirAssign) -> None:
        context_stack = getattr(self, "_constructor_cleanup_context_stack", None)
        if not context_stack or not self._is_constructor_self_field_assign(stmt):
            return
        context = context_stack[-1]
        field_name = stmt.target.name
        flag = context.get("field_flags", {}).get(field_name)
        if flag is None:
            return
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="const", value=True, type=bool_type),
            rhs=MirOperand(kind="var", value=flag),
        ))
        context.setdefault("initialized_fields", set()).add(field_name)

    def _emit_constructor_self_field_overwrite_cleanup_if_needed(self, stmt: HirAssign) -> None:
        context_stack = getattr(self, "_constructor_cleanup_context_stack", None)
        if not context_stack or not self._is_constructor_self_field_assign(stmt):
            return
        context = context_stack[-1]
        field_name = stmt.target.name
        if field_name not in context.get("initialized_fields", set()):
            return
        flag = context.get("field_flags", {}).get(field_name)
        class_name = context.get("class_name")
        self_var = context.get("self_var")
        if flag is None or class_name is None or self_var is None:
            return
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        flag_value = self._current_func.new_var(f"{field_name}_overwrite_initialized")
        flag_value.type = bool_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=flag_value,
            lhs=MirOperand(kind="var", value=flag),
        ))
        cleanup_block = self._current_func.new_block(f"{field_name}_overwrite_cleanup")
        next_block = self._current_func.new_block("constructor_overwrite_next")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=flag_value),
            rhs=MirOperand(kind="const", value=(cleanup_block.label, next_block.label)),
        )
        self._current_block = cleanup_block
        self._emit_class_fields_cleanup_for_addr(self_var, class_name, [field_name])
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="const", value=False, type=bool_type),
            rhs=MirOperand(kind="var", value=flag),
        ))
        cleanup_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=next_block.label),
        )
        self._current_block = next_block

    def _is_constructor_self_field_assign(self, stmt: HirAssign) -> bool:
        target = stmt.target
        return (
            isinstance(target, HirAttr)
            and isinstance(target.obj, HirNameRef)
            and target.obj.name == "self"
        )
