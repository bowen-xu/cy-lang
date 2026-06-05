"""MIR helpers for tuple/class match pattern conditions and bindings."""

from __future__ import annotations

from cyc.hir.class_layout import class_base_field_offset
from cyc.hir.match_patterns import (
    tuple_pattern_fixed_element_indexes,
    tuple_pattern_matching_tuple_members,
    tuple_pattern_matches_arity,
    tuple_pattern_rest_index,
    tuple_pattern_rest_type,
)
from cyc.hir.nodes import (
    HirBinOp,
    HirCrefType,
    HirExpression,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirTupleType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


class MatchPatternLoweringMixin:
    """Lower tuple/class match pattern conditions and pattern-local bindings."""

    def _lower_literal_pattern_condition(self, value_addr: MirVar, value_type, literal_expr: HirExpression, subject_expr: HirNameRef | None = None) -> MirVar:
        value_type = self._canonical_type(value_type)
        literal_type = self._canonical_type(literal_expr.resolved_type)
        if isinstance(value_type, HirVariantType):
            return self._lower_variant_literal_pattern_condition(value_addr, value_type, literal_expr, literal_type)

        if subject_expr is not None:
            comparison = HirBinOp("==", subject_expr, literal_expr)
            comparison.resolved_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
            comparison.left.resolved_type = value_type
            comparison.right.resolved_type = literal_expr.resolved_type
            return self._lower_expr(comparison)[0]

        value = self._current_func.new_var("match_literal_value")
        value.type = value_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value,
            lhs=MirOperand(kind="var", value=value_addr),
        ))
        literal_value, _ = self._lower_expr(literal_expr)
        result = self._current_func.new_var("match_literal")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=result,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=literal_value),
        ))
        return result

    def _lower_variant_literal_pattern_condition(self, value_addr: MirVar, variant_type: HirVariantType, literal_expr: HirExpression, literal_type) -> MirVar:
        member_indexes = self._literal_match_variant_member_indexes(variant_type, literal_type)
        if not member_indexes:
            return self._const_bool_var(False, "match_literal_variant_no_member")
        if len(member_indexes) != 1:
            raise TypeError("literal match on variant subject must match exactly one member type")
        member_index = member_indexes[0]
        member_type = self._canonical_type(variant_type.members[member_index])
        value = self._current_func.new_var("match_literal_variant_subject")
        value.type = variant_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value,
            lhs=MirOperand(kind="var", value=value_addr),
        ))
        tag_var = self._current_func.new_var("match_literal_variant_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_TAG,
            dest=tag_var,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="const", value={"variant_type": variant_type}),
        ))
        tag_match = self._combine_variant_tag_matches(
            tag_var,
            [member_index],
            HirPrimitiveType(kind=PrimitiveKind.BOOL),
        )
        if self._is_none_type(member_type):
            return tag_match

        result_slot = self._current_func.new_var("match_literal_variant_result_addr")
        result_slot.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))
        false_value = self._const_bool_var(False, "match_literal_variant_false")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=false_value),
            rhs=MirOperand(kind="var", value=result_slot),
        ))
        compare_block = self._current_func.new_block("match_literal_variant_compare")
        done_block = self._current_func.new_block("match_literal_variant_done")
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=self._ensure_i1(tag_match)),
            rhs=MirOperand(kind="const", value=(compare_block.label, done_block.label)),
        )

        self._current_block = compare_block
        member_value = self._lower_match_binding_value_for_subject_type(variant_type, value, member_type)
        literal_value, _ = self._lower_expr(literal_expr)
        literal_match = self._current_func.new_var("match_literal_variant_value")
        literal_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CMP_EQ,
            dest=literal_match,
            lhs=MirOperand(kind="var", value=member_value),
            rhs=MirOperand(kind="var", value=literal_value),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=literal_match),
            rhs=MirOperand(kind="var", value=result_slot),
        ))
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=done_block.label),
        )

        self._current_block = done_block
        result = self._current_func.new_var("match_literal_variant_cond")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        return result

    def _literal_match_variant_member_indexes(self, subject_type: HirVariantType, literal_type) -> list[int]:
        indexes: list[int] = []
        for index, member in enumerate(subject_type.members):
            if self._type_matches(member, literal_type) or self._type_matches(literal_type, member):
                indexes.append(index)
        return indexes

    def _lower_tuple_match_case_condition(self, subject_slot: MirVar, subject_type, case) -> MirVar:
        tuple_type = self._tuple_match_case_type(subject_type, case)
        if tuple_type is None or not tuple_pattern_matches_arity(case, len(tuple_type.elements)):
            return self._const_bool_var(False, "match_tuple_shape")
        subject_addr = self._tuple_match_subject_addr(subject_slot, subject_type, tuple_type)
        condition = self._lower_tuple_pattern_condition(subject_addr, tuple_type, case)
        tag_condition = self._lower_tuple_match_variant_tag_condition(subject_slot, subject_type, tuple_type)
        if tag_condition is not None:
            condition = self._and_bool_vars(condition, tag_condition, "match_tuple_tag_cond")
        return condition

    def _lower_tuple_pattern_condition(self, tuple_addr: MirVar, tuple_type: HirTupleType, case) -> MirVar:
        if not tuple_pattern_matches_arity(case, len(tuple_type.elements)):
            return self._const_bool_var(False, "match_tuple_shape")
        condition = self._const_bool_var(True, "match_tuple_init")
        for index, element_case in tuple_pattern_fixed_element_indexes(case, tuple_type):
            elem_condition = self._lower_tuple_match_element_condition(
                tuple_addr,
                tuple_type.elements[index],
                index,
                element_case,
            )
            condition = self._and_bool_vars(condition, elem_condition, "match_tuple_cond")
        return condition

    def _tuple_match_case_type(self, subject_type, case) -> HirTupleType | None:
        subject_type = self._canonical_type(subject_type)
        if isinstance(subject_type, HirTupleType):
            return subject_type
        if isinstance(subject_type, HirVariantType):
            matches = tuple_pattern_matching_tuple_members(case, subject_type.members, self._canonical_type)
            if tuple_pattern_rest_index(case) is not None and len(matches) > 1:
                raise TypeError("tuple rest match pattern on variant subject must match exactly one tuple member")
            if matches:
                return matches[0]
        return None

    def _lower_tuple_match_variant_tag_condition(self, subject_slot: MirVar, subject_type, tuple_type: HirTupleType) -> MirVar | None:
        subject_type = self._canonical_type(subject_type)
        if not isinstance(subject_type, HirVariantType):
            return None
        indexes = self._variant_member_indexes(subject_type, tuple_type)
        if not indexes:
            return self._const_bool_var(False, "match_tuple_tag")
        subject_value = self._current_func.new_var("match_tuple_tag_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=subject_value,
            lhs=MirOperand(kind="var", value=subject_slot),
        ))
        tag_var = self._current_func.new_var("match_tuple_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_TAG,
            dest=tag_var,
            lhs=MirOperand(kind="var", value=subject_value),
            rhs=MirOperand(kind="const", value={"variant_type": subject_type}),
        ))
        return self._combine_variant_tag_matches(tag_var, indexes, HirPrimitiveType(kind=PrimitiveKind.BOOL))

    def _tuple_match_subject_addr(self, subject_slot: MirVar, subject_type, tuple_type: HirTupleType) -> MirVar:
        subject_type = self._canonical_type(subject_type)
        if isinstance(subject_type, HirTupleType):
            return subject_slot
        if isinstance(subject_type, HirVariantType):
            subject_value = self._current_func.new_var("match_tuple_subject")
            subject_value.type = subject_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            ))
            tuple_value = self._lower_match_binding_value_for_subject_type(subject_type, subject_value, tuple_type)
            tuple_addr = self._current_func.new_var("match_tuple_addr")
            tuple_addr.type = tuple_type
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=tuple_addr))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=tuple_value),
                rhs=MirOperand(kind="var", value=tuple_addr),
            ))
            return tuple_addr
        return subject_slot

    def _lower_tuple_match_element_condition(self, tuple_addr: MirVar, elem_type, index: int, element_case) -> MirVar:
        if element_case.kind == "wildcard":
            return self._const_bool_var(True, "match_tuple_elem")
        if element_case.kind == "type":
            elem_addr = self._tuple_elem_addr(tuple_addr, elem_type, index, "match_tuple_type_addr")
            return self._lower_type_subpattern_condition(elem_addr, elem_type, element_case.pattern_type)
        if element_case.kind == "tuple":
            elem_addr = self._tuple_elem_addr(tuple_addr, elem_type, index, "match_tuple_nested_addr")
            return self._lower_tuple_match_case_condition(elem_addr, elem_type, element_case)
        if element_case.kind == "class":
            elem_addr = self._tuple_elem_addr(tuple_addr, elem_type, index, "match_tuple_class_addr")
            return self._lower_class_match_case_condition(elem_addr, elem_type, element_case)
        if element_case.kind == "literal":
            elem_addr = self._tuple_elem_addr(tuple_addr, elem_type, index, "match_tuple_literal_addr")
            return self._lower_literal_pattern_condition(elem_addr, elem_type, element_case.pattern_expr)
        raise TypeError(f"unsupported tuple match element kind {element_case.kind}")

    def _lower_class_match_case_condition(self, subject_slot: MirVar, subject_type, case) -> MirVar:
        class_type = self._class_match_case_type(subject_type, case)
        if class_type is None:
            return self._const_bool_var(False, "match_class_shape")
        if self._class_match_needs_vref_runtime_type_check(subject_type, class_type):
            return self._lower_vref_runtime_class_pattern_condition(subject_slot, subject_type, class_type, case)
        subject_addr = self._class_match_subject_addr(subject_slot, subject_type, class_type)
        condition = self._lower_class_pattern_condition(subject_addr, class_type, case)
        tag_condition = self._lower_class_match_variant_tag_condition(subject_slot, subject_type, class_type)
        if tag_condition is not None:
            condition = self._and_bool_vars(condition, tag_condition, "match_class_tag_cond")
        return condition

    def _class_match_case_type(self, subject_type, case) -> HirUnresolvedType | None:
        pattern_type = self._canonical_type(case.pattern_type)
        if not isinstance(pattern_type, HirUnresolvedType) or pattern_type.name not in self._class_fields:
            return None
        subject_type = self._canonical_type(subject_type)
        if self._class_pattern_type_matches(subject_type, pattern_type):
            return pattern_type
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            inner_type = self._canonical_type(subject_type.inner)
            if self._class_pattern_type_matches(inner_type, pattern_type):
                return pattern_type
        if isinstance(subject_type, HirVrefType):
            inner_type = self._canonical_type(subject_type.inner)
            if self._class_pattern_type_matches(inner_type, pattern_type) or self._class_pattern_type_matches(pattern_type, inner_type):
                return pattern_type
        if isinstance(subject_type, HirVariantType):
            matches = self._class_variant_member_indexes(subject_type, pattern_type)
            if len(matches) > 1:
                raise TypeError("class match pattern on variant subject must match exactly one class member")
            if matches:
                return pattern_type
        return None

    def _class_pattern_type_matches(self, subject_type, pattern_type: HirUnresolvedType) -> bool:
        subject_type = self._canonical_type(subject_type)
        return isinstance(subject_type, HirUnresolvedType) and self._type_matches(subject_type, pattern_type)

    def _class_variant_member_indexes(self, subject_type: HirVariantType, class_type: HirUnresolvedType) -> list[int]:
        indexes: list[int] = []
        for index, member in enumerate(subject_type.members):
            if self._class_pattern_type_matches(member, class_type):
                indexes.append(index)
        return indexes

    def _class_match_subject_addr(self, subject_slot: MirVar, subject_type, class_type: HirUnresolvedType) -> MirVar:
        subject_type = self._canonical_type(subject_type)
        if self._class_pattern_type_matches(subject_type, class_type):
            subject_slot.type = subject_slot.type or subject_type
            subject_slot.type_hint = subject_slot.type_hint or subject_type.name
            return self._adjust_class_pattern_addr(subject_slot, subject_type, class_type)
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            inner_type = self._canonical_type(subject_type.inner)
            if not self._class_pattern_type_matches(inner_type, class_type):
                raise TypeError(f"class match pattern type {class_type} is not compatible with {subject_type}")
            subject_addr = self._current_func.new_var("match_ref_class_subject")
            subject_addr.type = class_type
            subject_addr.type_hint = class_type.name
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_addr,
                lhs=MirOperand(kind="var", value=subject_slot),
            ))
            return self._adjust_class_pattern_addr(subject_addr, inner_type, class_type)
        if isinstance(subject_type, HirVrefType):
            inner_type = self._canonical_type(subject_type.inner)
            if not (
                self._class_pattern_type_matches(inner_type, class_type)
                or self._class_pattern_type_matches(class_type, inner_type)
            ):
                raise TypeError(f"class match pattern type {class_type} is not compatible with {subject_type}")
            subject_value = self._current_func.new_var("match_vref_class_value")
            subject_value.type = subject_type
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            ))
            subject_addr = self._current_func.new_var("match_vref_class_subject")
            subject_addr.type = HirRefType(inner=class_type)
            subject_addr.type_hint = class_type.name
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=subject_addr,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(kind="const", value={
                    "extract_object": True,
                    "target_type": class_type,
                    **self._vref_extract_type_check_meta(inner_type, class_type),
                }),
            ))
            return subject_addr
        if isinstance(subject_type, HirVariantType):
            member_indexes = self._class_variant_member_indexes(subject_type, class_type)
            if not member_indexes:
                raise TypeError(f"class match pattern type {class_type} is not a variant member")
            if len(member_indexes) > 1:
                raise TypeError("class match pattern on variant subject must match exactly one class member")
            member_index = member_indexes[0]
            member_type = self._canonical_type(subject_type.members[member_index])
            member_addr = self._current_func.new_var("match_class_subject")
            member_addr.type = member_type
            member_addr.type_hint = self._class_name_from_type(member_type)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VARIANT_MEMBER_ADDR,
                dest=member_addr,
                lhs=MirOperand(kind="var", value=subject_slot),
                rhs=MirOperand(kind="const", value={
                    "variant_type": subject_type,
                    "member_index": member_index,
                    "member_type": member_type,
                }),
            ))
            return self._adjust_class_pattern_addr(member_addr, member_type, class_type)
        return subject_slot

    def _adjust_class_pattern_addr(self, class_addr: MirVar, actual_type, pattern_type: HirUnresolvedType) -> MirVar:
        actual_type = self._canonical_type(actual_type)
        if not isinstance(actual_type, HirUnresolvedType):
            return class_addr
        if actual_type.name == pattern_type.name:
            class_addr.type = class_addr.type or pattern_type
            class_addr.type_hint = class_addr.type_hint or pattern_type.name
            return class_addr
        actual_cls = self._classes.get(actual_type.name)
        if actual_cls is None:
            return class_addr
        offset = class_base_field_offset(actual_cls, pattern_type.name, self._classes)
        if offset is None or offset == 0:
            class_addr.type = pattern_type
            class_addr.type_hint = pattern_type.name
            return class_addr
        base_addr = self._current_func.new_var("match_base_class_subject")
        base_addr.type = pattern_type
        base_addr.type_hint = pattern_type.name
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CLASS_BASE_ADDR,
            dest=base_addr,
            lhs=MirOperand(kind="var", value=class_addr),
            rhs=MirOperand(kind="const", value={
                "actual_type": actual_type,
                "target_type": pattern_type,
                "field_offset": offset,
            }),
        ))
        return base_addr

    def _vref_extract_type_check_meta(self, inner_type, class_type: HirUnresolvedType) -> dict:
        if self._class_pattern_type_matches(class_type, inner_type):
            return {"target_type_id": self._type_id(class_type)}
        return {}

    def _class_match_needs_vref_runtime_type_check(self, subject_type, class_type: HirUnresolvedType) -> bool:
        subject_type = self._canonical_type(subject_type)
        if not isinstance(subject_type, HirVrefType):
            return False
        inner_type = self._canonical_type(subject_type.inner)
        return self._class_pattern_type_matches(class_type, inner_type)

    def _lower_class_match_vref_runtime_type_condition(self, subject_slot: MirVar, subject_type, class_type: HirUnresolvedType) -> MirVar:
        subject_type = self._canonical_type(subject_type)
        subject_value = self._current_func.new_var("match_vref_type_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=subject_value,
            lhs=MirOperand(kind="var", value=subject_slot),
        ))
        type_match = self._current_func.new_var("match_vref_type")
        type_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VREF_CALL,
            dest=type_match,
            lhs=MirOperand(kind="var", value=subject_value),
            rhs=MirOperand(kind="const", value={
                "check_type_id": self._type_id(class_type),
            }),
        ))
        return type_match

    def _lower_vref_runtime_class_pattern_condition(self, subject_slot: MirVar, subject_type, class_type: HirUnresolvedType, case) -> MirVar:
        result_slot = self._current_func.new_var("match_vref_class_result")
        result_slot.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=result_slot))
        false_value = self._const_bool_var(False, "match_vref_class_false")
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=false_value),
            rhs=MirOperand(kind="var", value=result_slot),
        ))

        type_condition = self._lower_class_match_vref_runtime_type_condition(subject_slot, subject_type, class_type)
        current = self._current_block
        type_block = self._current_func.new_block("match_vref_class_type_ok")
        done_block = self._current_func.new_block("match_vref_class_done")
        current.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=self._ensure_i1(type_condition)),
            rhs=MirOperand(kind="const", value=(type_block.label, done_block.label)),
        )

        self._current_block = type_block
        subject_addr = self._class_match_subject_addr(subject_slot, subject_type, class_type)
        field_condition = self._lower_class_pattern_condition(subject_addr, class_type, case)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=field_condition),
            rhs=MirOperand(kind="var", value=result_slot),
        ))
        self._current_block.terminator = MirInstr(opcode=Opcode.BR, lhs=MirOperand(kind="const", value=done_block.label))

        self._current_block = done_block
        result = self._current_func.new_var("match_vref_class_cond")
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=result,
            lhs=MirOperand(kind="var", value=result_slot),
        ))
        return result

    def _lower_class_match_variant_tag_condition(self, subject_slot: MirVar, subject_type, class_type: HirUnresolvedType) -> MirVar | None:
        subject_type = self._canonical_type(subject_type)
        if not isinstance(subject_type, HirVariantType):
            return None
        indexes = self._class_variant_member_indexes(subject_type, class_type)
        if not indexes:
            return self._const_bool_var(False, "match_class_tag")
        subject_value = self._current_func.new_var("match_class_tag_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=subject_value,
            lhs=MirOperand(kind="var", value=subject_slot),
        ))
        tag_var = self._current_func.new_var("match_class_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_TAG,
            dest=tag_var,
            lhs=MirOperand(kind="var", value=subject_value),
            rhs=MirOperand(kind="const", value={"variant_type": subject_type}),
        ))
        return self._combine_variant_tag_matches(tag_var, indexes, HirPrimitiveType(kind=PrimitiveKind.BOOL))

    def _lower_class_pattern_condition(self, class_addr: MirVar, class_type: HirUnresolvedType, case) -> MirVar:
        condition = self._const_bool_var(True, "match_class_init")
        for field_case in self._class_match_field_cases(case):
            field_type = self._class_match_field_type(class_type, field_case)
            field_addr = self._class_field_addr(class_addr, class_type, field_case.field_name, field_type, "match_class_field_addr")
            field_condition = self._lower_match_subpattern_condition(field_addr, field_type, field_case)
            condition = self._and_bool_vars(condition, field_condition, "match_class_cond")
        return condition

    def _lower_match_subpattern_condition(self, value_addr: MirVar, value_type, subcase) -> MirVar:
        if subcase.kind == "wildcard":
            return self._const_bool_var(True, "match_subpattern")
        if subcase.kind == "type":
            return self._lower_type_subpattern_condition(value_addr, value_type, subcase.pattern_type)
        if subcase.kind == "tuple":
            return self._lower_tuple_match_case_condition(value_addr, value_type, subcase)
        if subcase.kind == "class":
            return self._lower_class_match_case_condition(value_addr, value_type, subcase)
        if subcase.kind == "literal":
            return self._lower_literal_pattern_condition(value_addr, value_type, subcase.pattern_expr)
        raise TypeError(f"unsupported match subpattern kind {subcase.kind}")

    def _lower_type_subpattern_condition(self, value_addr: MirVar, value_type, pattern_type) -> MirVar:
        value_type = self._canonical_type(value_type)
        pattern_type = self._canonical_type(pattern_type)
        if not isinstance(value_type, HirVariantType):
            return self._const_bool_var(True, "match_type_subpattern")
        member_indexes = self._variant_member_indexes(value_type, pattern_type)
        if not member_indexes:
            return self._const_bool_var(False, "match_type_variant_no_member")
        value = self._current_func.new_var("match_type_variant_subject")
        value.type = value_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value,
            lhs=MirOperand(kind="var", value=value_addr),
        ))
        tag_var = self._current_func.new_var("match_type_variant_tag")
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.VARIANT_TAG,
            dest=tag_var,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="const", value={"variant_type": value_type}),
        ))
        return self._combine_variant_tag_matches(
            tag_var,
            member_indexes,
            HirPrimitiveType(kind=PrimitiveKind.BOOL),
        )

    def _class_match_field_type(self, class_type: HirUnresolvedType, field_case):
        fields = getattr(self._classes.get(class_type.name), "_field_types", {}) or {}
        field_name = getattr(field_case, "field_name", None)
        if field_name not in fields:
            raise AttributeError(f"Class {class_type.name} has no field {field_name}")
        return fields[field_name]

    def _class_match_field_cases(self, case) -> list:
        cases = list(getattr(case, "pattern_elements", []) or []) + list(getattr(case, "pattern_fields", []) or [])
        seen: set[str] = set()
        for field_case in cases:
            field_name = getattr(field_case, "field_name", None)
            if field_name in seen:
                raise TypeError(f"class match pattern field {field_name} is matched more than once")
            seen.add(field_name)
        return cases

    def _class_field_addr(self, class_addr: MirVar, class_type: HirUnresolvedType, field_name: str, field_type, prefix: str) -> MirVar:
        field_idx = self._class_fields.get(class_type.name, {}).get(field_name)
        if field_idx is None:
            raise AttributeError(f"Class {class_type.name} has no field {field_name}")
        field_addr = self._current_func.new_var(prefix)
        field_addr.type = field_type
        field_addr.type_hint = self._class_name_from_type(field_type)
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.GEP,
            dest=field_addr,
            lhs=MirOperand(kind="var", value=class_addr),
            rhs=MirOperand(kind="const", value=field_idx),
        ))
        return field_addr

    def _load_tuple_match_element(self, tuple_addr: MirVar, elem_type, index: int) -> MirVar:
        elem_addr = self._tuple_elem_addr(tuple_addr, elem_type, index, "match_tuple_elem_addr")
        elem_value = self._current_func.new_var("match_tuple_elem")
        elem_value.type = elem_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=elem_value,
            lhs=MirOperand(kind="var", value=elem_addr),
        ))
        return elem_value

    def _bind_tuple_match_case_values(self, subject_slot: MirVar, subject_type, case) -> None:
        if case.kind != "tuple":
            return
        tuple_type = self._tuple_match_case_type(subject_type, case)
        if tuple_type is None or not tuple_pattern_matches_arity(case, len(tuple_type.elements)):
            return
        tuple_addr = self._tuple_match_subject_addr(subject_slot, subject_type, tuple_type)
        self._bind_tuple_pattern_values(tuple_addr, tuple_type, case)

    def _bind_class_match_case_values(self, subject_slot: MirVar, subject_type, case) -> None:
        if case.kind != "class":
            return
        class_type = self._class_match_case_type(subject_type, case)
        if class_type is None:
            return
        class_addr = self._class_match_subject_addr(subject_slot, subject_type, class_type)
        self._bind_class_pattern_values(class_addr, class_type, case)

    def _bind_tuple_pattern_values(self, tuple_addr: MirVar, tuple_type: HirTupleType, case) -> None:
        rest_index = tuple_pattern_rest_index(case)
        if rest_index is not None:
            self._bind_tuple_rest_pattern_value(tuple_addr, tuple_type, case)
        for index, element_case in tuple_pattern_fixed_element_indexes(case, tuple_type):
            element_type = tuple_type.elements[index]
            if element_case.kind == "tuple":
                nested_addr = self._tuple_elem_addr(tuple_addr, element_type, index, "match_tuple_nested_bind_addr")
                self._bind_tuple_subpattern_values(nested_addr, element_type, element_case)
                continue
            if element_case.kind == "class":
                nested_addr = self._tuple_elem_addr(tuple_addr, element_type, index, "match_tuple_class_bind_addr")
                self._bind_match_subpattern_value(nested_addr, element_type, element_case)
                continue
            if not element_case.bind_name:
                continue
            bind_type = element_type if element_case.kind in ("wildcard", "literal") else element_case.pattern_type
            elem_addr = self._tuple_elem_addr(tuple_addr, element_type, index, "match_tuple_bind_addr")
            self._bind_scalar_match_pattern_value(elem_addr, bind_type, element_case.bind_name)

    def _bind_tuple_rest_pattern_value(self, tuple_addr: MirVar, tuple_type: HirTupleType, case) -> None:
        rest_index = tuple_pattern_rest_index(case)
        if rest_index is None:
            return
        rest_case = case.pattern_elements[rest_index]
        if not rest_case.bind_name:
            return
        rest_type = tuple_pattern_rest_type(case, tuple_type)
        alloc = MirVar(name=f"%{rest_case.bind_name}_addr", type=rest_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        for offset, elem_type in enumerate(rest_type.elements):
            source_index = rest_index + offset
            source_value = self._load_tuple_match_element(tuple_addr, elem_type, source_index)
            dest_addr = self._tuple_elem_addr(alloc, elem_type, offset, "match_tuple_rest_elem_addr")
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=source_value),
                rhs=MirOperand(kind="var", value=dest_addr),
            ))
        self._var_map[rest_case.bind_name] = alloc

    def _bind_tuple_pattern_value(self, tuple_addr: MirVar, tuple_type: HirTupleType, case) -> None:
        if not case.bind_name:
            return
        alloc = MirVar(name=f"%{case.bind_name}_addr", type=tuple_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        tuple_value = self._current_func.new_var("match_tuple_pattern_bind")
        tuple_value.type = tuple_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=tuple_value,
            lhs=MirOperand(kind="var", value=tuple_addr),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=tuple_value),
            rhs=MirOperand(kind="var", value=alloc),
        ))
        self._var_map[case.bind_name] = alloc

    def _bind_class_pattern_values(self, class_addr: MirVar, class_type: HirUnresolvedType, case) -> None:
        if case.bind_name:
            self._var_map[case.bind_name] = class_addr
        for field_case in self._class_match_field_cases(case):
            field_type = self._class_match_field_type(class_type, field_case)
            field_addr = self._class_field_addr(class_addr, class_type, field_case.field_name, field_type, "match_class_bind_field")
            self._bind_match_subpattern_value(field_addr, field_type, field_case)

    def _bind_match_subpattern_value(self, value_addr: MirVar, value_type, subcase) -> None:
        value_type = self._canonical_type(value_type)
        if subcase.kind == "tuple":
            self._bind_tuple_subpattern_values(value_addr, value_type, subcase)
            return
        if subcase.kind == "class":
            self._bind_class_subpattern_values(value_addr, value_type, subcase)
            return
        if subcase.bind_name:
            bind_type = value_type if subcase.kind in ("wildcard", "literal") else subcase.pattern_type
            self._bind_scalar_match_pattern_value(value_addr, bind_type, subcase.bind_name)

    def _bind_tuple_subpattern_values(self, value_addr: MirVar, value_type, subcase) -> None:
        tuple_type = self._tuple_match_case_type(value_type, subcase)
        if tuple_type is None or not tuple_pattern_matches_arity(subcase, len(tuple_type.elements)):
            return
        tuple_addr = self._tuple_match_subject_addr(value_addr, value_type, tuple_type)
        self._bind_tuple_pattern_value(tuple_addr, tuple_type, subcase)
        self._bind_tuple_pattern_values(tuple_addr, tuple_type, subcase)

    def _bind_class_subpattern_values(self, value_addr: MirVar, value_type, subcase) -> None:
        class_type = self._class_match_case_type(value_type, subcase)
        if class_type is None:
            return
        class_addr = self._class_match_subject_addr(value_addr, value_type, class_type)
        self._bind_class_pattern_values(class_addr, class_type, subcase)

    def _bind_scalar_match_pattern_value(self, value_addr: MirVar, bind_type, bind_name: str) -> None:
        bind_type = self._canonical_type(bind_type)
        value_type = self._canonical_type(value_addr.type)
        if isinstance(value_type, HirVariantType) and repr(value_type) != repr(bind_type):
            self._bind_variant_scalar_match_pattern_value(value_addr, value_type, bind_type, bind_name)
            return
        if self._class_name_from_type(bind_type) is not None:
            self._var_map[bind_name] = value_addr
            return
        alloc = MirVar(name=f"%{bind_name}_addr", type=bind_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        value = self._current_func.new_var("match_bind_value")
        value.type = bind_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=value,
            lhs=MirOperand(kind="var", value=value_addr),
        ))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=value),
            rhs=MirOperand(kind="var", value=alloc),
        ))
        self._var_map[bind_name] = alloc

    def _bind_variant_scalar_match_pattern_value(self, value_addr: MirVar, value_type: HirVariantType, bind_type, bind_name: str) -> None:
        member_index = self._variant_member_index(value_type, bind_type)
        if member_index is None:
            raise TypeError(f"match binding type {bind_type} is not a variant member")
        member_type = self._canonical_type(value_type.members[member_index])
        if self._class_name_from_type(member_type) is not None:
            member_addr = self._current_func.new_var("match_variant_bind_addr")
            member_addr.type = member_type
            member_addr.type_hint = self._class_name_from_type(member_type)
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.VARIANT_MEMBER_ADDR,
                dest=member_addr,
                lhs=MirOperand(kind="var", value=value_addr),
                rhs=MirOperand(kind="const", value={
                    "variant_type": value_type,
                    "member_index": member_index,
                    "member_type": member_type,
                }),
            ))
            self._var_map[bind_name] = member_addr
            return
        variant_value = self._current_func.new_var("match_variant_bind_subject")
        variant_value.type = value_type
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.LOAD,
            dest=variant_value,
            lhs=MirOperand(kind="var", value=value_addr),
        ))
        bind_value = self._lower_match_binding_value_for_subject_type(value_type, variant_value, bind_type)
        alloc = MirVar(name=f"%{bind_name}_addr", type=bind_type)
        self._current_func.locals.append(alloc)
        self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc))
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.STORE,
            lhs=MirOperand(kind="var", value=bind_value),
            rhs=MirOperand(kind="var", value=alloc),
        ))
        self._var_map[bind_name] = alloc
