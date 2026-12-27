"""MIR lowering helpers for structured control flow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast, override

from cyc.hir.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.match_narrowing import match_narrowing_key
from cyc.hir.nodes import (
    HirBinOp,
    HirExpression,
    HirIf,
    HirIsinstance,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirStatement,
    HirTupleType,
    HirType,
    HirUnaryOp,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirWhile,
)
from cyc.mir.cleanup_contract import CleanupLoweringContext
from cyc.mir.control_flow_static_conditions import (
    ControlFlowStaticConditionHost,
    predeclared_variant_union_decls,
    static_condition_bool,
    static_isinstance_bool,
    static_type_matches_isinstance,
)
from cyc.mir.ir import MirBasicBlock, MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.match_binding_lowering import MatchBindingLoweringMixin
from cyc.mir.match_control_flow import MatchLoweringMixin
from cyc.mir.match_control_flow_host import MatchControlFlowHost
from cyc.mir.match_pattern_contract import VrefExtractTypeCheckMetadata
from cyc.mir.match_pattern_lowering import MatchPatternLoweringMixin
from cyc.mir.match_variant_subset import MatchVariantSubsetLoweringMixin

__all__: list[str] = ["ControlFlowLoweringMixin", "ControlFlowLoweringOrchestrator"]


def _end_what_a_loop_exit_leaves(host: MatchControlFlowHost) -> bool:
    """End what a ``break`` or ``continue`` leaves beyond its own loop.

    A loop exit that leaves a ``finally`` body running for an exception ends that exception
    and runs the ``finally`` bodies around it. One that leaves a loop of the body itself
    leaves nothing: the body goes on and its exception stays pending. Either leaves an
    ``except`` handler only when that handler lies inside the loop, and its exception
    ends too; a loop of the handler body itself leaves the handler caught. Returns
    whether the block the statement is lowered in is still open.
    """

    if not host._loop_leaves_pending_finally_body(len(host._loop_stack)):
        return True
    host._emit_finally_override_exception_cleanup()
    host._emit_zero_cost_finally_override_exception_cleanup()
    if host._current_block.terminator is not None:
        return False
    host._emit_active_finally_bodies()
    if host._current_block.terminator is not None:
        return False
    host._emit_zero_cost_end_catch_left_by_a_loop_exit(len(host._loop_stack))
    return True


@dataclass(slots=True)
class ControlFlowLoweringOrchestrator:
    """Own structured control-flow entry points while keeping core logic in responsibility-specific fragments."""

    host: MatchControlFlowHost

    def ensure_i1(self, value: MirVar) -> MirVar:
        """Narrow a condition value to i1."""

        return ControlFlowLoweringMixin._ensure_i1(  # pyright: ignore[reportPrivateUsage]  # invoke fragment core via narrow host contract
            self.host, value
        )

    def lower_if_body(
        self, body: list[HirStatement]
    ) -> None:
        """Lower a scoped if body."""

        ControlFlowLoweringMixin._lower_if_body(  # pyright: ignore[reportPrivateUsage]  # invoke fragment core via narrow host contract
            self.host, body
        )

    def push_if_condition_narrowings(
        self,
        conditions: list[HirExpression],
        *,
        truthy: bool,
    ) -> None:
        """Push false-branch narrowing for an if condition."""

        ControlFlowLoweringMixin._push_if_condition_narrowings(  # pyright: ignore[reportPrivateUsage]  # invoke fragment core via narrow host contract
            self.host, conditions, truthy=truthy
        )

    def push_if_isinstance_narrowing(
        self,
        condition: HirExpression,
        *,
        truthy: bool,
    ) -> None:
        """Push a single isinstance narrowing."""

        ControlFlowLoweringMixin._push_if_isinstance_narrowing(  # pyright: ignore[reportPrivateUsage]  # invoke fragment core via narrow host contract
            self.host, condition, truthy=truthy
        )

    def if_isinstance_narrowing(
        self,
        condition: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, MirVar | None] | None:
        """Compute narrowing for a single isinstance condition."""

        return ControlFlowLoweringMixin._if_isinstance_narrowing(  # pyright: ignore[reportPrivateUsage]  # invoke fragment core via narrow host contract
            self.host, condition, truthy=truthy
        )

    def lower_if_isinstance_narrowed_var(
        self,
        condition: HirIsinstance,
        *,
        truthy: bool,
    ) -> MirVar | None:
        """Lower variant narrowing bindings in an isinstance branch."""

        return ControlFlowLoweringMixin._lower_if_isinstance_narrowed_var(  # pyright: ignore[reportPrivateUsage]  # invoke fragment core via narrow host contract
            self.host, condition, truthy=truthy
        )

    def lower_variant_subset_binding_value(
        self,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
    ) -> MirVar:
        """Lower a variant subset binding value."""

        return MatchVariantSubsetLoweringMixin._lower_variant_subset_binding_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # invoke fragment core via narrow match-variant host contract
            self.host, subject_type, subject_value, bind_type
        )

    def emit_variant_subset_binding_case(
        self,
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
        """Emit a variant subset binding case."""

        MatchVariantSubsetLoweringMixin._emit_variant_subset_binding_case(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment kernel via narrow match-variant host contract
            self.host,
            subject_type=subject_type,
            subject_value=subject_value,
            bind_type=bind_type,
            merge_block=merge_block,
            result_slot=result_slot,
            source_index=source_index,
            target_index=target_index,
            member_type=member_type,
        )

    def lower_match_binding_subject_addr(
        self, subject_slot: MirVar, bind_type: HirType, case: HirMatchCase
    ) -> MirVar | None:
        """Try to reuse the match subject as the binding address."""

        return MatchBindingLoweringMixin._lower_match_binding_subject_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Call fragment kernel via narrow match-binding host contract
            self.host, subject_slot, bind_type, case
        )

    def lower_match_binding_addr(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        bind_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        """Try to obtain the variant/class match member address."""

        return MatchBindingLoweringMixin._lower_match_binding_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Call fragment kernel via narrow match-binding host contract
            self.host, stmt, subject_slot, bind_type, case
        )

    def lower_match_binding_value(
        self, stmt: HirMatch, subject_value: MirVar, bind_type: HirType
    ) -> MirVar:
        """Convert the match subject value to the binding type."""

        return MatchBindingLoweringMixin._lower_match_binding_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Call fragment kernel via narrow match-binding host contract
            self.host, stmt, subject_value, bind_type
        )

    def lower_match_binding_value_for_subject_type(
        self, subject_type: HirType, subject_value: MirVar, bind_type: HirType
    ) -> MirVar:
        """Convert the match binding value according to the resolved subject type."""

        return MatchBindingLoweringMixin._lower_match_binding_value_for_subject_type(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Call fragment kernel via narrow match-binding host contract
            self.host, subject_type, subject_value, bind_type
        )

    def match_binding_callable_storage_metadata(
        self, bind_type: HirType
    ) -> dict[str, object]:
        """Return callable storage metadata for the match binding."""

        return MatchBindingLoweringMixin._match_binding_callable_storage_metadata(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Call fragment kernel via narrow match-binding host contract
            self.host, bind_type
        )

    def mark_match_binding_clean_callable_value(
        self, var: MirVar, bind_type: HirType
    ) -> None:
        """Mark the callable value produced by the match binding as clean storage."""

        MatchBindingLoweringMixin._mark_match_binding_clean_callable_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment kernel via narrow match-binding host contract
            self.host, var, bind_type
        )

    def lower_static_condition_effects(self, expression: HirExpression) -> None:
        """Lower expression side effects that must still execute in a static condition."""

        ControlFlowLoweringMixin._lower_static_condition_effects(  # pyright: ignore[reportPrivateUsage]  # Call fragment kernel via narrow host contract
            self.host, expression
        )

    def preallocate_variant_union_locals(self, statement: HirStatement) -> None:
        """Preallocate a variant union local slot."""

        ControlFlowLoweringMixin._preallocate_variant_union_locals(  # pyright: ignore[reportPrivateUsage]  # Call fragment kernel via narrow host contract
            self.host, statement
        )

    def preallocate_type_object_union_locals(self, statement: HirStatement) -> None:
        """Preallocate a type-object union local slot."""

        ControlFlowLoweringMixin._preallocate_type_object_union_locals(  # pyright: ignore[reportPrivateUsage]  # Call fragment kernel via narrow host contract
            self.host, statement
        )

    def lower_static_true_while(self, statement: HirWhile) -> None:
        """Lower a statically true while loop."""

        ControlFlowLoweringMixin._lower_static_true_while(  # pyright: ignore[reportPrivateUsage]  # Call fragment kernel via narrow host contract
            self.host, statement
        )

    def static_condition_bool(self, expression: HirExpression) -> bool | None:
        """Query the static condition value."""

        return ControlFlowLoweringMixin._static_condition_bool(  # pyright: ignore[reportPrivateUsage]  # Call fragment kernel via narrow host contract
            self.host, expression
        )

    def static_isinstance_bool(self, expression: HirExpression) -> bool | None:
        """Query the static isinstance condition value."""

        return ControlFlowLoweringMixin._static_isinstance_bool(  # pyright: ignore[reportPrivateUsage]  # Call fragment kernel via narrow host contract
            self.host, expression
        )

    def static_type_matches_isinstance(
        self,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None:
        """Query whether two types satisfy a static isinstance check."""

        return ControlFlowLoweringMixin._static_type_matches_isinstance(  # pyright: ignore[reportPrivateUsage]  # Call fragment kernel via narrow host contract
            self.host, subject_type, target_type
        )

    def lower_if(self, stmt: HirIf) -> None:
        """Lower if/elif/else while preserving original narrowing and cleanup semantics."""

        ControlFlowLoweringMixin.lower_if(self.host, stmt)

    def lower_match(self, stmt: HirMatch) -> None:
        """Lower match/case while preserving pattern binding and guard CFG semantics."""

        ControlFlowLoweringMixin.lower_match(self.host, stmt)

    def lower_match_subject_slot(
        self, stmt: HirMatch
    ) -> tuple[MirVar, HirType]:
        """Set up narrowing and a storage slot for the match subject."""

        return MatchLoweringMixin._lower_match_subject_slot(  # pyright: ignore[reportPrivateUsage]  # Call subject-slot fragment via match host contract
            self.host, stmt
        )

    def match_case_is_statically_unreachable(
        self, subject_type: HirType, case: HirMatchCase
    ) -> bool:
        """Determine whether a match case is statically unreachable due to tuple shape."""

        return MatchLoweringMixin._match_case_is_statically_unreachable(  # pyright: ignore[reportPrivateUsage]  # Call fragment via match host contract
            self.host, subject_type, case
        )

    def lower_match_case_body(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        subject_slot: MirVar,
        subject_type: HirType,
        *,
        bind_patterns: bool = True,
    ) -> None:
        """Lower a match case's bindings, body, and scope cleanup."""

        MatchLoweringMixin._lower_match_case_body(  # pyright: ignore[reportPrivateUsage]  # Call fragment via match host contract
            self.host,
            stmt,
            case,
            subject_slot,
            subject_type,
            bind_patterns=bind_patterns,
        )

    def preallocate_match_binding_locals(self, stmt: HirMatch) -> None:
        """Preallocate function-scoped entry slots for match pattern bindings."""

        MatchBindingLoweringMixin._preallocate_match_binding_locals(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment core via narrow match-binding host contract
            self.host, stmt
        )

    def commit_match_binding_value(
        self,
        bind_name: str,
        bind_type: HirType,
        value: MirVar,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Store a match pattern binding value into its function-scoped slot."""

        MatchBindingLoweringMixin._commit_match_binding_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment core via narrow match-binding host contract
            self.host, bind_name, bind_type, value, bind_decl=bind_decl
        )

    def commit_match_binding_from_addr(
        self,
        bind_name: str,
        bind_type: HirType,
        value_addr: MirVar,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Load a match pattern binding from an address and commit an owned copy."""

        MatchBindingLoweringMixin._commit_match_binding_from_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment core via narrow match-binding host contract
            self.host, bind_name, bind_type, value_addr, bind_decl=bind_decl
        )

    def match_case_narrowed_subject_name(self, case: HirMatchCase) -> str | None:
        """Return the narrowing binding name for a match case."""

        return MatchLoweringMixin._match_case_narrowed_subject_name(  # pyright: ignore[reportPrivateUsage]  # Call fragment via match host contract
            self.host, case
        )

    def match_pattern_bind_names(self, case: HirMatchCase) -> list[str]:
        """Collect binding names from a match pattern."""

        return MatchLoweringMixin._match_pattern_bind_names(  # pyright: ignore[reportPrivateUsage]  # Call fragment via match host contract
            self.host, case
        )

    def push_match_case_narrowing(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        narrowed_var: MirVar | None,
    ) -> None:
        """Push subject narrowing for a match case."""

        MatchLoweringMixin._push_match_case_narrowing(  # pyright: ignore[reportPrivateUsage]  # Invoke fragment via match host contract
            self.host, stmt, case, narrowed_var
        )

    def lower_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower the pattern condition of a match case."""

        return MatchLoweringMixin._lower_match_case_condition(  # pyright: ignore[reportPrivateUsage]  # Invoke fragment via match host contract
            self.host, subject_slot, subject_type, case
        )

    def lower_literal_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        subject_expr: HirNameRef,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a literal match case condition."""

        return MatchLoweringMixin._lower_literal_match_case_condition(  # pyright: ignore[reportPrivateUsage]  # Invoke fragment via match host contract
            self.host, subject_slot, subject_type, subject_expr, case
        )

    def lower_literal_pattern_condition(
        self,
        value_addr: MirVar,
        value_type: HirType,
        literal_expr: HirExpression,
        subject_expr: HirNameRef | None = None,
    ) -> MirVar:
        """Lower the comparison condition for a literal pattern."""

        return MatchLoweringMixin._lower_literal_pattern_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment via match-pattern host contract
            self.host,
            value_addr,
            value_type,
            literal_expr,
            subject_expr=subject_expr,
        )

    def lower_tuple_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a tuple match case condition."""

        return MatchLoweringMixin._lower_tuple_match_case_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment via match-pattern host contract
            self.host, subject_slot, subject_type, case
        )

    def lower_class_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a class match case condition."""

        return MatchLoweringMixin._lower_class_match_case_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment via match-pattern host contract
            self.host, subject_slot, subject_type, case
        )

    def tuple_match_case_type(
        self, subject_type: HirType, case: HirMatchCase
    ) -> HirTupleType | None:
        """Resolve the subject type of a tuple match pattern."""

        return MatchPatternLoweringMixin._tuple_match_case_type(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_type, case
        )

    def tuple_match_subject_addr(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar:
        """Get the address of a tuple match subject."""

        return MatchPatternLoweringMixin._tuple_match_subject_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_slot, subject_type, tuple_type
        )

    def class_match_case_type(
        self, subject_type: HirType, case: HirMatchCase
    ) -> HirUnresolvedType | None:
        """Resolve the subject type of a class match pattern."""

        return MatchPatternLoweringMixin._class_match_case_type(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_type, case
        )

    def class_match_subject_addr(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar:
        """Get the address of a class match subject."""

        return MatchPatternLoweringMixin._class_match_subject_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_slot, subject_type, class_type
        )

    def class_pattern_type_matches(
        self, subject_type: HirType, pattern_type: HirType
    ) -> bool:
        """Determine whether the class pattern type matches."""

        return MatchPatternLoweringMixin._class_pattern_type_matches(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_type, pattern_type
        )

    def class_variant_member_indexes(
        self, subject_type: HirVariantType, class_type: HirUnresolvedType
    ) -> list[int]:
        """Return the member index in the variant matching the class pattern."""

        return MatchPatternLoweringMixin._class_variant_member_indexes(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_type, class_type
        )

    def adjust_class_pattern_addr(
        self,
        class_addr: MirVar,
        actual_type: HirType,
        pattern_type: HirUnresolvedType,
    ) -> MirVar:
        """Adjust the base class address for an inherited class pattern."""

        return MatchPatternLoweringMixin._adjust_class_pattern_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, class_addr, actual_type, pattern_type
        )

    def vref_extract_type_check_meta(
        self, inner_type: HirType, class_type: HirUnresolvedType
    ) -> VrefExtractTypeCheckMetadata:
        """Return extraction check metadata for a vref class pattern."""

        return MatchPatternLoweringMixin._vref_extract_type_check_meta(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, inner_type, class_type
        )

    def class_match_needs_vref_runtime_type_check(
        self, subject_type: HirType, class_type: HirUnresolvedType
    ) -> bool:
        """Determine whether a class match requires a vref runtime type check."""

        return MatchPatternLoweringMixin._class_match_needs_vref_runtime_type_check(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_type, class_type
        )

    def lower_class_match_vref_runtime_type_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar:
        """Lower the runtime type check for a vref class pattern."""

        return MatchPatternLoweringMixin._lower_class_match_vref_runtime_type_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_slot, subject_type, class_type
        )

    def lower_vref_runtime_class_pattern_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower the compound condition for a vref class pattern."""

        return MatchPatternLoweringMixin._lower_vref_runtime_class_pattern_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_slot, subject_type, class_type, case
        )

    def lower_class_match_variant_tag_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar | None:
        """Lower a class variant tag condition."""

        return MatchPatternLoweringMixin._lower_class_match_variant_tag_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_slot, subject_type, class_type
        )

    def lower_class_pattern_condition(
        self,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar:
        """Lower a class pattern field condition."""

        return MatchPatternLoweringMixin._lower_class_pattern_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, class_addr, class_type, case
        )

    def class_match_field_type(
        self, class_type: HirUnresolvedType, field_case: HirMatchCase
    ) -> HirType:
        """Resolve a class pattern field type."""

        return MatchPatternLoweringMixin._class_match_field_type(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, class_type, field_case
        )

    def class_match_field_cases(self, case: HirMatchCase) -> list[HirMatchCase]:
        """Collect and validate class pattern fields."""

        return MatchPatternLoweringMixin._class_match_field_cases(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, case
        )

    def class_field_addr(
        self,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        field_name: str,
        field_type: HirType,
        prefix: str,
    ) -> MirVar:
        """Get the address of a class pattern field."""

        return MatchPatternLoweringMixin._class_field_addr(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, class_addr, class_type, field_name, field_type, prefix
        )

    def lower_match_subpattern_condition(
        self,
        value_addr: MirVar,
        value_type: HirType,
        subcase: HirMatchCase,
    ) -> MirVar:
        """Lower a recursive match subpattern condition."""

        return MatchPatternLoweringMixin._lower_match_subpattern_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, value_addr, value_type, subcase
        )

    def lower_type_subpattern_condition(
        self, value_addr: MirVar, value_type: HirType, pattern_type: HirType
    ) -> MirVar:
        """Lower a type subpattern condition."""

        return MatchPatternLoweringMixin._lower_type_subpattern_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, value_addr, value_type, pattern_type
        )

    def bind_tuple_pattern_values(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """Bind field values of a tuple pattern."""

        MatchPatternLoweringMixin._bind_tuple_pattern_values(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, tuple_addr, tuple_type, case
        )

    def bind_tuple_rest_pattern_value(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """Bind a tuple rest pattern."""

        MatchPatternLoweringMixin._bind_tuple_rest_pattern_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, tuple_addr, tuple_type, case
        )

    def bind_tuple_pattern_value(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None:
        """Bind the tuple pattern itself."""

        MatchPatternLoweringMixin._bind_tuple_pattern_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, tuple_addr, tuple_type, case
        )

    def bind_class_pattern_values(
        self, class_addr: MirVar, class_type: HirUnresolvedType, case: HirMatchCase
    ) -> None:
        """Bind field values of a class pattern."""

        MatchPatternLoweringMixin._bind_class_pattern_values(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, class_addr, class_type, case
        )

    def bind_match_subpattern_value(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """Bind a recursive match subpattern value."""

        MatchPatternLoweringMixin._bind_match_subpattern_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, value_addr, value_type, subcase
        )

    def bind_tuple_subpattern_values(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """Bind a tuple subpattern value."""

        MatchPatternLoweringMixin._bind_tuple_subpattern_values(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, value_addr, value_type, subcase
        )

    def bind_class_subpattern_values(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None:
        """Bind a class subpattern value."""

        MatchPatternLoweringMixin._bind_class_subpattern_values(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, value_addr, value_type, subcase
        )

    def bind_scalar_match_pattern_value(
        self,
        value_addr: MirVar,
        bind_type: HirType,
        bind_name: str,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Bind a scalar match pattern value."""

        MatchPatternLoweringMixin._bind_scalar_match_pattern_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, value_addr, bind_type, bind_name, bind_decl=bind_decl
        )

    def bind_variant_scalar_match_pattern_value(
        self,
        value_addr: MirVar,
        value_type: HirVariantType,
        bind_type: HirType,
        bind_name: str,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None:
        """Bind a variant scalar match pattern value."""

        MatchPatternLoweringMixin._bind_variant_scalar_match_pattern_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host,
            value_addr,
            value_type,
            bind_type,
            bind_name,
            bind_decl=bind_decl,
        )

    def load_tuple_match_element(
        self, tuple_addr: MirVar, elem_type: HirType, index: int
    ) -> MirVar:
        """Load a tuple pattern element value."""

        return MatchPatternLoweringMixin._load_tuple_match_element(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, tuple_addr, elem_type, index
        )

    def lower_tuple_pattern_condition(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> MirVar:
        """Lower a tuple pattern field condition."""

        return MatchPatternLoweringMixin._lower_tuple_pattern_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, tuple_addr, tuple_type, case
        )

    def lower_tuple_match_variant_tag_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar | None:
        """Lower a tuple variant tag condition."""

        return MatchPatternLoweringMixin._lower_tuple_match_variant_tag_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_slot, subject_type, tuple_type
        )

    def lower_tuple_match_element_condition(
        self,
        tuple_addr: MirVar,
        elem_type: HirType,
        index: int,
        element_case: HirMatchCase,
    ) -> MirVar:
        """Lower a single-element tuple condition."""

        return MatchPatternLoweringMixin._lower_tuple_match_element_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, tuple_addr, elem_type, index, element_case
        )

    def lower_variant_literal_pattern_condition(
        self,
        value_addr: MirVar,
        variant_type: HirVariantType,
        literal_expr: HirExpression,
        literal_type: HirType,
    ) -> MirVar:
        """Lower a variant literal pattern condition."""

        return MatchPatternLoweringMixin._lower_variant_literal_pattern_condition(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, value_addr, variant_type, literal_expr, literal_type
        )

    def literal_match_variant_member_indexes(
        self, subject_type: HirVariantType, literal_type: HirType
    ) -> list[int]:
        """Return the variant member index matching the literal."""

        return MatchPatternLoweringMixin._literal_match_variant_member_indexes(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment kernel via narrow match-pattern host contract
            self.host, subject_type, literal_type
        )

    def bind_match_case_narrowed_subject(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None:
        """Build the narrowed subject for a match case."""

        return MatchLoweringMixin._bind_match_case_narrowed_subject(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType, reportUnknownVariableType]  # Invoke fragment via match-binding host contract
            self.host, stmt, subject_slot, subject_type, case
        )

    def bind_match_case_value(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """Bind the explicit value of a match case."""

        MatchLoweringMixin._bind_match_case_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment via match-binding host contract
            self.host, stmt, subject_slot, subject_type, case
        )

    def bind_tuple_match_case_values(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """Bind subvalues of a tuple pattern."""

        MatchLoweringMixin._bind_tuple_match_case_values(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment via match-pattern host contract
            self.host, subject_slot, subject_type, case
        )

    def bind_class_match_case_values(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """Bind field values of a class pattern."""

        MatchLoweringMixin._bind_class_match_case_values(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment via match-pattern host contract
            self.host, subject_slot, subject_type, case
        )

    def bind_match_tuple_case_value(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None:
        """Bind the whole value of a tuple match case."""

        MatchBindingLoweringMixin._bind_match_tuple_case_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment core via narrow match-binding host contract
            self.host, stmt, subject_slot, subject_type, case
        )

    def bind_match_class_case_value(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> None:
        """Bind the whole value of a class match case."""

        MatchBindingLoweringMixin._bind_match_class_case_value(  # pyright: ignore[reportAttributeAccessIssue, reportPrivateUsage, reportUnknownMemberType]  # Call fragment core via narrow match-binding host contract
            self.host, subject_slot, subject_type, case
        )

    def lower_while(self, stmt: HirWhile) -> None:
        """Lower a while loop while preserving static condition optimization."""

        ControlFlowLoweringMixin.lower_while(self.host, stmt)

    def lower_break(self) -> None:
        """Lower break while maintaining finally/catch cleanup boundaries via the host."""

        ControlFlowLoweringMixin.lower_break(self.host)

    def lower_continue(self) -> None:
        """Lower continue while maintaining finally/catch cleanup boundaries via the host."""

        ControlFlowLoweringMixin.lower_continue(self.host)


class ControlFlowLoweringMixin(MatchLoweringMixin):
    """Lower if/elif/else, while, and loop control statements."""

    def lower_if(self: MatchControlFlowHost, stmt: HirIf) -> None:
        """Lower if/elif/else via the public responsibility entry point."""

        ControlFlowLoweringMixin._lower_if(self, stmt)

    def lower_match(self: MatchControlFlowHost, stmt: HirMatch) -> None:
        """Lower match/case via the public responsibility entry point."""

        MatchLoweringMixin._lower_match(self, stmt)

    def lower_while(self: MatchControlFlowHost, stmt: HirWhile) -> None:
        """Lower while via the public responsibility entry point."""

        ControlFlowLoweringMixin._lower_while(self, stmt)

    def lower_break(self: MatchControlFlowHost) -> None:
        """Lower break via the public responsibility entry point."""

        ControlFlowLoweringMixin._lower_break(self)

    def lower_continue(self: MatchControlFlowHost) -> None:
        """Lower continue via the public responsibility entry point."""

        ControlFlowLoweringMixin._lower_continue(self)

    if TYPE_CHECKING:

        @property
        @override
        def _current_block(self) -> MirBasicBlock: ...

        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...

    @override
    def _ensure_i1(self: MatchControlFlowHost, val: MirVar) -> MirVar:
        """Ensure a value is i1 by comparing with 0."""
        mf = self._current_func
        cmp_v = mf.new_var("cmp")
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.CMP_NE,
                dest=cmp_v,
                lhs=MirOperand(kind="var", value=val),
                rhs=MirOperand(kind="const", value=0),
            )
        )
        return cmp_v

    @override
    def _lower_if(self: MatchControlFlowHost, stmt: HirIf) -> None:
        mf = self._current_func
        self._preallocate_variant_union_locals(stmt)
        merge_block = None

        def ensure_merge_block() -> MirBasicBlock:
            nonlocal merge_block
            if merge_block is None:
                merge_block = mf.new_block("merge")
            return merge_block

        def branch_to_merge() -> None:
            if self._current_block.terminator is None:
                self._current_block.terminator = MirInstr(
                    opcode=Opcode.BR,
                    lhs=MirOperand(kind="const", value=ensure_merge_block().label),
                )

        branch_specs = [(stmt.cond, stmt.then_body), *stmt.elif_clauses]
        static_branch_selected = False
        failed_conditions: list[HirExpression] = []
        for i, (cond, body) in enumerate(branch_specs):
            if self._current_block.terminator is not None:
                break

            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            cond_value = self._static_condition_bool(cond)
            del self._match_narrowing_stack[narrowing_len:]
            if cond_value is not None:
                self._lower_static_condition_effects(cond)
                if self._current_block.terminator is not None:
                    break
                if cond_value is False:
                    failed_conditions.append(cond)
                    continue
                narrowing_len = len(self._match_narrowing_stack)
                self._push_if_condition_narrowings(failed_conditions, truthy=False)
                self._push_if_isinstance_narrowing(cond, truthy=True)
                try:
                    self._lower_if_body(body)
                finally:
                    del self._match_narrowing_stack[narrowing_len:]
                if merge_block is not None:
                    branch_to_merge()
                static_branch_selected = True
                break

            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            cond_val, _ = self._lower_expr(cond)
            del self._match_narrowing_stack[narrowing_len:]
            cond_i1 = self._ensure_i1(cond_val)
            then_block = mf.new_block("then" if i == 0 else f"elif{i - 1}_body")
            if i + 1 < len(branch_specs):
                next_block = mf.new_block(f"elif{i}")
            elif stmt.else_body:
                next_block = mf.new_block("else")
            else:
                next_block = ensure_merge_block()
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR_COND,
                lhs=MirOperand(kind="var", value=cond_i1),
                rhs=MirOperand(
                    kind="const", value=(then_block.label, next_block.label)
                ),
            )

            self._current_block = then_block
            narrowing_len = len(self._match_narrowing_stack)
            self._push_if_condition_narrowings(failed_conditions, truthy=False)
            self._push_if_isinstance_narrowing(cond, truthy=True)
            try:
                self._lower_if_body(body)
            finally:
                del self._match_narrowing_stack[narrowing_len:]
            branch_to_merge()
            self._current_block = next_block
            failed_conditions.append(cond)

        if self._current_block.terminator is None and not static_branch_selected:
            if stmt.else_body:
                narrowing_len = len(self._match_narrowing_stack)
                self._push_if_condition_narrowings(failed_conditions, truthy=False)
                try:
                    self._lower_if_body(stmt.else_body)
                finally:
                    del self._match_narrowing_stack[narrowing_len:]
            if merge_block is not None and self._current_block is not merge_block:
                branch_to_merge()
        if merge_block is not None:
            self._current_block = merge_block

    @override
    def _lower_if_body(
        self: MatchControlFlowHost,
        body: list[HirStatement],
    ) -> None:
        self._enter_scope()
        for s in body:
            self._lower_stmt(s)
            if self._current_block.terminator is not None:
                break
        self._leave_scope()

    @override
    def _push_if_condition_narrowings(
        self: MatchControlFlowHost,
        conditions: list[HirExpression],
        *,
        truthy: bool,
    ) -> None:
        for cond in conditions:
            self._push_if_isinstance_narrowing(cond, truthy=truthy)

    @override
    def _push_if_isinstance_narrowing(
        self: MatchControlFlowHost,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> None:
        self._match_narrowing_stack.append(
            self._if_isinstance_narrowing(cond, truthy=truthy) or {}
        )

    @override
    def _if_isinstance_narrowing(
        self: MatchControlFlowHost,
        cond: HirExpression,
        *,
        truthy: bool,
    ) -> dict[str, MirVar | None] | None:
        if isinstance(cond, HirUnaryOp) and cond.op == "not":
            return self._if_isinstance_narrowing(cond.operand, truthy=not truthy)
        if not isinstance(cond, HirIsinstance):
            return None
        key = match_narrowing_key(cond.expr)
        if key is None:
            return None
        narrowed_var = self._lower_if_isinstance_narrowed_var(cond, truthy=truthy)
        if narrowed_var is None:
            return None
        return {key: narrowed_var}

    @override
    def _lower_if_isinstance_narrowed_var(
        self: MatchControlFlowHost, cond: HirIsinstance, *, truthy: bool
    ) -> MirVar | None:
        source_slot = self._match_narrowed_expr_var(cond.expr)
        source_type = (
            cast(HirType | None, source_slot.type) if source_slot is not None else None
        )
        subject_type = self._canonical_type(
            source_type or cond.expr.resolved_type
        )
        target_type = self._canonical_type(cond.type)
        if not isinstance(subject_type, HirVariantType):
            return None
        if target_type is None:
            return None
        matching_indexes = set(self._variant_member_indexes(subject_type, target_type))
        if not matching_indexes or len(matching_indexes) == len(subject_type.members):
            return None
        selected_indexes = [
            index
            for index in range(len(subject_type.members))
            if (index in matching_indexes) is truthy
        ]
        if not selected_indexes or len(selected_indexes) == len(subject_type.members):
            return None
        if source_slot is None:
            if not self._is_lowerable_lvalue_expr(cond.expr):
                return None
            source_slot = self._lower_lvalue_addr(cond.expr)
        if len(selected_indexes) > 1:
            subject_value = self._current_func.new_var("if_isinstance_subject")
            subject_value.type = subject_type
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.LOAD,
                    dest=subject_value,
                    lhs=MirOperand(kind="var", value=source_slot),
                )
            )
            narrowed_members: list[HirType] = []
            for index in selected_indexes:
                narrowed_member = self._canonical_type(subject_type.members[index])
                if narrowed_member is None:
                    return None
                narrowed_members.append(narrowed_member)
            narrowed_type = HirVariantType(members=narrowed_members)
            narrowed_value = self._lower_variant_subset_binding_value(
                subject_type, subject_value, narrowed_type
            )
            narrowed_slot = self._current_func.new_var("if_isinstance_bind_addr")
            narrowed_slot.type = narrowed_type
            self._mark_clean_callable_storage_abi(narrowed_slot, narrowed_type)
            self._current_block.instructions.append(
                MirInstr(opcode=Opcode.ALLOCA, dest=narrowed_slot)
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=narrowed_value),
                    rhs=MirOperand(kind="var", value=narrowed_slot),
                )
            )
            return narrowed_slot
        member_index = selected_indexes[0]
        member_type = self._canonical_type(subject_type.members[member_index])
        if member_type is None:
            return None
        if self._is_none_type(member_type):
            return None
        if self._is_class_value_variant_member(member_type):
            member_addr = self._current_func.new_var("if_isinstance_bind_addr")
            member_addr.type = member_type
            member_addr.type_hint = self._variant_method_receiver_class(member_type)
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.VARIANT_MEMBER_ADDR,
                    dest=member_addr,
                    lhs=MirOperand(kind="var", value=source_slot),
                    rhs=MirOperand(
                        kind="const",
                        value={
                            "variant_type": subject_type,
                            "member_index": member_index,
                            "member_type": member_type,
                        },
                    ),
                )
            )
            return member_addr
        subject_value = self._current_func.new_var("if_isinstance_subject")
        subject_value.type = subject_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LOAD,
                dest=subject_value,
                lhs=MirOperand(kind="var", value=source_slot),
            )
        )
        narrowed_value = self._current_func.new_var("if_isinstance_bind")
        narrowed_value.type = member_type
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.VARIANT_UNWRAP,
                dest=narrowed_value,
                lhs=MirOperand(kind="var", value=subject_value),
                rhs=MirOperand(
                    kind="const",
                    value={
                        "variant_type": subject_type,
                        "member_index": member_index,
                        "member_type": member_type,
                        **self._match_binding_callable_storage_metadata(member_type),
                    },
                ),
            )
        )
        self._mark_clean_callable_storage_abi(narrowed_value, member_type)
        self._mark_match_binding_clean_callable_value(narrowed_value, member_type)
        narrowed_slot = self._current_func.new_var("if_isinstance_bind_addr")
        narrowed_slot.type = member_type
        self._mark_clean_callable_storage_abi(narrowed_slot, member_type)
        self._mark_match_binding_clean_callable_value(narrowed_slot, member_type)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=narrowed_slot)
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="var", value=narrowed_value),
                rhs=MirOperand(kind="var", value=narrowed_slot),
            )
        )
        return narrowed_slot

    @override
    def _static_condition_bool(
        self: MatchControlFlowHost, expr: HirExpression
    ) -> bool | None:
        host = cast(ControlFlowStaticConditionHost, cast(object, self))
        return static_condition_bool(host, expr)

    @override
    def _lower_static_condition_effects(
        self: MatchControlFlowHost, expr: HirExpression
    ) -> None:
        try:
            _ = eval_const_expr(expr)
            return
        except ConstEvalError as exc:
            _ = exc
        if isinstance(expr, HirUnaryOp) and expr.op == "not":
            self._lower_static_condition_effects(expr.operand)
            return
        if isinstance(expr, HirBinOp) and expr.op in ("and", "or"):
            left_value = self._static_condition_bool(expr.left)
            self._lower_static_condition_effects(expr.left)
            if self._current_block.terminator is not None:
                return
            if (
                expr.op == "and"
                and left_value is True
                or expr.op == "or"
                and left_value is False
            ):
                self._lower_static_condition_effects(expr.right)
            return
        if isinstance(expr, HirIsinstance):
            _ = self._lower_expr(expr.expr)
            return
        _ = self._lower_expr(expr)

    @override
    def _static_isinstance_bool(
        self: MatchControlFlowHost, expr: HirExpression
    ) -> bool | None:
        host = cast(ControlFlowStaticConditionHost, cast(object, self))
        return static_isinstance_bool(host, expr)

    @override
    def _static_type_matches_isinstance(
        self: MatchControlFlowHost,
        subject_type: HirType,
        target_type: HirType,
    ) -> bool | None:
        host = cast(ControlFlowStaticConditionHost, cast(object, self))
        return static_type_matches_isinstance(host, subject_type, target_type)

    @override
    def _preallocate_variant_union_locals(
        self: MatchControlFlowHost, stmt: HirStatement
    ) -> None:
        entry = self._current_func.entry_block or self._current_block
        for decl in predeclared_variant_union_decls(stmt):
            if decl.name in self._var_map:
                continue
            decl_type = decl.resolved_type or decl.type_annotation
            if decl_type is None:
                continue
            alloc_var = MirVar(name=f"%{decl.name}_addr", type=decl_type)
            self._current_func.locals.append(alloc_var)
            insert_at = 0
            while insert_at < len(entry.instructions):
                instruction = entry.instructions[insert_at]
                if not isinstance(instruction, MirInstr) or instruction.opcode != Opcode.ALLOCA:
                    break
                insert_at += 1
            entry.instructions.insert(
                insert_at, MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var)
            )
            self._var_map[decl.name] = alloc_var
            self._register_uninitialized_owned_local(decl.name, decl_type)

    @override
    def _preallocate_type_object_union_locals(
        self: MatchControlFlowHost, stmt: HirStatement
    ) -> None:
        self._preallocate_variant_union_locals(stmt)

    @override
    def _lower_while(self: MatchControlFlowHost, stmt: HirWhile) -> None:
        cond_value = self._static_condition_bool(stmt.cond)
        if cond_value is False:
            self._lower_static_condition_effects(stmt.cond)
            return
        if cond_value is True:
            self._lower_static_true_while(stmt)
            return

        mf = self._current_func
        cond_block = mf.new_block("while_cond")
        body_block = mf.new_block("while_body")
        merge_block = mf.new_block("while_merge")

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        cleanup_host = cast(CleanupLoweringContext, cast(object, self))
        if cleanup_host._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # Narrow dynamic-cleanup host contract
            with cleanup_host._dynamic_temp_allocation_region():  # pyright: ignore[reportPrivateUsage]  # Narrow dynamic-cleanup host contract
                cond_val, _ = self._lower_expr(stmt.cond)
        else:
            cond_val, _ = self._lower_expr(stmt.cond)
        cond_i1 = self._ensure_i1(cond_val)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR_COND,
            lhs=MirOperand(kind="var", value=cond_i1),
            rhs=MirOperand(kind="const", value=(body_block.label, merge_block.label)),
        )

        # Temporaries in the condition belong to the enclosing lexical scope; loop-body jumps must not clean them up early.
        self._loop_stack.append(self._loop_info(merge_block.label, cond_block.label))
        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=cond_block.label),
            )

        self._current_block = merge_block
        _ = self._loop_stack.pop()

    @override
    def _lower_static_true_while(
        self: MatchControlFlowHost, stmt: HirWhile
    ) -> None:
        mf = self._current_func
        cond_block = mf.new_block("while_cond")
        body_block = mf.new_block("while_body")
        merge_block = mf.new_block("while_merge")

        self._current_block.terminator = MirInstr(
            opcode=Opcode.BR,
            lhs=MirOperand(kind="const", value=cond_block.label),
        )

        self._current_block = cond_block
        cleanup_host = cast(CleanupLoweringContext, cast(object, self))
        if cleanup_host._dynamic_cleanup_stack is not None:  # pyright: ignore[reportPrivateUsage]  # Narrow dynamic-cleanup host contract
            with cleanup_host._dynamic_temp_allocation_region():  # pyright: ignore[reportPrivateUsage]  # Narrow dynamic-cleanup host contract
                self._lower_static_condition_effects(stmt.cond)
        else:
            self._lower_static_condition_effects(stmt.cond)
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=body_block.label),
            )

        loop_info = self._loop_info(merge_block.label, cond_block.label)
        self._loop_stack.append(loop_info)
        self._current_block = body_block
        self._enter_scope()
        for s in stmt.body:
            self._lower_stmt(s)
            if self._current_block.terminator is not None:
                break
        self._leave_scope()
        if self._current_block.terminator is None:
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR,
                lhs=MirOperand(kind="const", value=cond_block.label),
            )

        _ = self._loop_stack.pop()
        if not loop_info["break_emitted"]:
            merge_block.terminator = MirInstr(opcode=Opcode.TRAP)
        self._current_block = merge_block

    @override
    def _lower_break(self: MatchControlFlowHost) -> None:
        if self._loop_stack:
            info = self._loop_stack[-1]
            if not _end_what_a_loop_exit_leaves(self):
                return
            self._emit_control_flow_cleanup(info)
            info["break_emitted"] = True
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=info["merge"])
            )

    @override
    def _lower_continue(self: MatchControlFlowHost) -> None:
        if self._loop_stack:
            info = self._loop_stack[-1]
            if not _end_what_a_loop_exit_leaves(self):
                return
            self._emit_control_flow_cleanup(info)
            self._current_block.terminator = MirInstr(
                opcode=Opcode.BR, lhs=MirOperand(kind="const", value=info["continue"])
            )
