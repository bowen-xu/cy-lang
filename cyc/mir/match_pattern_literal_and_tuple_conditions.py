"""Match pattern lowering 的 literal_and_tuple_conditions 职责分片。"""

from __future__ import annotations

__all__: list[str] = ["MatchPatternLiteralAndTupleConditionsMixin"]

from cyc.hir.nodes import (
    HirBinOp,
    HirExpression,
    HirMatchCase,
    HirNameRef,
    HirPrimitiveType,
    HirTupleType,
    HirType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_pattern_contract import (
    MatchPatternLoweringContext,
    VariantTagMetadata,
    match_pattern_matches_arity,
    match_pattern_rest_index,
    required_pattern_expr,
    required_pattern_type,
    typed_tuple_pattern_fixed_element_indexes,
)


class MatchPatternLiteralAndTupleConditionsMixin:
    """封装 match pattern 的 literal_and_tuple_conditions 阶段。"""

    def _lower_literal_pattern_condition(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        value_type: HirType,
        literal_expr: HirExpression,
        subject_expr: HirNameRef | None = None,
    ) -> MirVar:
        value_type = self._canonical_type(value_type)
        literal_type = self._canonical_type(literal_expr.resolved_type)
        if literal_type is None:
            raise TypeError("literal match pattern requires resolved literal type")
        if isinstance(value_type, HirVariantType):
            return self._lower_variant_literal_pattern_condition(
                value_addr,
                value_type,
                literal_expr,
                literal_type,
            )

        if subject_expr is not None:
            comparison = HirBinOp("==", subject_expr, literal_expr)
            comparison.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            comparison.left.resolved_type = value_type
            comparison.right.resolved_type = literal_expr.resolved_type
            return self._lower_expr(comparison)[0]

        value = self._current_func.new_var("match_literal_value")
        value.type = value_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        literal_value, _ = self._lower_expr(literal_expr)
        result = self._current_func.new_var("match_literal")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=result,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=literal_value),
            )
        )
        return result

    def _lower_variant_literal_pattern_condition(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        variant_type: HirVariantType,
        literal_expr: HirExpression,
        literal_type: HirType,
    ) -> MirVar:
        member_indexes = self._literal_match_variant_member_indexes(
            variant_type, literal_type
        )
        if not member_indexes:
            return self._const_bool_var(False, "match_literal_variant_no_member")
        if len(member_indexes) != 1:
            raise TypeError(
                "literal match on variant subject must match exactly one member type"
            )
        member_index = member_indexes[0]
        member_type = self._canonical_type(variant_type.members[member_index])
        value = self._current_func.new_var("match_literal_variant_subject")
        value.type = variant_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        tag_var = self._current_func.new_var("match_literal_variant_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        tag_metadata = VariantTagMetadata(variant_type=variant_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="const", value=tag_metadata),
            )
        )
        tag_match = self._combine_variant_tag_matches(
            tag_var,
            [member_index],
            HirPrimitiveType(kind=PrimitiveKind.BOOL),
        )
        if self._is_none_type(member_type):
            return tag_match

        result_slot = self._current_func.new_var("match_literal_variant_result_addr")
        result_slot.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )
        false_value = self._const_bool_var(False, "match_literal_variant_false")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=false_value),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )
        compare_block = self._current_func.new_block("match_literal_variant_compare")
        done_block = self._current_func.new_block("match_literal_variant_done")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=self._ensure_i1(tag_match)),
            rhs=MirOperand(kind="const", value=(compare_block.label, done_block.label)),
        )

        # 组合根负责初始化 block；fragment 只切换当前控制流位置。
        self._current_block = compare_block  # pyright: ignore[reportUninitializedInstanceVariable, reportUnannotatedClassAttribute]  # 当前 block 由组合根初始化
        member_value = self._lower_match_binding_value_for_subject_type(
            variant_type,
            value,
            member_type,
        )
        literal_value, _ = self._lower_expr(literal_expr)
        literal_match = self._current_func.new_var("match_literal_variant_value")
        literal_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_EQ,
                dest=literal_match,
                lhs=MirOperand(kind="var", value=member_value),
                rhs=MirOperand(kind="var", value=literal_value),
            )
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=literal_match),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=done_block.label),
        )

        self._current_block = done_block
        result = self._current_func.new_var("match_literal_variant_cond")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result

    def _literal_match_variant_member_indexes(
        self: MatchPatternLoweringContext,
        subject_type: HirVariantType,
        literal_type: HirType,
    ) -> list[int]:
        indexes: list[int] = []
        for index, member in enumerate(subject_type.members):
            if self._type_matches(member, literal_type) or self._type_matches(
                literal_type, member
            ):
                indexes.append(index)
        return indexes

    def _lower_tuple_match_case_condition(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        tuple_type = self._tuple_match_case_type(subject_type, case)
        if tuple_type is None or not match_pattern_matches_arity(
            case,
            len(tuple_type.elements),
        ):
            return self._const_bool_var(False, "match_tuple_shape")
        subject_addr = self._tuple_match_subject_addr(
            subject_slot, subject_type, tuple_type
        )
        condition = self._lower_tuple_pattern_condition(subject_addr, tuple_type, case)
        tag_condition = self._lower_tuple_match_variant_tag_condition(
            subject_slot,
            subject_type,
            tuple_type,
        )
        if tag_condition is not None:
            condition = self._and_bool_vars(
                condition, tag_condition, "match_tuple_tag_cond"
            )
        return condition

    def _lower_tuple_pattern_condition(
        self: MatchPatternLoweringContext,
        tuple_addr: MirVar,
        tuple_type: HirTupleType,
        case: HirMatchCase,
    ) -> MirVar:
        if not match_pattern_matches_arity(case, len(tuple_type.elements)):
            return self._const_bool_var(False, "match_tuple_shape")
        condition = self._const_bool_var(True, "match_tuple_init")
        for index, element_case in typed_tuple_pattern_fixed_element_indexes(
            case,
            tuple_type,
        ):
            elem_condition = self._lower_tuple_match_element_condition(
                tuple_addr,
                tuple_type.elements[index],
                index,
                element_case,
            )
            condition = self._and_bool_vars(
                condition, elem_condition, "match_tuple_cond"
            )
        return condition

    def _tuple_match_case_type(
        self: MatchPatternLoweringContext,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> HirTupleType | None:
        subject_type = self._canonical_type(subject_type)
        if isinstance(subject_type, HirTupleType):
            return subject_type
        if isinstance(subject_type, HirVariantType):
            matches = [
                member_type
                for member in subject_type.members
                if isinstance(
                    member_type := self._canonical_type(member),
                    HirTupleType,
                )
                and match_pattern_matches_arity(case, len(member_type.elements))
            ]
            if match_pattern_rest_index(case) is not None and len(matches) > 1:
                message = "tuple rest match pattern on variant subject"
                message += " must match exactly one tuple member"
                raise TypeError(message)
            if matches:
                return matches[0]
        return None

    def _lower_tuple_match_variant_tag_condition(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar | None:
        subject_type = self._canonical_type(subject_type)
        if not isinstance(subject_type, HirVariantType):
            return None
        indexes = self._variant_member_indexes(subject_type, tuple_type)
        if not indexes:
            return self._const_bool_var(False, "match_tuple_tag")
        subject_value = self._current_func.new_var("match_tuple_tag_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        tag_var = self._current_func.new_var("match_tuple_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        tag_metadata = VariantTagMetadata(variant_type=subject_type)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(kind="const", value=tag_metadata),
            )
        )
        return self._combine_variant_tag_matches(
            tag_var,
            indexes,
            HirPrimitiveType(kind=PrimitiveKind.BOOL),
        )

    def _tuple_match_subject_addr(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar:
        subject_type = self._canonical_type(subject_type)
        if isinstance(subject_type, HirTupleType):
            return subject_slot
        if isinstance(subject_type, HirVariantType):
            subject_value = self._current_func.new_var("match_tuple_subject")
            subject_value.type = subject_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=subject_value,
                    lhs=MirOperand(kind="var", value=subject_slot),
                )
            )
            tuple_value = self._lower_match_binding_value_for_subject_type(
                subject_type,
                subject_value,
                tuple_type,
            )
            tuple_addr = self._current_func.new_var("match_tuple_addr")
            tuple_addr.type = tuple_type
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=tuple_addr)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=tuple_value),
                    rhs=MirOperand(kind="var", value=tuple_addr),
                )
            )
            return tuple_addr
        return subject_slot

    def _lower_tuple_match_element_condition(
        self: MatchPatternLoweringContext,
        tuple_addr: MirVar,
        elem_type: HirType,
        index: int,
        element_case: HirMatchCase,
    ) -> MirVar:
        if element_case.kind == "wildcard":
            return self._const_bool_var(True, "match_tuple_elem")
        if element_case.kind == "type":
            elem_addr = self._tuple_elem_addr(
                tuple_addr, elem_type, index, "match_tuple_type_addr"
            )
            return self._lower_type_subpattern_condition(
                elem_addr,
                elem_type,
                required_pattern_type(element_case),
            )
        if element_case.kind == "tuple":
            elem_addr = self._tuple_elem_addr(
                tuple_addr,
                elem_type,
                index,
                "match_tuple_nested_addr",
            )
            return self._lower_tuple_match_case_condition(
                elem_addr, elem_type, element_case
            )
        if element_case.kind == "class":
            elem_addr = self._tuple_elem_addr(
                tuple_addr,
                elem_type,
                index,
                "match_tuple_class_addr",
            )
            return self._lower_class_match_case_condition(
                elem_addr, elem_type, element_case
            )
        if element_case.kind == "literal":
            elem_addr = self._tuple_elem_addr(
                tuple_addr,
                elem_type,
                index,
                "match_tuple_literal_addr",
            )
            return self._lower_literal_pattern_condition(
                elem_addr,
                elem_type,
                required_pattern_expr(element_case),
            )
        raise TypeError(f"unsupported tuple match element kind {element_case.kind}")
