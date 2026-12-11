"""Analyze and lower exception cleanup for partially initialized constructor fields."""

from __future__ import annotations

from typing import cast

from cyc.hir.match_coverage import (
    match_case_guard_value,
    match_guards_are_complementary,
)
from cyc.hir.nodes import (
    HirAssign,
    HirAttr,
    HirCall,
    HirExpression,
    HirFor,
    HirFunction,
    HirIf,
    HirLiteral,
    HirMatch,
    HirNameRef,
    HirPrimitiveType,
    HirRaise,
    HirStatement,
    HirTry,
    HirWhile,
    PrimitiveKind,
)
from cyc.mir.exception_analysis_host import ExceptionAnalysisHost
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirInstr,
    MirOperand,
    Opcode,
)

__all__: list[str] = ["ExceptionConstructorCleanupMixin"]


class ExceptionConstructorCleanupMixin:
    """Maintain field initialization and exception cleanup boundaries for zero-cost constructors."""

    def _constructor_cleanup_has_initialized_fields(
        self: ExceptionAnalysisHost,
    ) -> bool:
        context = self._constructor_cleanup_context()
        return context is not None and bool(context["initialized_fields"])

    def _emit_constructor_initialized_fields_cleanup(
        self: ExceptionAnalysisHost,
    ) -> None:
        context = self._constructor_cleanup_context()
        if context is None or not context["initialized_fields"]:
            return
        obj_ref = context["self_var"]
        if obj_ref is None:
            return
        class_name = context["class_name"]
        field_flags = context["field_flags"]
        initialized_fields = context["initialized_fields"]
        field_indexes = self._class_fields.get(class_name, {})
        current_function = _active_function(self)
        for field_name in reversed(list(field_indexes)):
            if field_name not in initialized_fields:
                continue
            flag = field_flags.get(field_name)
            if flag is None:
                continue
            flag_value = current_function.new_var(f"{field_name}_initialized_value")
            flag_value.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            current_block = _active_block(self)
            current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=flag_value,
                    lhs=MirOperand(kind="var", value=flag),
                )
            )
            cleanup_block = current_function.new_block(f"{field_name}_field_cleanup")
            next_block = current_function.new_block("constructor_field_cleanup_next")
            current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=flag_value),
                rhs=MirOperand(
                    kind="const", value=(cleanup_block.label, next_block.label)
                ),
            )
            self.activate_mir_block(cleanup_block)
            # Clear the initialization flag before destruction starts to avoid double-cleaning the same field.
            cleanup_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="const", value=False, type=flag_value.type),
                    rhs=MirOperand(kind="var", value=flag),
                )
            )
            self._emit_class_fields_cleanup_for_addr(obj_ref, class_name, [field_name])
            # Field destruction may split basic blocks, so branches must be emitted from the current active block.
            _active_block(self).terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=next_block.label),
            )
            self.activate_mir_block(next_block)

    def _zero_cost_ctor_initialized_fields_before_unwind(
        self: ExceptionAnalysisHost,
        constructor: HirFunction | None,
    ) -> list[str]:
        if constructor is None:
            return []
        visiting: set[int] = set()
        initialized, _ = self._zero_cost_ctor_initialized_fields_after_body(
            constructor.body,
            constructor,
            visiting,
            [],
        )
        return initialized

    def _zero_cost_ctor_initialized_fields_after_body(
        self: ExceptionAnalysisHost,
        body: list[HirStatement],
        constructor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> tuple[list[str], bool]:
        initialized = list(initial_fields)
        for stmt in body:
            field_name = _self_field_name(stmt)
            if isinstance(stmt, HirAssign) and field_name is not None:
                if self._expr_may_unwind_before_assignment_completes(
                    stmt.value, visiting
                ):
                    return initialized, False
                if field_name not in initialized:
                    initialized.append(field_name)
                continue
            if isinstance(stmt, HirIf):
                merged = self._zero_cost_ctor_initialized_fields_after_if(
                    stmt,
                    constructor,
                    visiting,
                    initialized,
                )
                if merged is None:
                    return initialized, False
                initialized = merged
                continue
            if isinstance(stmt, HirMatch):
                merged = self._zero_cost_ctor_initialized_fields_after_match(
                    stmt,
                    constructor,
                    visiting,
                    initialized,
                )
                if merged is None:
                    return initialized, False
                initialized = merged
                continue
            if self._stmt_can_throw_in_zero_cost_ctor(
                stmt,
                constructor,
                visiting,
            ):
                return initialized, False
        return initialized, True

    def _zero_cost_ctor_initialized_fields_after_if(
        self: ExceptionAnalysisHost,
        stmt: HirIf,
        constructor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> list[str] | None:
        conditions = [stmt.cond, *(cond for cond, _ in stmt.elif_clauses)]
        if any(
            self._expr_may_unwind_before_assignment_completes(cond, visiting)
            for cond in conditions
        ):
            return None

        branch_bodies = [stmt.then_body, *(body for _, body in stmt.elif_clauses)]
        if stmt.else_body is not None:
            branch_bodies.append(stmt.else_body)
        else:
            branch_bodies.append([])

        completed_branches: list[list[str]] = []
        for branch_body in branch_bodies:
            branch_fields, completed = (
                self._zero_cost_ctor_initialized_fields_after_body(
                    branch_body,
                    constructor,
                    visiting,
                    initial_fields,
                )
            )
            if not completed:
                return None
            completed_branches.append(branch_fields)

        return self._merge_zero_cost_ctor_definite_branch_fields(
            initial_fields, completed_branches
        )

    def _zero_cost_ctor_initialized_fields_after_match(
        self: ExceptionAnalysisHost,
        stmt: HirMatch,
        constructor: HirFunction | None,
        visiting: set[int],
        initial_fields: list[str],
    ) -> list[str] | None:
        if self._expr_may_unwind_before_assignment_completes(stmt.subject, visiting):
            return None
        if any(case.guard is not None for case in stmt.cases):
            return None

        branch_bodies = [case.body for case in stmt.cases]
        has_wildcard = any(case.kind == "wildcard" for case in stmt.cases)
        has_exhaustive_bool_literals = (
            self._zero_cost_match_has_exhaustive_bool_literal_cases(stmt)
        )
        if not has_wildcard and not has_exhaustive_bool_literals:
            branch_bodies.append([])

        completed_branches: list[list[str]] = []
        for branch_body in branch_bodies:
            branch_fields, completed = (
                self._zero_cost_ctor_initialized_fields_after_body(
                    branch_body,
                    constructor,
                    visiting,
                    initial_fields,
                )
            )
            if not completed:
                return None
            completed_branches.append(branch_fields)

        return self._merge_zero_cost_ctor_definite_branch_fields(
            initial_fields, completed_branches
        )

    def _zero_cost_match_has_exhaustive_bool_literal_cases(
        self: ExceptionAnalysisHost,
        statement: HirMatch,
    ) -> bool:
        subject_type = statement.subject.resolved_type
        if (
            not isinstance(subject_type, HirPrimitiveType)
            or subject_type.kind != PrimitiveKind.BOOL
        ):
            return False

        seen: set[bool] = set()
        for index, case in enumerate(statement.cases):
            if case.kind != "literal" or not isinstance(case.pattern_expr, HirLiteral):
                continue
            if case.pattern_expr.kind != "bool":
                continue
            value = bool(case.pattern_expr.value)
            if match_case_guard_value(case) is True:
                seen.add(value)
                continue
            if index == 0:
                continue
            previous = statement.cases[index - 1]
            previous_pattern = previous.pattern_expr
            if (
                previous.kind == "literal"
                and isinstance(previous_pattern, HirLiteral)
                and previous_pattern.kind == "bool"
                and bool(previous_pattern.value) == value
                and match_guards_are_complementary(previous, case)
            ):
                seen.add(value)
        return seen == {False, True}

    def _merge_zero_cost_ctor_definite_branch_fields(
        self: ExceptionAnalysisHost,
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

    def _stmt_can_throw_in_zero_cost_ctor(
        self: ExceptionAnalysisHost,
        statement: HirStatement,
        constructor: HirFunction | None,
        visiting: set[int],
    ) -> bool:
        if isinstance(statement, HirRaise):
            return True
        if self._stmt_contains_call_expr(
            statement
        ) and not self._stmt_calls_only_zero_cost_no_unwind_functions(
            statement,
            visiting,
        ):
            return True
        if isinstance(statement, HirTry):
            return not self._try_finally_supports_zero_cost_normal_only(
                statement,
                current_func=constructor,
                visiting=visiting,
            )
        return isinstance(statement, (HirIf, HirWhile, HirFor))

    def _expr_may_unwind_before_assignment_completes(
        self: ExceptionAnalysisHost,
        expression: HirExpression,
        visiting: set[int],
    ) -> bool:
        for node in self._walk_expressions(expression):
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


def _self_field_name(statement: HirStatement) -> str | None:
    """Return the field name of a ``self.field`` assignment."""

    if not isinstance(statement, HirAssign):
        return None
    target = statement.target
    if not (
        isinstance(target, HirAttr)
        and isinstance(target.obj, HirNameRef)
        and target.obj.name == "self"
    ):
        return None
    return target.name


def _active_function(host: ExceptionAnalysisHost) -> MirFunction:
    """Return the current MIR function and validate cleanup lowering preconditions."""

    current_function = cast(MirFunction | None, host._current_func)
    if current_function is None:
        raise RuntimeError("constructor cleanup requires an active MIR function")
    return current_function


def _active_block(host: ExceptionAnalysisHost) -> MirBasicBlock:
    """Return the current MIR block and validate cleanup lowering preconditions."""

    current_block = cast(MirBasicBlock | None, host._current_block)
    if current_block is None:
        raise RuntimeError("constructor cleanup requires an active MIR block")
    return current_block
