"""Match pattern lowering 的 pattern_bindings 职责分片。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_types_equal

from cyc.mir.match_pattern_lowering import (
    HirTupleType,
    HirUnresolvedType,
    HirVariantType,
    MirInstr,
    MirOperand,
    MirVar,
    Opcode,
    tuple_pattern_fixed_element_indexes,
    tuple_pattern_matches_arity,
    tuple_pattern_rest_index,
    tuple_pattern_rest_type,
)


class _MatchPatternPatternBindings:
    """封装 match pattern 的 pattern_bindings 阶段。"""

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
            if isinstance(value_type, HirVariantType) and not semantic_types_equal(
                value_type,
                bind_type,
            ):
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
