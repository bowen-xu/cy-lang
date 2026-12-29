"""MIR lowering helpers for match statement control flow."""

from __future__ import annotations

from typing import override

from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.match_patterns import tuple_pattern_matches_arity
from cyc.hir.nodes import (
    HirIsinstance,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_binding_lowering import MatchBindingLoweringMixin
from cyc.mir.match_control_flow_host import MatchControlFlowHost
from cyc.mir.match_pattern_lowering import MatchPatternLoweringMixin
from cyc.mir.match_variant_subset import MatchVariantSubsetLoweringMixin

__all__: list[str] = ["MatchLoweringMixin"]


class MatchLoweringMixin(
    MatchPatternLoweringMixin,
    MatchBindingLoweringMixin,
    MatchVariantSubsetLoweringMixin,
):
    """Lower match/case statements, pattern conditions, and case bindings."""

    def _lower_match(self: MatchControlFlowHost, stmt: HirMatch) -> None:
        mf = self._current_func
        self._preallocate_type_object_union_locals(stmt)
        self._preallocate_match_binding_locals(stmt)
        self._enter_scope()
        subject_slot, subject_type = self._lower_match_subject_slot(stmt)

        merge_block = mf.new_block("match_merge")
        unmatched_block = mf.new_block("match_unmatched")
        dispatch_blocks = [
            mf.new_block(f"match_case{i}") for i in range(len(stmt.cases))
        ]
        guard_blocks = [
            mf.new_block(f"match_case{i}_guard") if case.guard is not None else None
            for i, case in enumerate(stmt.cases)
        ]
        body_blocks = [
            mf.new_block(f"match_case{i}_body") for i in range(len(stmt.cases))
        ]

        first_label = (
            dispatch_blocks[0].label if dispatch_blocks else unmatched_block.label
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=first_label)
        )

        for index, case in enumerate(stmt.cases):
            guard_block = guard_blocks[index]
            success_label = (
                guard_block.label
                if guard_block is not None
                else body_blocks[index].label
            )
            next_label = (
                dispatch_blocks[index + 1].label
                if index + 1 < len(dispatch_blocks)
                else unmatched_block.label
            )
            # Composition root switches the current block along the match case lifecycle.
            current_block = dispatch_blocks[index]
            # The current block is flow state owned by the composition root.
            self._current_block = current_block  # pyright: ignore[reportUnannotatedClassAttribute]
            statically_unreachable = self._match_case_is_statically_unreachable(
                subject_type, case
            )
            if statically_unreachable:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=next_label),
                )
            elif case.kind == "wildcard":
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=success_label),
                )
            else:
                cond = self._lower_match_case_condition(
                    subject_slot, subject_type, case
                )
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR_COND,
                    lhs=MirOperand(kind="var", value=self._ensure_i1(cond)),
                    rhs=MirOperand(kind="const", value=(success_label, next_label)),
                )

            if guard_block is not None:
                guard = case.guard
                if guard is None:
                    raise TypeError("match guard block requires a guard expression")
                self._current_block = guard_block
                if not statically_unreachable:
                    self._bind_match_case_value(stmt, subject_slot, subject_type, case)
                    self._bind_tuple_match_case_values(subject_slot, subject_type, case)
                    self._bind_class_match_case_values(subject_slot, subject_type, case)
                guard_val, _ = self._lower_expr(guard)
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR_COND,
                    lhs=MirOperand(kind="var", value=self._ensure_i1(guard_val)),
                    rhs=MirOperand(
                        kind="const", value=(body_blocks[index].label, next_label)
                    ),
                )

            self._current_block = body_blocks[index]
            if statically_unreachable:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=merge_block.label),
                )
                continue
            self._lower_match_case_body(
                stmt,
                case,
                subject_slot,
                subject_type,
                bind_patterns=guard_block is None,
            )
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=merge_block.label),
                )

        self._current_block = unmatched_block
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR, lhs=MirOperand(kind="const", value=merge_block.label)
        )
        self._current_block = merge_block
        self._leave_scope()

    @override
    def _lower_match_case_body(
        self: MatchControlFlowHost,
        stmt: HirMatch,
        case: HirMatchCase,
        subject_slot: MirVar,
        subject_type: HirType,
        *,
        bind_patterns: bool = True,
    ) -> None:
        """Bind function-scoped pattern values if needed, apply case-local narrowing, and lower the body."""

        case_local_names: set[str] = set()
        _collect_case_local_binding_names(case, case_local_names)
        saved_case_locals = {
            name: self._var_map.pop(name, None) for name in case_local_names
        }
        self._enter_scope()
        narrowed_name = self._match_case_narrowed_subject_name(case)
        old_narrowed = self._var_map.get(narrowed_name) if narrowed_name else None
        narrowing_len = len(self._match_narrowing_stack)
        try:
            narrowed_var = self._bind_match_case_narrowed_subject(
                stmt, subject_slot, subject_type, case
            )
            self._push_match_case_narrowing(stmt, case, narrowed_var)
            if bind_patterns:
                self._bind_match_case_value(stmt, subject_slot, subject_type, case)
                self._bind_tuple_match_case_values(subject_slot, subject_type, case)
                self._bind_class_match_case_values(subject_slot, subject_type, case)
            for child in case.body:
                self._lower_stmt(child)
        finally:
            del self._match_narrowing_stack[narrowing_len:]
            if narrowed_name:
                if old_narrowed is None:
                    _ = self._var_map.pop(narrowed_name, None)
                else:
                    self._var_map[narrowed_name] = old_narrowed
            self._leave_scope()
            for name, previous_var in saved_case_locals.items():
                if previous_var is None:
                    _ = self._var_map.pop(name, None)
                else:
                    self._var_map[name] = previous_var

    @override
    def _match_case_is_statically_unreachable(
        self: MatchControlFlowHost,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> bool:
        if case.kind != "tuple":
            return False
        canonical_subject_type = self._canonical_type(subject_type)
        return isinstance(
            canonical_subject_type, HirTupleType
        ) and not tuple_pattern_matches_arity(
            case, len(canonical_subject_type.elements)
        )

    @override
    def _lower_match_subject_slot(
        self: MatchControlFlowHost, stmt: HirMatch
    ) -> tuple[MirVar, HirType]:
        subject_type = stmt.subject_type or stmt.subject.resolved_type
        if subject_type is None:
            raise TypeError("match subject requires a resolved type")
        if self._is_lowerable_lvalue_expr(stmt.subject):
            subject_slot = self._lower_lvalue_addr(stmt.subject)
            subject_slot.type = subject_type
            return subject_slot, subject_type

        subject_val, lowered_type = self._lower_expr(stmt.subject)
        subject_type = subject_type or lowered_type
        subject_slot = self._current_func.new_var("match_subject_addr")
        subject_slot.type = subject_type
        self._copy_callable_storage_abi(subject_slot, subject_val)
        entry_block = self._current_func.entry_block or self._current_block
        insert_idx = 0
        while insert_idx < len(entry_block.instructions):
            inst = entry_block.instructions[insert_idx]
            if not isinstance(inst, MirInstr) or inst.opcode != Opcode.ALLOCA:
                break
            insert_idx += 1
        entry_block.instructions.insert(
            insert_idx, MirInstr(opcode=Opcode.ALLOCA, dest=subject_slot)
        )
        struct_hint = self._class_name_from_type(subject_type)
        if struct_hint is not None and not self._is_ref_like_type(subject_type):
            subject_slot.type_hint = struct_hint
            self._discard_class_cleanup_for_var(subject_val)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=subject_val),
                rhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        self._register_owned_temp_slot(subject_slot.name, subject_type)
        return subject_slot, subject_type

    @override
    def _match_case_narrowed_subject_name(
        self: MatchControlFlowHost, case: HirMatchCase
    ) -> str | None:
        narrowed_decl = case.narrowed_subject_decl
        return narrowed_decl.name if narrowed_decl is not None else None

    @override
    def _match_pattern_bind_names(
        self: MatchControlFlowHost, case: HirMatchCase
    ) -> list[str]:
        names: list[str] = []
        for element in case.pattern_elements:
            if element.bind_name:
                names.append(element.bind_name)
            names.extend(self._match_pattern_bind_names(element))
        for field in case.pattern_fields:
            if field.bind_name:
                names.append(field.bind_name)
            names.extend(self._match_pattern_bind_names(field))
        return names

    @override
    def _push_match_case_narrowing(
        self: MatchControlFlowHost,
        stmt: HirMatch,
        case: HirMatchCase,
        narrowed_var: MirVar | None,
    ) -> None:
        key = match_expr_key(stmt.subject) if case.kind == "type" else None
        if key and narrowed_var is not None:
            self._match_narrowing_stack.append({key: narrowed_var})
        else:
            self._match_narrowing_stack.append({})

    @override
    def _lower_match_case_condition(
        self: MatchControlFlowHost,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        subject_expr = HirNameRef(name="__match_subject")
        subject_expr.resolved_type = subject_type
        subject_expr.resolved_def = None
        old_binding = self._var_map.get(subject_expr.name)
        self._var_map["__match_subject"] = subject_slot
        try:
            if case.kind == "literal":
                return self._lower_literal_match_case_condition(
                    subject_slot, subject_type, subject_expr, case
                )
            if case.kind == "type":
                pattern_type = case.pattern_type
                if pattern_type is None:
                    raise TypeError("type match case requires a pattern type")
                check = HirIsinstance(subject_expr, pattern_type)
                check.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
                return self._lower_isinstance_expr(check)[0]
            if case.kind == "tuple":
                return self._lower_tuple_match_case_condition(
                    subject_slot, subject_type, case
                )
            if case.kind == "class":
                return self._lower_class_match_case_condition(
                    subject_slot, subject_type, case
                )
        finally:
            if old_binding is None:
                _ = self._var_map.pop(subject_expr.name, None)
            else:
                self._var_map[subject_expr.name] = old_binding
        raise TypeError(f"unsupported match case kind {case.kind}")

    @override
    def _lower_literal_match_case_condition(
        self: MatchControlFlowHost,
        subject_slot: MirVar,
        subject_type: HirType,
        subject_expr: HirNameRef,
        case: HirMatchCase,
    ) -> MirVar:
        pattern_expr = case.pattern_expr
        if pattern_expr is None:
            raise TypeError("literal match case requires a pattern expression")
        return self._lower_literal_pattern_condition(
            subject_slot,
            subject_type,
            pattern_expr,
            subject_expr=subject_expr,
        )


def _collect_case_local_binding_names(case: HirMatchCase, out: set[str]) -> None:
    """Collect names of case-local match bindings declared by ``case``."""

    if (
        isinstance(case.bind_decl, HirVarDecl)
        and case.bind_decl.is_case_local_match_binding
    ):
        out.add(case.bind_decl.name)
    for child in (*case.pattern_elements, *case.pattern_fields):
        _collect_case_local_binding_names(child, out)
