"""MIR lowering helpers for structured control flow."""

from __future__ import annotations

from cyc.hir.match_narrowing import match_narrowing_key
from cyc.hir.nodes import (
    HirBinOp,
    HirCrefType,
    HirExpression,
    HirIf,
    HirIsinstance,
    HirLiteral,
    HirPrimitiveType,
    HirRefType,
    HirStatement,
    HirType,
    HirUnaryOp,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    HirWhile,
)
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_control_flow import MatchLoweringMixin

__all__: list[str] = ["ControlFlowLoweringMixin"]


class ControlFlowLoweringMixin(MatchLoweringMixin):
    """Lower if/elif/else, while, and loop control statements."""

    def _ensure_i1(self, val: MirVar) -> MirVar:
        """Ensure a value is i1 by comparing with 0."""
        mf = self._current_func
        cmp_v = mf.new_var("cmp")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_NE,
                dest=cmp_v,
                lhs=MirOperand(kind="var", value=val),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return cmp_v

    def _lower_if(self, stmt: HirIf) -> None:
        mf = self._current_func
        self._preallocate_variant_union_locals(stmt)
        merge_block = None

        def ensure_merge_block() -> MirBasicBlock:
            nonlocal merge_block
            if merge_block is None:
                merge_block = mf.new_block("merge")
            return merge_block

        def branch_to_merge() -> None:
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=ensure_merge_block().label),
                )

        branch_specs = [(stmt.cond, stmt.then_body), *stmt.elif_clauses]
        static_branch_selected = False
        failed_conditions = []
        for i, (cond, body) in enumerate(branch_specs):
            if self._current_block.terminator is not None:
                break

            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            cond_value = self._static_condition_bool(cond)
            del self._match_narrowing_stack[narrowing_len:]
            if cond_value is not None:
                self._lower_static_condition_effects(cond)
                if self._current_block.terminator is not None:
                    break
                if cond_value is False:
                    failed_conditions.append(cond)
                    continue
                narrowing_len = len(self._match_narrowing_stack)
                self._push_if_condition_narrowings(failed_conditions, truthy=False)
                self._push_if_isinstance_narrowing(cond, truthy=True)
                try:
                    self._lower_if_body(body)
                finally:
                    del self._match_narrowing_stack[narrowing_len:]
                if merge_block is not None:
                    branch_to_merge()
                static_branch_selected = True
                break

            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            cond_val, _ = self._lower_expr(cond)
            del self._match_narrowing_stack[narrowing_len:]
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
                lhs=MirOperand(kind="var", value=cond_i1),
                rhs=MirOperand(
                    kind="const", value=(then_block.label, next_block.label)
                ),
            )

            self._current_block = then_block
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            self._push_if_isinstance_narrowing(cond, truthy=True)
            try:
                self._lower_if_body(body)
            finally:
                del self._match_narrowing_stack[narrowing_len:]
            branch_to_merge()
            self._current_block = next_block
            failed_conditions.append(cond)

        if self._current_block.terminator is None and not static_branch_selected:
            if stmt.else_body:
                narrowing_len = len(self._match_narrowing_stack)
                self._push_if_condition_narrowings(failed_conditions, truthy=False)
                try:
                    self._lower_if_body(stmt.else_body)
                finally:
                    del self._match_narrowing_stack[narrowing_len:]
            if merge_block is not None and self._current_block is not merge_block:
                branch_to_merge()
        if merge_block is not None:
            self._current_block = merge_block

    def _lower_if_body(self, body: list[HirStatement]) -> None:
        self._enter_scope()
        for s in body:
            self._lower_stmt(s)
            if self._current_block.terminator is not None:
                break
        self._leave_scope()

    def _push_if_condition_narrowings(
        self,
        conditions: list[HirExpression],
        *,
        truthy: bool,
    ) -> None:
        for cond in conditions:
            self._push_if_isinstance_narrowing(cond, truthy=truthy)

    def _push_if_isinstance_narrowing(
        self,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> None:
        self._match_narrowing_stack.append(
            self._if_isinstance_narrowing(cond, truthy=truthy) or {}
        )

    def _if_isinstance_narrowing(
        self,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, MirVar] | None:
        if isinstance(cond, HirUnaryOp) and cond.op == "not":
            return self._if_isinstance_narrowing(cond.operand, truthy=not truthy)
        if not isinstance(cond, HirIsinstance):
            return None
        key = match_narrowing_key(cond.expr)
        if key is None:
            return None
        narrowed_var = self._lower_if_isinstance_narrowed_var(cond, truthy=truthy)
        if narrowed_var is None:
            return None
        return {key: narrowed_var}

    def _lower_if_isinstance_narrowed_var(
        self, cond: HirIsinstance, *, truthy: bool
    ) -> MirVar | None:
        source_slot = self._match_narrowed_expr_var(cond.expr)
        subject_type = self._canonical_type(
            (source_slot.type if source_slot is not None else None)
            or cond.expr.resolved_type
        )
        target_type = self._canonical_type(cond.type)
        if not isinstance(subject_type, HirVariantType):
            return None
        matching_indexes = set(self._variant_member_indexes(subject_type, target_type))
        if not matching_indexes or len(matching_indexes) == len(subject_type.members):
            return None
        selected_indexes = [
            index
            for index in range(len(subject_type.members))
            if (index in matching_indexes) is truthy
        ]
        if not selected_indexes or len(selected_indexes) == len(subject_type.members):
            return None
        if source_slot is None:
            if not self._is_lowerable_lvalue_expr(cond.expr):
                return None
            source_slot = self._lower_lvalue_addr(cond.expr)
        if len(selected_indexes) > 1:
            subject_value = self._current_func.new_var("if_isinstance_subject")
            subject_value.type = subject_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=subject_value,
                    lhs=MirOperand(kind="var", value=source_slot),
                )
            )
            narrowed_type = HirVariantType(
                members=[
                    self._canonical_type(subject_type.members[index])
                    for index in selected_indexes
                ]
            )
            narrowed_value = self._lower_variant_subset_binding_value(
                subject_type, subject_value, narrowed_type
            )
            narrowed_slot = self._current_func.new_var("if_isinstance_bind_addr")
            narrowed_slot.type = narrowed_type
            self._mark_clean_callable_storage_abi(narrowed_slot, narrowed_type)
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=narrowed_slot)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=narrowed_value),
                    rhs=MirOperand(kind="var", value=narrowed_slot),
                )
            )
            return narrowed_slot
        member_index = selected_indexes[0]
        member_type = self._canonical_type(subject_type.members[member_index])
        if self._is_none_type(member_type):
            return None
        if self._is_class_value_variant_member(member_type):
            member_addr = self._current_func.new_var("if_isinstance_bind_addr")
            member_addr.type = member_type
            member_addr.type_hint = self._variant_method_receiver_class(member_type)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.VARIANT_MEMBER_ADDR,
                    dest=member_addr,
                    lhs=MirOperand(kind="var", value=source_slot),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "variant_type": subject_type,
                            "member_index": member_index,
                            "member_type": member_type,
                        },
                    ),
                )
            )
            return member_addr
        subject_value = self._current_func.new_var("if_isinstance_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=source_slot),
            )
        )
        narrowed_value = self._current_func.new_var("if_isinstance_bind")
        narrowed_value.type = member_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_UNWRAP,
                dest=narrowed_value,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": subject_type,
                        "member_index": member_index,
                        "member_type": member_type,
                        **self._match_binding_callable_storage_metadata(member_type),
                    },
                ),
            )
        )
        self._mark_clean_callable_storage_abi(narrowed_value, member_type)
        self._mark_match_binding_clean_callable_value(narrowed_value, member_type)
        narrowed_slot = self._current_func.new_var("if_isinstance_bind_addr")
        narrowed_slot.type = member_type
        self._mark_clean_callable_storage_abi(narrowed_slot, member_type)
        self._mark_match_binding_clean_callable_value(narrowed_slot, member_type)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=narrowed_slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=narrowed_value),
                rhs=MirOperand(kind="var", value=narrowed_slot),
            )
        )
        return narrowed_slot

    def _static_condition_bool(self, expr: HirExpression) -> bool | None:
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

    def _lower_static_condition_effects(self, expr: HirExpression) -> None:
        try:
            eval_const_expr(expr)
            return
        except ConstEvalError as exc:
            _ = exc
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            self._lower_static_condition_effects(expr.operand)
            return
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left_value = self._static_condition_bool(expr.left)
            self._lower_static_condition_effects(expr.left)
            if self._current_block.terminator is not None:
                return
            if (
                expr.op == "and"
                and left_value is True
                or expr.op == "or"
                and left_value is False
            ):
                self._lower_static_condition_effects(expr.right)
            return
        if isinstance(expr, HirIsinstance):
            self._lower_expr(expr.expr)
            return
        self._lower_expr(expr)

    def _static_isinstance_bool(self, expr: HirExpression) -> bool | None:
        if not isinstance(expr, HirIsinstance):
            return None
        subject_type = self._canonical_type(expr.expr.resolved_type)
        if subject_type is None or self._is_dynamic_isinstance_subject_type(
            subject_type
        ):
            return None
        return self._static_type_matches_isinstance(subject_type, expr.type)

    def _static_type_matches_isinstance(
        self,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None:
        subject_type = self._canonical_type(subject_type)
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            subject_type = self._canonical_type(subject_type.inner)
        if is_variant_family_type(target_type):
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
        if isinstance(subject_type, HirPrimitiveType) and isinstance(
            target_type, HirPrimitiveType
        ):
            return subject_type.kind == target_type.kind
        if (
            isinstance(subject_type, HirUnresolvedType)
            and self._is_runtime_protocol_type(target_type)
            and subject_type.name in self._classes
        ):
            return self._type_satisfies_runtime_protocol(subject_type, target_type)
        if (
            isinstance(subject_type, HirUnresolvedType)
            and isinstance(target_type, HirUnresolvedType)
            and subject_type.name in self._classes
            and target_type.name in self._classes
        ):
            if self._is_subclass_name(subject_type.name, target_type.name):
                return True
            interface_result = self._type_satisfies_runtime_class_interface(
                subject_type, target_type
            )
            if interface_result is not None:
                return interface_result
            return False
        if (
            isinstance(subject_type, HirUnresolvedType)
            and self._is_runtime_class_interface_type(target_type)
            and subject_type.name in self._classes
        ):
            return self._type_satisfies_runtime_class_interface(
                subject_type, target_type
            )
        return None

    def _is_dynamic_isinstance_subject_type(self, typ: HirType) -> bool:
        return isinstance(typ, HirVrefType) or is_variant_family_type(typ)

    def _preallocate_variant_union_locals(self, stmt: HirStatement) -> None:
        for decl in self._predeclared_variant_union_decls(stmt):
            if not isinstance(decl, HirVarDecl) or decl.name in self._var_map:
                continue
            decl_type = decl.resolved_type or decl.type_annotation
            if decl_type is None:
                continue
            alloc_var = MirVar(name=f"%{decl.name}_addr", type=decl_type)
            self._current_func.locals.append(alloc_var)
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
            )
            self._var_map[decl.name] = alloc_var
            self._register_owned_variant(decl.name, decl_type)

    def _predeclared_variant_union_decls(
        self,
        stmt: HirStatement,
    ) -> list[HirVarDecl]:
        decls: list[HirVarDecl] = []
        seen: set[int] = set()
        for decl in stmt.predeclared_variant_union_decls:
            if id(decl) in seen:
                continue
            seen.add(id(decl))
            decls.append(decl)
        return decls

    def _preallocate_type_object_union_locals(self, stmt: HirStatement) -> None:
        self._preallocate_variant_union_locals(stmt)

    def _lower_while(self, stmt: HirWhile) -> None:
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
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        cond_val, _ = self._lower_expr(stmt.cond)
        cond_i1 = self._ensure_i1(cond_val)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_i1),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )

        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=cond_block.label),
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

    def _lower_break(self) -> None:
        if self._loop_stack:
            info = self._loop_stack[-1]
            self._emit_finally_override_exception_cleanup()
            self._emit_zero_cost_finally_override_exception_cleanup()
            if self._current_block.terminator is not None:
                return
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            # break 可能直接离开 except handler；先消费当前异常，再跳出循环。
            self._emit_active_zero_cost_end_catch()
            self._emit_control_flow_cleanup(info)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=info["merge"])
            )

    def _lower_continue(self) -> None:
        if self._loop_stack:
            info = self._loop_stack[-1]
            self._emit_finally_override_exception_cleanup()
            self._emit_zero_cost_finally_override_exception_cleanup()
            if self._current_block.terminator is not None:
                return
            self._emit_active_finally_bodies()
            if self._current_block.terminator is not None:
                return
            # continue 与 break 具有相同的 catch 生命周期边界。
            self._emit_active_zero_cost_end_catch()
            self._emit_control_flow_cleanup(info)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=info["continue"])
            )

    def _is_negative_constant(self, expr: HirExpression) -> bool:
        """Check if an expression is a compile-time negative constant."""
        if isinstance(expr, HirLiteral):
            return isinstance(expr.value, (int, float)) and expr.value < 0
        if isinstance(expr, HirUnaryOp) and expr.op == "-":
            return self._is_positive_constant(expr.operand)
        return False

    def _is_zero_constant(self, expr: HirExpression) -> bool:
        if isinstance(expr, HirLiteral):
            return expr.value == 0
        if isinstance(expr, HirUnaryOp) and expr.op in ("+", "-"):
            return self._is_zero_constant(expr.operand)
        return False

    def _is_positive_constant(self, expr: HirExpression) -> bool:
        if isinstance(expr, HirLiteral):
            return isinstance(expr.value, (int, float)) and expr.value > 0
        if isinstance(expr, HirUnaryOp) and expr.op == "+":
            return self._is_positive_constant(expr.operand)
        return False
