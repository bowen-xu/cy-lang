"""MIR lowering helpers for assignments and destructuring."""

from __future__ import annotations

from cyc.hir.nodes import *
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class AssignmentLoweringMixin:
    """Lower assignment forms and assignment-related helpers."""
    def _lower_assign(self, stmt: HirAssign):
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
                self._emit_destructor_for_address(elem_addr, stmt.target.resolved_type)
                self._current_block.instructions.append(MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind='var', value=val),
                    rhs=MirOperand(kind='var', value=elem_addr),
                ))
                return
            raise NotImplementedError("subscript assignment lowering not implemented for this type")
        if isinstance(stmt.target, HirAttr):
            # Field assignment: obj.field = expr → GEP + store
            obj_var, _ = self._lower_expr(stmt.target.obj)
            field_idx = self._get_field_idx(stmt.target)
            gep_var = self._current_func.new_var("gep")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=field_idx),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=gep_var),
            ))
            return
        if isinstance(stmt.target, HirCall) and len(stmt.target.args) == 0:
            # Deref assignment: x() = expr
            ref_var, _ = self._lower_expr(stmt.target.callee)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=ref_var),
            ))
            return
        if isinstance(stmt.target, HirNameRef):
            alloc = self._var_map.get(stmt.target.name)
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

    def _emit_destructor_for_address(self, addr: MirVar, typ) -> None:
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

    def _store_destructured_value(self, target: HirExpression, val: MirVar):
        if isinstance(target, HirNameRef):
            alloc = self._var_map.get(target.name)
            if not alloc:
                raise NameError(f"Unknown destructuring target: {target.name}")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=alloc),
            ))
            return
        if isinstance(target, HirAttr):
            obj_var, _ = self._lower_expr(target.obj)
            field_idx = self._get_field_idx(target)
            gep_var = self._current_func.new_var("gep")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.GEP, dest=gep_var,
                lhs=MirOperand(kind='var', value=obj_var),
                rhs=MirOperand(kind='const', value=field_idx),
            ))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=gep_var),
            ))
            return
        if isinstance(target, HirCall) and len(target.args) == 0:
            ref_var, _ = self._lower_expr(target.callee)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind='var', value=val),
                rhs=MirOperand(kind='var', value=ref_var),
            ))
            return
        raise NotImplementedError(f"unsupported destructuring target: {type(target).__name__}")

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

