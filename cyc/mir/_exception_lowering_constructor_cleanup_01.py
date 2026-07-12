"""Exception lowering 的 constructor_cleanup 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAssign,
    HirAttr,
    HirCall,
    HirFor,
    HirFunction,
    HirIf,
    HirLiteral,
    HirMatch,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirTry,
    HirWhile,
    MirInstr,
    MirOperand,
    Opcode,
    PrimitiveKind,
)

class _ExceptionLoweringConstructorCleanup01:
    """封装 constructor_cleanup 相关的 zero-cost EH 行为。"""

    def _constructor_cleanup_has_initialized_fields(self) -> bool:
        context = self._constructor_cleanup_context()
        return bool(context and context.get("initialized_fields"))

    def _emit_constructor_initialized_fields_cleanup(self) -> None:
        context = self._constructor_cleanup_context()
        if not context or not context.get("initialized_fields"):
            return
        obj_ref = context.get("self_var")
        class_name = context.get("class_name")
        if obj_ref is None or class_name is None:
            return
        field_flags = context.get("field_flags", {})
        initialized_fields = set(context.get("initialized_fields", set()))
        field_indexes = getattr(self, "_class_fields", {}).get(class_name, {})
        for field_name in reversed(list(field_indexes)):
            if field_name not in initialized_fields:
                continue
            flag = field_flags.get(field_name)
            if flag is None:
                continue
            flag_value = self._current_func.new_var(f"{field_name}_initialized_value")
            flag_value.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=flag_value,
                lhs=MirOperand(kind="var", value=flag),
            ))
            cleanup_block = self._current_func.new_block(f"{field_name}_field_cleanup")
            next_block = self._current_func.new_block("constructor_field_cleanup_next")
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=flag_value),
                rhs=MirOperand(kind="const", value=(cleanup_block.label, next_block.label)),
            )
            self._current_block = cleanup_block
            self._emit_class_fields_cleanup_for_addr(obj_ref, class_name, [field_name])
            cleanup_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=next_block.label),
            )
            self._current_block = next_block

    def _zero_cost_ctor_initialized_fields_before_unwind(self, ctor: HirFunction | None) -> list[str]:
        if ctor is None:
            return []
        visiting: set[int] = set()
        initialized, _ = self._zero_cost_ctor_initialized_fields_after_body(
            getattr(ctor, "body", []),
            ctor,
            visiting,
            [],
        )
        return initialized

    def _zero_cost_ctor_initialized_fields_after_body(
        self,
        body,
        ctor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> tuple[list[str], bool]:
        initialized = list(initial_fields)
        for stmt in body:
            if isinstance(stmt, HirAssign) and self._is_self_field_assign(stmt):
                if self._expr_may_unwind_before_assignment_completes(stmt.value, visiting):
                    return initialized, False
                field_name = stmt.target.name
                if field_name not in initialized:
                    initialized.append(field_name)
                continue
            if isinstance(stmt, HirIf):
                merged = self._zero_cost_ctor_initialized_fields_after_if(stmt, ctor, visiting, initialized)
                if merged is None:
                    return initialized, False
                initialized = merged
                continue
            if isinstance(stmt, HirMatch):
                merged = self._zero_cost_ctor_initialized_fields_after_match(stmt, ctor, visiting, initialized)
                if merged is None:
                    return initialized, False
                initialized = merged
                continue
            if self._stmt_can_throw_in_zero_cost_ctor(stmt, ctor, visiting):
                return initialized, False
        return initialized, True

    def _zero_cost_ctor_initialized_fields_after_if(
        self,
        stmt: HirIf,
        ctor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> list[str] | None:
        conditions = [stmt.cond, *(cond for cond, _ in stmt.elif_clauses)]
        if any(self._expr_may_unwind_before_assignment_completes(cond, visiting) for cond in conditions):
            return None

        branch_bodies = [stmt.then_body, *(body for _, body in stmt.elif_clauses)]
        if stmt.else_body is not None:
            branch_bodies.append(stmt.else_body)
        else:
            branch_bodies.append([])

        completed_branches: list[list[str]] = []
        for branch_body in branch_bodies:
            branch_fields, completed = self._zero_cost_ctor_initialized_fields_after_body(
                branch_body,
                ctor,
                visiting,
                initial_fields,
            )
            if not completed:
                return None
            completed_branches.append(branch_fields)

        return self._merge_zero_cost_ctor_definite_branch_fields(initial_fields, completed_branches)

    def _zero_cost_ctor_initialized_fields_after_match(
        self,
        stmt: HirMatch,
        ctor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> list[str] | None:
        if self._expr_may_unwind_before_assignment_completes(stmt.subject, visiting):
            return None
        if any(case.guard is not None for case in stmt.cases):
            return None

        branch_bodies = [case.body for case in stmt.cases]
        has_wildcard = any(case.kind == "wildcard" for case in stmt.cases)
        has_exhaustive_bool_literals = self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
        if not has_wildcard and not has_exhaustive_bool_literals:
            branch_bodies.append([])

        completed_branches: list[list[str]] = []
        for branch_body in branch_bodies:
            branch_fields, completed = self._zero_cost_ctor_initialized_fields_after_body(
                branch_body,
                ctor,
                visiting,
                initial_fields,
            )
            if not completed:
                return None
            completed_branches.append(branch_fields)

        return self._merge_zero_cost_ctor_definite_branch_fields(initial_fields, completed_branches)

    def _zero_cost_match_has_exhaustive_bool_literal_cases(self, stmt: HirMatch) -> bool:
        subject_type = getattr(stmt.subject, "resolved_type", None)
        if not isinstance(subject_type, HirPrimitiveType) or subject_type.kind != PrimitiveKind.BOOL:
            return False

        seen: set[bool] = set()
        for case in stmt.cases:
            if case.kind != "literal" or not isinstance(case.pattern_expr, HirLiteral):
                continue
            if case.pattern_expr.kind == "bool":
                seen.add(bool(case.pattern_expr.value))
        return seen == {False, True}

    def _merge_zero_cost_ctor_definite_branch_fields(
        self,
        initial_fields: list[str],
        completed_branches: list[list[str]],
    ) -> list[str]:
        if not completed_branches:
            return list(initial_fields)
        definitely_initialized = set(completed_branches[0])
        for branch_fields in completed_branches[1:]:
            definitely_initialized.intersection_update(branch_fields)

        merged = list(initial_fields)
        for field_name in completed_branches[0]:
            if field_name in definitely_initialized and field_name not in merged:
                merged.append(field_name)
        return merged

    def _is_self_field_assign(self, stmt: HirAssign) -> bool:
        target = stmt.target
        return (
            isinstance(target, HirAttr)
            and isinstance(target.obj, HirNameRef)
            and target.obj.name == "self"
        )

    def _stmt_can_throw_in_zero_cost_ctor(
        self,
        stmt,
        ctor: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        if isinstance(stmt, HirRaise):
            return True
        if (
            self._stmt_contains_call_expr(stmt)
            and not self._stmt_calls_only_zero_cost_no_unwind_functions(stmt, visiting)
        ):
            return True
        if isinstance(stmt, HirTry):
            return not self._try_finally_supports_zero_cost_normal_only(
                stmt,
                current_func=ctor,
                visiting=visiting,
            )
        if isinstance(stmt, (HirIf, HirWhile, HirFor)):
            return True
        return False

    def _expr_may_unwind_before_assignment_completes(self, expr, visiting: set[int]) -> bool:
        for node in self._walk_expressions(expr):
            if self._metadata_expr_exception_effect_summary(
                node,
                visiting,
            ).may_unwind:
                return True
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                return True
            for target in targets:
                if self._function_exception_effect_summary(
                    target,
                    visiting,
                ).may_unwind:
                    return True
        return False
