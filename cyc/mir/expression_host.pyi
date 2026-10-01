"""声明 expression fragments 消费的静态宿主能力。"""

from collections.abc import Mapping, Sequence
from typing import Protocol, overload

from cyc.grounding.grounded import GroundedFunction
from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirHasattr,
    HirIsinstance,
    HirLiteral,
    HirNameRef,
    HirParam,
    HirProtocol,
    HirSlice,
    HirSubscript,
    HirTernary,
    HirTupleType,
    HirType,
    HirTypeExpr,
    HirUnaryOp,
    HirVarDecl,
    HirVariantType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupEntry
from cyc.mir.exception_abi import ExceptionObjectSlots
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.ir import MirBasicBlock, MirFunction, MirOperand, MirVar, Opcode

__all__: list[str] = ["ExpressionLoweringContext"]

class ExpressionLoweringContext(Protocol):
    """声明 expression fragments 从完整 MIR lowerer 消费的能力。"""

    _current_func: MirFunction
    _current_block: MirBasicBlock
    _var_map: dict[str, MirVar]
    _class_fields: dict[str, dict[str, int]]
    _classes: dict[str, HirClass]
    _protocols: dict[str, HirProtocol]
    _by_ref_capture_names: set[str]
    _match_narrowing_stack: list[dict[str, MirVar | None]]
    _cleanup_vars: list[CleanupEntry]
    _grounding: GroundingSpace

    @overload
    def _canonical_type(self, typ: None) -> None: ...
    @overload
    def _canonical_type(self, typ: HirType) -> HirType: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult: ...
    def _lower_literal_expr(self, _expr: HirLiteral) -> ExpressionLoweringResult: ...
    def _lower_name_ref_expr(self, _expr: HirNameRef) -> ExpressionLoweringResult: ...
    def _lower_binop_expr(self, _expr: HirBinOp) -> ExpressionLoweringResult: ...
    def _lower_unary_expr(self, _expr: HirUnaryOp) -> ExpressionLoweringResult: ...
    def _lower_call_expr(self, _expr: HirCall) -> ExpressionLoweringResult: ...
    def _lower_interface_type_object_constructor_call(
        self, _expr: HirCall
    ) -> ExpressionLoweringResult | None: ...
    def _lower_variant_type_object_constructor_call(
        self, _expr: HirCall
    ) -> ExpressionLoweringResult | None: ...
    def _constructor_class_for_call(self, _call: HirCall) -> HirClass | None: ...
    def _resolved_constructor_for_call(
        self, _call: HirCall
    ) -> HirFunction | None: ...
    def _emit_constructor_call(
        self,
        *,
        class_name: str,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
        unwind_label: str | None = None,
    ) -> None: ...
    def _lower_constructor_arg_exprs(
        self, _ctor: HirFunction | None, _call: HirCall
    ) -> list[MirVar]: ...
    def _zero_value(
        self, _function: MirFunction, _value_type: HirType | None
    ) -> MirVar: ...
    def _emit_grounded_call(
        self, _name: str, _args: list[HirExpression]
    ) -> MirVar: ...
    def _lower_builtin_call_expr(
        self, _expr: HirCall, _callee_name: str
    ) -> tuple[MirVar, HirType | None] | None: ...
    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def _mark_callable_result_storage_abi_from_functions(
        self,
        _result: MirVar,
        _result_type: HirType | None,
        _funcs: list[HirFunction],
    ) -> None: ...
    def _expr_is_legacy_callable_boundary_source(
        self, _expr: HirExpression | None
    ) -> bool: ...
    def _tuple_needs_cleanup(self, _value_type: HirType | None) -> bool: ...
    def _copy_callable_storage_abi_preserving_existing(
        self, _target: MirVar, _source: MirVar | None
    ) -> None: ...
    def _materialize_owned_subscript_source(
        self,
        _value: MirVar,
        _typ: HirType | None,
        *,
        transfer_callable_ownership: bool = False,
        transfer_container_ownership: bool = False,
        transfer_tuple_ownership: bool = False,
        transfer_variant_ownership: bool = False,
    ) -> MirVar: ...
    def _call_target_functions(self, _expr: HirCall) -> list[HirFunction]: ...
    def _lower_var_decl(self, _declaration: HirVarDecl) -> None: ...
    def _apply_ref_inner_callable_storage_abi(
        self,
        _target: MirVar,
        _target_type: HirType | None,
        _source: MirVar,
    ) -> None: ...
    def _active_zero_cost_unwind_label(self) -> str | None: ...
    def _active_zero_cost_catch_cleanup_label(self) -> str | None: ...
    def _zero_cost_function_cleanup_unwind_label(
        self, *, force: bool = False
    ) -> str | None: ...
    def _zero_cost_scope_cleanup_rethrow_unwind_label(
        self, _parent_unwind_label: str | None
    ) -> str | None: ...
    def _active_zero_cost_region_handles_scope_cleanup(self) -> bool: ...
    def _zero_cost_function_needs_cleanup(self) -> bool: ...
    def _lower_call_special_cases(
        self, _expr: HirCall
    ) -> ExpressionLoweringResult | None: ...
    def _resolve_direct_call_target(
        self, _expr: HirCall
    ) -> tuple[
        str,
        HirFunction | None,
        MirVar | None,
        HirType | None,
        list[HirExpression],
        set[int],
    ]: ...
    def _lower_call_arguments(
        self,
        _args: list[HirExpression],
        _lvalue_argument_ids: set[int],
        _resolved_func: HirFunction | None,
        _callee_value: MirVar | None,
    ) -> tuple[list[MirVar], bool]: ...
    def _lower_direct_call_expr(self, _expr: HirCall) -> ExpressionLoweringResult: ...
    def _lower_attr_expr(self, _expr: HirAttr) -> ExpressionLoweringResult: ...
    def _lower_attr_call_expr(
        self, _expr: HirCall
    ) -> tuple[MirVar, HirType | None]: ...
    def _lower_isinstance_expr(
        self, _expr: HirIsinstance
    ) -> ExpressionLoweringResult: ...
    def _lower_type_expr(self, _expr: HirTypeExpr) -> ExpressionLoweringResult: ...
    def _lower_hasattr_expr(self, _expr: HirHasattr) -> ExpressionLoweringResult: ...
    def _make_const_0(self, _function: MirFunction) -> MirVar: ...
    def _lower_ternary_expr(self, _expr: HirTernary) -> ExpressionLoweringResult: ...
    def _lower_subscript_expr(
        self, _expr: HirSubscript
    ) -> ExpressionLoweringResult: ...
    def _lower_slice_expr(self, _expr: HirSlice) -> ExpressionLoweringResult: ...
    def _lower_type_object_value(
        self,
        _typ: HirType | None,
    ) -> ExpressionLoweringResult: ...
    def _lower_constructor_expr(
        self,
        expr: HirExpression,
    ) -> ExpressionLoweringResult | None: ...
    def _lower_membership_expr(self, _expr: HirBinOp) -> ExpressionLoweringResult: ...
    def _is_tuple_comparison_expr(self, _expr: HirBinOp) -> bool: ...
    def _lower_tuple_comparison_expr(
        self,
        _expr: HirBinOp,
    ) -> ExpressionLoweringResult: ...
    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType | None,
        allow_clean_callable: bool,
    ) -> ExpressionLoweringResult: ...
    def _lower_lvalue_addr(self, expr: HirExpression) -> MirVar: ...
    def _is_lowerable_lvalue_expr(self, _expr: HirExpression) -> bool: ...
    def _make_const_0(self, _function: MirFunction) -> MirVar: ...
    def _map_binop(self, _operator: str) -> Opcode: ...
    def _primitive_binop_target(
        self,
        _expr: HirBinOp,
        _left_value: MirVar | None = None,
        _right_value: MirVar | None = None,
    ) -> GroundedFunction | None: ...
    def _primitive_unary_target(
        self,
        _expr: HirUnaryOp,
    ) -> GroundedFunction | None: ...
    def _type_requires_inline_primitive_operator(
        self, _typ: HirType | None
    ) -> bool: ...
    def _project_list_element_callable_metadata(
        self,
        list_var: MirVar | None,
        list_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> dict[str, object]: ...
    def _apply_projected_callable_storage_metadata(
        self,
        _target: MirVar,
        _target_type: HirType | None,
        _metadata: Mapping[str, object],
    ) -> None: ...
    def _mark_callable_result_storage_abi(
        self,
        result: MirVar,
        result_type: HirType | None,
        *,
        returns_clean_callable: bool = False,
        returns_clean_list: bool = False,
        returns_clean_dict: bool = False,
        returns_clean_set: bool = False,
        returns_clean_tuple: bool = False,
        returns_clean_array: bool = False,
    ) -> None: ...
    def _materialize_owned_call_args(
        self,
        lowered_args: list[MirVar],
        arg_exprs: Sequence[HirExpression | MirVar],
        params: Sequence[HirParam | HirType],
        *,
        param_offset: int = 0,
        clean_callable_params: bool = True,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list[MirVar]: ...
    def _call_site_uses_clean_value_param_abi(
        self,
        func: HirFunction | None,
    ) -> bool: ...
    def _current_function_uses_zero_cost_call_cleanup(self) -> bool: ...
    def _lowered_function_name(self, func: HirFunction) -> str: ...
    def _function_exception_effect_summary(
        self,
        _function: HirFunction,
        _visiting: set[int] | None = None,
    ) -> ExceptionEffectSummary: ...
    def _call_may_unwind_for_function_cleanup(
        self,
        resolved_func: HirFunction | None,
    ) -> bool: ...
    def _emit_call_or_invoke(
        self,
        *,
        callee: MirOperand,
        args: list[MirVar],
        dest: MirVar | None,
        return_type: HirType | None,
        unwind_label: str | None = None,
        may_unwind_for_cleanup: bool = False,
    ) -> bool: ...
    def _match_narrowed_expr_var(self, _expr: HirExpression) -> MirVar | None: ...
    def _lower_match_narrowed_expr_value(
        self,
        _expr: HirExpression,
        _narrowed: MirVar,
    ) -> ExpressionLoweringResult: ...
    def _callable_target_can_use_clean_abi(self, _function: HirFunction) -> bool: ...
    def _force_legacy_callable_value_active(self) -> bool: ...
    def _expected_clean_callable_value_type(self) -> HirType | None: ...
    def _module_global_for_decl(self, _declaration: HirVarDecl) -> MirVar | None: ...
    def _copy_callable_storage_abi(self, _target: MirVar, _source: MirVar) -> None: ...
    def _runtime_type_id(self, _typ: HirType | None) -> int: ...
    def _type_id(self, _typ: HirType | None) -> int: ...
    def _type_matches(
        self, _actual: HirType | None, _expected: HirType | None
    ) -> bool: ...
    def _type_has_member(self, _typ: HirType | None, _member_name: str) -> bool: ...
    def _protocol_type_name(self, _typ: HirType | None) -> str | None: ...
    def _runtime_protocol_class_names(
        self, _protocol_type: HirType | None
    ) -> list[str]: ...
    def _is_runtime_class_interface_type(self, _typ: HirType | None) -> bool: ...
    def _is_runtime_class_type(self, _typ: HirType | None) -> bool: ...
    def _runtime_class_interface_class_names(
        self, _interface_type: HirType | None
    ) -> list[str]: ...
    def _is_subclass_name(self, _cls_name: str, _base_name: str) -> bool: ...
    def _variant_member_indexes(
        self, _variant_type: HirVariantType, _target_type: HirType
    ) -> list[int]: ...
    def _expr_storage_type_hint(self, _expr: HirExpression) -> HirType | None: ...
    def _class_name_from_type(self, _typ: HirType | None) -> str | None: ...
    def _lower_class_value_temp_addr(
        self,
        _expr: HirExpression,
        _typ: HirType | None = None,
    ) -> MirVar: ...
    def _get_field_idx(self, _attribute: HirAttr) -> int: ...
    def _class_field_type_for_attr(self, _attribute: HirAttr) -> HirType | None: ...
    def _class_hint_for_expr(self, expr: HirExpression) -> str | None: ...
    def _list_value_matches_elem_list_callable_abi(
        self, _value: MirVar, _value_type: HirType | None
    ) -> bool: ...
    def _apply_class_field_callable_storage_metadata(
        self,
        _target: MirVar,
        _class_hint: str | None,
        _field_name: str,
        _field_type: HirType | None,
    ) -> None: ...
    def _exception_slots_for_binding(
        self,
        _declaration: HirVarDecl | None,
    ) -> ExceptionObjectSlots | None: ...
    def _active_except_binding_resolved_type(
        self,
        _declaration: HirVarDecl,
    ) -> HirType | None: ...
    def _except_match_var(
        self, _exc_type_value: MirVar, _caught_name: str
    ) -> MirVar: ...
    def _load_exception_record_field(
        self, _record_addr: MirVar, _field_name: str, _name: str
    ) -> MirVar: ...
    def _lower_record_temp_addr(self, _expr: HirExpression) -> MirVar: ...
    def _load_str(self, _slot: MirVar, _prefix: str) -> MirVar: ...
    def _load_int64(self, _slot: MirVar, _prefix: str) -> MirVar: ...
    def _load_payload(self, _slot: MirVar, _name: str) -> MirVar: ...
    def _ensure_i1(self, _value: MirVar) -> MirVar: ...
    def _lower_slice_part(
        self,
        _expr: HirExpression | None,
        _default_value: int,
    ) -> MirVar: ...
    def _lower_slice_subscript(
        self, _expr: HirSubscript
    ) -> ExpressionLoweringResult: ...
    def _lower_tuple_subscript_value(
        self,
        _expr: HirSubscript,
        _tuple_type: HirTupleType,
    ) -> ExpressionLoweringResult: ...
    def _emit_sequence_protocol_getitem(
        self,
        _object: MirVar,
        _index: MirVar,
        _function: HirFunction,
        _value_type: HirType | None,
    ) -> MirVar: ...
    def _lower_subscript_addr(self, _expr: HirSubscript) -> MirVar | None: ...
