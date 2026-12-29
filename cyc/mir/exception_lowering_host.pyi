"""Declare host capabilities consumed by raise and zero-cost cleanup lowering."""

from collections.abc import Container, Iterator, Sequence
from contextlib import AbstractContextManager
from typing import Protocol, TypeGuard, override

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirExpression,
    HirFunction,
    HirRaise,
    HirStatement,
    HirTry,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.mir.cleanup_contract import CleanupEntry, CleanupKind
from cyc.mir.cleanup_entry_index import CleanupEntryIndex
from cyc.mir.cleanup_landing_pads import ClassCleanupEntryState, CleanupLandingPad
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.eh import (
    MirCatchClause,
    MirCatchCleanupLayout,
    MirCatchLandingSequence,
    MirEHRegion,
    MirLandingPad,
    MirTryCatchLayout,
)
from cyc.mir.exception_abi import (
    ExceptionBindingSlotsRegistry,
    ExceptionObjectSlots,
    ExceptionObjectValues,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext
from cyc.mir.exception_flow_contract import ExceptionClause
from cyc.mir.exception_lowering_contract import (
    ExceptionLoweringStateSlots,
    ExceptionTryTransferFrame,
)
from cyc.mir.exception_lowering_state import PendingFinallyBody
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.function_contract import FunctionExecutionState
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirBasicBlock, MirFunction, MirInstr, MirVar
from cyc.mir.lower_contract import FinallyBody, FinallyFrame

__all__: list[str] = ["ExceptionLoweringHost"]

class ExceptionLoweringHost(FunctionLoweringHost, Protocol):
    """Summarize static capability requirements of exception lowering on the full MIR lowerer."""

    @property
    @override
    def _class_fields(self) -> dict[str, dict[str, int]]: ...
    @_class_fields.setter
    def _class_fields(self, value: dict[str, dict[str, int]]) -> None: ...
    @property
    @override
    def _classes(self) -> dict[str, HirClass]: ...
    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None: ...
    @property
    @override
    def _cleanup_vars(self) -> list[CleanupEntry]: ...
    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None: ...
    @property
    @override
    def _constructor_cleanup_context_stack(self) -> list[ConstructorCleanupContext]: ...
    @_constructor_cleanup_context_stack.setter
    def _constructor_cleanup_context_stack(
        self, value: list[ConstructorCleanupContext]
    ) -> None: ...
    @property
    @override
    def _constructor_initialized_fields_stack(self) -> list[set[str]]: ...
    @_constructor_initialized_fields_stack.setter
    def _constructor_initialized_fields_stack(
        self, value: list[set[str]]
    ) -> None: ...
    @property
    @override
    def _current_block(self) -> MirBasicBlock: ...
    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None: ...
    @property
    @override
    def _current_func(self) -> MirFunction: ...
    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None: ...
    @property
    @override
    def _current_hir_func(self) -> HirFunction | None: ...
    @_current_hir_func.setter
    def _current_hir_func(self, value: HirFunction | None) -> None: ...
    @property
    def _emitting_zero_cost_cleanup_landing(self) -> bool: ...
    @_emitting_zero_cost_cleanup_landing.setter
    def _emitting_zero_cost_cleanup_landing(self, value: bool) -> None: ...
    @property
    def _propagating_exception_cleanup(self) -> bool: ...
    @_propagating_exception_cleanup.setter
    def _propagating_exception_cleanup(self, value: bool) -> None: ...
    def _active_zero_cost_cleanup_start(self, fallback: int) -> int: ...
    def _zero_cost_cleanup_target(
        self, current_index: int, fallback: int
    ) -> tuple[str | None, int]: ...
    @property
    def _exception_binding_slots(self) -> ExceptionBindingSlotsRegistry: ...
    @_exception_binding_slots.setter
    def _exception_binding_slots(self, value: ExceptionBindingSlotsRegistry) -> None: ...
    @property
    @override
    def _exc_state(self) -> ExceptionLoweringStateSlots | None: ...
    @_exc_state.setter
    def _exc_state(self, value: ExceptionLoweringStateSlots | None) -> None: ...
    @property
    def _except_exception_decl_stack(self) -> list[HirVarDecl | None]: ...
    @_except_exception_decl_stack.setter
    def _except_exception_decl_stack(self, value: list[HirVarDecl | None]) -> None: ...
    @property
    def _except_binding_resolved_types(self) -> dict[int, HirType]: ...
    @_except_binding_resolved_types.setter
    def _except_binding_resolved_types(self, value: dict[int, HirType]) -> None: ...
    @property
    def _except_exception_payload_class_stack(self) -> list[str | None]: ...
    @_except_exception_payload_class_stack.setter
    def _except_exception_payload_class_stack(
        self, value: list[str | None]
    ) -> None: ...
    @property
    def _except_exception_type_stack(self) -> list[MirCatchLandingSequence]: ...
    @_except_exception_type_stack.setter
    def _except_exception_type_stack(
        self, value: list[MirCatchLandingSequence]
    ) -> None: ...
    @property
    def _except_record_view_alias_stack(self) -> list[set[str]]: ...
    @_except_record_view_alias_stack.setter
    def _except_record_view_alias_stack(self, value: list[set[str]]) -> None: ...
    @property
    def _finally_pending_exception_stack(
        self,
    ) -> list[ExceptionLoweringStateSlots | None]: ...
    @_finally_pending_exception_stack.setter
    def _finally_pending_exception_stack(
        self, value: list[ExceptionLoweringStateSlots | None]
    ) -> None: ...
    @property
    def _finally_stack(self) -> list[FinallyFrame]: ...
    @_finally_stack.setter
    def _finally_stack(self, value: list[FinallyFrame]) -> None: ...
    @property
    @override
    def _nested_functions(self) -> list[MirFunction]: ...
    @_nested_functions.setter
    def _nested_functions(self, value: list[MirFunction]) -> None: ...
    @property
    def _scope_stack(self) -> list[int]: ...
    @_scope_stack.setter
    def _scope_stack(self, value: list[int]) -> None: ...
    @property
    def _suppress_zero_cost_catch_body_consumption(self) -> bool: ...
    @_suppress_zero_cost_catch_body_consumption.setter
    def _suppress_zero_cost_catch_body_consumption(self, value: bool) -> None: ...
    @property
    def _try_stack(self) -> list[ExceptionTryTransferFrame]: ...
    @_try_stack.setter
    def _try_stack(self, value: list[ExceptionTryTransferFrame]) -> None: ...
    @property
    @override
    def _var_map(self) -> dict[str, MirVar]: ...
    @_var_map.setter
    def _var_map(self, value: dict[str, MirVar]) -> None: ...
    @property
    def _zero_cost_builtin_throw_helpers(
        self,
    ) -> dict[tuple[str, tuple[str, str | None]], str]: ...
    @_zero_cost_builtin_throw_helpers.setter
    def _zero_cost_builtin_throw_helpers(
        self, value: dict[tuple[str, tuple[str, str | None]], str]
    ) -> None: ...
    @property
    def _zero_cost_catch_cleanup_stack(self) -> list[MirCatchCleanupLayout]: ...
    @_zero_cost_catch_cleanup_stack.setter
    def _zero_cost_catch_cleanup_stack(
        self, value: list[MirCatchCleanupLayout]
    ) -> None: ...
    @property
    def _zero_cost_catch_sequence_stack(self) -> list[MirCatchLandingSequence]: ...
    @_zero_cost_catch_sequence_stack.setter
    def _zero_cost_catch_sequence_stack(
        self, value: list[MirCatchLandingSequence]
    ) -> None: ...
    @property
    def _zero_cost_catch_loop_counts(self) -> list[int]: ...
    def _emit_active_zero_cost_end_catch(self) -> None: ...
    def _emit_zero_cost_end_catch_left_by_a_loop_exit(self, loop_count: int) -> None: ...
    @_zero_cost_catch_loop_counts.setter
    def _zero_cost_catch_loop_counts(self, value: list[int]) -> None: ...
    @property
    @override
    def _zero_cost_eh_region_stack(self) -> list[MirEHRegion]: ...
    @_zero_cost_eh_region_stack.setter
    def _zero_cost_eh_region_stack(self, value: list[MirEHRegion]) -> None: ...
    @property
    def _zero_cost_finally_pending_exception_stack(
        self,
    ) -> list[MirCatchLandingSequence | None]: ...
    @_zero_cost_finally_pending_exception_stack.setter
    def _zero_cost_finally_pending_exception_stack(
        self, value: list[MirCatchLandingSequence | None]
    ) -> None: ...
    @property
    def _zero_cost_finally_body_stack(self) -> list[PendingFinallyBody]: ...
    @_zero_cost_finally_body_stack.setter
    def _zero_cost_finally_body_stack(
        self, value: list[PendingFinallyBody]
    ) -> None: ...
    @property
    def _zero_cost_finally_ended_exception(self) -> MirCatchLandingSequence | None: ...
    def _active_zero_cost_eh_regions(self) -> list[MirEHRegion]: ...
    def _loop_leaves_pending_finally_body(self, loop_count: int) -> bool: ...
    def set_zero_cost_finally_ended_exception(
        self, exception: MirCatchLandingSequence | None
    ) -> None: ...
    @property
    def _zero_cost_try_transferred_class_cleanup_stack(self) -> list[set[str]]: ...
    @_zero_cost_try_transferred_class_cleanup_stack.setter
    def _zero_cost_try_transferred_class_cleanup_stack(
        self, value: list[set[str]]
    ) -> None: ...

    def _reset_exception_lowering_state(self) -> None: ...
    def activate_mir_block(self, block: MirBasicBlock) -> None: ...
    @override
    def apply_function_execution_state(self, state: FunctionExecutionState) -> None: ...
    @override
    def capture_function_execution_state(self) -> FunctionExecutionState: ...
    def replace_cleanup_entries(self, entries: list[CleanupEntry]) -> None: ...
    @override
    def replace_zero_cost_catch_cleanup_stack(
        self,
        replacement: list[MirCatchCleanupLayout],
    ) -> list[MirCatchCleanupLayout]: ...
    def set_catch_body_consumption_suppressed(self, suppressed: bool) -> None: ...
    @override
    def set_zero_cost_cleanup_landing(self, active: bool) -> bool: ...
    @property
    def _field_cleanup_unwind_label(self) -> str | None: ...
    @_field_cleanup_unwind_label.setter
    def _field_cleanup_unwind_label(self, value: str | None) -> None: ...
    def _class_destructor_cleanup_range_unwind_label(self) -> str | None: ...
    def _type_cleanup_has_effect(self, value_type: HirType, visiting: set[str]) -> bool: ...
    def _active_zero_cost_call_unwind_label(self) -> str | None: ...
    def _zero_cost_function_cleanup_unwind_label(self, *, force: bool = False) -> str | None: ...
    def set_field_cleanup_unwind_label(self, value: str | None) -> None: ...
    def _zero_cost_class_fields_unwind_label(
        self,
        address: MirVar,
        class_name: str,
        fields: list[str] | None,
        parent_unwind_label: str | None,
    ) -> str: ...
    def set_propagating_exception_cleanup(self, active: bool) -> bool: ...
    def _bind_zero_cost_user_exception_as_name(
        self,
        as_name: str,
        except_decl: HirVarDecl | None,
        caught_name: str,
        landing_sequence: MirCatchLandingSequence,
    ) -> None: ...
    @override
    def _call_target_functions(
        self: FunctionLoweringHost,
        expr: HirCall,
    ) -> list[HirFunction]: ...
    @override
    def _call_target_uses_unbridgeable_explicit_exception_abi(
        self,
        call: HirCall,
        resolved: HirFunction | None,
    ) -> bool: ...
    @override
    def _class_name_from_type(
        self: FunctionLoweringHost,
        typ: HirType | None,
    ) -> str | None: ...
    @override
    def _clean_callable_param_names(
        self: FunctionLoweringHost,
        func: HirFunction | None,
    ) -> set[str]: ...
    @override
    def _clean_callable_list_param_names(
        self: FunctionLoweringHost,
        func: HirFunction | None,
    ) -> set[str]: ...
    @override
    def _clean_callable_dict_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    @override
    def _clean_callable_set_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    @override
    def _clean_callable_tuple_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    @override
    def _clean_callable_array_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    def _copy_exception_object_slots_to_state(
        self,
        source: ExceptionObjectSlots,
        target: ExceptionLoweringStateSlots,
        name: str,
        *,
        flag_name: str = "exc_on",
    ) -> None: ...
    def _emit_active_caught_exception_payload_cleanup_unless_payload(
        self,
        payload_value: MirVar,
    ) -> None: ...
    @override
    def _emit_pending_destructors(self) -> None: ...
    @override
    def _legacy_callable_boundary_param_names(
        self, func: HirFunction | None
    ) -> set[str]: ...
    @override
    def _legacy_thrown_names_from_summary(
        self,
        summary: ExceptionEffectSummary,
    ) -> set[str] | None: ...
    @override
    def _lower_stmt(self, statement: HirStatement) -> None: ...
    def _lower_zero_cost_catch_bodies(
        self,
        statement: HirTry,
        layout: MirTryCatchLayout,
        outer_cleanup_vars: list[CleanupEntry],
        transferred_cleanup_names: set[str],
        thrown_names: set[str] | None,
    ) -> list[CleanupEntry]: ...
    @override
    def _mir_function_uses_zero_cost_exception_abi(
        self,
        func: MirFunction,
    ) -> bool: ...
    def _store_exception_values(
        self,
        target: ExceptionLoweringStateSlots,
        values: ExceptionObjectValues,
        *,
        flag_name: str = "exc_on",
    ) -> None: ...
    @override
    def _walk_expressions(
        self,
        expr: HirExpression,
        *,
        skipped_subtrees: Container[int] = ...,
    ) -> Iterator[HirExpression]: ...
    @override
    def _walk_statements(
        self,
        body: Sequence[HirStatement],
    ) -> Iterator[HirStatement]: ...
    @override
    def _zero_cost_eh_region(
        self,
        region: MirEHRegion,
    ) -> AbstractContextManager[MirEHRegion]: ...
    @override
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
    def _active_except_binding_decl(self) -> HirVarDecl | None: ...
    def _active_zero_cost_catch_cleanup_label(self) -> str | None: ...
    @override
    def _active_zero_cost_unwind_label(self) -> str | None: ...
    def _alloc_bool(self, _prefix: str) -> MirVar: ...
    def _apply_class_field_callable_storage_metadata(
        self,
        target: MirVar,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> None: ...
    def _bind_exception_object_field_slots(
        self,
        object_addr: MirVar,
        slots: ExceptionObjectSlots,
    ) -> None: ...
    def _bind_exception_slots(
        self,
        declaration: HirVarDecl,
        slots: ExceptionObjectSlots,
        *,
        payload_class_name: str | None,
    ) -> None: ...
    def _bind_zero_cost_exception_record_as_name(
        self,
        as_name: str,
        except_decl: HirVarDecl | None,
        landing_sequence: MirCatchLandingSequence,
    ) -> None: ...
    @override
    def _body_exception_effect_summary(
        self,
        body: list[HirStatement],
        current_function: HirFunction,
        visiting: set[int],
    ) -> ExceptionEffectSummary: ...
    def _build_zero_cost_builtin_cold_throw_helper_function(
        self, helper_name: str, exception_name: str, message_key: tuple[str, str | None]
    ) -> MirFunction: ...
    def _build_zero_cost_builtin_exception_object(
        self, stmt: HirRaise, *, prelowered_message: MirVar | None = None
    ) -> ExceptionObjectSlots: ...
    def _build_zero_cost_catch_cleanup_layout(
        self,
        cleanup_class_name: str | None,
        landing_sequence: MirCatchLandingSequence,
        *,
        name_prefix: str,
    ) -> MirCatchCleanupLayout: ...
    def _build_zero_cost_exception_object_from_values(
        self,
        values: ExceptionObjectValues,
        name: str,
    ) -> ExceptionObjectSlots: ...
    def _build_zero_cost_finally_body_unwind_region(
        self,
        *,
        pending_landing_pad: MirLandingPad,
        parent_unwind_label: str | None,
        pending_exception: MirCatchLandingSequence | None,
    ) -> MirEHRegion: ...
    def _build_zero_cost_finally_cleanup_region(
        self,
        finally_body: FinallyBody,
        *,
        region_name: str,
    ) -> tuple[
        MirBasicBlock,
        MirBasicBlock,
        MirLandingPad,
        MirEHRegion,
        bool,
        str | None,
    ]: ...
    def _build_zero_cost_payload_ctor_cleanup_landing(
        self,
        obj_ref: MirVar,
        class_name: str,
        initialized_fields: list[str] | None = None,
    ) -> MirBasicBlock: ...
    def _build_zero_cost_raise_object(
        self,
        stmt: HirRaise,
        *,
        prelowered_user_exception_args: list[MirVar] | None = None,
        prelowered_builtin_message: MirVar | None = None,
    ) -> ExceptionObjectSlots | None: ...
    def _build_zero_cost_user_exception_object(
        self, stmt: HirRaise, *, prelowered_args: list[MirVar] | None = None
    ) -> ExceptionObjectSlots: ...
    def _build_zero_cost_user_exception_object_raise_object(
        self, stmt: HirRaise
    ) -> ExceptionObjectSlots: ...
    @override
    def _canonical_type(self, typ: HirType | None) -> HirType | None: ...
    def _clean_callable_context_for_function(
        self, func: HirFunction | None
    ) -> CleanCallableAnalysisContext: ...
    def _clean_callable_context_from_var_map(self) -> CleanCallableAnalysisContext: ...
    def _cleanup_range_has_effect(self, _start: int, _end: int) -> bool: ...
    def _clear_exception_state(
        self,
        exc_state: ExceptionLoweringStateSlots,
    ) -> None: ...
    def _compare_exception_type(
        self, exc_type_value: MirVar, expected_type_id: int
    ) -> MirVar: ...
    @override
    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]: ...
    def _constructor_cleanup_has_initialized_fields(self) -> bool: ...
    def _copy_exception_state(
        self,
        source: ExceptionLoweringStateSlots | MirCatchLandingSequence,
        target: ExceptionLoweringStateSlots,
        name: str,
        *,
        flag_name: str = "exc_on",
    ) -> None: ...
    def _default_exception_return(self) -> MirInstr: ...
    def _discard_class_cleanup_for_name(self, _variable_name: str) -> None: ...
    @override
    def _discard_class_cleanup_for_var(self, variable: MirVar) -> None: ...
    def _emit_active_caught_exception_payload_cleanup(self) -> None: ...
    def _emit_active_finally_bodies(
        self, *, target_check_label: str | None = None
    ) -> None: ...
    def _emit_caught_exception_payload_cleanup(
        self,
        exc_state: ExceptionLoweringStateSlots | MirCatchLandingSequence,
        class_name: str | None = None,
    ) -> None: ...
    def _emit_class_fields_cleanup_for_addr(
        self,
        _address: MirVar,
        _class_name: str,
        _initialized_fields: list[str] | None = None,
        *,
        field_flags_alloc: MirVar | None = None,
    ) -> None: ...
    def _emit_payload_ctor_fields_cleanup(
        self,
        obj_ref: MirVar,
        class_name: str,
        initialized_fields: list[str],
    ) -> None: ...
    def _emit_cleanup_range(self, _start: int, _end: int) -> None: ...
    @override
    def _emit_constructor_call(
        self,
        *,
        class_name: str,
        self_var: MirVar,
        ctor: HirFunction | None,
        args: list[MirVar],
        unwind_label: str | None = None,
    ) -> None: ...
    def _emit_constructor_initialized_fields_cleanup(self) -> None: ...
    def _emit_current_scope_cleanups_for_exception(self) -> None: ...
    @override
    def _emit_destructor_for_address(
        self, addr: MirVar, typ: HirType | None
    ) -> None: ...
    def _emit_exception_object_payload_cleanup(
        self, slots: ExceptionObjectSlots, class_name: str | None = None
    ) -> None: ...
    def _emit_exception_payload_cleanup_before_trap(
        self,
        exc_state: ExceptionLoweringStateSlots,
    ) -> None: ...
    def _emit_exception_payload_cleanup_by_slots(
        self, payload_slot: MirVar, type_slot: MirVar, class_name: str | None = None
    ) -> None: ...
    def _emit_exception_payload_dynamic_cleanup(
        self, payload_slot: MirVar, type_slot: MirVar
    ) -> None: ...
    @override
    def _emit_exception_payload_dynamic_value_cleanup(
        self, payload_value: MirVar, type_value: MirVar
    ) -> None: ...
    def _emit_exception_payload_slot_cleanup(
        self, payload_slot: MirVar, class_name: str | None
    ) -> None: ...
    def _emit_exception_payload_value_cleanup(
        self, payload: MirVar, class_name: str | None
    ) -> None: ...
    def _emit_exception_transfer(
        self,
        exc_state: ExceptionLoweringStateSlots,
        *,
        emit_pending_destructors: bool = False,
    ) -> None: ...
    def _emit_finally_body(self, frame_or_body: FinallyFrame | FinallyBody) -> None: ...
    def _emit_finally_override_exception_cleanup(self) -> None: ...
    def _emit_zero_cost_catch_consumed_cleanup(
        self,
        class_name: str | None,
        landing_sequence: MirCatchLandingSequence,
    ) -> None: ...
    def _emit_zero_cost_catch_consumed_cleanup_unless_payload(
        self,
        class_name: str | None,
        landing_sequence: MirCatchLandingSequence,
        replacement_payload: MirVar,
    ) -> None: ...
    def _emit_zero_cost_current_exception_rethrow(self) -> None: ...
    def _emit_zero_cost_finally_outgoing_function_cleanup(
        self,
        parent_unwind_label: str | None,
        cleanup_vars: list[CleanupEntry],
        *,
        cleanup_start: int = 0,
        dynamic_mark: MirVar | None = None,
    ) -> None: ...
    def _emit_zero_cost_finally_body_for_pending_exception(
        self,
        stmt: HirTry,
        *,
        region: MirEHRegion,
        pending_exception: MirCatchLandingSequence | None,
        parent_unwind_label: str | None,
        outgoing_cleanup_vars: list[CleanupEntry],
        cleanup_start: int,
    ) -> None: ...
    def _emit_zero_cost_finally_pending_exception_exit(
        self,
        landing_pad: MirLandingPad,
        *,
        pending_exception: MirCatchLandingSequence | None,
        parent_unwind_label: str | None,
        outgoing_cleanup_vars: list[CleanupEntry],
        cleanup_start: int,
    ) -> None: ...
    def _emit_zero_cost_finally_override_exception_cleanup(self) -> None: ...
    def _emit_zero_cost_finally_pending_exception_sequence(
        self, landing_pad: MirLandingPad
    ) -> MirCatchLandingSequence: ...
    def _enter_scope(self) -> None: ...
    @property
    def _cached_cleanup_entry_index(self) -> CleanupEntryIndex | None: ...
    def _set_cached_cleanup_entry_index(
        self, value: CleanupEntryIndex | None
    ) -> None: ...
    def _cleanup_entry_has_effect(self, entry: CleanupEntry) -> bool: ...
    def _cleanup_entry_index(self) -> CleanupEntryIndex: ...
    def _cleanup_owner_moved(self, kind: CleanupKind, allocation: MirVar | None) -> bool: ...
    def _cleanup_landing_pads_depend_on_the_cleanup_list(self, is_function_exit: bool) -> bool: ...
    def _class_cleanup_entry_state(self, entry: CleanupEntry) -> ClassCleanupEntryState | None: ...
    def _cleanup_entry_is_skipped_at_function_exit(self, entry: CleanupEntry) -> bool: ...
    def _cleanup_entry_is_skipped_in_scope(self, entry: CleanupEntry) -> bool: ...
    def _temp_cleanup_entries_with_effect(self, start: int) -> list[CleanupEntry]: ...
    def _cleanup_landing_pad_to_continue(
        self,
        parent_unwind_label: str | None,
        start: int,
        *,
        is_function_exit: bool,
    ) -> CleanupLandingPad | None: ...
    def _cleanup_landing_pad_serves(
        self,
        pad: CleanupLandingPad,
        *,
        is_function_exit: bool,
    ) -> bool: ...
    def _continue_cleanup_landing_pad(self, pad: CleanupLandingPad) -> None: ...
    def _remember_cleanup_landing_pad(
        self,
        label: str,
        parent_unwind_label: str | None,
        start: int,
        *,
        is_function_exit: bool,
        end_block: MirBasicBlock,
        continued: CleanupLandingPad | None = ...,
    ) -> None: ...
    def _zero_cost_function_needs_cleanup(self) -> bool: ...
    def _active_zero_cost_region_handles_scope_cleanup(self) -> bool: ...
    def _emit_temp_cleanup_entries(
        self,
        entries: list[CleanupEntry],
        *,
        active_unwind: bool = False,
    ) -> None: ...
    def _is_function_exit_unwind_label(self, unwind_label: str | None) -> bool: ...
    @property
    def _dynamic_scope_marks(self) -> list[MirVar]: ...
    @property
    def _dynamic_region_marks(self) -> dict[str, MirVar]: ...
    def _emit_dynamic_cleanup_drain(
        self,
        *,
        mark: MirVar | None,
        active_unwind: bool,
    ) -> None: ...
    def _except_binding_record_view_alias_info(
        self,
        name: str,
        body: list[HirStatement],
        *,
        payload_field_allowed: bool = False,
        direct_alias_payload_field_allowed: bool = False,
    ) -> tuple[set[str], set[str]]: ...
    def _except_match_var(self, exc_type_value: MirVar, caught_name: str) -> MirVar: ...
    @override
    def _exception_class_matches(
        self, raised_class: str, caught_name: str | None
    ) -> bool: ...
    def _exception_payload_class_names(self) -> list[str]: ...
    def _exception_record_field_slot(
        self, record_addr: MirVar, field_name: str, name: str
    ) -> MirVar: ...
    def _exception_slots_for_binding(
        self, declaration: HirVarDecl | None
    ) -> ExceptionObjectSlots | None: ...
    def _active_except_binding_resolved_type(
        self, declaration: HirVarDecl
    ) -> HirType | None: ...
    def _exception_state_object_slots(
        self,
        source: ExceptionLoweringStateSlots | MirCatchLandingSequence,
    ) -> ExceptionObjectSlots: ...
    def _exception_state_propagates_to_caller(
        self,
        source: ExceptionLoweringStateSlots,
    ) -> bool: ...
    def _exception_type_id(self, name: str) -> int: ...
    def _explicit_catch_new_exception_can_store_before_cleanup(
        self, stmt: HirRaise
    ) -> bool: ...
    @override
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
    @override
    def _expr_may_unwind_before_assignment_completes(
        self, expression: HirExpression, visiting: set[int]
    ) -> bool: ...
    @override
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
    def _finally_body_always_exits(self, body: FinallyBody) -> bool: ...
    def _finally_body_always_raises(self, body: FinallyBody) -> bool: ...
    def _finally_body_calls_only_zero_cost_no_unwind_functions(
        self, body: list[HirStatement], visiting: set[int] | None = None
    ) -> bool: ...
    def _finally_body_contains_call(self, body: list[HirStatement]) -> bool: ...
    def _finally_body_may_override(self, body: FinallyBody) -> bool: ...
    def _finally_body_needs_active_eh_region_after_pending_exception(
        self, body: list[HirStatement]
    ) -> bool: ...
    def _function_exception_effect_summary(
        self, _function: HirFunction, _visiting: set[int] | None = None
    ) -> ExceptionEffectSummary: ...
    @override
    def _is_array_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_builtin_exception_raise(self, stmt: HirRaise) -> bool: ...
    def _is_current_except_record_view_alias_reraise(self, stmt: HirRaise) -> bool: ...
    @override
    def _is_dict_view_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_except_binding_reraise(self, stmt: HirRaise) -> bool: ...
    def _is_exception_record_raise(self, stmt: HirRaise) -> bool: ...
    @override
    def _is_list_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    @override
    def _is_lowerable_lvalue_expr(self, expression: HirExpression) -> bool: ...
    @override
    def _is_set_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_subclass_name(self, cls_name: str, base_name: str) -> bool: ...
    @override
    def _is_tuple_iterator_type(
        self, typ: HirType | None
    ) -> TypeGuard[HirUnresolvedType]: ...
    def _is_user_exception_object_raise(self, stmt: HirRaise) -> bool: ...
    def _is_user_exception_raise(self, stmt: HirRaise) -> bool: ...
    def _leave_scope(self) -> None: ...
    def _load_exception_record_field(
        self, record_addr: MirVar, field_name: str, name: str
    ) -> MirVar: ...
    def _load_exception_record_values(
        self,
        record_addr: MirVar,
        name: str,
    ) -> ExceptionObjectValues: ...
    def _load_exception_state_flag(
        self,
        source: ExceptionLoweringStateSlots,
        name: str,
    ) -> MirVar: ...
    def _load_exception_state_payload(
        self,
        source: ExceptionLoweringStateSlots | MirCatchLandingSequence,
        name: str,
    ) -> MirVar: ...
    def _load_int64(self, slot: MirVar, prefix: str) -> MirVar: ...
    def _load_payload(self, slot: MirVar, name: str) -> MirVar: ...
    def _lower_bare_raise(self) -> None: ...
    @override
    def _lower_constructor_arg_exprs(
        self, ctor: HirFunction | None, call: HirCall
    ) -> list[MirVar]: ...
    def _lower_except_binding_reraise(self, stmt: HirRaise) -> None: ...
    def _lower_exception_record_raise(self, stmt: HirRaise) -> None: ...
    @override
    def _lower_expr(self, expression: HirExpression) -> ExpressionLoweringResult: ...
    @override
    def _lower_lvalue_addr(
        self, expression: HirExpression, *, use_narrowing: bool = True
    ) -> MirVar: ...
    def _lower_record_temp_addr(self, expr: HirExpression) -> MirVar: ...
    def _lower_user_exception_object_raise(self, stmt: HirRaise) -> None: ...
    def _lower_user_exception_raise(self, stmt: HirRaise) -> None: ...
    def _lower_zero_cost_catch_new_exception_raise(self, stmt: HirRaise) -> None: ...
    def _lower_zero_cost_exception_record_raise(self, stmt: HirRaise) -> None: ...
    def _lower_zero_cost_finally_control_flow_cleanup(self, stmt: HirTry) -> None: ...
    def _lower_zero_cost_finally_control_flow_cleanup_with_unwind_region(
        self, stmt: HirTry, *, region_name: str
    ) -> None: ...
    def _lower_zero_cost_user_exception_object_payload(
        self, stmt: HirRaise
    ) -> tuple[str, MirVar]: ...
    def _lower_zero_cost_user_exception_object_reraise(
        self, stmt: HirRaise
    ) -> None: ...
    def _raise_cref_value_source(self, stmt: HirRaise) -> MirVar: ...
    def _raise_exception_name(self, stmt: HirRaise) -> str: ...
    def _raise_message_value(self, stmt: HirRaise) -> MirVar | None: ...
    def _raise_value_source(self, stmt: HirRaise) -> MirVar: ...
    def _should_use_zero_cost_builtin_cold_throw_helper(
        self, stmt: HirRaise
    ) -> bool: ...
    def _stmt_contains_call_expr(self, stmt: HirStatement) -> bool: ...
    def _store_active_exception_object(
        self,
        target: ExceptionObjectSlots,
        values: ExceptionObjectValues,
        *,
        type_name: str = "exc_type_value",
        message_name: str = "exc_message_empty",
    ) -> None: ...
    def _store_bool(self, slot: MirVar, value: int, prefix: str) -> None: ...
    def _store_builtin_exception_state(
        self,
        target: ExceptionLoweringStateSlots,
        exception_name: str,
        message_value: MirVar | None,
    ) -> None: ...
    def _store_exception_payload(
        self,
        state: ExceptionLoweringStateSlots,
        stmt: HirRaise,
    ) -> None: ...
    def _store_user_exception_object_state(
        self,
        target: ExceptionLoweringStateSlots,
        class_name: str,
        payload_value: MirVar,
    ) -> None: ...
    @override
    def _store_var(self, slot: MirVar, value: MirVar) -> None: ...
    def _store_var_int64(self, slot: MirVar, value: MirVar) -> None: ...
    def _try_body_may_unwind_in_current_zero_cost_context(
        self, stmt: HirTry
    ) -> bool: ...
    @override
    def _type_id(self, typ: HirType | None) -> int: ...
    @override
    def _uses_zero_cost_exceptions(
        self, _function: HirFunction | None = None
    ) -> bool: ...
    def _without_zero_cost_catch_body_consumption(
        self,
    ) -> AbstractContextManager[None]: ...
    def _without_zero_cost_catch_cleanup(
        self,
    ) -> AbstractContextManager[None]: ...
    def _zero_cost_builtin_cold_throw_helper(self, stmt: HirRaise) -> str: ...
    def _zero_cost_builtin_raise_has_cleanup_safe_message(
        self, stmt: HirRaise
    ) -> bool: ...
    def _zero_cost_builtin_raise_supported_before_catch_cleanup(
        self,
        stmt: HirRaise,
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
    def _zero_cost_builtin_throw_helper_message(
        self, message_key: tuple[str, str | None]
    ) -> MirVar | None: ...
    def _zero_cost_builtin_throw_message_key(
        self, stmt: HirRaise
    ) -> tuple[str, str | None]: ...
    def _zero_cost_catch_clauses(
        self,
        except_clauses: list[ExceptionClause],
        catch_labels: list[str],
    ) -> tuple[MirCatchClause, ...]: ...
    def _zero_cost_catch_cleanup_class_name(
        self, caught_name: str | None, thrown_names: set[str] | None
    ) -> str | None: ...
    def _zero_cost_catch_new_exception_raise_supported(
        self,
        stmt: HirRaise,
        *,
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
    def _zero_cost_catch_user_exception_constructor_raise_supported(
        self,
        expr: HirCall,
        *,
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
    def _zero_cost_catch_user_exception_raise_can_build_before_cleanup(
        self, stmt: HirRaise
    ) -> bool: ...
    def _zero_cost_exact_catch_types(
        self, caught_name: str
    ) -> list[tuple[str, int]]: ...
    def _zero_cost_payload_field_allowed_for_catch_binding(
        self,
        caught_name: str | None,
        as_name: str | None,
        body: list[HirStatement],
        thrown_names: set[str] | None,
    ) -> bool: ...
    def _zero_cost_region_unwind_label(self, region: MirEHRegion) -> str | None: ...
    def _zero_cost_try_layout_name_prefix(
        self, mf: MirFunction, catch_names: tuple[str, ...]
    ) -> str: ...
    def _zero_cost_user_exception_ctor_is_trivial(
        self, ctor: HirFunction | None, visiting: set[int] | None = None
    ) -> bool: ...
    def _zero_cost_user_exception_raise_parts(
        self, statement: HirRaise
    ) -> tuple[str, HirFunction | None, HirCall]: ...
    @override
    def _zero_value(
        self, function: MirFunction, value_type: HirType | None
    ) -> MirVar: ...
