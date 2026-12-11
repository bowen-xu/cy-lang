"""The class_conditions responsibility slice for match pattern lowering."""

from __future__ import annotations

from typing import TYPE_CHECKING

__all__: list[str] = ["MatchPatternClassConditionsMixin"]

from cyc.hir.class_layout import class_base_field_offset
from cyc.hir.nodes import (
    HirCrefType,
    HirMatchCase,
    HirPrimitiveType,
    HirRefType,
    HirType,
    HirUnresolvedType,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_pattern_contract import (
    ClassBaseAddressMetadata,
    MatchPatternLoweringContext,
    VariantMemberMetadata,
    VariantTagMetadata,
    VrefExtractMetadata,
    VrefExtractTypeCheckMetadata,
    VrefTypeCheckMetadata,
    required_pattern_field_name,
    required_pattern_type,
)


class MatchPatternClassConditionsMixin:
    """Encapsulates the class_conditions stage for match patterns."""

    if TYPE_CHECKING:
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...  # pyright: ignore[reportUnusedParameter]  # Parameter name matches property setter contract

    def _lower_class_match_case_condition(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        class_type = self._class_match_case_type(subject_type, case)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if class_type is None:
            return self._const_bool_var(False, "match_class_shape")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if self._class_match_needs_vref_runtime_type_check(subject_type, class_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            return self._lower_vref_runtime_class_pattern_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                subject_slot,
                subject_type,
                class_type,
                case,
            )
        subject_addr = self._class_match_subject_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_slot, subject_type, class_type
        )
        condition = self._lower_class_pattern_condition(subject_addr, class_type, case)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        tag_condition = self._lower_class_match_variant_tag_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_slot,
            subject_type,
            class_type,
        )
        if tag_condition is not None:
            condition = self._and_bool_vars(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                condition, tag_condition, "match_class_tag_cond"
            )
        return condition

    def _class_match_case_type(
        self: MatchPatternLoweringContext,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> HirUnresolvedType | None:
        pattern_type = self._canonical_type(required_pattern_type(case))  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if (
            not isinstance(pattern_type, HirUnresolvedType)
            or pattern_type.name not in self._class_fields  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        ):
            return None
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if self._class_pattern_type_matches(subject_type, pattern_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            return pattern_type
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            inner_type = self._canonical_type(subject_type.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            if self._class_pattern_type_matches(inner_type, pattern_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                return pattern_type
        if isinstance(subject_type, HirVrefType):
            inner_type = self._canonical_type(subject_type.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            if self._class_pattern_type_matches(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                inner_type,
                pattern_type,
            ) or self._class_pattern_type_matches(pattern_type, inner_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                return pattern_type
        if isinstance(subject_type, HirVariantType):
            matches = self._class_variant_member_indexes(subject_type, pattern_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            if len(matches) > 1:
                raise TypeError(
                    "class match pattern on variant subject must match exactly one class member"
                )
            if matches:
                return pattern_type
        return None

    def _class_pattern_type_matches(
        self: MatchPatternLoweringContext,
        subject_type: HirType,
        pattern_type: HirType,
    ) -> bool:
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        return isinstance(subject_type, HirUnresolvedType) and self._type_matches(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_type,
            pattern_type,
        )

    def _class_variant_member_indexes(
        self: MatchPatternLoweringContext,
        subject_type: HirVariantType,
        class_type: HirUnresolvedType,
    ) -> list[int]:
        indexes: list[int] = []
        for index, member in enumerate(subject_type.members):
            if self._class_pattern_type_matches(member, class_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                indexes.append(index)
        return indexes

    def _class_match_subject_addr(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar:
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if isinstance(
            subject_type, HirUnresolvedType
        ) and self._class_pattern_type_matches(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_type,
            class_type,
        ):
            subject_slot.type = subject_type
            subject_slot.type_hint = subject_slot.type_hint or subject_type.name
            return self._adjust_class_pattern_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                subject_slot, subject_type, class_type
            )
        if isinstance(subject_type, (HirRefType, HirCrefType)):
            inner_type = self._canonical_type(subject_type.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            if not self._class_pattern_type_matches(inner_type, class_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                message = (
                    f"class match pattern type {class_type} is not compatible with"
                )
                raise TypeError(f"{message} {subject_type}")
            subject_addr = self._current_func.new_var("match_ref_class_subject")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_addr.type = class_type
            subject_addr.type_hint = class_type.name
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=subject_addr,
                    lhs=MirOperand(kind="var", value=subject_slot),
                )
            )
            return self._adjust_class_pattern_addr(subject_addr, inner_type, class_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if isinstance(subject_type, HirVrefType):
            inner_type = self._canonical_type(subject_type.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            if not (
                self._class_pattern_type_matches(inner_type, class_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                or self._class_pattern_type_matches(class_type, inner_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            ):
                message = (
                    f"class match pattern type {class_type} is not compatible with"
                )
                raise TypeError(f"{message} {subject_type}")
            subject_value = self._current_func.new_var("match_vref_class_value")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_value.type = subject_type
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=subject_value,
                    lhs=MirOperand(kind="var", value=subject_slot),
                )
            )
            subject_addr = self._current_func.new_var("match_vref_class_subject")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_addr.type = HirRefType(inner=class_type)
            subject_addr.type_hint = class_type.name
            extract_metadata = VrefExtractMetadata(
                extract_object=True,
                target_type=class_type,
                **self._vref_extract_type_check_meta(inner_type, class_type),  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                MirInstr(
                    opcode=Opcode.VREF_CALL,
                    dest=subject_addr,
                    lhs=MirOperand(kind="var", value=subject_value),
                    rhs=MirOperand(kind="const", value=extract_metadata),
                )
            )
            return subject_addr
        if isinstance(subject_type, HirVariantType):
            member_indexes = self._class_variant_member_indexes(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                subject_type, class_type
            )
            if not member_indexes:
                raise TypeError(
                    f"class match pattern type {class_type} is not a variant member"
                )
            if len(member_indexes) > 1:
                raise TypeError(
                    "class match pattern on variant subject must match exactly one class member"
                )
            member_index = member_indexes[0]
            member_type = self._canonical_type(subject_type.members[member_index])  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            member_addr = self._current_func.new_var("match_class_subject")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            member_addr.type = member_type
            member_addr.type_hint = self._class_name_from_type(member_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            member_metadata = VariantMemberMetadata(
                variant_type=subject_type,
                member_index=member_index,
                member_type=member_type,
            )
            self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                MirInstr(
                    opcode=Opcode.VARIANT_MEMBER_ADDR,
                    dest=member_addr,
                    lhs=MirOperand(kind="var", value=subject_slot),
                    rhs=MirOperand(kind="const", value=member_metadata),
                )
            )
            return self._adjust_class_pattern_addr(member_addr, member_type, class_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        return subject_slot

    def _adjust_class_pattern_addr(
        self: MatchPatternLoweringContext,
        class_addr: MirVar,
        actual_type: HirType,
        pattern_type: HirUnresolvedType,
    ) -> MirVar:
        actual_type = self._canonical_type(actual_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if not isinstance(actual_type, HirUnresolvedType):
            return class_addr
        if actual_type.name == pattern_type.name:
            class_addr.type = pattern_type
            class_addr.type_hint = class_addr.type_hint or pattern_type.name
            return class_addr
        actual_cls = self._classes.get(actual_type.name)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if actual_cls is None:
            return class_addr
        offset = class_base_field_offset(actual_cls, pattern_type.name, self._classes)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if offset is None or offset == 0:
            class_addr.type = pattern_type
            class_addr.type_hint = pattern_type.name
            return class_addr
        base_addr = self._current_func.new_var("match_base_class_subject")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        base_addr.type = pattern_type
        base_addr.type_hint = pattern_type.name
        address_metadata = ClassBaseAddressMetadata(
            actual_type=actual_type,
            target_type=pattern_type,
            field_offset=offset,
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.CLASS_BASE_ADDR,
                dest=base_addr,
                lhs=MirOperand(kind="var", value=class_addr),
                rhs=MirOperand(kind="const", value=address_metadata),
            )
        )
        return base_addr

    def _vref_extract_type_check_meta(
        self: MatchPatternLoweringContext,
        inner_type: HirType,
        class_type: HirUnresolvedType,
    ) -> VrefExtractTypeCheckMetadata:
        if self._class_pattern_type_matches(class_type, inner_type):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            return {"target_type_id": self._type_id(class_type)}  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        return {}

    def _class_match_needs_vref_runtime_type_check(
        self: MatchPatternLoweringContext,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> bool:
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if not isinstance(subject_type, HirVrefType):
            return False
        inner_type = self._canonical_type(subject_type.inner)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        return self._class_pattern_type_matches(class_type, inner_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract

    def _lower_class_match_vref_runtime_type_condition(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar:
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        subject_value = self._current_func.new_var("match_vref_type_subject")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        subject_value.type = subject_type
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        type_match = self._current_func.new_var("match_vref_type")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        type_match.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        check_metadata = VrefTypeCheckMetadata(
            check_type_id=self._type_id(class_type),  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.VREF_CALL,
                dest=type_match,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(kind="const", value=check_metadata),
            )
        )
        return type_match

    def _lower_vref_runtime_class_pattern_condition(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar:
        result_slot = self._current_func.new_var("match_vref_class_result")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        result_slot.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(opcode=Opcode.ALLOCA, dest=result_slot)
        )
        false_value = self._const_bool_var(False, "match_vref_class_false")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=false_value),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )

        type_condition = self._lower_class_match_vref_runtime_type_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_slot,
            subject_type,
            class_type,
        )
        current = self._current_block  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        type_block = self._current_func.new_block("match_vref_class_type_ok")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        done_block = self._current_func.new_block("match_vref_class_done")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        current.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=self._ensure_i1(type_condition)),  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            rhs=MirOperand(kind="const", value=(type_block.label, done_block.label)),
        )

        self._current_block = type_block  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        subject_addr = self._class_match_subject_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_slot, subject_type, class_type
        )
        field_condition = self._lower_class_pattern_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            subject_addr, class_type, case
        )
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=field_condition),
                rhs=MirOperand(kind="var", value=result_slot),
            )
        )
        self._current_block.terminator = MirInstr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=done_block.label),
        )

        self._current_block = done_block  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        result = self._current_func.new_var("match_vref_class_cond")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        result.type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=result,
                lhs=MirOperand(kind="var", value=result_slot),
            )
        )
        return result

    def _lower_class_match_variant_tag_condition(
        self: MatchPatternLoweringContext,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar | None:
        subject_type = self._canonical_type(subject_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if not isinstance(subject_type, HirVariantType):
            return None
        indexes = self._class_variant_member_indexes(subject_type, class_type)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        if not indexes:
            return self._const_bool_var(False, "match_class_tag")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        subject_value = self._current_func.new_var("match_class_tag_subject")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        subject_value.type = subject_type
        self._copy_callable_storage_abi(subject_value, subject_slot)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=subject_slot),
            )
        )
        tag_var = self._current_func.new_var("match_class_tag")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        tag_var.type = HirPrimitiveType(kind=PrimitiveKind.INT64)
        tag_metadata = VariantTagMetadata(variant_type=subject_type)
        self._current_block.instructions.append(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            MirInstr(
                opcode=Opcode.VARIANT_TAG,
                dest=tag_var,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(kind="const", value=tag_metadata),
            )
        )
        return self._combine_variant_tag_matches(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            tag_var,
            indexes,
            HirPrimitiveType(kind=PrimitiveKind.BOOL),
        )

    def _lower_class_pattern_condition(
        self: MatchPatternLoweringContext,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar:
        condition = self._const_bool_var(True, "match_class_init")  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
        for field_case in self._class_match_field_cases(case):  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            field_type = self._class_match_field_type(class_type, field_case)  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
            field_addr = self._class_field_addr(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                class_addr,
                class_type,
                required_pattern_field_name(field_case),
                field_type,
                "match_class_field_addr",
            )
            field_condition = self._lower_match_subpattern_condition(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                field_addr,
                field_type,
                field_case,
            )
            condition = self._and_bool_vars(  # pyright: ignore[reportPrivateUsage]  # Narrow match-pattern host contract
                condition, field_condition, "match_class_cond"
            )
        return condition
