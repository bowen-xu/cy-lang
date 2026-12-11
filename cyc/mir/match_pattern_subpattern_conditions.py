"""subpattern_conditions responsibility slice for match pattern lowering."""

from __future__ import annotations

__all__: list[str] = ["MatchPatternSubpatternConditionsMixin"]

from cyc.hir.nodes import (
    HirMatchCase,
    HirPrimitiveType,
    HirType,
    HirUnresolvedType,
    HirVariantType,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_pattern_contract import (
    MatchPatternLoweringContext,
    VariantTagMetadata,
    match_pattern_elements,
    match_pattern_fields,
    match_pattern_matches_arity,
    required_pattern_expr,
    required_pattern_field_name,
    required_pattern_type,
    resolved_class_field_types,
)


class MatchPatternSubpatternConditionsMixin:
    """Encapsulates the subpattern_conditions stage for match patterns."""

    def _lower_match_subpattern_condition(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        value_type: HirType,
        subcase: HirMatchCase,
    ) -> MirVar:
        if subcase.kind == "wildcard":
            return self._const_bool_var(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                True, "match_subpattern"
            )
        if subcase.kind == "type":
            return self._lower_type_subpattern_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                value_addr,
                value_type,
                required_pattern_type(subcase),
            )
        if subcase.kind == "tuple":
            return self._lower_tuple_match_case_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                value_addr, value_type, subcase
            )
        if subcase.kind == "class":
            return self._lower_class_match_case_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                value_addr, value_type, subcase
            )
        if subcase.kind == "literal":
            return self._lower_literal_pattern_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                value_addr,
                value_type,
                required_pattern_expr(subcase),
            )
        raise TypeError(f"unsupported match subpattern kind {subcase.kind}")

    def _lower_type_subpattern_condition(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        value_type: HirType,
        pattern_type: HirType,
    ) -> MirVar:
        value_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        pattern_type = self._canonical_type(pattern_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if not isinstance(value_type, HirVariantType):
            return self._const_bool_var(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                True, "match_type_subpattern"
            )
        member_indexes = self._variant_member_indexes(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            value_type, pattern_type
        )
        if not member_indexes:
            return self._const_bool_var(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                False, "match_type_variant_no_member"
            )
        value = self._current_func.new_var("match_type_variant_subject")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        value.type = value_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        tag_var = self._current_func.new_var("match_type_variant_tag")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        tag_metadata = VariantTagMetadata(variant_type=value_type)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="const", value=tag_metadata),
            )
        )
        return self._combine_variant_tag_matches(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            tag_var,
            member_indexes,
            HirPrimitiveType(kind=PrimitiveKind.BOOL),
        )

    def _class_match_field_type(
        self: MatchPatternLoweringContext,
        class_type: HirUnresolvedType,
        field_case: HirMatchCase,
    ) -> HirType:
        class_declaration = self._classes.get(class_type.name)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if class_declaration is None:
            raise TypeError(f"Class {class_type.name} has no resolved declaration")
        fields = resolved_class_field_types(
            class_declaration,
            self._classes,  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        )
        field_name = required_pattern_field_name(field_case)
        if field_name not in fields:
            raise AttributeError(f"Class {class_type.name} has no field {field_name}")
        return fields[field_name]

    def _class_match_field_cases(
        self: MatchPatternLoweringContext,
        case: HirMatchCase,
    ) -> list[HirMatchCase]:
        cases = [*match_pattern_elements(case), *match_pattern_fields(case)]
        seen: set[str] = set()
        for field_case in cases:
            field_name = required_pattern_field_name(field_case)
            if field_name in seen:
                raise TypeError(
                    f"class match pattern field {field_name} is matched more than once"
                )
            seen.add(field_name)
        return cases

    def _class_field_addr(
        self: MatchPatternLoweringContext,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        field_name: str,
        field_type: HirType,
        prefix: str,
    ) -> MirVar:
        field_idx = self._class_fields.get(class_type.name, {}).get(field_name)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if field_idx is None:
            raise AttributeError(f"Class {class_type.name} has no field {field_name}")
        field_addr = self._current_func.new_var(prefix)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        field_addr.type = field_type
        field_addr.type_hint = self._class_name_from_type(field_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.GEP,
                dest=field_addr,
                lhs=MirOperand(kind="var", value=class_addr),
                rhs=MirOperand(kind="const", value=field_idx),
            )
        )
        return field_addr

    def _load_tuple_match_element(
        self: MatchPatternLoweringContext,
        tuple_addr: MirVar,
        elem_type: HirType,
        index: int,
    ) -> MirVar:
        elem_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            tuple_addr, elem_type, index, "match_tuple_elem_addr"
        )
        elem_value = self._current_func.new_var("match_tuple_elem")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        elem_value.type = elem_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=elem_value,
                lhs=MirOperand(kind="var", value=elem_addr),
            )
        )
        return elem_value

    def _bind_tuple_match_case_values(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        if case.kind != "tuple":
            return
        tuple_type = self._tuple_match_case_type(subject_type, case)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if tuple_type is None or not match_pattern_matches_arity(
            case,
            len(tuple_type.elements),
        ):
            return
        tuple_addr = self._tuple_match_subject_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_slot, subject_type, tuple_type
        )
        self._bind_tuple_pattern_values(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            tuple_addr, tuple_type, case
        )

    def _bind_class_match_case_values(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        if case.kind != "class":
            return
        class_type = self._class_match_case_type(subject_type, case)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if class_type is None:
            return
        class_addr = self._class_match_subject_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_slot, subject_type, class_type
        )
        self._bind_class_pattern_values(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            class_addr, class_type, case
        )
