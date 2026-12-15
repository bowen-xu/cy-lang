"""Declare static host capabilities consumed by function lowering fragments."""

from collections.abc import (
    Callable,
    Iterator,
    Mapping,
    Sequence,
)
from contextlib import AbstractContextManager
from typing import (
    Protocol,
    TypeGuard,
)

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDel,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFor,
    HirFunction,
    HirIf,
    HirListLiteral,
    HirListType,
    HirMatch,
    HirMatchCase,
    HirModule,
    HirNewExpr,
    HirNode,
    HirParam,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirRaise,
    HirRefExpr,
    HirSetLiteral,
    HirSetType,
    HirStatement,
    HirSubscript,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_contract import CleanupEntry, CleanupKind, CleanupLoopInfo
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.dict_view_membership_contract import DictViewMembershipBlocks
from cyc.mir.eh import MirCatchCleanupLayout, MirEHRegion
from cyc.mir.exception_abi import ExceptionLoweringMode
from cyc.mir.exception_abi_reason import ExceptionAbiFallbackReason
from cyc.mir.exception_contract import CleanCallableAnalysisContext
from cyc.mir.exception_lowering_contract import ExceptionLoweringStateSlots
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    NestedCallableAbis,
    OptionalCallableAbis,
)
from cyc.mir.function_contract import (
    ClassCallableFieldStorageMetadata,
    FunctionCaptureParameterModes,
    FunctionExecutionState,
    FunctionModuleState,
)
from cyc.mir.function_contract import (
    LegacyCallableScanContext as _LegacyCallableScanContext,
)
from cyc.mir.hash_iterator_contract import HashIteratorSpec
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirGlobalVar,
    MirModule,
    MirOperand,
    MirTypeObjectConstructorEntry,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessTable,
    MirVar,
    Opcode,
)

__all__: list[str] = ["FunctionLoweringHost"]


_HashIteratorSpec = HashIteratorSpec
_DictViewMembershipBlocks = DictViewMembershipBlocks

class FunctionLoweringHost(Protocol):
    """Declare capabilities consumed by function fragments from the full MIR lowerer."""

    @property
    def _by_ref_capture_names(self) -> set[str]: ...
    @_by_ref_capture_names.setter
    def _by_ref_capture_names(self, value: set[str]) -> None: ...
    @property
    def _class_fields(self) -> dict[str, dict[str, int]]: ...
    @_class_fields.setter
    def _class_fields(self, value: dict[str, dict[str, int]]) -> None: ...
    @property
    def _class_methods(self) -> dict[str, set[str]]: ...
    @_class_methods.setter
    def _class_methods(self, value: dict[str, set[str]]) -> None: ...
    @property
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...
    @property
    def _cleanup_vars(self) -> list[CleanupEntry]: ...
    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None: ...
    @property
    def _constructor_cleanup_context_stack(self) -> list[ConstructorCleanupContext]: ...
    @_constructor_cleanup_context_stack.setter
    def _constructor_cleanup_context_stack(
        self, value: list[ConstructorCleanupContext]
    ) -> None: ...
    @property
    def _constructor_initialized_fields_stack(self) -> list[set[str]]: ...
    @_constructor_initialized_fields_stack.setter
    def _constructor_initialized_fields_stack(
        self, value: list[set[str]]
    ) -> None: ...
    @property
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    @property
    def _current_func(self) -> MirFunction: ...
    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None: ...
    @property
    def _current_function_origin_module(self) -> str | None: ...
    @_current_function_origin_module.setter
    def _current_function_origin_module(self, value: str | None) -> None: ...
    @property
    def _current_hir_func(self) -> HirFunction | None: ...
    @_current_hir_func.setter
    def _current_hir_func(self, value: HirFunction | None) -> None: ...
    @property
    def _external_dependency_value_type_names(self) -> set[str]: ...
    @_external_dependency_value_type_names.setter
    def _external_dependency_value_type_names(self, value: set[str]) -> None: ...
    @property
    def _external_dependency_value_type_origins(self) -> dict[str, str]: ...
    @_external_dependency_value_type_origins.setter
    def _external_dependency_value_type_origins(self, value: dict[str, str]) -> None: ...
    @property
    def _external_function_declaration_names(self) -> set[str]: ...
    @_external_function_declaration_names.setter
    def _external_function_declaration_names(self, value: set[str]) -> None: ...
    @property
    def _externalize_imported_dependencies(self) -> bool: ...
    @_externalize_imported_dependencies.setter
    def _externalize_imported_dependencies(self, value: bool) -> None: ...
    @property
    def _exc_state(self) -> ExceptionLoweringStateSlots | None: ...
    @_exc_state.setter
    def _exc_state(self, value: ExceptionLoweringStateSlots | None) -> None: ...
    @property
    def _force_legacy_callable_value_stack(self) -> list[bool]: ...
    @_force_legacy_callable_value_stack.setter
    def _force_legacy_callable_value_stack(self, value: list[bool]) -> None: ...
    @property
    def _grounding(self) -> GroundingSpace: ...
    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None: ...
    @property
    def _lowered_class_ids(self) -> set[int]: ...
    @_lowered_class_ids.setter
    def _lowered_class_ids(self, value: set[int]) -> None: ...
    @property
    def _lowered_class_keys(self) -> set[tuple[str | None, str]]: ...
    @_lowered_class_keys.setter
    def _lowered_class_keys(self, value: set[tuple[str | None, str]]) -> None: ...
    @property
    def _lowered_protocol_default_names(self) -> set[str]: ...
    @_lowered_protocol_default_names.setter
    def _lowered_protocol_default_names(self, value: set[str]) -> None: ...
    @property
    def _match_narrowing_stack(self) -> list[dict[str, MirVar | None]]: ...
    @_match_narrowing_stack.setter
    def _match_narrowing_stack(self, value: list[dict[str, MirVar | None]]) -> None: ...
    @property
    def _module_global_decls(self) -> list[HirVarDecl]: ...
    @_module_global_decls.setter
    def _module_global_decls(self, value: list[HirVarDecl]) -> None: ...
    @property
    def _global_var_map(self) -> dict[tuple[str | None, str], MirVar]: ...
    @_global_var_map.setter
    def _global_var_map(self, value: dict[tuple[str | None, str], MirVar]) -> None: ...
    @property
    def _global_init_stack(self) -> list[tuple[MirVar, HirType | None]]: ...
    @_global_init_stack.setter
    def _global_init_stack(self, value: list[tuple[MirVar, HirType | None]]) -> None: ...
    @property
    def _module_lifecycle_zero_cost_enabled(self) -> bool: ...
    @_module_lifecycle_zero_cost_enabled.setter
    def _module_lifecycle_zero_cost_enabled(self, value: bool) -> None: ...
    @property
    def _module_name(self) -> str | None: ...
    @_module_name.setter
    def _module_name(self, value: str | None) -> None: ...
    @property
    def _nested_function_counter(self) -> int: ...
    @_nested_function_counter.setter
    def _nested_function_counter(self, value: int) -> None: ...
    @property
    def _nested_function_names(self) -> dict[int, str]: ...
    @_nested_function_names.setter
    def _nested_function_names(self, value: dict[int, str]) -> None: ...
    @property
    def _nested_functions(self) -> list[MirFunction]: ...
    @_nested_functions.setter
    def _nested_functions(self, value: list[MirFunction]) -> None: ...
    @property
    def _protocols(self) -> dict[str, HirProtocol]: ...
    @_protocols.setter
    def _protocols(self, value: dict[str, HirProtocol]) -> None: ...
    @property
    def _legacy_callable_storage_target_names(self) -> set[str]: ...
    @_legacy_callable_storage_target_names.setter
    def _legacy_callable_storage_target_names(self, value: set[str]) -> None: ...
    @property
    def _type_object_constructor_table_counter(self) -> int: ...
    @_type_object_constructor_table_counter.setter
    def _type_object_constructor_table_counter(self, value: int) -> None: ...
    @property
    def _type_object_constructor_tables(self) -> list[MirTypeObjectConstructorTable]: ...
    @_type_object_constructor_tables.setter
    def _type_object_constructor_tables(self, value: list[MirTypeObjectConstructorTable]) -> None: ...
    @property
    def _type_object_static_witness_table_counter(self) -> int: ...
    @_type_object_static_witness_table_counter.setter
    def _type_object_static_witness_table_counter(self, value: int) -> None: ...
    @property
    def _type_object_static_witness_tables(self) -> list[MirTypeObjectStaticWitnessTable]: ...
    @_type_object_static_witness_tables.setter
    def _type_object_static_witness_tables(self, value: list[MirTypeObjectStaticWitnessTable]) -> None: ...
    @property
    def function_runtime_vref_method_names(self) -> set[str]: ...
    @function_runtime_vref_method_names.setter
    def function_runtime_vref_method_names(self, value: set[str]) -> None: ...
    @property
    def function_runtime_vref_reachable_method_names(self) -> set[str]: ...
    @function_runtime_vref_reachable_method_names.setter
    def function_runtime_vref_reachable_method_names(self, value: set[str]) -> None: ...
    @property
    def _saved_internal_module_state(self) -> FunctionExecutionState | None: ...
    @_saved_internal_module_state.setter
    def _saved_internal_module_state(self, value: FunctionExecutionState | None) -> None: ...
    @property
    def _var_map(self) -> dict[str, MirVar]: ...
    @_var_map.setter
    def _var_map(self, value: dict[str, MirVar]) -> None: ...
    @property
    def _zero_cost_eh_region_stack(self) -> list[MirEHRegion]: ...
    @_zero_cost_eh_region_stack.setter
    def _zero_cost_eh_region_stack(self, value: list[MirEHRegion]) -> None: ...
    def replace_zero_cost_catch_cleanup_stack(
        self, replacement: list[MirCatchCleanupLayout]
    ) -> list[MirCatchCleanupLayout]: ...
    @property
    def _zero_cost_support_stack(self) -> set[int]: ...
    @_zero_cost_support_stack.setter
    def _zero_cost_support_stack(self, value: set[int]) -> None: ...
    @property
    def _capture_parameter_modes(self) -> FunctionCaptureParameterModes: ...
    @_capture_parameter_modes.setter
    def _capture_parameter_modes(self, value: FunctionCaptureParameterModes) -> None: ...
    @property
    def function_class_callable_storage(self) -> dict[str, ClassCallableFieldStorageMetadata]: ...
    @function_class_callable_storage.setter
    def function_class_callable_storage(self, value: dict[str, ClassCallableFieldStorageMetadata]) -> None: ...
    @property
    def _vref_clean_callable_param_indices(self) -> dict[int, frozenset[int]]: ...
    @_vref_clean_callable_param_indices.setter
    def _vref_clean_callable_param_indices(self, value: dict[int, frozenset[int]]) -> None: ...

    def _set_current_block(self, block: MirBasicBlock) -> None: ...
    def _store_var(self, slot: MirVar, value: MirVar) -> None: ...

    def apply_function_execution_state(self, state: FunctionExecutionState) -> None: ...
    def apply_function_module_state(self, state: FunctionModuleState) -> None: ...
    def capture_function_execution_state(self) -> FunctionExecutionState: ...
    def capture_function_module_state(self) -> FunctionModuleState: ...
    def _lower_module_declarations(
        self, hir_module: HirModule, mir: MirModule
    ) -> None: ...
    def _lower_module_function_values(
        self, hir_module: HirModule, mir: MirModule
    ) -> None: ...
    def _finalize_module_lowering(self, mir: MirModule) -> None: ...
    def _prepare_module_lowering(self, hir_module: HirModule) -> None: ...
    def restore_internal_module_execution_state(self) -> None: ...
    def save_internal_module_execution_state(self) -> None: ...
    def _active_zero_cost_unwind_label(self) -> str | None: ...
    def _all_runtime_callable_scan_functions(
        self, hir_module: HirModule
    ) -> list[HirFunction]: ...
    def _annotate_exception_abi_fallback_reason(
        self, mf: MirFunction, func: HirFunction
    ) -> None: ...
    def _append_capture_params(self, func: HirFunction) -> None: ...
    def _append_external_function_declaration(
        self,
        func: HirFunction,
        mir: MirModule,
        *,
        cls: HirClass | None = None,
    ) -> None: ...
    def _append_method_self_param(self, func: HirFunction, cls_name: str) -> None: ...
    def _append_user_param_vars(
        self, params: list[HirParam]
    ) -> list[tuple[HirParam, MirVar, str | None]]: ...
    def _class_param_name(self, param: HirParam) -> str | None: ...
    def _current_function_uses_zero_cost_exception_abi(self) -> bool: ...
    def _copy_callable_storage_abi(
        self, target: MirVar, source: MirVar | None
    ) -> None: ...
    def _apply_projected_callable_storage_metadata(
        self,
        target: MirVar,
        target_type: HirType | None,
        metadata: Mapping[str, object],
    ) -> None: ...
    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult: ...
    def _lower_lvalue_addr(self, expression: HirExpression) -> MirVar: ...
    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool: ...
    def _array_size(self, value_type: HirType | None) -> int: ...
    def _emit_sequence_protocol_method_call(
        self,
        obj_var: MirVar,
        method: HirFunction,
        args: list[MirVar],
        result: MirVar,
    ) -> None: ...
    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ) -> ExpressionLoweringResult: ...
    def _dict_view_storage_type(self, typ: HirType | None) -> HirType: ...
    def _init_dict_view_storage(
        self,
        expr: HirCall,
        view_var: MirVar,
        view_type: HirType | None = None,
    ) -> None: ...
    def _tuple_literal_callable_abis(
        self, expr: HirTupleLiteral, tuple_type: HirTupleType
    ) -> OptionalCallableAbis: ...
    def _tuple_literal_supports_clean_list_elem_callable_abis(
        self,
        expr: HirTupleLiteral,
        tuple_type: HirType | None,
        tuple_elem_list_elem_callable_abis: OptionalCallableAbis | None,
    ) -> bool: ...
    def _invalidate_match_narrowing_for_var_redefinition(
        self, decl: HirVarDecl, alloc: MirVar
    ) -> None: ...
    def _emit_class_assign_from_vars(
        self, owner: HirParam, target: MirVar, sources: list[MirVar]
    ) -> bool: ...
    def _mark_clean_callable_storage_abi(
        self, result: MirVar, typ: HirType | None
    ) -> None: ...
    def _mark_callable_result_storage_abi_from_function(
        self,
        result: MirVar,
        result_type: HirType | None,
        func: HirFunction | None,
    ) -> None: ...
    def _mark_clean_callable_list_storage_abi(
        self, result: MirVar, list_type: HirListType
    ) -> None: ...
    def _mark_clean_callable_dict_storage_abi(
        self, result: MirVar, dict_type: HirDictType
    ) -> None: ...
    def _mark_clean_callable_set_storage_abi(
        self, result: MirVar, set_type: HirSetType
    ) -> None: ...
    def _mark_clean_callable_tuple_storage_abi(
        self, result: MirVar, tuple_type: HirTupleType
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
    def _mark_ref_inner_callable_result_storage_abi_from_functions(
        self,
        result: MirVar,
        result_type: HirType | None,
        funcs: list[HirFunction],
    ) -> None: ...
    def _mark_ref_inner_clean_callable_storage_abi(
        self, result: MirVar, ref_type: HirType | None
    ) -> None: ...
    def _materialize_class_param(
        self, param: HirParam, param_var: MirVar, cls_name: str
    ) -> None: ...
    def _materialize_plain_param(self, param: HirParam, param_var: MirVar) -> None: ...
    def _param_declared_type(self, param: HirParam) -> HirType | None: ...
    def _register_owned_array(self, name: str, value_type: HirType | None, *, initialized: bool = True) -> None: ...
    def _register_owned_callable(self, name: str, value_type: HirType | None, *, initialized: bool = True) -> None: ...
    def _register_owned_container(self, name: str, value_type: HirType | None, *, initialized: bool = True) -> None: ...
    def _register_owned_tuple(self, name: str, value_type: HirType | None, *, initialized: bool = True) -> None: ...
    def _register_owned_variant(self, name: str, value_type: HirType | None, *, initialized: bool = True) -> None: ...
    def _register_uninitialized_owned_local(self, name: str, value_type: HirType | None) -> None: ...
    def _array_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool: ...
    def _array_element_callable_storage_abi(
        self,
        array_var: MirVar | None,
        array_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _array_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_array_names: set[str] | None = None,
        clean_array_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _array_iterator_value_type(self, typ: HirType) -> HirType: ...
    def _array_iterator_storage_type(self, iterator_type: HirType) -> HirUnresolvedType: ...
    def _array_iterator_array_type(self, typ: HirType) -> HirArrayType: ...
    def _array_iterator_array_slot(
        self, iter_var: MirVar, iterator_type: HirType
    ) -> MirVar: ...
    def _array_iterator_index_slot(self, iter_var: MirVar) -> MirVar: ...
    def _materialize_iterator_rvalue_source(
        self, value_var: MirVar, source_type: HirType, name: str
    ) -> MirVar: ...
    def _apply_array_iterator_source_callable_storage_abi(
        self, target: MirVar, source: MirVar, array_type: HirArrayType
    ) -> None: ...
    def _is_ref_array_iterator_source_expr(self, expr: HirExpression) -> bool: ...
    def _lower_array_iter_call(
        self, expr: HirCall
    ) -> tuple[MirVar, HirType | None]: ...
    def _assign_stmt_calls_unbridgeable_explicit_exception_abi_function(
        self, stmt: HirStatement
    ) -> bool: ...
    def _assignment_targets_with_resolved_setitem(
        self, target: HirExpression | None
    ) -> Iterator[HirSubscript]: ...
    def _begin_internal_module_function(self, name: str) -> MirFunction: ...
    def _body_exception_effect_summary(
        self,
        body: list[HirStatement],
        current_function: HirFunction,
        visiting: set[int],
    ) -> ExceptionEffectSummary: ...
    def _build_class_fields(self, hir_module: HirModule) -> None: ...
    def _build_destructor_unraisable_wrapper(
        self,
        func: HirFunction,
        cls: HirClass,
        *,
        wrapper_name: str,
        body_name: str,
    ) -> MirFunction: ...
    def _build_zero_cost_main_uncaught_region(self) -> MirEHRegion | None: ...
    def _call_has_runtime_kwargs_unpack(self, call: HirCall) -> bool: ...
    def _call_returns_clean_callable_storage_matching(
        self, expr: HirCall, expected: CallableStorageAbi | None
    ) -> bool: ...
    def _call_site_uses_clean_value_param_abi(
        self, func: HirFunction | None
    ) -> bool: ...
    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def _constructor_call_needs_owned_arg_cleanup(self) -> bool: ...
    def _current_function_uses_zero_cost_call_cleanup(self) -> bool: ...
    def _materialize_owned_call_args(
        self,
        lowered_args: list[MirVar],
        arg_exprs: Sequence[HirExpression | MirVar],
        params: list[HirParam],
        *,
        param_offset: int = 0,
        clean_callable_params: bool = True,
        clean_callable_param_indices: set[int] | None = None,
    ) -> list[MirVar]: ...
    def _call_may_unwind_for_function_cleanup(
        self, function: HirFunction | None
    ) -> bool: ...
    def _call_target_functions(self, expr: HirCall) -> list[HirFunction]: ...
    def _call_target_uses_unbridgeable_explicit_exception_abi(
        self, call: HirCall, resolved: HirFunction | None
    ) -> bool: ...
    def _callable_decl_has_later_legacy_redefinition(
        self, decl: HirVarDecl, current_func: HirFunction | None = None
    ) -> bool: ...
    def _callable_param_has_later_legacy_redefinition(
        self, param: HirParam, current_func: HirFunction | None = None
    ) -> bool: ...
    def _callable_storage_abi_for_clean_signature(
        self, typ: HirType | None
    ) -> CallableStorageAbi | None: ...
    def _callable_storage_has_child_coverage(
        self, abi: CallableStorageAbi | None, expected_kind: str, count: int
    ) -> bool: ...
    def _callable_target_can_use_clean_abi(
        self, target: HirFunction | None
    ) -> bool: ...
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _captured_values_support_zero_cost_fast_path(
        self, func: HirFunction, *, allow_by_ref: bool = False
    ) -> bool: ...
    def _class_derives_from(self, cls: HirClass, base_name: str) -> bool: ...
    def _class_field_clean_callable_dict_list_elem_abi(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> str | None: ...
    def _class_field_clean_callable_dict_tuple_abis(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> tuple[str | None, ...] | None: ...
    def _class_field_clean_callable_dict_value_abi(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> str | None: ...
    def _class_field_clean_callable_list_elem_abi(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> str | None: ...
    def _class_field_clean_callable_list_list_elem_abi(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> str | None: ...
    def _class_field_clean_callable_list_tuple_abis(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> tuple[str | None, ...] | None: ...
    def _class_field_clean_callable_storage_abi(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> CallableStorageAbi | None: ...
    def _class_field_clean_callable_storage_abi_kind(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
        expected_kind: str,
    ) -> bool: ...
    def _class_field_clean_callable_tuple_abis(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> tuple[str | None, ...] | None: ...
    def _class_field_supports_zero_cost_fast_path(
        self, typ: HirType | None
    ) -> bool: ...
    def _class_field_type_for_attr(self, attr: HirAttr) -> HirType | None: ...
    def _class_field_uses_clean_callable_storage(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> bool: ...
    def _class_field_uses_clean_callable_tuple_storage(
        self, class_name: str | None, field_name: str, field_type: HirType | None
    ) -> bool: ...
    def _class_fields_support_zero_cost_fast_path(self, cls: HirClass) -> bool: ...
    def _class_hint_for_expr(self, expr: HirExpression) -> str | None: ...
    def _slice_field_idx(
        self, obj: HirExpression, field_name: str
    ) -> int | None: ...
    def _exception_record_field_idx(
        self, obj: HirExpression, field_name: str
    ) -> int | None: ...
    def _class_inheritance_chain(self, cls: HirClass) -> list[HirClass]: ...
    def _class_methods_support_zero_cost_fast_path(self, class_name: str) -> bool: ...
    def _class_name_from_type(self, typ: HirType | None) -> str | None: ...
    def _class_fields_have_cleanup_effect(
        self, class_name: str, visiting: set[str] | None = None
    ) -> bool: ...
    def _class_needs_owned_value_copy(
        self, class_name: str, visiting: set[str] | None = None
    ) -> bool: ...
    def _class_nominal_bases_support_zero_cost_storage(
        self, cls: HirClass, seen: set[str] | None = None
    ) -> bool: ...
    def _class_ref_supports_zero_cost_fast_path(self, cls: HirClass) -> bool: ...
    def _class_value_storage_supports_zero_cost_fast_path(
        self, cls: HirClass
    ) -> bool: ...
    def _class_vref_receiver_key(self, method: HirFunction) -> str: ...
    def _class_vref_surface_key(
        self, method: HirFunction
    ) -> tuple[str, str, tuple[str, ...], str]: ...
    def _class_vref_type_key(self, typ: HirType | None) -> str: ...
    def _clean_callable_array_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    def _clean_callable_assignment_preserves_zero_cost_context(
        self, stmt: HirAssign, func: HirFunction, clean_context: dict[str, set[str]]
    ) -> bool: ...
    def _clean_callable_context_before_try(
        self,
        target: HirTry,
        current_function: HirFunction | MirFunction | None,
    ) -> CleanCallableAnalysisContext: ...
    def _clean_callable_dict_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    def _clean_callable_dict_targets_from_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_dict_targets_from_dict_view_loop(
        self, stmt: HirFor, clean_callable_dict_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_dict_targets_from_list_iterator_loop(
        self, stmt: HirFor, clean_callable_list_iterator_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_dict_targets_from_list_loop(
        self,
        stmt: HirFor,
        clean_callable_list_names: set[str] | None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> set[str]: ...
    def _clean_callable_field_metadata_without_class_hint[ValueT](
        self,
        field_name: str,
        field_type: HirType | None,
        select: Callable[[ClassCallableFieldStorageMetadata], Mapping[str, ValueT]],
    ) -> ValueT | None: ...
    def _clean_callable_field_name_without_class_hint(
        self, field_name: str, field_type: HirType | None
    ) -> bool: ...
    def _clean_callable_list_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    def _clean_callable_list_targets_from_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_list_targets_from_dict_view_loop(
        self, stmt: HirFor, clean_callable_dict_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_list_targets_from_list_iterator_loop(
        self, stmt: HirFor, clean_callable_list_iterator_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_list_targets_from_list_loop(
        self,
        stmt: HirFor,
        clean_callable_list_names: set[str] | None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> set[str]: ...
    def _clean_callable_param_names(self, func: HirFunction | None) -> set[str]: ...
    def _clean_callable_return_layout_has_verified_exits(
        self, func: HirFunction, saw_return: bool
    ) -> bool: ...
    def _clean_callable_set_param_names(self, func: HirFunction | None) -> set[str]: ...
    def _clean_callable_storage_param_names_by_abi(
        self, func: HirFunction | None
    ) -> dict[str, str]: ...
    def _clean_callable_storage_return_targets(
        self, expr: HirCall
    ) -> list[HirFunction]: ...
    def _clean_callable_targets_from_array_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_array_names: set[str] | None,
        clean_callable_array_iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_array_loop(
        self, stmt: HirFor, clean_callable_array_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_targets_from_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_dict_view_loop(
        self, stmt: HirFor, clean_callable_dict_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_targets_from_list_iterator_loop(
        self, stmt: HirFor, clean_callable_list_iterator_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_targets_from_set_iterator_loop(
        self, stmt: HirFor, clean_callable_set_iterator_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_targets_from_set_loop(
        self, stmt: HirFor, clean_callable_set_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_targets_from_tuple_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_tuple_names: set[str] | None,
        clean_callable_tuple_iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_targets_from_tuple_loop(
        self, stmt: HirFor, clean_callable_tuple_names: set[str] | None
    ) -> set[str]: ...
    def _clean_callable_tuple_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    def _clean_callable_tuple_targets_from_dict_items_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]: ...
    def _clean_callable_tuple_targets_from_dict_items_loop(
        self, stmt: HirFor, clean_callable_dict_names: set[str] | None
    ) -> set[str]: ...
    def _clean_ref_callable_storage_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    def _clear_vref_callable_param_abi_metadata(
        self, _hir_module: HirModule
    ) -> None: ...
    def _collect_external_dependency_value_type_origins(
        self, hir_module: HirModule
    ) -> dict[str, str]: ...
    def _collect_function_value_targets(
        self, hir_module: HirModule
    ) -> list[HirFunction]: ...
    def _collect_legacy_callable_boundary_target(
        self, expr: HirExpression, names: set[str]
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names(
        self, hir_module: HirModule
    ) -> set[str]: ...
    def _collect_legacy_callable_storage_target_names_from_call(
        self, expr: HirCall, names: set[str]
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_call_target(
        self,
        expr: HirCall,
        names: set[str],
        resolved: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_cref_load(
        self,
        expr: HirCrefLoadExpr,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_dict(
        self, expr: HirDictLiteral, names: set[str], context: _LegacyCallableScanContext
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_expr(
        self,
        expr: HirExpression,
        names: set[str],
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_new(
        self, expr: HirNewExpr, names: set[str]
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_reference(
        self,
        expr: HirRefExpr | HirCrefExpr,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_sequence(
        self,
        elements: list[HirExpression],
        names: set[str],
        *,
        element_expected: HirType | None,
        context: _LegacyCallableScanContext,
        storage_kind: str,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_stmt(
        self,
        stmt: HirStatement,
        names: set[str],
        *,
        current_func: HirFunction | None = None,
        runtime_callable_names: set[str] | None = None,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_tuple(
        self,
        expr: HirTupleLiteral,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_var_decl(
        self,
        decl: HirVarDecl,
        names: set[str],
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_variant(
        self,
        expr: HirVariantConsExpr,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None: ...
    def _collect_legacy_callable_storage_target_names_from_vref_call(
        self, expr: HirCall, names: set[str]
    ) -> bool: ...
    def _collect_module_global_decls(
        self, hir_module: HirModule
    ) -> list[HirVarDecl]: ...
    def _collect_module_globals(self, hir_module: HirModule) -> list[MirGlobalVar]: ...
    def _collect_runtime_vref_method_names(self, hir_module: HirModule) -> set[str]: ...
    def _collect_runtime_vref_methods_for_protocol(
        self, protocol: HirProtocol, names: set[str]
    ) -> None: ...
    def _collect_runtime_vref_reachable_method_names(
        self, hir_module: HirModule
    ) -> set[str]: ...
    def _collect_runtime_vref_reachable_methods_for_protocol(
        self, protocol: HirProtocol, names: set[str]
    ) -> None: ...
    def _collect_runtime_vref_target_names(self, hir_module: HirModule) -> set[str]: ...
    def _collect_runtime_vref_target_names_from_expr(
        self, expr: HirExpression, names: set[str]
    ) -> None: ...
    def _collect_runtime_vref_target_names_from_function(
        self, func: HirFunction, names: set[str]
    ) -> None: ...
    def _collect_runtime_vref_target_names_from_type(
        self, typ: HirType | None, names: set[str]
    ) -> None: ...
    def _configure_exception_lowering(self, mf: MirFunction) -> None: ...
    def _configure_function_exception_abi_metadata(
        self, mf: MirFunction, func: HirFunction, *, is_method: bool
    ) -> None: ...
    def _configure_function_return_callable_abi(
        self, mf: MirFunction, func: HirFunction, return_type: HirType | None
    ) -> None: ...
    def _constructor_name(self, class_name: str, ctor: HirFunction | None) -> str: ...
    def _copy_zero_cost_support_clean_context(
        self, context: dict[str, set[str]]
    ) -> dict[str, set[str]]: ...
    def _declare_external_class_methods_once(
        self, cls: HirClass, mir: MirModule
    ) -> None: ...
    def _del_stmt_supports_zero_cost_fast_path(self, stmt: HirDel) -> bool: ...
    def _dict_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _dict_runtime_storage_supports_zero_cost_fast_path(
        self, typ: HirType | None
    ) -> bool: ...
    def _dict_value_callable_abi_for_clean_signature(
        self, dict_type: HirType | None
    ) -> str | None: ...
    def _dict_value_callable_storage_abi(
        self,
        dict_var: MirVar | None,
        dict_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _dict_value_list_elem_callable_abi_for_clean_signature(
        self, dict_type: HirType | None
    ) -> str | None: ...
    def _dict_value_tuple_callable_abis_for_clean_signature(
        self, dict_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _dict_value_tuple_dict_value_callable_abis_for_clean_signature(
        self, dict_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _dict_value_tuple_list_elem_callable_abis_for_clean_signature(
        self, dict_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
        self, dict_type: HirType | None
    ) -> NestedCallableAbis | None: ...
    def _dict_view_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _dict_view_iterator_decl_uses_clean_vref_storage(
        self,
        stmt: HirVarDecl,
        clean_vref_dict_view_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _dict_view_iterator_value_type(self, typ: HirType) -> HirType: ...
    def _dict_view_iterator_storage_type(
        self, iterator_type: HirType
    ) -> HirUnresolvedType: ...
    def _dict_view_iterator_dict_slot(self, iter_var: MirVar) -> MirVar: ...
    def _dict_view_iterator_index_slot(self, iter_var: MirVar) -> MirVar: ...
    def _dict_view_iterator_owned_slot(self, iter_var: MirVar) -> MirVar: ...
    def _dict_view_source_expr(self, expr: HirExpression) -> HirExpression: ...
    def _lower_dict_view_source(self, expr: HirExpression) -> MirVar: ...
    def _lower_dict_view_iter_call(
        self,
        expr: HirCall,
        obj_var: MirVar,
        owns_source: bool = False,
    ) -> tuple[MirVar, HirType | None]: ...
    def _lower_dict_view_membership(
        self, expr: HirExpression, needle_expr: HirExpression
    ) -> MirVar: ...
    def _lower_dict_values_membership(
        self, expr: HirExpression, needle_var: MirVar
    ) -> MirVar: ...
    def _lower_dict_items_membership(
        self, expr: HirExpression, needle_expr: HirExpression
    ) -> MirVar: ...
    def _alloc_initialized_slot(self, name: str, typ: HirType) -> MirVar: ...
    def _lower_dict_view_len(self, dict_var: MirVar, name: str) -> MirVar: ...
    def _lower_dict_values_len(self, dict_var: MirVar) -> MirVar: ...
    def _new_dict_view_membership_blocks(
        self, prefix: str
    ) -> object: ...
    def _new_dict_values_membership_blocks(
        self,
    ) -> object: ...
    def _lower_dict_view_membership_cond(
        self,
        idx_alloc: MirVar,
        len_var: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _DictViewMembershipBlocks,
        prefix: str,
    ) -> MirVar: ...
    def _lower_dict_values_membership_cond(
        self,
        idx_alloc: MirVar,
        len_var: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _DictViewMembershipBlocks,
    ) -> MirVar: ...
    def _lower_dict_values_membership_body(
        self,
        expr: HirExpression,
        dict_var: MirVar,
        idx_val: MirVar,
        needle_var: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _DictViewMembershipBlocks,
    ) -> None: ...
    def _lower_dict_items_membership_body(
        self,
        view_type: HirType,
        dict_var: MirVar,
        idx_val: MirVar,
        needle_key: MirVar,
        needle_value: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _DictViewMembershipBlocks,
    ) -> None: ...
    def _lower_dict_view_membership_found(
        self,
        result_alloc: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _DictViewMembershipBlocks,
    ) -> None: ...
    def _lower_dict_values_membership_found(
        self,
        result_alloc: MirVar,
        bool_type: HirPrimitiveType,
        blocks: _DictViewMembershipBlocks,
    ) -> None: ...
    def _lower_dict_view_step(
        self, step_block: MirBasicBlock, idx_alloc: MirVar, cond_label: str
    ) -> None: ...
    def _load_dict_view_membership_result(
        self, result_alloc: MirVar, bool_type: HirPrimitiveType, name: str
    ) -> MirVar: ...
    def _load_dict_values_membership_result(
        self, result_alloc: MirVar, bool_type: HirPrimitiveType
    ) -> MirVar: ...
    def _load_view_membership_operand(
        self, addr: MirVar, typ: HirType, name: str
    ) -> MirVar: ...
    def _dict_view_key_type(self, view_type: HirUnresolvedType) -> HirType: ...
    def _dict_view_value_type(self, view_type: HirUnresolvedType) -> HirType: ...
    def _lower_dict_view_key(
        self, dict_var: MirVar, key_type: HirType, idx_val: MirVar
    ) -> MirVar: ...
    def _lower_dict_view_value(
        self, dict_var: MirVar, value_type: HirType, idx_val: MirVar
    ) -> MirVar: ...
    def _tuple_elem_addr(
        self, tuple_ptr: MirVar, elem_type: HirType, index: int, name: str
    ) -> MirVar: ...
    def _lower_dict_items_membership_tuple_addr(
        self, needle_expr: HirExpression
    ) -> MirVar: ...
    def _lower_dict_items_membership_scan(
        self, expr: HirExpression, needle_key: MirVar, needle_value: MirVar
    ) -> MirVar: ...
    def _effective_vref_receiver_expr(self, expr: HirExpression) -> HirExpression: ...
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
    def _emit_exception_payload_dynamic_value_cleanup(
        self, payload_value: MirVar, type_value: MirVar
    ) -> None: ...
    def _emit_function_exit_cleanups(self) -> None: ...
    def _emit_module_global_finalizers(self) -> None: ...
    def _emit_module_global_initializers(self) -> None: ...
    def _emit_module_lifecycle_call(self, name: str) -> None: ...
    def _emit_pending_destructors(self) -> None: ...
    @property
    def _dynamic_cleanup_stack(self) -> MirVar | None: ...
    @property
    def _dynamic_temp_region_depth(self) -> int: ...
    @property
    def _dynamic_slot_vars(self) -> dict[str, MirVar]: ...
    @property
    def _loop_stack(self) -> list[CleanupLoopInfo]: ...
    def _class_has_cleanup_effect(self, class_name: str) -> bool: ...
    @property
    def _subscript_assigned_names(self) -> frozenset[str]: ...
    @property
    def _array_elem_guard_state(self) -> dict[str, tuple[MirVar, MirVar]]: ...
    @property
    def _field_assigned_names(self) -> frozenset[str]: ...
    @property
    def _has_ref_deref_assignment(self) -> bool: ...
    @property
    def _class_field_guard_state(self) -> dict[str, tuple[MirVar, MirVar, str]]: ...
    @property
    def _ref_owner_state(self) -> dict[str, tuple[MirVar, MirVar, MirVar]]: ...
    @property
    def _ref_expr_owners(self) -> dict[str, tuple[int, MirVar, MirVar]]: ...
    def _array_static_size_value(self, array_type: HirArrayType) -> int: ...
    def _init_dynamic_cleanup_stack(self) -> None: ...
    def _dynamic_slot_var_for_alloc(self, alloc: MirVar) -> MirVar: ...
    def _alloc_for_name(self, name: str) -> MirVar | None: ...
    def _emit_dynamic_cleanup_push(
        self,
        *,
        ptr_var: MirVar,
        kind: CleanupKind,
        hir_type: HirType | None,
        class_name: str | None = None,
        owns_heap: bool = False,
        guarded_elements: bool = False,
        guarded_fields: bool = False,
        slot_var: MirVar | None = None,
    ) -> MirVar | None: ...
    def _emit_dynamic_cleanup_destroy_slot(
        self,
        slot_var: MirVar,
        *,
        active_unwind: bool = False,
    ) -> None: ...
    def _emit_dynamic_cleanup_deactivate_for_alloc(self, alloc: MirVar) -> None: ...
    def _end_internal_module_function(self) -> None: ...
    def _exception_class_matches(
        self,
        raised_class: str,
        caught_name: str | None,
    ) -> bool: ...
    def _exception_class_matches_builtin_base(self, cls_name: str) -> bool: ...
    def _expr_call_is_clean_callable_iterator_construction(
        self,
        call: HirCall,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_calls_explicit_exception_abi_function(
        self,
        expr: HirExpression,
        current_func: HirFunction,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_creates_cleanup_temporary(self, expr: HirExpression) -> bool: ...
    def _expr_is_clean_callable_array_element(
        self, expr: HirExpression | None, clean_array_names: set[str] | None = None
    ) -> bool: ...
    def _expr_is_clean_callable_array_iterator_value(
        self,
        expr: HirExpression | None,
        clean_array_names: set[str] | None = None,
        clean_array_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_array_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_element(
        self,
        expr: HirExpression | None,
        clean_dict_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_literal(
        self,
        expr: HirDictLiteral,
        clean_locals: set[str] | None,
        clean_dict_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_subscript(
        self,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_dict_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_list_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_dict_view_iterator_value(
        self,
        expr: HirExpression | None,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_list_concat(
        self,
        expr: HirBinOp,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool: ...
    def _expr_is_clean_callable_list_element(
        self,
        expr: HirExpression | None,
        clean_list_names: set[str] | None = None,
        *,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_list_iterator_value(
        self,
        expr: HirExpression | None,
        clean_list_names: set[str] | None = None,
        clean_list_iterator_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_list_literal(
        self,
        expr: HirListLiteral,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool: ...
    def _clean_callable_list_subscript_source_result(
        self,
        expr: HirSubscript,
        result_type: HirType | None,
        obj_type: HirType | None,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool | None: ...
    def _expr_is_clean_callable_list_subscript(
        self,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool: ...
    def _expr_is_clean_callable_list_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_set_iterator_value(
        self,
        expr: HirExpression | None,
        clean_set_names: set[str] | None = None,
        clean_set_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_set_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_storage_value(
        self,
        expr: HirExpression | None,
        typ: HirType,
        expected: CallableStorageAbi | None,
        clean_storage_names: dict[str, str],
        clean_callable_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_element(
        self,
        expr: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_iterator_value(
        self,
        expr: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        clean_tuple_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_literal(
        self,
        expr: HirTupleLiteral,
        clean_locals: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_subscript(
        self,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool: ...
    def _expr_is_clean_callable_tuple_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_callable_value(
        self, expr: HirExpression | None, clean_locals: set[str] | None = None
    ) -> bool: ...
    def _expr_is_clean_callable_value_or_storage_element(
        self,
        expr: HirExpression | None,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_ref_callable_deref(self, expr: HirExpression | None) -> bool: ...
    def _expr_is_clean_ref_callable_storage_deref(
        self, expr: HirExpression | None, expected_kind: str | None = None
    ) -> bool: ...
    def _expr_is_clean_ref_callable_storage_source(
        self, expr: HirExpression | None
    ) -> bool: ...
    def _expr_is_clean_ref_callable_storage_value(
        self, expr: HirExpression | None, clean_ref_names: set[str] | None = None
    ) -> bool: ...
    def _expr_is_clean_ref_callable_tuple_deref(
        self, expr: HirExpression | None
    ) -> bool: ...
    def _expr_is_clean_vref_dict_view_iterator_value(
        self,
        expr: HirExpression | None,
        clean_vref_dict_view_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_clean_vref_list_iterator_value(
        self,
        expr: HirExpression | None,
        clean_vref_list_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_is_legacy_callable_boundary_source(
        self, expr: HirExpression | None
    ) -> bool: ...
    def _expr_is_legacy_callable_storage_element(
        self, expr: HirExpression | None
    ) -> bool: ...
    def _expr_is_top_level_legacy_callable_boundary_value(
        self,
        expr: HirExpression | None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_matches_clean_callable_storage(
        self,
        expr: HirExpression | None,
        typ: HirType,
        expected: CallableStorageAbi | None,
        clean_locals: set[str] | None = None,
    ) -> bool: ...
    def _expr_may_unwind_before_assignment_completes(
        self, expression: HirExpression, visiting: set[int]
    ) -> bool: ...
    def _expr_uses_dynamic_exception_abi_call(
        self,
        expr: HirExpression,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        allow_clean_vref_dispatch: bool = False,
    ) -> bool: ...
    def _expr_uses_runtime_callable_call(
        self,
        expr: HirExpression,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool: ...
    def _expr_uses_vref_dynamic_method_call(
        self, expr: HirExpression, *, allow_clean_dispatch: bool = False
    ) -> bool: ...
    def _function_abi_symbol_name(
        self, func: HirFunction, *, fallback_owner_name: str | None = None
    ) -> str: ...
    def _function_alias_decl_is_runtime_value(
        self, decl: HirVarDecl, *, runtime_callable_names: set[str] | None = None
    ) -> bool: ...
    def _function_alias_has_duck_params(self, target: HirFunction) -> bool: ...
    def _function_allows_owned_runtime_container_fast_path(
        self, func: HirFunction
    ) -> bool: ...
    def _function_allows_owned_runtime_container_fast_path_body(
        self, func: HirFunction, visiting: set[int]
    ) -> bool: ...
    def _function_allows_owned_runtime_container_fast_path_closure(
        self, func: HirFunction, visiting: set[int]
    ) -> bool: ...
    def _function_body_supports_zero_cost_fast_path(
        self,
        body: list[HirStatement],
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _function_contains_try(self, func: HirFunction) -> bool: ...
    def _function_decorators_support_zero_cost_fast_path(
        self, func: HirFunction
    ) -> bool: ...
    def _function_effective_return_type(self, func: HirFunction) -> HirType | None: ...
    def _function_explicit_exception_abi_reason(
        self, func: HirFunction
    ) -> ExceptionAbiFallbackReason | None: ...
    def _function_has_unsupported_catch_binding_payload_access(
        self, func: HirFunction
    ) -> bool: ...
    def _function_if_supports_zero_cost_fast_path(
        self,
        stmt: HirIf,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _function_is_exception_record_identity_helper(
        self, func: HirFunction
    ) -> bool: ...
    def _function_is_exception_record_identity_return(
        self,
        func: HirFunction,
        parameter_name: str,
        visiting: set[tuple[int, str]] | None = None,
    ) -> bool: ...
    def _function_is_unsupported_exception_abi_boundary(
        self, resolved: object
    ) -> bool: ...
    def _function_match_supports_zero_cost_fast_path(
        self,
        stmt: HirMatch,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _function_payload_borrow_effect_summary(
        self, function: HirFunction
    ) -> ExceptionEffectSummary: ...
    def _function_returns_clean_callable_array_value(
        self, func: HirFunction
    ) -> bool: ...
    def _function_returns_clean_callable_dict_value(
        self, func: HirFunction
    ) -> bool: ...
    def _function_returns_clean_callable_list_value(
        self, func: HirFunction
    ) -> bool: ...
    def _function_returns_clean_callable_set_value(self, func: HirFunction) -> bool: ...
    def _function_returns_clean_callable_storage_value(
        self, func: HirFunction
    ) -> bool: ...
    def _function_returns_clean_callable_tuple_value(
        self, func: HirFunction
    ) -> bool: ...
    def _function_returns_clean_callable_value(self, func: HirFunction) -> bool: ...
    def _function_returns_clean_ref_callable_storage_value(
        self, func: HirFunction
    ) -> bool: ...
    def _function_signature(
        self, func: HirFunction, *, cls: HirClass | None = None
    ) -> MirFunction: ...
    def _function_signature_supports_no_unwind_container_fast_path(
        self, func: HirFunction
    ) -> bool: ...
    def _function_stmt_base_supports_zero_cost_fast_path(
        self,
        stmt: HirStatement,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _function_stmt_expressions_support_zero_cost_fast_path(
        self, stmt: HirStatement, func: HirFunction, clean_context: dict[str, set[str]]
    ) -> bool: ...
    def _function_stmt_supports_zero_cost_fast_path(
        self,
        stmt: HirStatement,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _function_support_body_can_fallthrough(
        self, body: Sequence[HirStatement]
    ) -> bool: ...
    def _function_support_stmt_can_fallthrough(self, stmt: HirStatement) -> bool: ...
    def _function_supports_zero_cost_fast_path(self, func: HirFunction) -> bool: ...
    def _function_supports_zero_cost_fast_path_uncached(
        self, func: HirFunction
    ) -> bool: ...
    def _internal_module_function_exception_lowering_mode(
        self, name: str
    ) -> ExceptionLoweringMode: ...
    def _internal_module_function_supports_zero_cost_lifecycle(
        self, name: str
    ) -> bool: ...
    def _is_array_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_class_constraint_param_template(self, func: HirFunction) -> bool: ...
    def _is_class_interface_method(self, method: HirFunction) -> bool: ...
    def _is_class_member_alias(self, func: HirFunction) -> bool: ...
    def _is_class_vref_surface_method(self, method: HirFunction) -> bool: ...
    def _is_dict_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_hash_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_dict_view_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_dict_view_type(self, typ: HirType | None) -> bool: ...
    def _hash_iterator_storage_type(
        self, iterator_type: HirUnresolvedType
    ) -> HirUnresolvedType: ...
    def _hash_iterator_spec(self, iterator_type: HirType) -> _HashIteratorSpec: ...
    def _hash_iterator_collection_slot(
        self, iter_var: MirVar, iterator_type: HirType, spec: _HashIteratorSpec
    ) -> MirVar: ...
    def _hash_iterator_index_slot(
        self, iter_var: MirVar, spec: _HashIteratorSpec
    ) -> MirVar: ...
    def _hash_iterator_owned_slot(
        self, iter_var: MirVar, spec: _HashIteratorSpec
    ) -> MirVar: ...
    def _prepare_hash_iterator_targets(
        self,
        target_specs: list[tuple[str, HirType, str]],
        spec: _HashIteratorSpec,
        mf: MirFunction,
        int64_type: HirType,
    ) -> tuple[
        list[tuple[str, MirVar | None]],
        dict[str, MirVar],
        MirVar | None,
    ]: ...
    def _lower_hash_iterator_condition(
        self,
        *,
        iterator_type: HirType,
        iter_var: MirVar,
        spec: _HashIteratorSpec,
        mf: MirFunction,
        int64_type: HirType,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
    ) -> tuple[
        MirVar,
        MirVar,
        MirVar,
        CallableStorageAbi | None,
        CallableStorageMetadata,
    ]: ...
    def _lower_hash_iterator_body(
        self,
        *,
        stmt: HirFor,
        spec: _HashIteratorSpec,
        mf: MirFunction,
        iter_var: MirVar,
        idx_addr: MirVar,
        idx_val: MirVar,
        collection_var: MirVar,
        collection_callable_storage_abi: CallableStorageAbi | None,
        elem_metadata: CallableStorageMetadata,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        loop_index_alloc: MirVar | None,
    ) -> None: ...
    def _lower_hash_iter_call(
        self,
        expr: HirCall,
        obj_var: MirVar,
        owns_source: bool = False,
    ) -> tuple[MirVar, HirType | None]: ...
    def _prepare_hash_index_targets(
        self,
        *,
        target_specs: list[tuple[str, HirType, str]],
        value_callable_abi: str | None,
        value_callable_storage_abi: CallableStorageAbi | None,
        elem_metadata: CallableStorageMetadata,
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]: ...
    def _build_hash_index_cfg(
        self,
        *,
        mf: MirFunction,
        collection_var: MirVar,
        len_opcode: Opcode,
        value_prefix: str,
        int64_type: HirType,
    ) -> tuple[
        MirVar,
        MirVar,
        MirBasicBlock,
        MirBasicBlock,
        MirBasicBlock,
        MirBasicBlock,
    ]: ...
    def _lower_hash_index_body(
        self,
        *,
        stmt: HirFor,
        mf: MirFunction,
        value_prefix: str,
        value_type: HirType,
        value_callable_abi: str | None,
        value_callable_storage_abi: CallableStorageAbi | None,
        addr_opcode: Opcode,
        addr_meta_key: str,
        collection_var: MirVar,
        collection_callable_storage_abi: CallableStorageAbi | None,
        elem_metadata: CallableStorageMetadata,
        idx_val: MirVar,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
    ) -> None: ...
    def _advance_hash_index(
        self,
        *,
        mf: MirFunction,
        value_prefix: str,
        int64_type: HirType,
        idx_alloc: MirVar,
    ) -> None: ...
    def _is_duck_param_template(self, func: HirFunction) -> bool: ...
    def _is_exception_record_type(self, value_type: HirType | None) -> bool: ...
    def _is_generic_class_template(self, cls: HirClass) -> bool: ...
    def _is_generic_function_template(self, func: HirFunction) -> bool: ...
    def _is_kwargs_template(self, func: HirFunction) -> bool: ...
    def _is_legacy_callable_storage_target(self, func: HirFunction) -> bool: ...
    def _is_legacy_callable_storage_target_name(self, lowered_name: str) -> bool: ...
    def _is_list_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _list_iterator_storage_type(self, iterator_type: HirType) -> HirUnresolvedType: ...
    def _list_iterator_list_slot(
        self, iter_var: MirVar, iterator_type: HirType
    ) -> MirVar: ...
    def _list_iterator_index_slot(
        self, iter_var: MirVar, iterator_type: HirType
    ) -> MirVar: ...
    def _list_iterator_owned_slot(
        self, iter_var: MirVar, iterator_type: HirType
    ) -> MirVar: ...
    def _lower_list_iter_call(
        self,
        expr: HirCall,
        obj_var: MirVar,
        owns_source: bool = False,
    ) -> tuple[MirVar, HirType | None]: ...
    def _is_none_type(self, _value_type: HirType | None) -> bool: ...
    def _is_set_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_signature_only_interface(self, func: HirFunction) -> bool: ...
    def _is_tuple_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _tuple_iterator_storage_type(self, iterator_type: HirType) -> HirType: ...
    def _tuple_iterator_tuple_type(self, typ: HirType) -> HirTupleType: ...
    def _tuple_iterator_tuple_slot(
        self, iter_var: MirVar, iterator_type: HirType
    ) -> MirVar: ...
    def _tuple_iterator_index_slot(self, iter_var: MirVar) -> MirVar: ...
    def _lower_tuple_iter_call(
        self, expr: HirCall
    ) -> tuple[MirVar, HirType | None]: ...
    def _is_union_param_template(self, func: HirFunction) -> bool: ...
    def _is_varargs_template(self, func: HirFunction) -> bool: ...
    def _is_vref_protocol_method(self, method: HirFunction) -> bool: ...
    def _iter_class_surface_declarations(
        self, hir_module: HirModule
    ) -> Iterator[HirNode]: ...
    def _iter_namespace_class_declarations(
        self, hir_module: HirModule
    ) -> Iterator[HirClass]: ...
    def _iterator_iter_method_supports_zero_cost_fast_path(
        self, method: HirFunction | None
    ) -> bool: ...
    def _iterator_next_method_supports_zero_cost_fast_path(
        self, method: HirFunction | None
    ) -> bool: ...
    def _iterator_protocol_stmt_supports_zero_cost_fast_path(
        self, stmt: HirFor
    ) -> bool: ...
    def _iterator_source_is_owned(self, source: HirExpression) -> bool: ...
    def _store_iterator_owned_flag(
        self, owned_slot: MirVar, owns_source: bool
    ) -> None: ...
    def _is_pointer_like_mir_var(self, value_var: MirVar) -> bool: ...
    def _legacy_callable_boundary_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    def _legacy_callable_scan_context(
        self,
        expr: HirExpression,
        expected_type: HirType | None,
        *,
        allow_clean_callable: bool,
    ) -> _LegacyCallableScanContext: ...
    def _legacy_exception_abi_reason_is_allowed_boundary(
        self, reason: ExceptionAbiFallbackReason | None
    ) -> bool: ...
    def _legacy_thrown_names_from_summary(
        self, summary: ExceptionEffectSummary
    ) -> set[str] | None: ...
    def _list_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _list_elem_dict_tuple_callable_abis_for_clean_signature(
        self, list_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
        self, list_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
        self, typ: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
        self, typ: HirType | None
    ) -> NestedCallableAbis | None: ...
    def _list_elem_dict_value_callable_abi_for_clean_signature(
        self, typ: HirType | None
    ) -> str | None: ...
    def _list_elem_list_elem_callable_abi_for_clean_signature(
        self, list_type: HirType | None
    ) -> str | None: ...
    def _list_elem_tuple_callable_abis_for_clean_signature(
        self, list_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_tuple_dict_value_callable_abis_for_clean_signature(
        self, list_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_tuple_list_elem_callable_abis_for_clean_signature(
        self, list_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
        self, list_type: HirType | None
    ) -> NestedCallableAbis | None: ...
    def _list_element_callable_storage_abi(
        self,
        list_var: MirVar | None,
        list_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _list_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_list_names: set[str] | None = None,
        clean_list_iterator_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool: ...
    def _list_iterator_decl_uses_clean_vref_storage(
        self, stmt: HirVarDecl, clean_vref_list_iterator_names: set[str] | None = None
    ) -> bool: ...
    def _list_iterator_value_type(self, typ: HirType) -> HirType: ...
    def _prepare_list_iterator_targets(
        self,
        *,
        target_specs: list[tuple[str, HirType, str]],
        elem_metadata: CallableStorageMetadata,
    ) -> tuple[list[tuple[str, MirVar | None]], dict[str, MirVar]]: ...
    def _build_list_iterator_condition(
        self,
        *,
        iterator_type: HirType,
        iter_var: MirVar,
        mf: MirFunction,
        int64_type: HirType,
        body_block: MirBasicBlock,
        merge_block: MirBasicBlock,
    ) -> tuple[MirVar, MirVar, MirVar]: ...
    def _lower_list_iterator_body(
        self,
        *,
        stmt: HirFor,
        mf: MirFunction,
        elem_type: HirType,
        list_var: MirVar,
        idx_addr: MirVar,
        idx_val: MirVar,
        loop_index_alloc: MirVar | None,
        target_specs: list[tuple[str, HirType, str]],
        target_allocs: dict[str, MirVar],
        list_callable_storage_abi: CallableStorageAbi | None,
        elem_callable_storage_abi: CallableStorageAbi | None,
        elem_metadata: CallableStorageMetadata,
    ) -> None: ...
    def _local_exact_class_value_decl_supports_zero_cost_fast_path(
        self, stmt: HirVarDecl, typ: HirType | None
    ) -> bool: ...
    def _local_var_decl_supports_zero_cost_fast_path(
        self,
        stmt: HirVarDecl,
        current_func: HirFunction,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_vref_list_iterator_names: set[str] | None = None,
        clean_vref_dict_view_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _lower_class(self, cls: HirClass, mir: MirModule) -> None: ...
    def _lower_class_once(self, cls: HirClass, mir: MirModule) -> None: ...
    def _lower_function(self, func: HirFunction) -> MirFunction: ...
    def _lower_alloc_call(
        self, expr: HirCall
    ) -> tuple[MirVar, HirType | None]: ...
    def _lower_dealloc_call(
        self, expr: HirCall
    ) -> tuple[MirVar, HirType | None]: ...
    def _lower_len_call(
        self, expr: HirCall
    ) -> tuple[MirVar, HirType | None]: ...
    def _lower_iter_call(
        self, expr: HirCall
    ) -> tuple[MirVar, HirType | None]: ...
    def _lower_var_redefinition(self, decl: HirVarDecl) -> bool: ...
    def _lower_ctor_var_decl(self, decl: HirVarDecl, call: HirCall) -> None: ...
    def _lower_runtime_function_alias_decl(self, decl: HirVarDecl) -> None: ...
    def _lower_var_initializer(
        self,
        *,
        decl: HirVarDecl,
        alloc_var: MirVar,
        decl_type: HirType | None,
        force_legacy_callable_storage: bool,
        struct_hint: str | None,
    ) -> None: ...
    def _direct_constructor_call(
        self, expr: HirExpression | None
    ) -> HirCall | None: ...
    def _constructor_class_for_call(self, call: HirCall) -> HirClass | None: ...
    def _emit_constructor_assignment_to_target(
        self,
        stmt: HirAssign,
        *,
        is_constructor_field_initializer: bool,
        target_type_hint: HirType | None = None,
    ) -> bool: ...
    def _lower_constructor_arg_exprs(
        self, ctor: HirFunction | None, call: HirCall
    ) -> list[MirVar]: ...
    def _emit_constructor_call(
        self,
        *,
        class_name: str,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
        unwind_label: str | None = None,
    ) -> None: ...
    def _emit_class_destructor_for_addr(
        self, address: MirVar, class_name: str | None
    ) -> None: ...
    def _emit_variant_destructor_for_addr(
        self, address: MirVar, variant_type: HirType | None
    ) -> None: ...
    def _emit_destructor_for_address(
        self, addr: MirVar, typ: HirType | None
    ) -> None: ...
    def _function_alias_is_runtime_value(self, decl: HirVarDecl) -> bool: ...
    def _callable_name_has_later_legacy_assignment(
        self,
        name: str,
        *,
        current_func: HirFunction | None = None,
        start_after: HirStatement | None = None,
        redefinition_only: bool = False,
    ) -> bool: ...
    def _tuple_iterator_decl_callable_abis(
        self, decl: HirVarDecl, decl_type: HirType | None
    ) -> tuple[str | None, ...] | None: ...
    def _tuple_initializer_source_callable_abis(
        self, initializer: HirExpression | None
    ) -> tuple[str | None, ...] | None: ...
    def _is_ref_like_type(self, typ: HirType | None) -> bool: ...
    def _module_global_for_decl(self, declaration: HirVarDecl) -> MirVar | None: ...
    def _emit_class_assign_for_decl(
        self, decl: HirVarDecl, target: MirVar
    ) -> bool: ...
    def _reject_clean_callable_to_legacy_slot_if_needed(
        self,
        alloc: MirVar,
        value: MirVar,
        source_expr: HirExpression | None = None,
        *,
        force_legacy_slot: bool = False,
    ) -> MirVar: ...
    def _copy_callable_storage_abi_preserving_existing(
        self, target: MirVar, source: MirVar | None
    ) -> None: ...
    def _register_owned_iterator(
        self, name: str, value_type: HirType | None, *, initialized: bool = True
    ) -> None: ...
    def _register_owned_dict_view(
        self, name: str, value_type: HirType | None, *, initialized: bool = True
    ) -> None: ...
    def _register_owned_type_object_result(
        self, name: str, value_type: HirType | None
    ) -> None: ...
    def _has_registered_cleanup_owner(self, variable_name: str) -> bool: ...
    def _register_initialized_class_cleanup(
        self, variable_name: str, class_name: str, *, initialized: bool = True
    ) -> None: ...
    def _discard_class_cleanup_for_var(self, variable: MirVar) -> None: ...
    def _guard_class_cleanup_for_name(self, variable_name: str) -> MirVar | None: ...
    def _emit_registered_cleanup_before_store(
        self, variable_name: str
    ) -> MirVar | None: ...
    def _mark_cleanup_owner_reinitialized(
        self,
        variable_name: str,
        *,
        push_dynamic_slot: bool = True,
    ) -> None: ...
    def _new_cleanup_owner_flag(self, name: str, *, initialized: bool = True) -> MirVar: ...
    def _store_class_cleanup_initialized_flag(
        self, flag: MirVar | None, value: bool
    ) -> None: ...
    def _sync_assignment_callable_storage_metadata(
        self, alloc: MirVar, value: MirVar
    ) -> None: ...
    def _lower_method(self, func: HirFunction, cls: HirClass) -> MirFunction: ...
    def _lower_method_body(
        self,
        func: HirFunction,
        cls: HirClass,
        *,
        symbol_name: str,
        source_name: str | None,
    ) -> MirFunction: ...
    def _lower_module_fini_function(self) -> MirFunction: ...
    def _lower_module_init_function(self) -> MirFunction: ...
    def _lower_protocol_defaults(
        self, protocol: HirProtocol, mir: MirModule
    ) -> None: ...
    def _lower_stmt(self, _statement: HirStatement) -> None: ...
    def _lowered_function_name(self, func: HirFunction) -> str: ...
    def _mark_clean_callable_field_storage(self, hir_module: HirModule) -> None: ...
    def _materialize_param_slots(
        self, pending: list[tuple[HirParam, MirVar, str | None]]
    ) -> None: ...
    def _merge_zero_cost_support_clean_context(
        self,
        target: dict[str, set[str]],
        fallthrough_contexts: list[dict[str, set[str]]],
    ) -> None: ...
    def _method_binds_receiver(self, _method: HirFunction | None) -> bool: ...
    def _method_decorators_support_zero_cost_fast_path(
        self, func: HirFunction
    ) -> bool: ...
    def _method_owner_supports_zero_cost_fast_path(
        self, func: HirFunction, class_name: str
    ) -> bool: ...
    def _mir_function_uses_zero_cost_exception_abi(self, func: MirFunction) -> bool: ...
    def _missing_imported_dependency_base_supports_zero_cost_storage(
        self, cls: HirClass
    ) -> bool: ...
    def _module_function_lowering_should_skip(self, func: HirFunction) -> bool: ...
    def _module_global_call_is_zero_cost_data_construction(
        self, call: HirCall
    ) -> bool: ...
    def _module_global_callable_abi(self, decl: HirVarDecl) -> str | None: ...
    def _module_global_class_initializer_is_zero_cost_safe(
        self, decl: HirVarDecl, class_name: str
    ) -> bool: ...
    def _module_global_class_supports_zero_cost_lifecycle(
        self, cls: HirClass
    ) -> bool: ...
    def _module_global_cleanup_is_zero_cost_safe(self, typ: HirType | None) -> bool: ...
    def _module_global_initializer_is_zero_cost_safe(
        self, initializer: HirExpression
    ) -> bool: ...
    def _module_global_is_zero_cost_main_safe(self, decl: HirVarDecl) -> bool: ...
    def _module_lifecycle_is_zero_cost_main_safe(self) -> bool: ...
    def _module_lifecycle_supports_zero_cost_fast_path(
        self, hir_module: HirModule
    ) -> bool: ...
    def _needs_module_lifecycle_functions(self) -> bool: ...
    def _new_receiver_class_value_requires_cleanup(
        self, target_type: HirType
    ) -> bool: ...
    def _normalize_vref_type_for_key(self, typ: HirType) -> HirType: ...
    def _operator_expr_calls_unbridgeable_explicit_exception_abi_function(
        self, expr: HirBinOp
    ) -> bool: ...
    def _owned_runtime_container_body_allows_fast_path(
        self,
        body: Sequence[HirStatement],
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _owned_runtime_container_if_allows_fast_path(
        self,
        stmt: HirIf,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _owned_runtime_container_match_allows_fast_path(
        self,
        stmt: HirMatch,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _owned_runtime_container_stmt_allows_fast_path(
        self,
        stmt: HirStatement,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _owned_runtime_container_stmt_expressions_allow_fast_path(
        self,
        stmt: HirStatement,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool: ...
    def _owned_runtime_container_var_decl_allows_fast_path(
        self, stmt: HirVarDecl, func: HirFunction, clean_context: dict[str, set[str]]
    ) -> bool: ...
    def _preallocate_implicit_destructure_locals(self, func: HirFunction) -> None: ...
    def _prepare_vref_callable_param_abi_metadata(
        self, hir_module: HirModule
    ) -> None: ...
    def _protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(
        self, expr: HirExpression
    ) -> bool: ...
    def _protocol_runtime_key(self, typ: HirType | None) -> str | None: ...
    def _push_constructor_cleanup_context(self, class_name: str) -> None: ...
    def _raise_supports_zero_cost_fast_path(
        self,
        stmt: HirRaise,
        visiting: set[int] | None = None,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool: ...
    def _ref_inner_callable_storage_abi(
        self,
        ref_var: MirVar | None,
        ref_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _reject_unsupported_exception_abi_fallback(
        self, mf: MirFunction, func: HirFunction
    ) -> None: ...
    def _resolved_constructor_for_call(self, call: HirCall) -> HirFunction | None: ...
    def _runtime_callable_assignment_target_type(
        self, target: HirExpression, current_func: HirFunction | None
    ) -> HirType | None: ...
    def _update_clean_callable_names_from_stmt(
        self,
        stmt: HirStatement,
        clean_callable_names: set[str],
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> None: ...
    def _runtime_callable_local_names(self, func: HirFunction) -> set[str]: ...
    def _runtime_container_element_supports_zero_cost_fast_path(
        self, typ: HirType | None
    ) -> bool: ...
    def _runtime_container_signature_supports_zero_cost_fast_path(
        self, typ: HirType | None
    ) -> bool: ...
    def _runtime_type_id(self, typ: HirType | None) -> int: ...
    def _runtime_vref_requirement_method(
        self,
        cls: HirClass,
        protocol: HirProtocol,
        method: HirProtocolMethod,
        protocol_type: HirType,
    ) -> HirFunction | None: ...
    def _sequence_protocol_expr_calls_unbridgeable_explicit_exception_abi_function(
        self, expr: HirBinOp
    ) -> bool: ...
    def _sequence_protocol_method_supports_zero_cost_fast_path(
        self, method: HirFunction | None
    ) -> bool: ...
    def _sequence_protocol_methods_support_zero_cost_fast_path(
        self, len_method: HirFunction | None, getitem_method: HirFunction | None
    ) -> bool: ...
    def _sequence_protocol_stmt_supports_zero_cost_fast_path(
        self, stmt: HirFor
    ) -> bool: ...
    def _set_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool: ...
    def _set_elem_callable_abi_for_clean_signature(
        self, typ: HirType | None
    ) -> str | None: ...
    def _set_element_callable_storage_abi(
        self,
        set_var: MirVar | None,
        set_callable_storage_abi: CallableStorageAbi | None = None,
    ) -> CallableStorageAbi | None: ...
    def _set_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_set_names: set[str] | None = None,
        clean_set_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _set_iterator_value_type(self, typ: HirType) -> HirType: ...
    def _set_literal_matches_clean_callable_storage(
        self,
        expr: HirSetLiteral,
        set_type: HirType,
        clean_locals: set[str] | None = None,
    ) -> bool: ...
    def _setitem_stmt_calls_unbridgeable_explicit_exception_abi_function(
        self, stmt: HirStatement
    ) -> bool: ...
    def _setup_function_exception_state(self, mf: MirFunction) -> None: ...
    def _should_externalize_imported_dependency(self, decl: HirNode) -> bool: ...
    def _statement_dynamic_call_effect_summary(
        self,
        stmt: HirStatement,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        allow_clean_vref_dispatch: bool = False,
    ) -> ExceptionEffectSummary: ...
    def _static_function_uses_unbridgeable_explicit_exception_abi(
        self, resolved: HirFunction | None
    ) -> bool: ...
    def _stmt_calls_explicit_exception_abi_function(
        self,
        stmt: HirStatement,
        current_func: HirFunction,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool: ...
    def _stmt_expressions(self, stmt: HirStatement) -> list[HirExpression]: ...
    def _stmt_uses_iterator_protocol_lowering(self, stmt: HirStatement) -> bool: ...
    def _stmt_uses_sequence_protocol_lowering(self, stmt: HirStatement) -> bool: ...
    def _terminate_open_function_block(self) -> None: ...
    def _try_supports_zero_cost_fast_path(
        self,
        stmt: HirTry,
        current_func: HirFunction | None = None,
        visiting: set[int] | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool: ...
    def _tuple_child_callable_storage_abi(
        self, tuple_callable_storage_abi: CallableStorageAbi | None, index: int
    ) -> CallableStorageAbi | None: ...
    def _tuple_child_callable_storage_abis(
        self, tuple_callable_storage_abi: CallableStorageAbi | None
    ) -> tuple[CallableStorageAbi | None, ...]: ...
    def _tuple_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool: ...
    def _tuple_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_tuple_names: set[str] | None = None,
        clean_tuple_iterator_names: set[str] | None = None,
    ) -> bool: ...
    def _tuple_iterator_value_type(self, typ: HirType) -> HirType: ...
    def _tuple_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _tuple_static_subscript_callable_storage_child_abi(
        self, expr: HirSubscript, storage_abi: CallableStorageAbi | None
    ) -> CallableStorageAbi | None: ...
    def _tuple_type_callable_abis_for_clean_signature(
        self, tuple_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _tuple_type_dict_value_callable_abis_for_clean_signature(
        self, tuple_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _tuple_type_list_elem_callable_abis_for_clean_signature(
        self, tuple_type: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _tuple_type_ref_inner_callable_abis_for_clean_signature(
        self, typ: HirType | None
    ) -> OptionalCallableAbis | None: ...
    def _tuple_type_tuple_elem_callable_abis_for_clean_signature(
        self, tuple_type: HirType | None
    ) -> NestedCallableAbis | None: ...
    def _type_can_use_clean_callable_storage_context(
        self, _typ: HirType | None
    ) -> bool: ...
    def _type_contains_clean_vref_receiver_storage(
        self, typ: HirType | None
    ) -> bool: ...
    def _type_contains_explicit_dynamic_exception_abi(
        self, typ: HirType | None
    ) -> bool: ...
    def _type_contains_raw_dynamic_callable_storage(
        self, typ: HirType | None
    ) -> bool: ...
    def _type_contains_runtime_callable_storage(self, typ: HirType | None) -> bool: ...
    def _type_has_clean_callable_storage(self, typ: HirType | None) -> bool: ...
    def _type_has_top_level_callable_storage_kind(
        self, typ: HirType | None, kind: str
    ) -> bool: ...
    def _type_is_clean_vref_storage_container(self, typ: HirType | None) -> bool: ...
    def _type_is_top_level_callable_array(self, typ: HirType | None) -> bool: ...
    def _type_is_top_level_callable_dict_value(self, typ: HirType | None) -> bool: ...
    def _type_is_top_level_callable_list(self, typ: HirType | None) -> bool: ...
    def _type_is_top_level_callable_set(self, typ: HirType | None) -> bool: ...
    def _type_is_top_level_callable_tuple(self, typ: HirType | None) -> bool: ...
    def _type_is_top_level_vref_dict_value(self, typ: HirType | None) -> bool: ...
    def _type_is_top_level_vref_list(self, typ: HirType | None) -> bool: ...
    def _type_is_top_level_vref_tuple(self, typ: HirType | None) -> bool: ...
    def _type_is_vref_like(self, typ: HirType | None) -> bool: ...
    def _type_is_vref_tuple(self, typ: HirType | None) -> bool: ...
    def set_zero_cost_cleanup_landing(self, active: bool) -> bool: ...
    def _owned_cleanup_may_unwind(self, typ: HirType, visiting: set[str] | None = None) -> bool: ...
    def _owned_cleanup_has_user_destructor(
        self, typ: HirType, visiting: set[str] | None = None
    ) -> bool: ...
    def _type_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _type_object_constructor_arg_key_items(
        self, entry: MirTypeObjectConstructorEntry
    ) -> tuple[tuple[HirType | None, str | None], ...]: ...
    def _type_supports_zero_cost_fast_path(
        self, typ: HirType | None, *, allow_top_level_dynamic_data: bool = True
    ) -> bool: ...
    def _update_clean_callable_context_from_stmt(
        self,
        stmt: HirStatement,
        clean_callable_names: set[str],
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> None: ...
    def _update_vref_callable_param_abi_metadata(
        self,
        interface_method: HirFunction | HirProtocolMethod,
        actual_methods: list[HirFunction],
    ) -> None: ...
    def _update_zero_cost_support_context_from_assign(
        self, stmt: HirAssign, clean_context: dict[str, set[str]]
    ) -> None: ...
    def _update_zero_cost_support_context_from_for_targets(
        self, stmt: HirFor, clean_context: dict[str, set[str]]
    ) -> None: ...
    def _update_zero_cost_support_context_from_linear_stmt(
        self, stmt: HirStatement, func: HirFunction, clean_context: dict[str, set[str]]
    ) -> None: ...
    def _update_zero_cost_support_context_from_match_case(
        self, case: HirMatchCase, clean_context: dict[str, set[str]]
    ) -> None: ...
    def _update_zero_cost_support_context_from_var_decl(
        self, stmt: HirVarDecl, func: HirFunction, clean_context: dict[str, set[str]]
    ) -> None: ...
    def _uses_zero_cost_exceptions(self) -> bool: ...
    def _variant_member_callable_storage_abi(
        self, variant_callable_storage_abi: CallableStorageAbi | None, index: int
    ) -> CallableStorageAbi | None: ...
    def _variant_member_supports_zero_cost_fast_path(
        self, typ: HirType, *, allow_top_level_dynamic_data: bool = False
    ) -> bool: ...
    def _variant_needs_cleanup(self, value_type: HirType | None) -> bool: ...
    def _vref_class_for_target_name(self, target_name: str) -> HirClass | None: ...
    def _vref_class_interface_methods(self, cls: HirClass) -> list[HirFunction]: ...
    def _vref_class_interface_methods_for_target_name(
        self, target_name: str
    ) -> list[HirFunction]: ...
    def _vref_dynamic_call_actual_methods(self, call: HirCall) -> list[HirFunction]: ...
    def _vref_dynamic_call_can_use_clean_abi(self, call: HirCall) -> bool: ...
    def _vref_expr_actual_class(self, expr: HirVrefExpr) -> HirClass | None: ...
    def _vref_expr_class_value_call_cleanup_temporary_can_use_clean_abi(
        self, expr: HirExpression
    ) -> bool: ...
    def _vref_expr_cleanup_temporary_can_use_clean_abi(
        self, expr: HirExpression
    ) -> bool: ...
    def _vref_method_accepts_interface_call(
        self, candidate: HirFunction, interface_method: HirFunction
    ) -> bool: ...
    def _vref_method_param_uses_clean_callable_abi(
        self,
        method: HirFunction,
        param_index: int,
    ) -> bool: ...
    def _vref_method_requires_legacy_actual_abi(self, method: HirFunction) -> bool: ...
    def _vref_method_value_params(self, method: HirFunction) -> list[HirParam]: ...
    def _vref_param_declared_type(self, param: HirParam) -> HirType | None: ...
    def _vref_param_type_can_use_clean_callable_storage_abi(
        self, typ: HirType | None
    ) -> bool: ...
    def _vref_param_type_matches(
        self, actual: HirType | None, expected: HirType | None
    ) -> bool: ...
    def _vref_receiver_call_arg_can_use_clean_abi(self, arg: HirExpression) -> bool: ...
    def _vref_receiver_expr_can_use_clean_abi(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_index_expr_can_use_clean_abi(
        self, expr: HirExpression
    ) -> bool: ...
    def _vref_receiver_is_clean_function_call_result(
        self, expr: HirExpression
    ) -> bool: ...
    def _vref_receiver_is_clean_new_ref(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_is_dict_value_element(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_is_direct_ref_deref(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_is_direct_ref_deref_path(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_is_dynamic_tuple_element(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_is_list_element(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_is_static_tuple_element(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_is_type_object_owned_result_view(
        self, expr: HirExpression
    ) -> bool: ...
    def _vref_receiver_is_vref_tuple_dict_value(self, expr: HirExpression) -> bool: ...
    def _vref_receiver_is_vref_tuple_list_element(
        self, expr: HirExpression
    ) -> bool: ...
    def _vref_receiver_owned_container_call_result_is_supported(
        self, expr: HirExpression
    ) -> bool: ...
    def _vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(
        self, arg: HirExpression, *, allow_vref_storage_value: bool = False
    ) -> bool: ...
    def _vref_receiver_storage_expr_can_use_clean_abi(
        self, expr: HirExpression
    ) -> bool: ...
    def _vref_runtime_class_actual_method(
        self, actual_cls: HirClass, interface_method: HirFunction
    ) -> HirFunction | None: ...
    def _vref_runtime_classes_for_target(self, target_name: str) -> list[HirClass]: ...
    def _walk_expressions(self, expr: HirExpression) -> Iterator[HirExpression]: ...
    def _walk_reachable_statements(
        self, body: Sequence[HirStatement]
    ) -> Iterator[HirStatement]: ...
    def _walk_statements(
        self, body: Sequence[HirStatement]
    ) -> Iterator[HirStatement]: ...
    def _zero_cost_catch_binding_needs_dynamic_payload(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None = None,
    ) -> bool: ...
    def _zero_cost_eh_region(
        self, region: MirEHRegion
    ) -> AbstractContextManager[MirEHRegion]: ...
    def _zero_cost_support_clean_context_from_function(
        self, func: HirFunction
    ) -> dict[str, set[str]]: ...
    def _zero_cost_try_body_effect_summary(
        self,
        stmt: HirTry,
        current_func: HirFunction | None,
        visiting: set[int] | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        bare_raise_exception_names: set[str] | None = None,
        record_view_reraise_names: set[str] | None = None,
        record_view_container_names: set[str] | None = None,
    ) -> ExceptionEffectSummary: ...
    def _zero_cost_try_nested_raise_ids(
        self,
        body: Sequence[HirStatement],
        current_func: HirFunction,
        visiting: set[int],
    ) -> set[int]: ...
    def _type_id(self, typ: HirType) -> int: ...
    def _zero_value(
        self, function: MirFunction, value_type: HirType | None
    ) -> MirVar: ...
