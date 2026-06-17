"""MIR lowering helpers for assignments and destructuring."""

from __future__ import annotations

from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.nodes import *
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class AssignmentLoweringMixin:
    """Lower assignment forms and assignment-related helpers."""
    def _lower_assign(self, stmt: HirAssign):
        self._mark_constructor_self_field_initializer(stmt)
        if (
            getattr(stmt, "_assign_func", None) is not None
            and getattr(stmt.target, "resolved_setitem", None) is None
        ):
            target_addr = self._assignment_target_addr(stmt.target)
            if target_addr is not None and self._emit_class_assign(stmt, target_addr):
                return

        if isinstance(stmt.target, HirNameRef):
            alloc = self._assign_target_alloc(stmt.target)
            if alloc is not None and self._variant_needs_cleanup(stmt.target.resolved_type):
                self._emit_variant_destructor_for_addr(alloc, self._canonical_type(stmt.target.resolved_type))

        direct_ctor = self._emit_constructor_assignment_to_target(stmt)
        if direct_ctor:
            return

        value_expected_type = None
        value_allow_clean_callable = True
        if isinstance(stmt.target, HirSubscript) and not self._is_slice_assignment_target(stmt.target):
            target_obj_type = self._canonical_type(self._expr_storage_type_hint(stmt.target.obj))
            if isinstance(target_obj_type, HirListType):
                value_expected_type = target_obj_type.inner
                value_allow_clean_callable = (
                    isinstance(self._canonical_type(target_obj_type.inner), HirFuncType)
                    or self._tuple_type_callable_abis_for_clean_signature(target_obj_type.inner) is not None
                )
            elif isinstance(target_obj_type, HirDictType):
                value_expected_type = target_obj_type.value
                value_allow_clean_callable = (
                    isinstance(self._canonical_type(target_obj_type.value), HirFuncType)
                    or self._tuple_type_callable_abis_for_clean_signature(target_obj_type.value) is not None
                )
        if value_expected_type is not None:
            val, val_type = self._lower_expr_with_callable_abi_context(
                stmt.value,
                expected_type=value_expected_type,
                allow_clean_callable=value_allow_clean_callable,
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
                value_callable_abi = getattr(dict_var, "dict_value_callable_abi", None)
                value_list_elem_callable_abi = getattr(dict_var, "dict_value_list_elem_callable_abi", None)
                value_tuple_elem_callable_abis = getattr(dict_var, "dict_value_tuple_elem_callable_abis", None)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.DICT_SET,
                    lhs=MirOperand(kind='var', value=dict_var),
                    rhs=MirOperand(kind='const', value={
                        "key_type": target_obj_type.key,
                        "value_type": target_obj_type.value,
                        "key": key_var,
                        "value": val,
                        "value_callable_abi": value_callable_abi,
                        "value_list_elem_callable_abi": value_list_elem_callable_abi,
                        "value_tuple_elem_callable_abis": value_tuple_elem_callable_abis,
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
                self._sync_assignment_callable_storage_metadata(alloc, val)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=val),
                    rhs=MirOperand(kind='var', value=alloc),
                ))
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
        if getattr(stmt, "_class_field_initializer", False):
            ctor_args = self._lower_constructor_arg_exprs(ctor, stmt.value)
            self._emit_constructor_self_field_overwrite_cleanup_if_needed(stmt)
        else:
            self._emit_destructor_for_address(target_addr, stmt.target.resolved_type)
            ctor_args = self._lower_constructor_arg_exprs(ctor, stmt.value)

        self._emit_constructor_call(
            class_name=ctor_class.name,
            self_var=target_addr,
            ctor=ctor,
            args=ctor_args,
        )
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
                value_callable_abi = getattr(dict_var, "dict_value_callable_abi", None)
                value_list_elem_callable_abi = getattr(dict_var, "dict_value_list_elem_callable_abi", None)
                value_tuple_elem_callable_abis = getattr(dict_var, "dict_value_tuple_elem_callable_abis", None)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.DICT_SET,
                    lhs=MirOperand(kind='var', value=dict_var),
                    rhs=MirOperand(kind='const', value={
                        "key_type": obj_type.key,
                        "value_type": obj_type.value,
                        "key": key_var,
                        "value": val,
                        "value_callable_abi": value_callable_abi,
                        "value_list_elem_callable_abi": value_list_elem_callable_abi,
                        "value_tuple_elem_callable_abis": value_tuple_elem_callable_abis,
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
        alloc.callable_abi = getattr(val, "callable_abi", None)
        alloc.list_elem_callable_abi = getattr(val, "list_elem_callable_abi", None)
        alloc.list_elem_list_elem_callable_abi = getattr(val, "list_elem_list_elem_callable_abi", None)
        alloc.list_elem_tuple_elem_callable_abis = getattr(val, "list_elem_tuple_elem_callable_abis", None)
        alloc.list_elem_tuple_elem_list_elem_callable_abis = getattr(val, "list_elem_tuple_elem_list_elem_callable_abis", None)
        alloc.list_elem_tuple_elem_tuple_elem_callable_abis = getattr(val, "list_elem_tuple_elem_tuple_elem_callable_abis", None)
        alloc.list_elem_tuple_elem_dict_value_callable_abis = getattr(val, "list_elem_tuple_elem_dict_value_callable_abis", None)
        alloc.list_elem_dict_value_callable_abi = getattr(val, "list_elem_dict_value_callable_abi", None)
        alloc.list_elem_dict_value_list_elem_callable_abi = getattr(val, "list_elem_dict_value_list_elem_callable_abi", None)
        alloc.list_elem_dict_value_tuple_elem_callable_abis = getattr(val, "list_elem_dict_value_tuple_elem_callable_abis", None)
        alloc.list_elem_dict_value_tuple_elem_list_elem_callable_abis = getattr(val, "list_elem_dict_value_tuple_elem_list_elem_callable_abis", None)
        alloc.list_elem_dict_value_tuple_elem_tuple_elem_callable_abis = getattr(val, "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis", None)
        alloc.list_elem_dict_value_tuple_elem_dict_value_callable_abis = getattr(val, "list_elem_dict_value_tuple_elem_dict_value_callable_abis", None)
        alloc.set_elem_callable_abi = getattr(val, "set_elem_callable_abi", None)
        alloc.dict_value_callable_abi = getattr(val, "dict_value_callable_abi", None)
        alloc.dict_value_list_elem_callable_abi = getattr(val, "dict_value_list_elem_callable_abi", None)
        alloc.dict_value_tuple_elem_callable_abis = getattr(val, "dict_value_tuple_elem_callable_abis", None)
        alloc.dict_value_tuple_elem_list_elem_callable_abis = getattr(val, "dict_value_tuple_elem_list_elem_callable_abis", None)
        alloc.dict_value_tuple_elem_tuple_elem_callable_abis = getattr(val, "dict_value_tuple_elem_tuple_elem_callable_abis", None)
        alloc.dict_value_tuple_elem_dict_value_callable_abis = getattr(val, "dict_value_tuple_elem_dict_value_callable_abis", None)
        alloc.tuple_elem_callable_abis = getattr(val, "tuple_elem_callable_abis", None)
        alloc.tuple_elem_list_elem_callable_abis = getattr(val, "tuple_elem_list_elem_callable_abis", None)
        alloc.tuple_elem_tuple_elem_callable_abis = getattr(val, "tuple_elem_tuple_elem_callable_abis", None)
        alloc.tuple_elem_dict_value_callable_abis = getattr(val, "tuple_elem_dict_value_callable_abis", None)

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

    def _emit_destructor_for_address(self, addr: MirVar, typ) -> None:
        if self._variant_needs_cleanup(typ):
            self._emit_variant_destructor_for_addr(addr, self._canonical_type(typ))
            return
        if self._tuple_needs_cleanup(typ):
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.TUPLE_DESTROY,
                lhs=MirOperand(kind="var", value=addr),
                rhs=MirOperand(kind="const", value={
                    "tuple_type": self._canonical_type(typ),
                    "tuple_elem_callable_abis": getattr(addr, "tuple_elem_callable_abis", None),
                    "tuple_elem_list_elem_callable_abis": getattr(addr, "tuple_elem_list_elem_callable_abis", None),
                    "tuple_elem_tuple_elem_callable_abis": getattr(addr, "tuple_elem_tuple_elem_callable_abis", None),
                    "tuple_elem_dict_value_callable_abis": getattr(addr, "tuple_elem_dict_value_callable_abis", None),
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirListType):
            value_var = self._current_func.new_var("list_cleanup")
            value_var.type = typ
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CONTAINER_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value={
                    "kind": "list",
                    "type": self._canonical_type(typ),
                    "elem_callable_abi": getattr(addr, "list_elem_callable_abi", None),
                    "elem_tuple_elem_callable_abis": getattr(addr, "list_elem_tuple_elem_callable_abis", None),
                    "elem_tuple_elem_list_elem_callable_abis": getattr(addr, "list_elem_tuple_elem_list_elem_callable_abis", None),
                    "elem_tuple_elem_tuple_elem_callable_abis": getattr(addr, "list_elem_tuple_elem_tuple_elem_callable_abis", None),
                    "elem_tuple_elem_dict_value_callable_abis": getattr(addr, "list_elem_tuple_elem_dict_value_callable_abis", None),
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirDictType):
            value_var = self._current_func.new_var("dict_cleanup")
            value_var.type = typ
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CONTAINER_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value={
                    "kind": "dict",
                    "type": self._canonical_type(typ),
                    "value_callable_abi": getattr(addr, "dict_value_callable_abi", None),
                    "value_list_elem_callable_abi": getattr(addr, "dict_value_list_elem_callable_abi", None),
                    "value_tuple_elem_callable_abis": getattr(addr, "dict_value_tuple_elem_callable_abis", None),
                    "value_tuple_elem_list_elem_callable_abis": getattr(addr, "dict_value_tuple_elem_list_elem_callable_abis", None),
                    "value_tuple_elem_tuple_elem_callable_abis": getattr(addr, "dict_value_tuple_elem_tuple_elem_callable_abis", None),
                    "value_tuple_elem_dict_value_callable_abis": getattr(addr, "dict_value_tuple_elem_dict_value_callable_abis", None),
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirSetType):
            value_var = self._current_func.new_var("set_cleanup")
            value_var.type = typ
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CONTAINER_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value={
                    "kind": "set",
                    "type": self._canonical_type(typ),
                    "elem_callable_abi": getattr(addr, "set_elem_callable_abi", None),
                }),
            ))
            return
        if isinstance(self._canonical_type(typ), HirFuncType):
            value_var = self._current_func.new_var("callable_cleanup")
            value_var.type = typ
            value_var.callable_abi = getattr(addr, "callable_abi", None)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=value_var,
                lhs=MirOperand(kind="var", value=addr),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.CALLABLE_FREE,
                lhs=MirOperand(kind="var", value=value_var),
                rhs=MirOperand(kind="const", value={"type": typ}),
            ))
            return
        cls_name = self._class_name_from_type(typ)
        if cls_name is None:
            return
        self._emit_class_destructor_for_addr(addr, cls_name)

    def _lower_tuple_destructure(self, stmt: HirAssign, val: MirVar, val_type):
        if not isinstance(stmt.target, HirTupleLiteral):
            return
        if not isinstance(stmt.value.resolved_type, HirTupleType):
            raise TypeError("Cannot destructure non-tuple value")

        tuple_ptr = val
        # Tuple literals already lower to an alloca pointer; tuple-valued calls/loads
        # produce an aggregate value, so spill them before GEPing elements.
        if not isinstance(stmt.value, HirTupleLiteral):
            tuple_ptr = self._current_func.new_var("tuple_tmp")
            tuple_ptr.type = val_type or stmt.value.resolved_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.ALLOCA, dest=tuple_ptr,
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=tuple_ptr),
            ))

        for idx, target in enumerate(stmt.target.elements):
            elem_type = stmt.value.resolved_type.elements[idx]
            self._ensure_destructure_target_storage(target, elem_type)
            gep_var = self._current_func.new_var("tup_gep")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=tuple_ptr),
                rhs=MirOperand(kind='const', value=idx),
            ))
            elem_var = self._current_func.new_var("tup_elem")
            elem_var.type = elem_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD, dest=elem_var,
                lhs=MirOperand(kind='var', value=gep_var),
            ))
            self._store_destructured_value(target, elem_var)

    def _ensure_destructure_target_storage(self, target: HirExpression, elem_type) -> None:
        if not isinstance(target, HirNameRef):
            return
        if target.name in self._var_map:
            return
        resolved = getattr(target, "resolved_def", None)
        if not isinstance(resolved, HirVarDecl) or not getattr(resolved, "_implicit_from_assignment", False):
            return
        alloc_var = MirVar(name=f"%{target.name}_addr", type=elem_type)
        self._current_func.locals.append(alloc_var)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.ALLOCA, dest=alloc_var,
        ))
        self._var_map[target.name] = alloc_var

    def _store_destructured_value(self, target: HirExpression, val: MirVar):
        self._store_to_existing_target(target, val)

    def _lower_ref_ptr_arith(self, stmt, alloc, val):
        """Lower ref pointer arithmetic: r = r + n → GEP."""
        # Emit GEP to advance the pointer
        gep_var = self._current_func.new_var("gep")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP, dest=gep_var,
            lhs=MirOperand(kind='var', value=alloc),
            rhs=MirOperand(kind='const', value=1),  # simplified: advance by 1 element
        ))
        # Store the GEP result back
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind='var', value=gep_var),
            rhs=MirOperand(kind='var', value=alloc),
        ))
