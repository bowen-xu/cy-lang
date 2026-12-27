"""Declare host capabilities consumed by match control-flow lowering."""

from cyc.hir.nodes import (
    HirExpression,
    HirIf,
    HirIsinstance,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirStatement,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirWhile,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupLoopInfo
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.ir import MirBasicBlock, MirFunction, MirVar
from cyc.mir.match_pattern_contract import VrefExtractTypeCheckMetadata

__all__: list[str] = ["MatchControlFlowHost"]

class MatchControlFlowHost:
    """Declare capabilities provided by the full MIR lowerer to match control flow."""

    @property
    def _current_func(self) -> MirFunction: ...
    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None: ...
    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    @property
    def _var_map(self) -> dict[str, MirVar]: ...
    @_var_map.setter
    def _var_map(self, value: dict[str, MirVar]) -> None: ...
    @property
    def _match_narrowing_stack(self) -> list[dict[str, MirVar | None]]: ...
    @_match_narrowing_stack.setter
    def _match_narrowing_stack(
        self, value: list[dict[str, MirVar | None]]
    ) -> None: ...

    def _enter_scope(self) -> None: ...
    def _leave_scope(self) -> None: ...
    def _lower_stmt(self, _statement: HirStatement) -> None: ...
    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult: ...
    def _lower_isinstance_expr(
        self,
        expr: HirIsinstance,
    ) -> ExpressionLoweringResult: ...
    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool: ...
    def _lower_lvalue_addr(
        self, expression: HirExpression, *, use_narrowing: bool = True
    ) -> MirVar: ...
    def _copy_callable_storage_abi(self, target: MirVar, source: MirVar) -> None: ...
    def _mark_clean_callable_storage_abi(
        self,
        result: MirVar,
        typ: HirType | None,
    ) -> None: ...
    def _is_class_value_variant_member(self, member_type: HirType) -> bool: ...
    def _variant_method_receiver_class(
        self,
        member_type: HirType | None,
    ) -> str | None: ...
    def _callable_storage_abi_for_clean_signature(
        self,
        typ: HirType | None,
    ) -> CallableStorageAbi | None: ...

    @property
    def _loop_stack(self) -> list[CleanupLoopInfo]: ...
    @_loop_stack.setter
    def _loop_stack(self, value: list[CleanupLoopInfo]) -> None: ...

    def _ensure_i1(self, val: MirVar) -> MirVar: ...
    def _lower_if(self, stmt: HirIf) -> None: ...
    def _lower_if_body(self, body: list[HirStatement]) -> None: ...
    def _push_if_condition_narrowings(
        self, conditions: list[HirExpression], *, truthy: bool
    ) -> None: ...
    def _push_if_isinstance_narrowing(
        self, cond: HirExpression, *, truthy: bool
    ) -> None: ...
    def _if_isinstance_narrowing(
        self, cond: HirExpression, *, truthy: bool
    ) -> dict[str, MirVar | None] | None: ...
    def _lower_if_isinstance_narrowed_var(
        self, cond: HirIsinstance, *, truthy: bool
    ) -> MirVar | None: ...
    def _static_condition_bool(self, expr: HirExpression) -> bool | None: ...
    def _lower_static_condition_effects(self, expr: HirExpression) -> None: ...
    def _static_isinstance_bool(self, expr: HirExpression) -> bool | None: ...
    def _static_type_matches_isinstance(
        self, subject_type: HirType, target_type: HirType
    ) -> bool | None: ...
    def _preallocate_variant_union_locals(self, stmt: HirStatement) -> None: ...
    def _preallocate_type_object_union_locals(self, stmt: HirStatement) -> None: ...
    def _lower_while(self, stmt: HirWhile) -> None: ...
    def _lower_static_true_while(self, stmt: HirWhile) -> None: ...
    def _lower_break(self) -> None: ...
    def _lower_continue(self) -> None: ...

    def _lower_match_subject_slot(
        self, stmt: HirMatch
    ) -> tuple[MirVar, HirType]: ...
    def _match_case_is_statically_unreachable(
        self, subject_type: HirType, case: HirMatchCase
    ) -> bool: ...
    def _lower_match_case_condition(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> MirVar: ...
    def _lower_match_case_body(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        subject_slot: MirVar,
        subject_type: HirType,
        *,
        bind_patterns: bool = True,
    ) -> None: ...
    def _preallocate_match_binding_locals(self, stmt: HirMatch) -> None: ...
    def _commit_match_binding_value(
        self,
        bind_name: str,
        bind_type: HirType,
        value: MirVar,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None: ...
    def _commit_match_binding_from_addr(
        self,
        bind_name: str,
        bind_type: HirType,
        value_addr: MirVar,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None: ...
    def _match_case_narrowed_subject_name(
        self, case: HirMatchCase
    ) -> str | None: ...
    def _match_pattern_bind_names(self, case: HirMatchCase) -> list[str]: ...
    def _bind_match_case_narrowed_subject(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None: ...
    def _push_match_case_narrowing(
        self,
        stmt: HirMatch,
        case: HirMatchCase,
        narrowed_var: MirVar | None,
    ) -> None: ...
    def _bind_match_case_value(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None: ...
    def _bind_tuple_match_case_values(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> None: ...
    def _bind_class_match_case_values(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> None: ...
    def _bind_match_tuple_case_value(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        subject_type: HirType,
        case: HirMatchCase,
    ) -> None: ...
    def _bind_match_class_case_value(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> None: ...
    def _lower_match_binding_subject_addr(
        self, subject_slot: MirVar, bind_type: HirType, case: HirMatchCase
    ) -> MirVar | None: ...
    def _lower_match_binding_addr(
        self,
        stmt: HirMatch,
        subject_slot: MirVar,
        bind_type: HirType,
        case: HirMatchCase,
    ) -> MirVar | None: ...
    def _lower_match_binding_value(
        self, stmt: HirMatch, subject_value: MirVar, bind_type: HirType
    ) -> MirVar: ...
    def _lower_match_binding_value_for_subject_type(
        self, subject_type: HirType, subject_value: MirVar, bind_type: HirType
    ) -> MirVar: ...
    def _emit_variant_subset_binding_case(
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
    ) -> None: ...
    def _lower_literal_match_case_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        subject_expr: HirNameRef,
        case: HirMatchCase,
    ) -> MirVar: ...
    def _lower_literal_pattern_condition(
        self,
        value_addr: MirVar,
        value_type: HirType,
        literal_expr: HirExpression,
        subject_expr: HirNameRef | None = None,
    ) -> MirVar: ...
    def _lower_tuple_match_case_condition(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> MirVar: ...
    def _lower_class_match_case_condition(
        self, subject_slot: MirVar, subject_type: HirType, case: HirMatchCase
    ) -> MirVar: ...
    def _tuple_match_case_type(
        self, subject_type: HirType, case: HirMatchCase
    ) -> HirTupleType | None: ...
    def _tuple_match_subject_addr(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar: ...
    def _class_match_case_type(
        self, subject_type: HirType, case: HirMatchCase
    ) -> HirUnresolvedType | None: ...
    def _class_match_subject_addr(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar: ...
    def _class_pattern_type_matches(
        self, subject_type: HirType, pattern_type: HirType
    ) -> bool: ...
    def _class_variant_member_indexes(
        self, subject_type: HirVariantType, class_type: HirUnresolvedType
    ) -> list[int]: ...
    def _adjust_class_pattern_addr(
        self,
        class_addr: MirVar,
        actual_type: HirType,
        pattern_type: HirUnresolvedType,
    ) -> MirVar: ...
    def _vref_extract_type_check_meta(
        self, inner_type: HirType, class_type: HirUnresolvedType
    ) -> VrefExtractTypeCheckMetadata: ...
    def _class_match_needs_vref_runtime_type_check(
        self, subject_type: HirType, class_type: HirUnresolvedType
    ) -> bool: ...
    def _lower_class_match_vref_runtime_type_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar: ...
    def _lower_vref_runtime_class_pattern_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar: ...
    def _lower_class_match_variant_tag_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        class_type: HirUnresolvedType,
    ) -> MirVar | None: ...
    def _lower_class_pattern_condition(
        self,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        case: HirMatchCase,
    ) -> MirVar: ...
    def _class_match_field_type(
        self, class_type: HirUnresolvedType, field_case: HirMatchCase
    ) -> HirType: ...
    def _class_match_field_cases(self, case: HirMatchCase) -> list[HirMatchCase]: ...
    def _class_field_addr(
        self,
        class_addr: MirVar,
        class_type: HirUnresolvedType,
        field_name: str,
        field_type: HirType,
        prefix: str,
    ) -> MirVar: ...
    def _lower_match_subpattern_condition(
        self,
        value_addr: MirVar,
        value_type: HirType,
        subcase: HirMatchCase,
    ) -> MirVar: ...
    def _lower_type_subpattern_condition(
        self, value_addr: MirVar, value_type: HirType, pattern_type: HirType
    ) -> MirVar: ...
    def _bind_tuple_pattern_values(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None: ...
    def _bind_tuple_rest_pattern_value(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None: ...
    def _bind_tuple_pattern_value(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> None: ...
    def _bind_class_pattern_values(
        self, class_addr: MirVar, class_type: HirUnresolvedType, case: HirMatchCase
    ) -> None: ...
    def _bind_match_subpattern_value(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None: ...
    def _bind_tuple_subpattern_values(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None: ...
    def _bind_class_subpattern_values(
        self, value_addr: MirVar, value_type: HirType, subcase: HirMatchCase
    ) -> None: ...
    def _bind_scalar_match_pattern_value(
        self,
        value_addr: MirVar,
        bind_type: HirType,
        bind_name: str,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None: ...
    def _bind_variant_scalar_match_pattern_value(
        self,
        value_addr: MirVar,
        value_type: HirVariantType,
        bind_type: HirType,
        bind_name: str,
        *,
        bind_decl: HirVarDecl | None = None,
    ) -> None: ...
    def _load_tuple_match_element(
        self, tuple_addr: MirVar, elem_type: HirType, index: int
    ) -> MirVar: ...
    def _lower_tuple_pattern_condition(
        self, tuple_addr: MirVar, tuple_type: HirTupleType, case: HirMatchCase
    ) -> MirVar: ...
    def _lower_tuple_match_variant_tag_condition(
        self,
        subject_slot: MirVar,
        subject_type: HirType,
        tuple_type: HirTupleType,
    ) -> MirVar | None: ...
    def _lower_tuple_match_element_condition(
        self,
        tuple_addr: MirVar,
        elem_type: HirType,
        index: int,
        element_case: HirMatchCase,
    ) -> MirVar: ...
    def _lower_variant_literal_pattern_condition(
        self,
        value_addr: MirVar,
        variant_type: HirVariantType,
        literal_expr: HirExpression,
        literal_type: HirType,
    ) -> MirVar: ...
    def _literal_match_variant_member_indexes(
        self, subject_type: HirVariantType, literal_type: HirType
    ) -> list[int]: ...

    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _class_name_from_type(self, typ: HirType | None) -> str | None: ...
    def _is_ref_like_type(self, typ: HirType | None) -> bool: ...
    def _is_none_type(self, typ: HirType | None) -> bool: ...
    def _variant_member_indexes(
        self, variant_type: HirVariantType, target_type: HirType
    ) -> list[int]: ...
    def _match_narrowed_expr_var(self, expr: HirExpression) -> MirVar | None: ...
    def _lower_variant_subset_binding_value(
        self,
        subject_type: HirVariantType,
        subject_value: MirVar,
        bind_type: HirVariantType,
    ) -> MirVar: ...
    def _match_binding_callable_storage_metadata(
        self, bind_type: HirType
    ) -> dict[str, object]: ...
    def _mark_match_binding_clean_callable_value(
        self, var: MirVar, bind_type: HirType
    ) -> None: ...
    def _register_owned_variant(
        self, name: str, value_type: HirType, *, initialized: bool = True
    ) -> None: ...
    def _register_uninitialized_owned_local(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _register_owned_temp_slot(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _discard_class_cleanup_for_var(self, variable: MirVar) -> None: ...
    def _loop_info(
        self, merge_label: str, continue_label: str
    ) -> CleanupLoopInfo: ...
    def _emit_control_flow_cleanup(self, loop_info: CleanupLoopInfo) -> None: ...
    def _emit_finally_override_exception_cleanup(self) -> None: ...
    def _emit_zero_cost_finally_override_exception_cleanup(self) -> None: ...
    def _loop_leaves_pending_finally_body(self, loop_count: int) -> bool: ...
    def _emit_active_finally_bodies(self) -> None: ...
    def _emit_active_zero_cost_end_catch(self) -> None: ...
    def _emit_zero_cost_end_catch_left_by_a_loop_exit(self, loop_count: int) -> None: ...
