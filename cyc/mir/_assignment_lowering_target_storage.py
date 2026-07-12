"""Assignment lowering 的 target_storage 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.assignments import (
    HirAssign,
    HirAttr,
    HirCall,
    HirDictType,
    HirExpression,
    HirNameRef,
    HirPrimitiveType,
    HirSlice,
    HirSubscript,
    HirUnresolvedType,
    HirVarDecl,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    PrimitiveKind,
)


class _AssignmentLoweringTargetStorage:
    """封装 assignment lowering 的 target_storage 阶段。"""

    def _emit_constructor_assignment_to_target(self, stmt: HirAssign) -> bool:
        if not isinstance(stmt.value, HirCall):
            return False
        ctor_class = self._constructor_class_for_call(stmt.value)
        if ctor_class is None:
            return False
        target_hint = getattr(stmt.target, "resolved_type", None)
        if self._class_name_from_type(target_hint) is None and isinstance(stmt.target, HirAttr):
            target_hint = self._class_field_type_for_attr(stmt.target)
        target_type = self._canonical_type(target_hint)
        if not isinstance(target_type, HirUnresolvedType) or target_type.name != ctor_class.name:
            return False

        target_addr = self._assignment_target_addr(stmt.target)
        if target_addr is None:
            return False

        ctor = self._resolved_constructor_for_call(stmt.value)
        ctor_args = self._lower_constructor_arg_exprs(ctor, stmt.value)
        target_initialized_flag = None
        if getattr(stmt, "_class_field_initializer", False):
            self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)
        elif self._is_constructor_self_field_assign(stmt):
            self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)
        else:
            if isinstance(stmt.target, HirNameRef):
                target_initialized_flag = self._guard_class_cleanup_for_name(stmt.target.name)
                self._store_class_cleanup_initialized_flag(target_initialized_flag, False)
            self._emit_destructor_for_address(target_addr, stmt.target.resolved_type)

        self._emit_constructor_call(
            class_name=ctor_class.name,
            self_var=target_addr,
            ctor=ctor,
            args=ctor_args,
        )
        self._store_class_cleanup_initialized_flag(target_initialized_flag, True)
        self._mark_constructor_self_field_runtime_initialized(stmt)
        return True

    def _assignment_target_addr(self, target: HirExpression) -> MirVar | None:
        if isinstance(target, HirNameRef):
            return self._assign_target_alloc(target)
        if isinstance(target, HirAttr):
            return self._lower_lvalue_addr(target, use_narrowing=False)
        if isinstance(target, HirCall) and len(target.args) == 0:
            ref_var, _ = self._lower_expr(target.callee)
            return ref_var
        if isinstance(target, HirSubscript) and not isinstance(target.index, HirSlice):
            return self._lower_subscript_addr(target)
        return None

    def _store_to_existing_target(
        self,
        target: HirExpression,
        val: MirVar,
        *,
        cleanup_existing: bool = True,
    ) -> None:
        if isinstance(target, HirNameRef):
            alloc = self._assign_target_alloc(target)
            if not alloc:
                raise NameError(f"Unknown assignment target: {target.name}")
            self._sync_assignment_callable_storage_metadata(alloc, val)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=alloc),
            ))
            self._invalidate_match_narrowing_for_assignment_target(target, alloc)
            return

        if isinstance(target, HirAttr):
            addr = self._lower_lvalue_addr(target, use_narrowing=False)
            self._store_to_addr(addr, val, target.resolved_type, cleanup_existing=cleanup_existing)
            self._invalidate_match_narrowing_for_assignment_target(target, addr)
            return

        if isinstance(target, HirCall) and len(target.args) == 0:
            ref_var, _ = self._lower_expr(target.callee)
            self._store_to_addr(ref_var, val, target.resolved_type, cleanup_existing=cleanup_existing)
            self._invalidate_match_narrowing_for_assignment_target(target, ref_var)
            return

        if isinstance(target, HirSubscript):
            if getattr(target, "resolved_setitem", None) is not None:
                self._emit_sequence_protocol_setitem(target, val)
                return
            if self._is_slice_assignment_target(target):
                if self._lower_slice_assign(target, val):
                    return
                raise TypeError("slice assignment currently requires list[T] or a resolved __setitem__(slice, value)")
            obj_type = self._canonical_type(self._expr_storage_type_hint(target.obj))
            if isinstance(obj_type, HirDictType):
                dict_var, _ = self._lower_expr(target.obj)
                key_var, _ = self._lower_expr(target.index)
                dict_callable_storage_abi = getattr(dict_var, "callable_storage_abi", None)
                value_metadata = self._project_dict_value_callable_metadata(dict_var, dict_callable_storage_abi)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.DICT_SET,
                    lhs=MirOperand(kind='var', value=dict_var),
                    rhs=MirOperand(kind='const', value={
                        "key_type": obj_type.key,
                        "value_type": obj_type.value,
                        "key": key_var,
                        "value": val,
                        **value_metadata,
                        "callable_storage_abi": dict_callable_storage_abi,
                    }),
                ))
                return
            addr = self._lower_subscript_addr(target)
            if addr is not None:
                self._store_to_addr(addr, val, target.resolved_type, cleanup_existing=cleanup_existing)
                self._invalidate_match_narrowing_for_assignment_target(target, addr)
                return
            raise TypeError("subscript assignment target is not addressable")

        raise TypeError(f"unsupported assignment target: {type(target).__name__}")

    def _sync_assignment_callable_storage_metadata(self, alloc: MirVar, val: MirVar) -> None:
        self._copy_callable_storage_abi(alloc, val)

    def _is_slice_assignment_target(self, target: HirSubscript) -> bool:
        return isinstance(target.index, HirSlice) or bool(getattr(target, "_slice_value_subscript", False))

    def _emit_sequence_protocol_setitem(self, target: HirSubscript, value: MirVar) -> None:
        setitem = target.resolved_setitem
        obj_var, _ = self._lower_expr(target.obj)
        idx_var, _ = self._lower_expr(target.index)
        result = self._current_func.new_var("seq_setitem")
        result.type = setitem.return_type or HirPrimitiveType(kind=PrimitiveKind.NONETYPE)
        self._emit_sequence_protocol_method_call(obj_var, setitem, [idx_var, value], result)

    def _store_to_addr(self, addr: MirVar, val: MirVar, target_type, *, cleanup_existing: bool = True) -> None:
        if cleanup_existing:
            self._emit_destructor_for_address(addr, target_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=val),
            rhs=MirOperand(kind='var', value=addr),
        ))

    def _assign_target_alloc(self, target: HirNameRef):
        alloc = self._var_map.get(target.name)
        if alloc is not None:
            return alloc
        resolved = getattr(target, "resolved_def", None)
        if isinstance(resolved, HirVarDecl) and getattr(resolved, "is_global", False):
            return self._module_global_for_decl(resolved)
        return None
