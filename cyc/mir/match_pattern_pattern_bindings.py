"""Pattern bindings slice for match pattern lowering."""

from __future__ import annotations

from typing import cast

__all__: list[str] = ["MatchPatternPatternBindingsMixin"]

from cyc.hir.nodes import (
    HirMatchCase,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVariantType,
)
from cyc.hir.type_identity import semantic_types_equal
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_pattern_contract import (
    MatchPatternLoweringContext,
    VariantMemberMetadata,
    match_pattern_elements,
    match_pattern_matches_arity,
    match_pattern_rest_index,
    match_pattern_rest_type,
    required_pattern_field_name,
    required_pattern_type,
    typed_tuple_pattern_fixed_element_indexes,
)


class MatchPatternPatternBindingsMixin:
    """Encapsulate the pattern_bindings phase for match patterns."""

    def _bind_tuple_pattern_values(
        self: MatchPatternLoweringContext,
        tuple_addr: MirVar,
        tuple_type: HirTupleType,
        case: HirMatchCase,
    ) -> None:
        rest_index = match_pattern_rest_index(case)
        if rest_index is not None:
            self._bind_tuple_rest_pattern_value(tuple_addr, tuple_type, case)  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
        for index, element_case in typed_tuple_pattern_fixed_element_indexes(
            case,
            tuple_type,
        ):
            element_type = tuple_type.elements[index]
            if element_case.kind == "tuple":
                nested_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                    tuple_addr,
                    element_type,
                    index,
                    "match_tuple_nested_bind_addr",
                )
                self._bind_tuple_subpattern_values(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                    nested_addr, element_type, element_case
                )
                continue
            if element_case.kind == "class":
                nested_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                    tuple_addr,
                    element_type,
                    index,
                    "match_tuple_class_bind_addr",
                )
                self._bind_match_subpattern_value(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                    nested_addr, element_type, element_case
                )
                continue
            if not element_case.bind_name:
                continue
            bind_type = (
                element_type
                if element_case.kind in ("wildcard", "literal")
                else required_pattern_type(element_case)
            )
            elem_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                tuple_addr,
                element_type,
                index,
                "match_tuple_bind_addr",
            )
            self._bind_scalar_match_pattern_value(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                elem_addr, bind_type, element_case.bind_name
            )

    def _bind_tuple_rest_pattern_value(
        self: MatchPatternLoweringContext,
        tuple_addr: MirVar,
        tuple_type: HirTupleType,
        case: HirMatchCase,
    ) -> None:
        rest_index = match_pattern_rest_index(case)
        if rest_index is None:
            return
        rest_case = match_pattern_elements(case)[rest_index]
        if not rest_case.bind_name:
            return
        rest_type = match_pattern_rest_type(case, tuple_type)
        if rest_type is None:
            raise TypeError("tuple rest pattern requires a derived rest tuple type")
        alloc = MirVar(name=f"%{rest_case.bind_name}_addr", type=rest_type)
        self._current_func.locals.append(alloc)  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )
        for offset, elem_type in enumerate(rest_type.elements):
            source_index = rest_index + offset
            source_value = self._load_tuple_match_element(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                tuple_addr, elem_type, source_index
            )
            dest_addr = self._tuple_elem_addr(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                alloc,
                elem_type,
                offset,
                "match_tuple_rest_elem_addr",
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=source_value),
                    rhs=MirOperand(kind="var", value=dest_addr),
                )
            )
        self._var_map[rest_case.bind_name] = alloc  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract

    def _bind_tuple_pattern_value(
        self: MatchPatternLoweringContext,
        tuple_addr: MirVar,
        tuple_type: HirTupleType,
        case: HirMatchCase,
    ) -> None:
        if not case.bind_name:
            return
        alloc = MirVar(name=f"%{case.bind_name}_addr", type=tuple_type)
        self._current_func.locals.append(alloc)  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )
        tuple_value = self._current_func.new_var("match_tuple_pattern_bind")  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
        tuple_value.type = tuple_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=tuple_value,
                lhs=MirOperand(kind="var", value=tuple_addr),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=tuple_value),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
        self._var_map[case.bind_name] = alloc  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract

    def _bind_class_pattern_values(
        self: MatchPatternLoweringContext,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> None:
        if case.bind_name:
            self._var_map[case.bind_name] = class_addr  # pyright: ignore[reportPrivateUsage]  # narrow match-pattern host contract
        for field_case in self._class_match_field_cases(case):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            field_type = self._class_match_field_type(class_type, field_case)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            field_addr = self._class_field_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                class_addr,
                class_type,
                required_pattern_field_name(field_case),
                field_type,
                "match_class_bind_field",
            )
            self._bind_match_subpattern_value(field_addr, field_type, field_case)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract

    def _bind_match_subpattern_value(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        value_type: HirType,
        subcase: HirMatchCase,
    ) -> None:
        value_type = self._canonical_type(value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if subcase.kind == "tuple":
            self._bind_tuple_subpattern_values(value_addr, value_type, subcase)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            return
        if subcase.kind == "class":
            self._bind_class_subpattern_values(value_addr, value_type, subcase)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            return
        if subcase.bind_name:
            bind_type = (
                value_type
                if subcase.kind in ("wildcard", "literal")
                else required_pattern_type(subcase)
            )
            self._bind_scalar_match_pattern_value(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                value_addr, bind_type, subcase.bind_name
            )

    def _bind_tuple_subpattern_values(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        value_type: HirType,
        subcase: HirMatchCase,
    ) -> None:
        tuple_type = self._tuple_match_case_type(value_type, subcase)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if tuple_type is None or not match_pattern_matches_arity(
            subcase,
            len(tuple_type.elements),
        ):
            return
        tuple_addr = self._tuple_match_subject_addr(value_addr, value_type, tuple_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        self._bind_tuple_pattern_value(tuple_addr, tuple_type, subcase)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        self._bind_tuple_pattern_values(tuple_addr, tuple_type, subcase)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract

    def _bind_class_subpattern_values(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        value_type: HirType,
        subcase: HirMatchCase,
    ) -> None:
        class_type = self._class_match_case_type(value_type, subcase)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if class_type is None:
            return
        class_addr = self._class_match_subject_addr(value_addr, value_type, class_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        self._bind_class_pattern_values(class_addr, class_type, subcase)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract

    def _bind_scalar_match_pattern_value(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        bind_type: HirType,
        bind_name: str,
    ) -> None:
        bind_type = self._canonical_type(bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        raw_value_type = cast(object, value_addr.type)
        if not isinstance(raw_value_type, HirType):
            raise TypeError("match binding address requires resolved HIR type metadata")
        value_type = self._canonical_type(raw_value_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if isinstance(value_type, HirVariantType) and not semantic_types_equal(
            value_type,
            bind_type,
        ):
            self._bind_variant_scalar_match_pattern_value(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                value_addr,
                value_type,
                bind_type,
                bind_name,
            )
            return
        if self._class_name_from_type(bind_type) is not None:  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            self._var_map[bind_name] = value_addr  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            return
        alloc = MirVar(name=f"%{bind_name}_addr", type=bind_type)
        self._current_func.locals.append(alloc)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )
        value = self._current_func.new_var("match_bind_value")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        value.type = bind_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=value,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=value),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
        self._var_map[bind_name] = alloc  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract

    def _bind_variant_scalar_match_pattern_value(
        self: MatchPatternLoweringContext,
        value_addr: MirVar,
        value_type: HirVariantType,
        bind_type: HirType,
        bind_name: str,
    ) -> None:
        member_index = self._variant_member_index(value_type, bind_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if member_index is None:
            raise TypeError(f"match binding type {bind_type} is not a variant member")
        member_type = self._canonical_type(value_type.members[member_index])  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if self._class_name_from_type(member_type) is not None:  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            member_addr = self._current_func.new_var("match_variant_bind_addr")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            member_addr.type = member_type
            member_addr.type_hint = self._class_name_from_type(member_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            member_metadata = VariantMemberMetadata(
                variant_type=value_type,
                member_index=member_index,
                member_type=member_type,
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                MirInstr(
                    opcode=Opcode.VARIANT_MEMBER_ADDR,
                    dest=member_addr,
                    lhs=MirOperand(kind="var", value=value_addr),
                    rhs=MirOperand(kind="const", value=member_metadata),
                )
            )
            self._var_map[bind_name] = member_addr  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            return
        variant_value = self._current_func.new_var("match_variant_bind_subject")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        variant_value.type = value_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=variant_value,
                lhs=MirOperand(kind="var", value=value_addr),
            )
        )
        bind_value = self._lower_match_binding_value_for_subject_type(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            value_type,
            variant_value,
            bind_type,
        )
        alloc = MirVar(name=f"%{bind_name}_addr", type=bind_type)
        self._current_func.locals.append(alloc)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=alloc)
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=bind_value),
                rhs=MirOperand(kind="var", value=alloc),
            )
        )
        self._var_map[bind_name] = alloc  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
