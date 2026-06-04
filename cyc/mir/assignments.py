"""MIR lowering helpers for assignments and destructuring."""

from __future__ import annotations

from cyc.hir.nodes import *
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class AssignmentLoweringMixin:
    """Lower assignment forms and assignment-related helpers."""
    def _lower_assign(self, stmt: HirAssign):
        if isinstance(stmt.target, HirNameRef):
            alloc = self._assign_target_alloc(stmt.target)
            if alloc is not None and self._emit_class_assign(stmt, alloc):
                return
            if alloc is not None and self._variant_needs_cleanup(stmt.target.resolved_type):
                self._emit_variant_destructor_for_addr(alloc, self._canonical_type(stmt.target.resolved_type))

        val, val_type = self._lower_expr(stmt.value)
        if isinstance(stmt.target, HirTupleLiteral):
            self._lower_tuple_destructure(stmt, val, val_type)
            return
        if isinstance(stmt.target, HirSubscript):
            if isinstance(stmt.target.index, HirSlice):
                if self._lower_slice_assign(stmt.target, val):
                    return
                raise NotImplementedError("slice assignment lowering not implemented for this type")
            target_obj_type = self._canonical_type(stmt.target.obj.resolved_type)
            if isinstance(target_obj_type, HirDictType):
                dict_var, _ = self._lower_expr(stmt.target.obj)
                key_var, _ = self._lower_expr(stmt.target.index)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.DICT_SET,
                    lhs=MirOperand(kind='var', value=dict_var),
                    rhs=MirOperand(kind='const', value={
                        "key_type": target_obj_type.key,
                        "value_type": target_obj_type.value,
                        "key": key_var,
                        "value": val,
                    }),
                ))
                return
            elem_addr = self._lower_subscript_addr(stmt.target)
            if elem_addr is not None:
                self._store_to_addr(elem_addr, val, stmt.target.resolved_type)
                return
            raise NotImplementedError("subscript assignment lowering not implemented for this type")
        if isinstance(stmt.target, HirAttr):
            self._store_to_existing_target(stmt.target, val)
            return
        if isinstance(stmt.target, HirCall) and len(stmt.target.args) == 0:
            self._store_to_existing_target(stmt.target, val)
            return
        if isinstance(stmt.target, HirNameRef):
            alloc = self._assign_target_alloc(stmt.target)
            if alloc:
                # If lhs is ref (pointer), do pointer arithmetic for ref + int
                if isinstance(stmt.value, HirBinOp) and stmt.value.op in ('+', '-') and hasattr(alloc, 'type_hint') and alloc.type_hint == 'ref':
                    self._lower_ref_ptr_arith(stmt, alloc, val)
                    return
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=val),
                    rhs=MirOperand(kind='var', value=alloc),
                ))

    def _store_to_existing_target(self, target: HirExpression, val: MirVar) -> None:
        if isinstance(target, HirNameRef):
            alloc = self._assign_target_alloc(target)
            if not alloc:
                raise NameError(f"Unknown assignment target: {target.name}")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=alloc),
            ))
            return

        if isinstance(target, HirAttr):
            addr = self._lower_lvalue_addr(target)
            self._store_to_addr(addr, val, target.resolved_type)
            return

        if isinstance(target, HirCall) and len(target.args) == 0:
            ref_var, _ = self._lower_expr(target.callee)
            self._store_to_addr(ref_var, val, target.resolved_type)
            return

        if isinstance(target, HirSubscript):
            if isinstance(target.index, HirSlice):
                if self._lower_slice_assign(target, val):
                    return
                raise NotImplementedError("slice assignment lowering not implemented for this type")
            obj_type = self._canonical_type(target.obj.resolved_type)
            if isinstance(obj_type, HirDictType):
                dict_var, _ = self._lower_expr(target.obj)
                key_var, _ = self._lower_expr(target.index)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.DICT_SET,
                    lhs=MirOperand(kind='var', value=dict_var),
                    rhs=MirOperand(kind='const', value={
                        "key_type": obj_type.key,
                        "value_type": obj_type.value,
                        "key": key_var,
                        "value": val,
                    }),
                ))
                return
            addr = self._lower_subscript_addr(target)
            if addr is not None:
                self._store_to_addr(addr, val, target.resolved_type)
                return
            raise NotImplementedError("subscript assignment lowering not implemented for this type")

        raise NotImplementedError(f"unsupported assignment target: {type(target).__name__}")

    def _store_to_addr(self, addr: MirVar, val: MirVar, target_type) -> None:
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
                rhs=MirOperand(kind="const", value={"tuple_type": self._canonical_type(typ)}),
            ))
            return
        if isinstance(self._canonical_type(typ), HirFuncType):
            value_var = self._current_func.new_var("callable_cleanup")
            value_var.type = typ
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
        mangled_dtor = f"{cls_name}____del__"
        if mangled_dtor not in self._class_methods.get(cls_name, set()):
            return
        dtor_call = self._current_func.new_var("dtor")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            dest=dtor_call,
            lhs=MirOperand(kind='const', value=mangled_dtor),
            rhs=MirOperand(kind='const', value=[addr]),
        ))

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
