"""MIR lowering helpers for structured control flow."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirBinOp,
    HirCrefType,
    HirIf,
    HirIsinstance,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    HirWhile,
)
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr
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
        merge_block = None

        def ensure_merge_block():
            nonlocal merge_block
            if merge_block is None:
                merge_block = mf.new_block("merge")
            return merge_block

        def branch_to_merge() -> None:
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind='const', value=ensure_merge_block().label),
                )

        branch_specs = [(stmt.cond, stmt.then_body), *stmt.elif_clauses]
        static_branch_selected = False
        for i, (cond, body) in enumerate(branch_specs):
            if self._current_block.terminator is not None:
                break

            cond_value = self._static_condition_bool(cond)
            if cond_value is not None:
                self._lower_static_condition_effects(cond)
                if self._current_block.terminator is not None:
                    break
                if cond_value is False:
                    continue
                self._lower_if_body(body)
                if merge_block is not None:
                    branch_to_merge()
                static_branch_selected = True
                break

            cond_val, _ = self._lower_expr(cond)
            cond_i1 = self._ensure_i1(cond_val)
            then_block = mf.new_block("then" if i == 0 else f"elif{i - 1}_body")
            if i + 1 < len(branch_specs):
                next_block = mf.new_block(f"elif{i}")
            elif stmt.else_body:
                next_block = mf.new_block("else")
            else:
                next_block = ensure_merge_block()
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind='var', value=cond_i1),
                rhs=MirOperand(kind='const', value=(then_block.label, next_block.label)),
            )

            self._current_block = then_block
            self._lower_if_body(body)
            branch_to_merge()
            self._current_block = next_block

        if self._current_block.terminator is None and not static_branch_selected:
            if stmt.else_body:
                self._lower_if_body(stmt.else_body)
            if merge_block is not None and self._current_block is not merge_block:
                branch_to_merge()
        if merge_block is not None:
            self._current_block = merge_block

    def _lower_if_body(self, body) -> None:
        self._enter_scope()
        for s in body:
            self._lower_stmt(s)
            if self._current_block.terminator is not None:
                break
        self._leave_scope()

    def _static_condition_bool(self, expr) -> bool | None:
        isinstance_value = self._static_isinstance_bool(expr)
        if isinstance_value is not None:
            return isinstance_value
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            operand_value = self._static_condition_bool(expr.operand)
            if operand_value is not None:
                return not operand_value
            return None
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left = self._static_condition_bool(expr.left)
            if expr.op == "and":
                if left is False:
                    return False
                if left is True:
                    return self._static_condition_bool(expr.right)
                return None
            if left is True:
                return True
            if left is False:
                return self._static_condition_bool(expr.right)
            return None
        try:
            return bool(eval_const_expr(expr))
        except ConstEvalError:
            return None

    def _lower_static_condition_effects(self, expr) -> None:
        try:
            eval_const_expr(expr)
            return
        except ConstEvalError:
            pass
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            self._lower_static_condition_effects(expr.operand)
            return
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left_value = self._static_condition_bool(expr.left)
            self._lower_static_condition_effects(expr.left)
            if self._current_block.terminator is not None:
                return
            if expr.op == "and" and left_value is True:
                self._lower_static_condition_effects(expr.right)
            elif expr.op == "or" and left_value is False:
                self._lower_static_condition_effects(expr.right)
            return
        if isinstance(expr, HirIsinstance):
            self._lower_expr(expr.expr)
            return
        self._lower_expr(expr)

    def _static_isinstance_bool(self, expr) -> bool | None:
        if not isinstance(expr, HirIsinstance):
            return None
        subject_type = self._canonical_type(getattr(expr.expr, "resolved_type", None))
        if subject_type is None or self._is_dynamic_isinstance_subject_type(subject_type):
            return None
        return self._static_type_matches_isinstance(subject_type, expr.type)

    def _static_type_matches_isinstance(self, subject_type, target_type) -> bool | None:
        subject_type = self._canonical_type(subject_type)
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            subject_type = self._canonical_type(subject_type.inner)
        if isinstance(target_type, (HirUnionType, HirVariantType)):
            saw_static = False
            for member in target_type.members:
                result = self._static_type_matches_isinstance(subject_type, member)
                if result is True:
                    return True
                if result is not None:
                    saw_static = True
            return False if saw_static else None

        subject_type = self._canonical_type(subject_type)
        target_type = self._canonical_type(target_type)
        if isinstance(subject_type, HirPrimitiveType) and isinstance(target_type, HirPrimitiveType):
            return subject_type.kind == target_type.kind
        if isinstance(subject_type, HirUnresolvedType) and isinstance(target_type, HirUnresolvedType):
            if subject_type.name in self._classes and target_type.name in self._classes:
                return self._is_subclass_name(subject_type.name, target_type.name)
        if isinstance(subject_type, HirUnresolvedType) and self._is_runtime_protocol_type(target_type):
            if subject_type.name in self._classes:
                return self._type_satisfies_runtime_protocol(subject_type, target_type)
        return None

    def _is_dynamic_isinstance_subject_type(self, typ) -> bool:
        return isinstance(typ, (HirVrefType, HirVariantType, HirUnionType))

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
        for decl in getattr(stmt, "_predeclare_explicit_variant_union_decls", []) or []:
            if id(decl) in seen:
                continue
            seen.add(id(decl))
            decls.append(decl)
        return decls

    def _preallocate_type_object_union_locals(self, stmt) -> None:
        self._preallocate_variant_union_locals(stmt)

    def _lower_while(self, stmt: HirWhile):
        cond_value = self._static_condition_bool(stmt.cond)
        if cond_value is False:
            self._lower_static_condition_effects(stmt.cond)
            return
        if cond_value is True:
            self._lower_static_true_while(stmt)
            return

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

    def _lower_static_true_while(self, stmt: HirWhile) -> None:
        mf = self._current_func
        cond_block = mf.new_block("while_cond")
        body_block = mf.new_block("while_body")
        merge_block = mf.new_block("while_merge")

        self._loop_stack.append(self._loop_info(merge_block.label, cond_block.label))

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        self._lower_static_condition_effects(stmt.cond)
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=body_block.label),
            )

        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
            if self._current_block.terminator is not None:
                break
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=cond_block.label),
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
