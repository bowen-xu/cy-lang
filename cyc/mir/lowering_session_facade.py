"""Session-owned property facade for MIR lowering collaborators."""

from __future__ import annotations

from typing import cast

from cyc.grounding.grounding_space import GroundingSpace
from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirClass,
    HirFunction,
    HirProtocol,
    HirType,
    HirVarDecl,
)
from cyc.mir.callable_storage_abi import CallableStorageAbiResolver
from cyc.mir.cleanup_contract import CleanupEntry, CleanupLoopInfo, CleanupRangeContext
from cyc.mir.cleanup_entry_index import (
    CleanupEntryIndex,
    CleanupEntryList,
    WatchedVariableMap,
)
from cyc.mir.cleanup_landing_pads import CleanupLandingPad
from cyc.mir.cleanup_state import MirCleanupLoweringState
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.eh import MirCatchCleanupLayout, MirCatchLandingSequence, MirEHRegion
from cyc.mir.exception_abi import ExceptionBindingSlotsRegistry
from cyc.mir.exception_lowering_contract import (
    ExceptionLoweringStateSlots,
    ExceptionTryTransferFrame,
)
from cyc.mir.exception_lowering_state import (
    MirExceptionLoweringState,
    PendingFinallyBody,
)
from cyc.mir.function_contract import (
    ClassCallableFieldStorageMetadata,
    ClassTableMemo,
    FunctionCaptureParameterModes,
    FunctionExecutionState,
    FunctionModuleState,
    MirCallableStorageState,
    MirFunctionContextState,
    MirLoopState,
    MirLoweringAnalysisState,
    ZeroCostAnalysisCache,
)
from cyc.mir.ir import (
    MirBasicBlock,
    MirFunction,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessTable,
    MirVar,
)
from cyc.mir.lower_contract import FinallyFrame
from cyc.mir.lowering_module_session import MirLoweringModuleSession
from cyc.mir.runtime_vref_targets import RuntimeVrefTargetResolver

__all__: list[str] = ["MirLoweringSessionFacade"]


class MirLoweringSessionFacade:
    """Expose lowering state owned by the composition root's session."""

    @property
    def _saved_internal_module_state(self) -> FunctionExecutionState | None:
        """Return the optional internal-module execution snapshot."""

        raise NotImplementedError

    @_saved_internal_module_state.setter
    def _saved_internal_module_state(
        self, value: FunctionExecutionState | None
    ) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _module_session(self) -> MirLoweringModuleSession:
        """Return the module session supplied by the composition root."""

        raise NotImplementedError

    @_module_session.setter
    def _module_session(self, value: MirLoweringModuleSession) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _function_context(self) -> MirFunctionContextState:
        """Return the function context supplied by the composition root."""

        raise NotImplementedError

    @_function_context.setter
    def _function_context(self, value: MirFunctionContextState) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _analysis_state(self) -> MirLoweringAnalysisState:
        """Return analysis state supplied by the composition root."""

        raise NotImplementedError

    @_analysis_state.setter
    def _analysis_state(self, value: MirLoweringAnalysisState) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _callable_storage_state(self) -> MirCallableStorageState:
        """Return callable-storage state supplied by the composition root."""

        raise NotImplementedError

    @_callable_storage_state.setter
    def _callable_storage_state(self, value: MirCallableStorageState) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _loop_state(self) -> MirLoopState:
        """Return loop state supplied by the composition root."""

        raise NotImplementedError

    @_loop_state.setter
    def _loop_state(self, value: MirLoopState) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _exception_state(self) -> MirExceptionLoweringState:
        """Return exception state supplied by the composition root."""

        raise NotImplementedError

    @_exception_state.setter
    def _exception_state(self, value: MirExceptionLoweringState) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _cleanup_state(self) -> MirCleanupLoweringState:
        """Return the cleanup state supplied by the composition root."""

        raise NotImplementedError

    @_cleanup_state.setter
    def _cleanup_state(self, value: MirCleanupLoweringState) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _externalize_imported_dependencies(self) -> bool:
        """Return the module dependency externalization policy."""

        raise NotImplementedError

    @_externalize_imported_dependencies.setter
    def _externalize_imported_dependencies(self, value: bool) -> None:
        _ = value
        raise NotImplementedError

    @property
    def _exception_binding_slots(self) -> ExceptionBindingSlotsRegistry:
        return self._exception_state.exception_binding_slots

    @_exception_binding_slots.setter
    def _exception_binding_slots(self, value: ExceptionBindingSlotsRegistry) -> None:
        self._exception_state.exception_binding_slots = value

    @property
    def _exc_state(self) -> ExceptionLoweringStateSlots | None:
        return self._exception_state.exc_state

    @_exc_state.setter
    def _exc_state(self, value: ExceptionLoweringStateSlots | None) -> None:
        self._exception_state.exc_state = value

    @property
    def _try_stack(self) -> list[ExceptionTryTransferFrame]:
        return self._exception_state.try_stack

    @_try_stack.setter
    def _try_stack(self, value: list[ExceptionTryTransferFrame]) -> None:
        self._exception_state.try_stack = value

    @property
    def _except_exception_type_stack(self) -> list[MirCatchLandingSequence]:
        return self._exception_state.except_exception_type_stack

    @_except_exception_type_stack.setter
    def _except_exception_type_stack(
        self, value: list[MirCatchLandingSequence]
    ) -> None:
        self._exception_state.except_exception_type_stack = value

    @property
    def _except_exception_payload_class_stack(self) -> list[str | None]:
        return self._exception_state.except_exception_payload_class_stack

    @_except_exception_payload_class_stack.setter
    def _except_exception_payload_class_stack(self, value: list[str | None]) -> None:
        self._exception_state.except_exception_payload_class_stack = value

    @property
    def _except_exception_decl_stack(self) -> list[HirVarDecl | None]:
        return self._exception_state.except_exception_decl_stack

    @_except_exception_decl_stack.setter
    def _except_exception_decl_stack(self, value: list[HirVarDecl | None]) -> None:
        self._exception_state.except_exception_decl_stack = value

    @property
    def _except_binding_resolved_types(self) -> dict[int, HirType]:
        return self._exception_state.except_binding_resolved_types

    @_except_binding_resolved_types.setter
    def _except_binding_resolved_types(self, value: dict[int, HirType]) -> None:
        self._exception_state.except_binding_resolved_types = value

    @property
    def _except_record_view_alias_stack(self) -> list[set[str]]:
        return self._exception_state.except_record_view_alias_stack

    @_except_record_view_alias_stack.setter
    def _except_record_view_alias_stack(self, value: list[set[str]]) -> None:
        self._exception_state.except_record_view_alias_stack = value

    @property
    def _finally_pending_exception_stack(
        self,
    ) -> list[ExceptionLoweringStateSlots | None]:
        return self._exception_state.finally_pending_exception_stack

    @_finally_pending_exception_stack.setter
    def _finally_pending_exception_stack(
        self, value: list[ExceptionLoweringStateSlots | None]
    ) -> None:
        self._exception_state.finally_pending_exception_stack = value

    @property
    def _zero_cost_finally_pending_exception_stack(
        self,
    ) -> list[MirCatchLandingSequence | None]:
        return self._exception_state.zero_cost_finally_pending_exception_stack

    @_zero_cost_finally_pending_exception_stack.setter
    def _zero_cost_finally_pending_exception_stack(
        self, value: list[MirCatchLandingSequence | None]
    ) -> None:
        self._exception_state.zero_cost_finally_pending_exception_stack = value

    @property
    def _zero_cost_finally_body_stack(self) -> list[PendingFinallyBody]:
        return self._exception_state.zero_cost_finally_body_stack

    @_zero_cost_finally_body_stack.setter
    def _zero_cost_finally_body_stack(self, value: list[PendingFinallyBody]) -> None:
        self._exception_state.zero_cost_finally_body_stack = value

    @property
    def _zero_cost_finally_ended_exception(self) -> MirCatchLandingSequence | None:
        return self._exception_state.zero_cost_finally_ended_exception

    def set_zero_cost_finally_ended_exception(
        self, exception: MirCatchLandingSequence | None
    ) -> None:
        """Record the exception the statement being lowered ended, ``None`` for none."""

        self._exception_state.zero_cost_finally_ended_exception = exception

    @property
    def _finally_stack(self) -> list[FinallyFrame]:
        return self._exception_state.finally_stack

    @_finally_stack.setter
    def _finally_stack(self, value: list[FinallyFrame]) -> None:
        self._exception_state.finally_stack = value

    @property
    def _active_cleanup_range_context(self) -> CleanupRangeContext | None:
        return self._cleanup_state.active_range_context

    @_active_cleanup_range_context.setter
    def _active_cleanup_range_context(self, value: CleanupRangeContext | None) -> None:
        self._cleanup_state.active_range_context = value

    @property
    def _constructor_initialized_fields_stack(self) -> list[set[str]]:
        return self._exception_state.constructor_initialized_fields_stack

    @_constructor_initialized_fields_stack.setter
    def _constructor_initialized_fields_stack(self, value: list[set[str]]) -> None:
        self._exception_state.constructor_initialized_fields_stack = value

    @property
    def _constructor_cleanup_context_stack(self) -> list[ConstructorCleanupContext]:
        return self._exception_state.constructor_cleanup_context_stack

    @_constructor_cleanup_context_stack.setter
    def _constructor_cleanup_context_stack(
        self, value: list[ConstructorCleanupContext]
    ) -> None:
        self._exception_state.constructor_cleanup_context_stack = value

    @property
    def _zero_cost_catch_sequence_stack(self) -> list[MirCatchLandingSequence]:
        return self._exception_state.zero_cost_catch_sequence_stack

    @_zero_cost_catch_sequence_stack.setter
    def _zero_cost_catch_sequence_stack(
        self, value: list[MirCatchLandingSequence]
    ) -> None:
        self._exception_state.zero_cost_catch_sequence_stack = value

    @property
    def _zero_cost_catch_loop_counts(self) -> list[int]:
        return self._exception_state.zero_cost_catch_loop_counts

    @_zero_cost_catch_loop_counts.setter
    def _zero_cost_catch_loop_counts(self, value: list[int]) -> None:
        self._exception_state.zero_cost_catch_loop_counts = value

    @property
    def _zero_cost_catch_cleanup_stack(self) -> list[MirCatchCleanupLayout]:
        return self._exception_state.zero_cost_catch_cleanup_stack

    @_zero_cost_catch_cleanup_stack.setter
    def _zero_cost_catch_cleanup_stack(
        self, value: list[MirCatchCleanupLayout]
    ) -> None:
        self._exception_state.zero_cost_catch_cleanup_stack = value

    @property
    def _zero_cost_try_transferred_class_cleanup_stack(self) -> list[set[str]]:
        return self._exception_state.zero_cost_try_transferred_class_cleanup_stack

    @_zero_cost_try_transferred_class_cleanup_stack.setter
    def _zero_cost_try_transferred_class_cleanup_stack(
        self, value: list[set[str]]
    ) -> None:
        self._exception_state.zero_cost_try_transferred_class_cleanup_stack = value

    @property
    def _suppress_zero_cost_catch_body_consumption(self) -> bool:
        return self._exception_state.suppress_zero_cost_catch_body_consumption

    @_suppress_zero_cost_catch_body_consumption.setter
    def _suppress_zero_cost_catch_body_consumption(self, value: bool) -> None:
        self._exception_state.suppress_zero_cost_catch_body_consumption = value

    @property
    def _zero_cost_builtin_throw_helpers(
        self,
    ) -> dict[tuple[str, tuple[str, str | None]], str]:
        return self._exception_state.zero_cost_builtin_throw_helpers

    @_zero_cost_builtin_throw_helpers.setter
    def _zero_cost_builtin_throw_helpers(
        self, value: dict[tuple[str, tuple[str, str | None]], str]
    ) -> None:
        self._exception_state.zero_cost_builtin_throw_helpers = value

    @property
    def _emitting_zero_cost_cleanup_landing(self) -> bool:
        return self._cleanup_state.emitting_zero_cost_landing

    @_emitting_zero_cost_cleanup_landing.setter
    def _emitting_zero_cost_cleanup_landing(self, value: bool) -> None:
        self._cleanup_state.emitting_zero_cost_landing = value

    @property
    def _field_cleanup_unwind_label(self) -> str | None:
        return self._cleanup_state.field_cleanup_unwind_label

    @_field_cleanup_unwind_label.setter
    def _field_cleanup_unwind_label(self, value: str | None) -> None:
        self._cleanup_state.field_cleanup_unwind_label = value

    @property
    def _propagating_exception_cleanup(self) -> bool:
        return self._cleanup_state.propagating_exception_cleanup

    @_propagating_exception_cleanup.setter
    def _propagating_exception_cleanup(self, value: bool) -> None:
        self._cleanup_state.propagating_exception_cleanup = value

    @property
    def _zero_cost_eh_region_stack(self) -> list[MirEHRegion]:
        return self._function_context.zero_cost_regions

    @_zero_cost_eh_region_stack.setter
    def _zero_cost_eh_region_stack(self, value: list[MirEHRegion]) -> None:
        self._function_context.zero_cost_regions = value

    @property
    def _exception_effect_summary_cache(self) -> dict[int, ExceptionEffectSummary]:
        return self._analysis_state.exception_effect_summary_cache

    @_exception_effect_summary_cache.setter
    def _exception_effect_summary_cache(
        self, value: dict[int, ExceptionEffectSummary]
    ) -> None:
        self._analysis_state.exception_effect_summary_cache = value

    @property
    def _control_flow_effect_summary_cache(self) -> dict[int, ExceptionEffectSummary]:
        return self._analysis_state.control_flow_effect_summary_cache

    @_control_flow_effect_summary_cache.setter
    def _control_flow_effect_summary_cache(
        self, value: dict[int, ExceptionEffectSummary]
    ) -> None:
        self._analysis_state.control_flow_effect_summary_cache = value

    @property
    def _zero_cost_support_stack(self) -> set[int]:
        return self._analysis_state.zero_cost_support_stack

    @_zero_cost_support_stack.setter
    def _zero_cost_support_stack(self, value: set[int]) -> None:
        self._analysis_state.zero_cost_support_stack = value

    @property
    def _callable_storage_abi_resolver(self) -> CallableStorageAbiResolver | None:
        return self._analysis_state.callable_storage_abi_resolver

    @_callable_storage_abi_resolver.setter
    def _callable_storage_abi_resolver(
        self, value: CallableStorageAbiResolver | None
    ) -> None:
        self._analysis_state.callable_storage_abi_resolver = value

    @property
    def _runtime_vref_target_resolver(self) -> RuntimeVrefTargetResolver | None:
        return self._analysis_state.runtime_vref_target_resolver

    @_runtime_vref_target_resolver.setter
    def _runtime_vref_target_resolver(
        self, value: RuntimeVrefTargetResolver | None
    ) -> None:
        self._analysis_state.runtime_vref_target_resolver = value

    @property
    def _module_exception_type_names(
        self,
    ) -> ClassTableMemo[tuple[tuple[int, str], ...]]:
        return self._analysis_state.module_exception_type_names

    @_module_exception_type_names.setter
    def _module_exception_type_names(
        self, value: ClassTableMemo[tuple[tuple[int, str], ...]]
    ) -> None:
        self._analysis_state.module_exception_type_names = value

    @property
    def _type_contains_callable_storage(
        self,
    ) -> ClassTableMemo[dict[tuple[object, ...], bool]]:
        return self._analysis_state.type_contains_callable_storage

    @_type_contains_callable_storage.setter
    def _type_contains_callable_storage(
        self, value: ClassTableMemo[dict[tuple[object, ...], bool]]
    ) -> None:
        self._analysis_state.type_contains_callable_storage = value

    @property
    def _zero_cost_analysis_cache(self) -> ZeroCostAnalysisCache:
        return self._analysis_state.zero_cost_analysis

    @property
    def _expected_clean_callable_type_stack(self) -> list[HirType | None]:
        return self._callable_storage_state.expected_clean_callable_type_stack

    @_expected_clean_callable_type_stack.setter
    def _expected_clean_callable_type_stack(
        self, value: list[HirType | None]
    ) -> None:
        self._callable_storage_state.expected_clean_callable_type_stack = value

    @property
    def _expected_clean_container_type_stack(self) -> list[HirType]:
        return self._callable_storage_state.expected_clean_container_type_stack

    @_expected_clean_container_type_stack.setter
    def _expected_clean_container_type_stack(self, value: list[HirType]) -> None:
        self._callable_storage_state.expected_clean_container_type_stack = value

    @property
    def _force_legacy_callable_value_stack(self) -> list[bool]:
        return self._callable_storage_state.force_legacy_callable_value_stack

    @_force_legacy_callable_value_stack.setter
    def _force_legacy_callable_value_stack(self, value: list[bool]) -> None:
        self._callable_storage_state.force_legacy_callable_value_stack = value

    @property
    def _loop_stack(self) -> list[CleanupLoopInfo]:
        return self._loop_state.loop_stack

    @_loop_stack.setter
    def _loop_stack(self, value: list[CleanupLoopInfo]) -> None:
        self._loop_state.loop_stack = value

    @property
    def _for_depth(self) -> int:
        return self._loop_state.for_depth

    @_for_depth.setter
    def _for_depth(self, value: int) -> None:
        self._loop_state.for_depth = value

    @property
    def _classes(self) -> dict[str, HirClass]:
        return self._module_session.classes

    @_classes.setter
    def _classes(self, value: dict[str, HirClass]) -> None:
        self._module_session.classes = value

    @property
    def _protocols(self) -> dict[str, HirProtocol]:
        return self._module_session.protocols

    @_protocols.setter
    def _protocols(self, value: dict[str, HirProtocol]) -> None:
        self._module_session.protocols = value

    @property
    def _class_fields(self) -> dict[str, dict[str, int]]:
        return self._module_session.class_fields

    @_class_fields.setter
    def _class_fields(self, value: dict[str, dict[str, int]]) -> None:
        self._module_session.class_fields = value

    @property
    def _class_methods(self) -> dict[str, set[str]]:
        return self._module_session.class_methods

    @_class_methods.setter
    def _class_methods(self, value: dict[str, set[str]]) -> None:
        self._module_session.class_methods = value

    @property
    def _module_name(self) -> str | None:
        return self._module_session.module_name

    @_module_name.setter
    def _module_name(self, value: str | None) -> None:
        self._module_session.module_name = value

    @property
    def _lowered_class_ids(self) -> set[int]:
        return self._module_session.lowered_class_ids

    @_lowered_class_ids.setter
    def _lowered_class_ids(self, value: set[int]) -> None:
        self._module_session.lowered_class_ids = value

    @property
    def _lowered_class_keys(self) -> set[tuple[str | None, str]]:
        return self._module_session.lowered_class_keys

    @_lowered_class_keys.setter
    def _lowered_class_keys(self, value: set[tuple[str | None, str]]) -> None:
        self._module_session.lowered_class_keys = value

    @property
    def _nested_functions(self) -> list[MirFunction]:
        return self._module_session.nested_functions

    @_nested_functions.setter
    def _nested_functions(self, value: list[MirFunction]) -> None:
        self._module_session.nested_functions = value

    @property
    def _nested_function_names(self) -> dict[int, str]:
        return self._module_session.nested_function_names

    @_nested_function_names.setter
    def _nested_function_names(self, value: dict[int, str]) -> None:
        self._module_session.nested_function_names = value

    @property
    def _nested_function_counter(self) -> int:
        return self._module_session.nested_function_counter

    @_nested_function_counter.setter
    def _nested_function_counter(self, value: int) -> None:
        self._module_session.nested_function_counter = value

    @property
    def _lowered_protocol_default_names(self) -> set[str]:
        return self._module_session.lowered_protocol_default_names

    @_lowered_protocol_default_names.setter
    def _lowered_protocol_default_names(self, value: set[str]) -> None:
        self._module_session.lowered_protocol_default_names = value

    @property
    def _module_global_decls(self) -> list[HirVarDecl]:
        return self._module_session.module_global_declarations

    @_module_global_decls.setter
    def _module_global_decls(self, value: list[HirVarDecl]) -> None:
        self._module_session.module_global_declarations = value

    @property
    def _module_lifecycle_zero_cost_enabled(self) -> bool:
        return self._module_session.lifecycle_zero_cost_enabled

    @_module_lifecycle_zero_cost_enabled.setter
    def _module_lifecycle_zero_cost_enabled(self, value: bool) -> None:
        self._module_session.lifecycle_zero_cost_enabled = value

    @property
    def _legacy_callable_storage_target_names(self) -> set[str]:
        return self._module_session.legacy_callable_storage_target_names

    @_legacy_callable_storage_target_names.setter
    def _legacy_callable_storage_target_names(self, value: set[str]) -> None:
        self._module_session.legacy_callable_storage_target_names = value

    @property
    def _type_object_static_witness_tables(
        self,
    ) -> list[MirTypeObjectStaticWitnessTable]:
        return self._module_session.static_witness_tables

    @_type_object_static_witness_tables.setter
    def _type_object_static_witness_tables(
        self, value: list[MirTypeObjectStaticWitnessTable]
    ) -> None:
        self._module_session.static_witness_tables = value

    @property
    def _type_object_constructor_tables(
        self,
    ) -> list[MirTypeObjectConstructorTable]:
        return self._module_session.constructor_tables

    @_type_object_constructor_tables.setter
    def _type_object_constructor_tables(
        self, value: list[MirTypeObjectConstructorTable]
    ) -> None:
        self._module_session.constructor_tables = value

    @property
    def _type_object_static_witness_table_counter(self) -> int:
        return self._module_session.static_witness_table_counter

    @_type_object_static_witness_table_counter.setter
    def _type_object_static_witness_table_counter(self, value: int) -> None:
        self._module_session.static_witness_table_counter = value

    @property
    def _type_object_constructor_table_counter(self) -> int:
        return self._module_session.constructor_table_counter

    @_type_object_constructor_table_counter.setter
    def _type_object_constructor_table_counter(self, value: int) -> None:
        self._module_session.constructor_table_counter = value

    @property
    def _external_function_declaration_names(self) -> set[str]:
        return self._module_session.external_function_declaration_names

    @_external_function_declaration_names.setter
    def _external_function_declaration_names(self, value: set[str]) -> None:
        self._module_session.external_function_declaration_names = value

    @property
    def _vref_clean_callable_param_indices(self) -> dict[int, frozenset[int]]:
        return self._module_session.vref_clean_callable_param_indices

    @_vref_clean_callable_param_indices.setter
    def _vref_clean_callable_param_indices(
        self, value: dict[int, frozenset[int]]
    ) -> None:
        self._module_session.vref_clean_callable_param_indices = value

    @property
    def function_runtime_vref_method_names(self) -> set[str]:
        """Return runtime vref methods used by the current function."""

        return self._module_session.runtime_vref_method_names

    @function_runtime_vref_method_names.setter
    def function_runtime_vref_method_names(self, value: set[str]) -> None:
        """Update runtime vref methods used by the current function."""

        self._module_session.runtime_vref_method_names = value

    @property
    def function_runtime_vref_reachable_method_names(self) -> set[str]:
        """Return runtime vref methods reachable from the current function."""

        return self._module_session.runtime_vref_reachable_method_names

    @function_runtime_vref_reachable_method_names.setter
    def function_runtime_vref_reachable_method_names(self, value: set[str]) -> None:
        """Update runtime vref methods reachable from the current function."""

        self._module_session.runtime_vref_reachable_method_names = value

    @property
    def function_class_callable_storage(
        self,
    ) -> dict[str, ClassCallableFieldStorageMetadata]:
        """Return class callable-storage metadata used by the current function."""

        return self._module_session.class_callable_storage

    @function_class_callable_storage.setter
    def function_class_callable_storage(
        self, value: dict[str, ClassCallableFieldStorageMetadata]
    ) -> None:
        """Update class callable-storage metadata for the current function."""

        self._module_session.class_callable_storage = value

    @property
    def _external_dependency_value_type_names(self) -> set[str]:
        return self._module_session.external_value_type_names

    @_external_dependency_value_type_names.setter
    def _external_dependency_value_type_names(self, value: set[str]) -> None:
        self._module_session.external_value_type_names = value

    @property
    def _external_dependency_value_type_origins(self) -> dict[str, str]:
        return self._module_session.external_value_type_origins

    @_external_dependency_value_type_origins.setter
    def _external_dependency_value_type_origins(self, value: dict[str, str]) -> None:
        self._module_session.external_value_type_origins = value

    @property
    def _global_var_map(self) -> dict[tuple[str | None, str], MirVar]:
        return self._module_session.global_var_map

    @_global_var_map.setter
    def _global_var_map(self, value: dict[tuple[str | None, str], MirVar]) -> None:
        self._module_session.global_var_map = value

    @property
    def _global_init_stack(self) -> list[tuple[MirVar, HirType | None]]:
        return self._module_session.global_init_stack

    @_global_init_stack.setter
    def _global_init_stack(self, value: list[tuple[MirVar, HirType | None]]) -> None:
        self._module_session.global_init_stack = value

    @property
    def _by_ref_capture_names(self) -> set[str]:
        return self._function_context.by_ref_capture_names

    @_by_ref_capture_names.setter
    def _by_ref_capture_names(self, value: set[str]) -> None:
        self._function_context.by_ref_capture_names = value

    @property
    def _capture_parameter_modes(self) -> FunctionCaptureParameterModes:
        return self._function_context.capture_parameter_modes

    @_capture_parameter_modes.setter
    def _capture_parameter_modes(self, value: FunctionCaptureParameterModes) -> None:
        self._function_context.capture_parameter_modes = value

    @property
    def _current_function_origin_module(self) -> str | None:
        return self._function_context.current_origin_module

    @_current_function_origin_module.setter
    def _current_function_origin_module(self, value: str | None) -> None:
        self._function_context.current_origin_module = value

    @property
    def _current_hir_func(self) -> HirFunction | None:
        return self._function_context.current_hir_function

    @_current_hir_func.setter
    def _current_hir_func(self, value: HirFunction | None) -> None:
        self._function_context.current_hir_function = value

    @property
    def _match_narrowing_stack(self) -> list[dict[str, MirVar | None]]:
        return self._function_context.match_narrowing_stack

    @_match_narrowing_stack.setter
    def _match_narrowing_stack(
        self, value: list[dict[str, MirVar | None]]
    ) -> None:
        self._function_context.match_narrowing_stack = value

    @property
    def _grounding(self) -> GroundingSpace:
        return self._function_context.grounding

    @_grounding.setter
    def _grounding(self, value: GroundingSpace) -> None:
        self._function_context.grounding = value

    @property
    def _current_func(self) -> MirFunction:
        return cast(MirFunction, self._function_context.current_function)

    @_current_func.setter
    def _current_func(self, value: MirFunction) -> None:
        self._function_context.current_function = value

    @property
    def _current_block(self) -> MirBasicBlock:
        return cast(MirBasicBlock, self._function_context.current_block)

    @_current_block.setter
    def _current_block(self, value: MirBasicBlock) -> None:
        self._function_context.current_block = value

    @property
    def _var_map(self) -> dict[str, MirVar]:
        return self._function_context.variables

    @_var_map.setter
    def _var_map(self, value: dict[str, MirVar]) -> None:
        self._function_context.variables = value

    @property
    def _cleanup_vars(self) -> list[CleanupEntry]:
        return self._cleanup_state.entries

    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None:
        self._cleanup_state.entries = value

    @property
    def _scope_stack(self) -> list[int]:
        """Return the cleanup scope stack owned by the cleanup session."""

        return self._cleanup_state.scope_stack

    @_scope_stack.setter
    def _scope_stack(self, value: list[int]) -> None:
        self._cleanup_state.scope_stack = value

    @property
    def _dynamic_cleanup_stack(self) -> MirVar | None:
        return self._cleanup_state.dynamic_cleanup_stack

    @_dynamic_cleanup_stack.setter
    def _dynamic_cleanup_stack(self, value: MirVar | None) -> None:
        self._cleanup_state.dynamic_cleanup_stack = value

    @property
    def _dynamic_slot_vars(self) -> dict[str, MirVar]:
        return self._cleanup_state.dynamic_slot_vars

    @_dynamic_slot_vars.setter
    def _dynamic_slot_vars(self, value: dict[str, MirVar]) -> None:
        self._cleanup_state.dynamic_slot_vars = value

    @property
    def _dynamic_scope_marks(self) -> list[MirVar]:
        return self._cleanup_state.dynamic_scope_marks

    @_dynamic_scope_marks.setter
    def _dynamic_scope_marks(self, value: list[MirVar]) -> None:
        self._cleanup_state.dynamic_scope_marks = value

    @property
    def _dynamic_region_marks(self) -> dict[str, MirVar]:
        return self._cleanup_state.dynamic_region_marks

    @_dynamic_region_marks.setter
    def _dynamic_region_marks(self, value: dict[str, MirVar]) -> None:
        self._cleanup_state.dynamic_region_marks = value

    @property
    def _dynamic_temp_region_depth(self) -> int:
        return self._cleanup_state.dynamic_temp_region_depth

    @_dynamic_temp_region_depth.setter
    def _dynamic_temp_region_depth(self, value: int) -> None:
        self._cleanup_state.dynamic_temp_region_depth = value

    @property
    def _subscript_assigned_names(self) -> frozenset[str]:
        return self._cleanup_state.subscript_assigned_names

    @_subscript_assigned_names.setter
    def _subscript_assigned_names(self, value: frozenset[str]) -> None:
        self._cleanup_state.subscript_assigned_names = value

    @property
    def _array_elem_guard_state(self) -> dict[str, tuple[MirVar, MirVar]]:
        return self._cleanup_state.array_elem_guard_state

    @_array_elem_guard_state.setter
    def _array_elem_guard_state(self, value: dict[str, tuple[MirVar, MirVar]]) -> None:
        self._cleanup_state.array_elem_guard_state = value

    @property
    def _field_assigned_names(self) -> frozenset[str]:
        return self._cleanup_state.field_assigned_names

    @_field_assigned_names.setter
    def _field_assigned_names(self, value: frozenset[str]) -> None:
        self._cleanup_state.field_assigned_names = value

    @property
    def _has_ref_deref_assignment(self) -> bool:
        return self._cleanup_state.has_ref_deref_assignment

    @_has_ref_deref_assignment.setter
    def _has_ref_deref_assignment(self, value: bool) -> None:
        self._cleanup_state.has_ref_deref_assignment = value

    @property
    def _class_field_guard_state(self) -> dict[str, tuple[MirVar, MirVar, str]]:
        return self._cleanup_state.class_field_guard_state

    @_class_field_guard_state.setter
    def _class_field_guard_state(
        self, value: dict[str, tuple[MirVar, MirVar, str]]
    ) -> None:
        self._cleanup_state.class_field_guard_state = value

    @property
    def _ref_owner_state(self) -> dict[str, tuple[MirVar, MirVar, MirVar]]:
        return self._cleanup_state.ref_owner_state

    @_ref_owner_state.setter
    def _ref_owner_state(
        self, value: dict[str, tuple[MirVar, MirVar, MirVar]]
    ) -> None:
        self._cleanup_state.ref_owner_state = value

    @property
    def _ref_expr_owners(self) -> dict[str, tuple[int, MirVar, MirVar]]:
        return self._cleanup_state.ref_expr_owners

    @_ref_expr_owners.setter
    def _ref_expr_owners(self, value: dict[str, tuple[int, MirVar, MirVar]]) -> None:
        self._cleanup_state.ref_expr_owners = value

    @property
    def _reusable_cleanup_landing_pads(self) -> list[CleanupLandingPad]:
        return self._cleanup_state.reusable_landing_pads

    @_reusable_cleanup_landing_pads.setter
    def _reusable_cleanup_landing_pads(self, value: list[CleanupLandingPad]) -> None:
        self._cleanup_state.reusable_landing_pads = value

    @property
    def _cached_cleanup_entry_index(self) -> CleanupEntryIndex | None:
        return self._cleanup_state.cleanup_entry_index

    def _set_cached_cleanup_entry_index(self, value: CleanupEntryIndex | None) -> None:
        self._cleanup_state.cleanup_entry_index = value

    def _set_current_block(self, block: MirBasicBlock) -> None:
        """Switch the active block through the controlled session boundary."""

        self._current_block = block

    def capture_function_execution_state(self) -> FunctionExecutionState:
        """Return an atomic snapshot of function execution state."""

        return FunctionExecutionState(
            current_function=cast(MirFunction | None, self._current_func),
            current_block=cast(MirBasicBlock | None, self._current_block),
            variables=self._var_map,
            cleanup_entries=self._cleanup_vars,
            by_ref_capture_names=self._by_ref_capture_names,
            capture_parameter_modes=self._capture_parameter_modes,
            current_origin_module=self._current_function_origin_module,
            current_hir_function=self._current_hir_func,
            match_narrowing_stack=self._match_narrowing_stack,
            zero_cost_regions=self._zero_cost_eh_region_stack,
            grounding=self._grounding,
            dynamic_cleanup_stack=self._dynamic_cleanup_stack,
            dynamic_slot_vars=self._dynamic_slot_vars,
            dynamic_scope_marks=self._dynamic_scope_marks,
            dynamic_region_marks=self._dynamic_region_marks,
            dynamic_temp_region_depth=self._dynamic_temp_region_depth,
            subscript_assigned_names=self._subscript_assigned_names,
            array_elem_guard_state=self._array_elem_guard_state,
            field_assigned_names=self._field_assigned_names,
            has_ref_deref_assignment=self._has_ref_deref_assignment,
            class_field_guard_state=self._class_field_guard_state,
            ref_owner_state=self._ref_owner_state,
            ref_expr_owners=self._ref_expr_owners,
            cleanup_landing_pads=self._reusable_cleanup_landing_pads,
        )

    def apply_function_execution_state(self, state: FunctionExecutionState) -> None:
        """Install one function execution state snapshot atomically.

        The cleanup entry index follows the entries and the bindings of a function through
        containers that report their changes (``CleanupEntryList``, ``WatchedVariableMap``). A
        state that holds plain ones gets these here, in the state as well as in the lowerer.
        """

        variables = state.variables
        if not isinstance(variables, WatchedVariableMap):
            variables = WatchedVariableMap()
            variables.update(state.variables)
            state.variables = variables
        entries = state.cleanup_entries
        if not isinstance(entries, CleanupEntryList):
            entries = CleanupEntryList(entries)
            state.cleanup_entries = entries
        self._current_func = cast(MirFunction, state.current_function)
        self._current_block = cast(MirBasicBlock, state.current_block)
        self._var_map = variables
        self._cleanup_vars = entries
        self._by_ref_capture_names = state.by_ref_capture_names
        self._capture_parameter_modes = state.capture_parameter_modes
        self._current_function_origin_module = state.current_origin_module
        self._current_hir_func = state.current_hir_function
        self._match_narrowing_stack = state.match_narrowing_stack
        self._zero_cost_eh_region_stack = state.zero_cost_regions
        self._grounding = state.grounding
        self._dynamic_cleanup_stack = state.dynamic_cleanup_stack
        self._dynamic_slot_vars = state.dynamic_slot_vars
        self._dynamic_scope_marks = state.dynamic_scope_marks
        self._dynamic_region_marks = state.dynamic_region_marks
        self._dynamic_temp_region_depth = state.dynamic_temp_region_depth
        self._subscript_assigned_names = state.subscript_assigned_names
        self._array_elem_guard_state = state.array_elem_guard_state
        self._field_assigned_names = state.field_assigned_names
        self._has_ref_deref_assignment = state.has_ref_deref_assignment
        self._class_field_guard_state = state.class_field_guard_state
        self._ref_owner_state = state.ref_owner_state
        self._ref_expr_owners = state.ref_expr_owners
        self._reusable_cleanup_landing_pads = state.cleanup_landing_pads

    def set_probe_function_state(
        self,
        current_func: MirFunction | None,
        current_block: MirBasicBlock | None,
        variables: dict[str, MirVar] | None = None,
    ) -> None:
        """Install the minimal function state needed by structure/ABI probes."""

        self._current_func = cast(MirFunction, current_func)
        self._current_block = cast(MirBasicBlock, current_block)
        if variables is not None:
            self._var_map = variables

    def capture_function_module_state(self) -> FunctionModuleState:
        """Return a snapshot of module-level function lowering state."""

        return FunctionModuleState(
            module_name=self._module_name,
            classes=self._classes,
            protocols=self._protocols,
            lowered_class_ids=self._lowered_class_ids,
            lowered_class_keys=self._lowered_class_keys,
            external_value_type_origins=self._external_dependency_value_type_origins,
            external_value_type_names=self._external_dependency_value_type_names,
            nested_functions=self._nested_functions,
            nested_function_names=self._nested_function_names,
            nested_function_counter=self._nested_function_counter,
            lowered_protocol_default_names=self._lowered_protocol_default_names,
            module_global_declarations=self._module_global_decls,
            lifecycle_zero_cost_enabled=self._module_lifecycle_zero_cost_enabled,
            legacy_callable_storage_target_names=self._legacy_callable_storage_target_names,
            static_witness_tables=self._type_object_static_witness_tables,
            constructor_tables=self._type_object_constructor_tables,
            static_witness_table_counter=self._type_object_static_witness_table_counter,
            constructor_table_counter=self._type_object_constructor_table_counter,
            external_function_declaration_names=self._external_function_declaration_names,
            vref_clean_callable_param_indices=self._vref_clean_callable_param_indices,
            zero_cost_support_stack=self._zero_cost_support_stack,
            runtime_vref_method_names=self.function_runtime_vref_method_names,
            runtime_vref_reachable_method_names=(
                self.function_runtime_vref_reachable_method_names
            ),
            class_callable_storage=self.function_class_callable_storage,
        )

    def apply_function_module_state(self, state: FunctionModuleState) -> None:
        """Install one module-level function lowering state atomically."""

        self._module_name = state.module_name
        self._classes = state.classes
        self._protocols = state.protocols
        self._lowered_class_ids = state.lowered_class_ids
        self._lowered_class_keys = state.lowered_class_keys
        self._external_dependency_value_type_origins = state.external_value_type_origins
        self._external_dependency_value_type_names = state.external_value_type_names
        self._nested_functions = state.nested_functions
        self._nested_function_names = state.nested_function_names
        self._nested_function_counter = state.nested_function_counter
        self._lowered_protocol_default_names = state.lowered_protocol_default_names
        self._module_global_decls = state.module_global_declarations
        self._module_lifecycle_zero_cost_enabled = state.lifecycle_zero_cost_enabled
        self._legacy_callable_storage_target_names = (
            state.legacy_callable_storage_target_names
        )
        self._type_object_static_witness_tables = state.static_witness_tables
        self._type_object_constructor_tables = state.constructor_tables
        self._type_object_static_witness_table_counter = (
            state.static_witness_table_counter
        )
        self._type_object_constructor_table_counter = state.constructor_table_counter
        self._external_function_declaration_names = (
            state.external_function_declaration_names
        )
        self._vref_clean_callable_param_indices = (
            state.vref_clean_callable_param_indices
        )
        self._zero_cost_support_stack = state.zero_cost_support_stack
        self.function_runtime_vref_method_names = state.runtime_vref_method_names
        self.function_runtime_vref_reachable_method_names = (
            state.runtime_vref_reachable_method_names
        )
        self.function_class_callable_storage = state.class_callable_storage

    def save_internal_module_execution_state(self) -> None:
        """Save function state while lowering an internal module function."""

        if self._saved_internal_module_state is not None:
            raise RuntimeError("internal module lowering state is already active")
        self._saved_internal_module_state = self.capture_function_execution_state()

    def restore_internal_module_execution_state(self) -> None:
        """Restore function state after lowering an internal module function."""

        saved = self._saved_internal_module_state
        if saved is None:
            raise RuntimeError("internal module lowering state is not active")
        self.apply_function_execution_state(saved)
        self._saved_internal_module_state = None
