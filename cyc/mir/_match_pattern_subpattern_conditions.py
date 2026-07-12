"""Match pattern lowering 的 subpattern_conditions 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.match_pattern_lowering import (
    HirPrimitiveType,
    HirUnresolvedType,
    HirVariantType,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    PrimitiveKind,
    tuple_pattern_matches_arity,
)


class _MatchPatternSubpatternConditions:
    """封装 match pattern 的 subpattern_conditions 阶段。"""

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
