"""Assignment lowering 的 destructure_and_refs 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.assignments import (
    HirAssign,
    HirExpression,
    HirNameRef,
    HirTupleLiteral,
    HirTupleType,
    HirVarDecl,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


class _AssignmentLoweringDestructureAndRefs:
    """封装 assignment lowering 的 destructure_and_refs 阶段。"""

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
