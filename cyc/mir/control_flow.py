"""MIR lowering helpers for structured control flow."""

from __future__ import annotations

from cyc.hir.nodes import HirIf, HirLiteral, HirUnaryOp, HirVarDecl, HirWhile
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_control_flow import MatchLoweringMixin


class ControlFlowLoweringMixin(MatchLoweringMixin):
    """Lower if/elif/else, while, and loop control statements."""

    def _ensure_i1(self, val: MirVar) -> MirVar:
        """Ensure a value is i1 by comparing with 0."""
        mf = self._current_func
        cmp_v = mf.new_var("cmp")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_NE, dest=cmp_v,
            lhs=MirOperand(kind='var', value=val),
            rhs=MirOperand(kind='const', value=0)))
        return cmp_v

    def _lower_if(self, stmt: HirIf):
        mf = self._current_func
        self._preallocate_variant_union_locals(stmt)
        cond_val, _ = self._lower_expr(stmt.cond)
        cond_i1 = self._ensure_i1(cond_val)

        merge_block = mf.new_block("merge")

        then_block = mf.new_block("then")
        elif_blocks = [(mf.new_block(f"elif{i}"), mf.new_block(f"elif{i}_body"))
                       for i in range(len(stmt.elif_clauses))]
        else_block = mf.new_block("else") if stmt.else_body else None

        next_label = elif_blocks[0][0].label if elif_blocks else (else_block.label if else_block else merge_block.label)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_i1),
            rhs=MirOperand(kind='const', value=(then_block.label, next_label)),
        )

        self._current_block = then_block
        self._enter_scope()
        for s in stmt.then_body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind='const', value=merge_block.label))

        for i, ((cond_ctx, body_stmts), (cond_block, body_block)) in enumerate(zip(stmt.elif_clauses, elif_blocks)):
            self._current_block = cond_block
            c_val, _ = self._lower_expr(cond_ctx)
            c_i1 = self._ensure_i1(c_val)
            next_elif = elif_blocks[i + 1][0].label if i + 1 < len(elif_blocks) else (else_block.label if else_block else merge_block.label)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind='var', value=c_i1),
                rhs=MirOperand(kind='const', value=(body_block.label, next_elif)),
            )
            self._current_block = body_block
            self._enter_scope()
            for s in body_stmts:
                self._lower_stmt(s)
            self._leave_scope()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR, lhs=MirOperand(kind='const', value=merge_block.label))

        if else_block:
            self._current_block = else_block
            self._enter_scope()
            for s in stmt.else_body:
                self._lower_stmt(s)
            self._leave_scope()
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR, lhs=MirOperand(kind='const', value=merge_block.label))

        self._current_block = merge_block

    def _preallocate_variant_union_locals(self, stmt) -> None:
        for decl in self._predeclared_variant_union_decls(stmt):
            if not isinstance(decl, HirVarDecl) or decl.name in self._var_map:
                continue
            decl_type = decl.resolved_type or decl.type_annotation
            if decl_type is None:
                continue
            alloc_var = MirVar(name=f"%{decl.name}_addr", type=decl_type)
            self._current_func.locals.append(alloc_var)
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var))
            self._var_map[decl.name] = alloc_var
            self._register_owned_variant(decl.name, decl_type)

    def _predeclared_variant_union_decls(self, stmt) -> list[HirVarDecl]:
        decls: list[HirVarDecl] = []
        seen: set[int] = set()
        for attr in ("_predeclare_variant_union_decls", "_predeclare_type_object_union_decls"):
            for decl in getattr(stmt, attr, []) or []:
                if id(decl) in seen:
                    continue
                seen.add(id(decl))
                decls.append(decl)
        return decls

    def _preallocate_type_object_union_locals(self, stmt) -> None:
        self._preallocate_variant_union_locals(stmt)

    def _lower_while(self, stmt: HirWhile):
        mf = self._current_func
        cond_block = mf.new_block("while_cond")
        body_block = mf.new_block("while_body")
        merge_block = mf.new_block("while_merge")

        self._loop_stack.append(self._loop_info(merge_block.label, cond_block.label))

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind='const', value=cond_block.label),
        )

        self._current_block = cond_block
        cond_val, _ = self._lower_expr(stmt.cond)
        cond_i1 = self._ensure_i1(cond_val)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind='var', value=cond_i1),
            rhs=MirOperand(kind='const', value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind='const', value=cond_block.label),
            )

        self._current_block = merge_block
        self._loop_stack.pop()

    def _lower_break(self):
        if self._loop_stack:
            info = self._loop_stack[-1]
            self._emit_finally_override_exception_cleanup()
            if self._current_block.terminator is not None:
                return
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            self._emit_control_flow_cleanup(info)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind='const', value=info['merge']))

    def _lower_continue(self):
        if self._loop_stack:
            info = self._loop_stack[-1]
            self._emit_finally_override_exception_cleanup()
            if self._current_block.terminator is not None:
                return
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            self._emit_control_flow_cleanup(info)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind='const', value=info['continue']))

    def _is_negative_constant(self, expr) -> bool:
        """Check if an expression is a compile-time negative constant."""
        if isinstance(expr, HirLiteral):
            return isinstance(expr.value, (int, float)) and expr.value < 0
        if isinstance(expr, HirUnaryOp) and expr.op == '-':
            return self._is_positive_constant(expr.operand)
        return False

    def _is_zero_constant(self, expr) -> bool:
        if isinstance(expr, HirLiteral):
            return expr.value == 0
        if isinstance(expr, HirUnaryOp) and expr.op in ('+', '-'):
            return self._is_zero_constant(expr.operand)
        return False

    def _is_positive_constant(self, expr) -> bool:
        if isinstance(expr, HirLiteral):
            return isinstance(expr.value, (int, float)) and expr.value > 0
        if isinstance(expr, HirUnaryOp) and expr.op == '+':
            return self._is_positive_constant(expr.operand)
        return False
