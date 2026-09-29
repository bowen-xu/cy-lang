"""MIR lowering helpers for match statement control flow."""

from __future__ import annotations

from typing import cast

from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.match_patterns import tuple_pattern_matches_arity
from cyc.hir.nodes import (
    HirFuncType,
    HirIsinstance,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirUnionType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.hir.type_identity import semantic_types_equal
from cyc.mir.callable_storage_abi import project_callable_storage_fields_for_abi
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_control_flow_host import MatchControlFlowHost
from cyc.mir.match_pattern_lowering import MatchPatternLoweringMixin

__all__: list[str] = ["MatchLoweringMixin"]


class MatchLoweringMixin(MatchPatternLoweringMixin):
    """Lower match/case statements, pattern conditions, and case bindings."""

    _current_block: MirBasicBlock

    def _lower_match(self: MatchControlFlowHost, stmt: HirMatch) -> None:
        mf = self._current_func
        self._preallocate_type_object_union_locals(stmt)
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
            self._current_block = dispatch_blocks[index]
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
            self._lower_match_case_body(stmt, case, subject_slot, subject_type)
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

    def _lower_match_case_body(
        self: MatchControlFlowHost,
        stmt: HirMatch,
        case: HirMatchCase,
        subject_slot: MirVar,
        subject_type: HirType,
    ) -> None:
        """绑定一个 match case 的局部状态、lower body 并恢复所有入口状态。"""

        self._enter_scope()
        old_binding = self._var_map.get(case.bind_name) if case.bind_name else None
        narrowed_name = self._match_case_narrowed_subject_name(case)
        old_narrowed = self._var_map.get(narrowed_name) if narrowed_name else None
        pattern_bind_names = self._match_pattern_bind_names(case)
        old_pattern_bindings = {
            name: self._var_map.get(name) for name in pattern_bind_names
        }
        try:
            narrowed_var = self._bind_match_case_narrowed_subject(
                stmt, subject_slot, subject_type, case
            )
            self._push_match_case_narrowing(stmt, case, narrowed_var)
            self._bind_match_case_value(stmt, subject_slot, subject_type, case)
            self._bind_tuple_match_case_values(subject_slot, subject_type, case)
            self._bind_class_match_case_values(subject_slot, subject_type, case)
            for child in case.body:
                self._lower_stmt(child)
        finally:
            _ = self._match_narrowing_stack.pop()
            if case.bind_name:
                if old_binding is None:
                    _ = self._var_map.pop(case.bind_name, None)
                else:
                    self._var_map[case.bind_name] = old_binding
            if narrowed_name:
                if old_narrowed is None:
                    _ = self._var_map.pop(narrowed_name, None)
                else:
                    self._var_map[narrowed_name] = old_narrowed
            for name, old_pattern_binding in old_pattern_bindings.items():
                if old_pattern_binding is None:
                    _ = self._var_map.pop(name, None)
                else:
                    self._var_map[name] = old_pattern_binding
            self._leave_scope()

    def _match_case_is_statically_unreachable(
        self: MatchControlFlowHost,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> bool:
        if case.kind != "tuple":
            return False
        subject_type = self._canonical_type(subject_type)
        return isinstance(
            subject_type, HirTupleType
        ) and not tuple_pattern_matches_arity(case, len(subject_type.elements))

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
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=subject_slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=subject_val),
                rhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        return subject_slot, subject_type

    def _match_case_narrowed_subject_name(
        self: MatchControlFlowHost, case: HirMatchCase
    ) -> str | None:
        narrowed_decl = case.narrowed_subject_decl
        return narrowed_decl.name if narrowed_decl is not None else None

    def _match_pattern_bind_names(self: MatchControlFlowHost, case: HirMatchCase) -> list[str]:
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

    def _bind_match_case_value(
        self: MatchControlFlowHost,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        bind_name = case.bind_name
        if bind_name is None:
            return
        if case.kind == "tuple":
            self._bind_match_tuple_case_value(stmt, subject_slot, subject_type, case)
            return
        if case.kind == "class":
            self._bind_match_class_case_value(subject_slot, subject_type, case)
            return
        bind_decl = case.bind_decl
        bind_type = (bind_decl.resolved_type if bind_decl is not None else None) or (
            subject_type
            if case.kind in ("wildcard", "literal")
            or isinstance(case.pattern_type, HirUnionType)
            else case.pattern_type
        )
        if bind_type is None:
            raise TypeError("match binding requires a resolved binding type")
        subject_alias = self._lower_match_binding_subject_addr(
            subject_slot, bind_type, case
        )
        if subject_alias is not None:
            self._var_map[bind_name] = subject_alias
            return
        member_addr = self._lower_match_binding_addr(
            stmt, subject_slot, bind_type, case
        )
        if member_addr is not None:
            self._var_map[bind_name] = member_addr
            return
        alloc = MirVar(name=f"%{bind_name}_addr", type=bind_type)
        self._mark_clean_callable_storage_abi(alloc, bind_type)
        self._mark_match_binding_clean_callable_value(alloc, bind_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )
        subject_value = self._current_func.new_var("match_bind_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        bind_value = self._lower_match_binding_value(stmt, subject_value, bind_type)
        self._mark_clean_callable_storage_abi(bind_value, bind_type)
        self._mark_match_binding_clean_callable_value(bind_value, bind_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=bind_value),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
        self._var_map[bind_name] = alloc

    def _bind_match_tuple_case_value(
        self: MatchControlFlowHost,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        bind_name = case.bind_name
        if bind_name is None:
            return
        bind_type = case.pattern_type or self._tuple_match_case_type(subject_type, case)
        if not isinstance(bind_type, HirTupleType):
            return
        alloc = MirVar(name=f"%{bind_name}_addr", type=bind_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )
        subject_value = self._current_func.new_var("match_tuple_bind_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        bind_value = self._lower_match_binding_value(stmt, subject_value, bind_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=bind_value),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
        self._var_map[bind_name] = alloc

    def _bind_match_class_case_value(
        self: MatchControlFlowHost,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        bind_name = case.bind_name
        if bind_name is None:
            return
        bind_type = case.pattern_type or self._class_match_case_type(subject_type, case)
        if not isinstance(bind_type, HirUnresolvedType):
            return
        class_addr = self._class_match_subject_addr(
            subject_slot, subject_type, bind_type
        )
        self._var_map[bind_name] = class_addr

    def _bind_match_case_narrowed_subject(
        self: MatchControlFlowHost,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        narrowed_name = self._match_case_narrowed_subject_name(case)
        narrowing_key = match_expr_key(stmt.subject) if case.kind == "type" else None
        if not narrowed_name and not narrowing_key:
            return None
        narrowed_decl = case.narrowed_subject_decl
        narrowed_type = (
            narrowed_decl.resolved_type if narrowed_decl is not None else None
        ) or case.pattern_type
        if narrowed_type is None:
            raise TypeError("match case narrowing requires a resolved pattern type")
        narrowed_var = self._lower_match_binding_subject_addr(
            subject_slot, narrowed_type, case
        )
        if narrowed_var is None:
            narrowed_var = self._lower_match_binding_addr(
                stmt, subject_slot, narrowed_type, case
            )
        if narrowed_var is None:
            subject_value = self._current_func.new_var("match_narrow_subject")
            subject_value.type = subject_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=subject_value,
                    lhs=MirOperand(kind="var", value=subject_slot),
                )
            )
            narrowed_value = self._lower_match_binding_value(
                stmt, subject_value, narrowed_type
            )
            self._mark_clean_callable_storage_abi(narrowed_value, narrowed_type)
            self._mark_match_binding_clean_callable_value(narrowed_value, narrowed_type)
            narrowed_var = self._current_func.new_var("match_narrow_subject_addr")
            narrowed_var.type = narrowed_type
            self._mark_clean_callable_storage_abi(narrowed_var, narrowed_type)
            self._mark_match_binding_clean_callable_value(narrowed_var, narrowed_type)
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=narrowed_var)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=narrowed_value),
                    rhs=MirOperand(kind="var", value=narrowed_var),
                )
            )
        else:
            self._mark_clean_callable_storage_abi(narrowed_var, narrowed_type)
            self._mark_match_binding_clean_callable_value(narrowed_var, narrowed_type)
        if narrowed_name:
            self._var_map[narrowed_name] = narrowed_var
        return narrowed_var

    def _lower_match_binding_subject_addr(
        self: MatchControlFlowHost,
        subject_slot: MirVar,
        bind_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        if case.kind not in ("wildcard", "type"):
            return None
        class_name = self._class_name_from_type(bind_type)
        if class_name is None:
            return None
        slot_type = cast(object, subject_slot.type)
        subject_type = self._canonical_type(
            slot_type if isinstance(slot_type, HirType) else bind_type
        )
        if case.kind == "type" and not self._type_matches(subject_type, bind_type):
            return None
        subject_slot.type = slot_type if isinstance(slot_type, HirType) else bind_type
        subject_slot.type_hint = subject_slot.type_hint or class_name
        return subject_slot

    def _lower_match_binding_addr(
        self: MatchControlFlowHost,
        stmt: HirMatch,
        subject_slot: MirVar,
        bind_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        if case.kind != "type":
            return None
        subject_type = self._canonical_type(
            stmt.subject_type or stmt.subject.resolved_type
        )
        if not isinstance(subject_type, HirVariantType):
            return None
        if not self._is_class_value_variant_member(bind_type):
            return None
        member_index = self._variant_member_index(subject_type, bind_type)
        if member_index is None:
            raise TypeError(f"match binding type {bind_type} is not a variant member")
        member_addr = self._current_func.new_var("match_bind_addr")
        member_addr.type = bind_type
        member_addr.type_hint = self._variant_method_receiver_class(bind_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_MEMBER_ADDR,
                dest=member_addr,
                lhs=MirOperand(kind="var", value=subject_slot),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": subject_type,
                        "member_index": member_index,
                        "member_type": bind_type,
                    },
                ),
            )
        )
        return member_addr

    def _lower_match_binding_value(
        self: MatchControlFlowHost,
        stmt: HirMatch,
        subject_value: MirVar,
        bind_type: HirType,
    ) -> MirVar:
        subject_type = self._canonical_type(
            stmt.subject_type or stmt.subject.resolved_type
        )
        if subject_type is None:
            raise TypeError("match binding requires a resolved subject type")
        return self._lower_match_binding_value_for_subject_type(
            subject_type, subject_value, bind_type
        )

    def _lower_match_binding_value_for_subject_type(
        self: MatchControlFlowHost,
        subject_type: HirType,
        subject_value: MirVar,
        bind_type: HirType,
    ) -> MirVar:
        subject_type = self._canonical_type(subject_type)
        bind_type = self._canonical_type(bind_type)
        if semantic_types_equal(subject_type, bind_type):
            return subject_value
        if isinstance(subject_type, HirVariantType):
            if isinstance(bind_type, HirVariantType):
                return self._lower_variant_subset_binding_value(
                    subject_type, subject_value, bind_type
                )
            member_index = self._variant_member_index(subject_type, bind_type)
            if member_index is None:
                raise TypeError(
                    f"match binding type {bind_type} is not a variant member"
                )
            result = self._current_func.new_var("match_bind")
            result.type = bind_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.VARIANT_UNWRAP,
                    dest=result,
                    lhs=MirOperand(kind="var", value=subject_value),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "variant_type": subject_type,
                            "member_index": member_index,
                            "member_type": bind_type,
                            **self._match_binding_callable_storage_metadata(bind_type),
                        },
                    ),
                )
            )
            self._mark_clean_callable_storage_abi(result, bind_type)
            self._mark_match_binding_clean_callable_value(result, bind_type)
            return result
        return subject_value

    def _match_binding_callable_storage_metadata(
        self: MatchControlFlowHost,
        bind_type: HirType,
    ) -> dict[str, object]:
        callable_storage_abi = self._callable_storage_abi_for_clean_signature(bind_type)
        if callable_storage_abi is None:
            return {}
        metadata = project_callable_storage_fields_for_abi(callable_storage_abi)
        metadata["callable_storage_abi"] = callable_storage_abi
        return metadata

    def _mark_match_binding_clean_callable_value(
        self: MatchControlFlowHost,
        var: MirVar,
        bind_type: HirType,
    ) -> None:
        if isinstance(self._canonical_type(bind_type), HirFuncType):
            var.callable_abi = "clean"

    def _lower_variant_subset_binding_value(
        self: MatchControlFlowHost,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
    ) -> MirVar:
        cases: list[tuple[int, int, object]] = []
        for source_index, member_type in enumerate(subject_type.members):
            target_index = self._variant_member_index(bind_type, member_type)
            if target_index is not None:
                cases.append(
                    (source_index, target_index, self._canonical_type(member_type))
                )
        if not cases:
            raise TypeError(
                f"match binding type {bind_type} is not a subset of {subject_type}"
            )

        result_slot = self._current_func.new_var("match_bind_variant_addr")
        result_slot.type = bind_type
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )

        merge_block = self._current_func.new_block("match_bind_variant_merge")
        case_blocks = [
            self._current_func.new_block(f"match_bind_variant_case{source_index}")
            for source_index, _, _ in cases
        ]
        trap_block = self._current_func.new_block("match_bind_variant_bad_tag")

        tag_var = self._current_func.new_var("match_bind_variant_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(kind="const", value={"variant_type": subject_type}),
            )
        )
        for index, ((source_index, _, _), case_block) in enumerate(
            zip(cases, case_blocks)
        ):
            next_block = (
                self._current_func.new_block(f"match_bind_variant_check{index + 1}")
                if index + 1 < len(cases)
                else trap_block
            )
            is_match = self._current_func.new_var("match_bind_variant_is_tag")
            is_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.CMP_EQ,
                    dest=is_match,
                    lhs=MirOperand(kind="var", value=tag_var),
                    rhs=MirOperand(kind="const", value=source_index),
                )
            )
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=is_match),
                rhs=MirOperand(
                    kind="const", value=(case_block.label, next_block.label)
                ),
            )
            if index + 1 < len(cases):
                self._current_block = next_block

        for case_block, (source_index, target_index, member_type) in zip(
            case_blocks, cases
        ):
            self._current_block = case_block
            self._emit_variant_subset_binding_case(
                subject_type=subject_type,
                subject_value=subject_value,
                bind_type=bind_type,
                merge_block=merge_block,
                result_slot=result_slot,
                source_index=source_index,
                target_index=target_index,
                member_type=member_type,
            )

        self._current_block = trap_block
        self._current_block.instructions.append(MirInstr(opcode=Opcode.TRAP))

        self._current_block = merge_block
        result = self._current_func.new_var("match_bind_variant")
        result.type = bind_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result

    def _emit_variant_subset_binding_case(
        self: MatchControlFlowHost,
        *,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
        merge_block: MirBasicBlock,
        result_slot: MirVar,
        source_index: int,
        target_index: int,
        member_type: HirType,
    ) -> None:
        """发射一个 variant subset case 的解包、重包和 merge 跳转。"""

        member_value = self._current_func.new_var("match_bind_variant_member")
        member_value.type = member_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_UNWRAP,
                dest=member_value,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": subject_type,
                        "member_index": source_index,
                        "member_type": member_type,
                    },
                ),
            )
        )
        boxed = self._current_func.new_var("match_bind_variant_boxed")
        boxed.type = bind_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_NEW,
                dest=boxed,
                lhs=MirOperand(kind="var", value=member_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": bind_type,
                        "selected_index": target_index,
                        "value_type": member_type,
                    },
                ),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=boxed),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=merge_block.label),
        )
