"""Expression lowering 的 ternary_and_subscript 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expressions import (
    Any,
    HirSlice,
    HirSubscript,
    HirTernary,
    HirTupleType,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
)


class _ExpressionLoweringTernaryAndSubscript:
    """封装 MIR expression 的 ternary_and_subscript 阶段。"""

    def _lower_ternary_expr(self, expr: HirTernary) -> tuple[MirVar, Any]:
        mf = self._current_func
        cond_val, _ = self._lower_expr(expr.cond)
        cond_i1 = self._ensure_i1(cond_val)
        tmp_var = mf.new_var("tern_tmp")
        tmp_var.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=tmp_var))

        true_block = mf.new_block("tern_true")
        false_block = mf.new_block("tern_false")
        merge_block = mf.new_block("tern_merge")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_i1),
            rhs=MirOperand(kind="const", value=(true_block.label, false_block.label)),
        )

        self._current_block = true_block
        true_val, _ = self._lower_expr(expr.true_val)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=true_val),
            rhs=MirOperand(kind="var", value=tmp_var),
        ))
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.BR, lhs=MirOperand(kind="const", value=merge_block.label))

        self._current_block = false_block
        false_val, _ = self._lower_expr(expr.false_val)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=false_val),
            rhs=MirOperand(kind="var", value=tmp_var),
        ))
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(opcode=Opcode.BR, lhs=MirOperand(kind="const", value=merge_block.label))

        self._current_block = merge_block
        v = self._current_func.new_var("tern")
        v.type = expr.resolved_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=v,
            lhs=MirOperand(kind="var", value=tmp_var),
        ))
        return v, expr.resolved_type

    def _lower_subscript_expr(self, expr: HirSubscript) -> tuple[MirVar, Any]:
        narrowed = self._match_narrowed_expr_var(expr)
        if narrowed is not None:
            return self._lower_match_narrowed_expr_value(expr, narrowed)
        if (
            (isinstance(expr.index, HirSlice) or getattr(expr, "_slice_value_subscript", False))
            and getattr(expr, "resolved_func", None) is None
        ):
            return self._lower_slice_subscript(expr)
        obj_type = self._canonical_type(self._expr_storage_type_hint(expr.obj))
        if isinstance(obj_type, HirTupleType):
            return self._lower_tuple_subscript_value(expr, obj_type)
        resolved_getitem = getattr(expr, "resolved_func", None)
        if resolved_getitem is not None:
            obj_var, _ = self._lower_expr(expr.obj)
            idx_var, _ = self._lower_expr(expr.index)
            return self._emit_sequence_protocol_getitem(
                obj_var,
                idx_var,
                resolved_getitem,
                expr.resolved_type,
            ), expr.resolved_type
        elem_addr = self._lower_subscript_addr(expr)
        if elem_addr is not None:
            v = self._current_func.new_var("subscript")
            v.type = expr.resolved_type
            self._copy_callable_storage_abi(v, elem_addr)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=v,
                lhs=MirOperand(kind="var", value=elem_addr),
            ))
            return v, expr.resolved_type

        obj_var, _ = self._lower_expr(expr.obj)
        idx_var, _ = self._lower_expr(expr.index)
        raise NotImplementedError("subscript lowering not implemented for this type")
