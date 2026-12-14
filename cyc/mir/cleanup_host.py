"""Shared host collaboration contract for MIR cleanup fragments."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Protocol, cast, overload

from cyc.hir.exception_effects import ExceptionEffectSummary
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirFunction,
    HirFuncType,
    HirTupleType,
    HirType,
)
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.cleanup_models import (
    AggregateCleanupMetadata,
    ArrayCleanupPayload,
    CleanupContainerKind,
    CleanupEntry,
    CleanupKind,
    CleanupLoopInfo,
    ContainerFreePayload,
    TupleCleanupPayload,
    VariantCleanupPayload,
)
from cyc.mir.ir import MirBasicBlock, MirFunction, MirOperand, MirVar

__all__: list[str] = ["CleanupLoweringContext", "CleanupRangeContext"]

CleanupRangeContext = tuple[int, int]

if TYPE_CHECKING:

    class CleanupLoweringContext(Protocol):
        """Declare the stable capabilities consumed by cleanup fragments from the host lowerer."""

        _current_func: MirFunction = cast(MirFunction, object())
        @property
        def _current_block(self) -> MirBasicBlock: ...
        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None: ...
        @property
        def _cleanup_vars(self) -> list[CleanupEntry]: ...
        @_cleanup_vars.setter
        def _cleanup_vars(self, value: list[CleanupEntry]) -> None: ...
        _scope_stack: list[int] = cast(list[int], object())
        @property
        def _active_cleanup_range_context(self) -> CleanupRangeContext | None: ...
        @_active_cleanup_range_context.setter
        def _active_cleanup_range_context(
            self, value: CleanupRangeContext | None
        ) -> None: ...
        def _set_active_cleanup_range_context(
            self, value: CleanupRangeContext | None
        ) -> None: ...
        @property
        def _emitting_zero_cost_cleanup_landing(self) -> bool: ...
        @_emitting_zero_cost_cleanup_landing.setter
        def _emitting_zero_cost_cleanup_landing(self, value: bool) -> None: ...
        @property
        def _field_cleanup_unwind_label(self) -> str | None: ...
        @_field_cleanup_unwind_label.setter
        def _field_cleanup_unwind_label(self, value: str | None) -> None: ...
        @property
        def _propagating_exception_cleanup(self) -> bool: ...
        @_propagating_exception_cleanup.setter
        def _propagating_exception_cleanup(self, value: bool) -> None: ...
        _var_map: dict[str, MirVar] = cast(dict[str, MirVar], object())
        _classes: dict[str, HirClass] = cast(dict[str, HirClass], object())
        _class_fields: dict[str, dict[str, int]] = cast(
            dict[str, dict[str, int]],
            object(),
        )
        _external_dependency_value_type_names: set[str] = cast(set[str], object())

        def _new_cleanup_owner_flag(self, name: str, *, initialized: bool = True) -> MirVar: ...
        def _owned_cleanup_may_unwind(
            self, typ: HirType, visiting: set[str] | None = None
        ) -> bool: ...
        def _owned_cleanup_has_user_destructor(
            self, typ: HirType, visiting: set[str] | None = None
        ) -> bool: ...
        def _emit_aggregate_destructor_for_addr(
            self,
            allocation: MirVar,
            payload: TupleCleanupPayload | ArrayCleanupPayload | VariantCleanupPayload,
        ) -> None: ...
        def _emit_guarded_aggregate_cleanup(
            self, entry: CleanupEntry, metadata: AggregateCleanupMetadata
        ) -> None: ...
        def _class_name_from_type(self, typ: HirType | None) -> str | None: ...
        def _emit_container_destructor_for_addr(
            self, allocation: MirVar, payload: ContainerFreePayload
        ) -> None: ...

        def _set_current_block(self, _block: MirBasicBlock) -> None: ...

        @overload
        def _canonical_type(self, _typ: None) -> None: ...

        @overload
        def _canonical_type(self, _typ: HirType) -> HirType: ...

        def _canonical_type(self, _typ: HirType | None) -> HirType | None:
            """Return the lowerer's canonical HIR type."""

            raise NotImplementedError

        def _alloc_bool(self, _prefix: str) -> MirVar:
            """Allocate a bool guard slot."""

            raise NotImplementedError

        def _lowered_function_name(self, _function: HirFunction) -> str:
            """Return the function's MIR symbol name."""

            raise NotImplementedError

        def _emit_call_or_invoke(
            self,
            *,
            callee: MirOperand,
            args: list[MirVar],
            dest: MirVar,
            return_type: HirType | None,
            unwind_label: str | None = None,
            may_unwind_for_cleanup: bool = False,
        ) -> bool:
            """Emit a call or invoke according to the exception context."""

            _ = (
                callee,
                args,
                dest,
                return_type,
                unwind_label,
                may_unwind_for_cleanup,
            )
            raise NotImplementedError

        def _uses_zero_cost_exceptions(
            self,
            _function: HirFunction | None = None,
        ) -> bool:
            """Report whether the current function uses zero-cost EH."""

            raise NotImplementedError

        def _function_exception_effect_summary(
            self,
            _function: HirFunction,
            _visiting: set[int] | None = None,
        ) -> ExceptionEffectSummary:
            """Return the authoritative exception effect summary of a function."""

            raise NotImplementedError

        def _zero_cost_remaining_cleanup_unwind_label(
            self,
            _start: int,
            _end: int,
        ) -> str | None:
            """Return the EH landing label for remaining cleanup."""

            raise NotImplementedError

        def _zero_cost_class_fields_unwind_label(
            self,
            _address: MirVar,
            _class_name: str,
            _fields: list[str] | None,
            _parent_unwind_label: str | None,
            *,
            field_flags_alloc: MirVar | None = None,
        ) -> str: ...

        def _active_zero_cost_call_unwind_label(self) -> str | None: ...
        def _zero_cost_function_cleanup_unwind_label(self) -> str | None: ...

        def _emit_class_fields_cleanup_for_addr(
            self,
            _address: MirVar,
            _class_name: str,
            _initialized_fields: list[str] | None = None,
            *,
            field_flags_alloc: MirVar | None = None,
        ) -> None:
            """Clean up initialized fields of a class value."""

            raise NotImplementedError

        def _class_destructor_function(
            self, _class_name: str
        ) -> HirFunction | None: ...
        def _emit_class_destructor_call(
            self,
            _destructor: HirFunction,
            _address: MirVar,
            _class_name: str,
            *,
            field_flags_alloc: MirVar | None = None,
        ) -> None: ...
        def _class_fields_have_cleanup_effect(
            self, _class_name: str, _visiting: set[str] | None = None
        ) -> bool: ...
        def _class_needs_owned_value_copy(
            self, _class_name: str, _visiting: set[str] | None = None
        ) -> bool: ...
        def _class_destructor_callee_name(
            self, _destructor: HirFunction, _class_name: str
        ) -> str: ...
        def _class_destructor_may_unwind(self, _destructor: HirFunction) -> bool: ...
        def _class_destructor_cleanup_range_unwind_label(self) -> str | None: ...
        def _class_destructor_function_name(
            self, _class_name: str
        ) -> str | None: ...
        def _type_cleanup_has_effect(
            self, _value_type: HirType, _visiting: set[str]
        ) -> bool: ...

        def _iterator_container_free_callable_metadata(
            self, _iterator_variable: MirVar, _iterator_type: HirType
        ) -> dict[str, object]: ...
        def _iterator_container_cleanup_kind(
            self, _iterator_type: HirType
        ) -> str | None: ...

        def _container_free_callable_metadata(
            self,
            _container: MirVar,
            _kind: str,
        ) -> dict[str, object]:
            """Return the recursive callable ABI projection for container cleanup."""

            raise NotImplementedError

        def _callable_storage_abi_for_clean_signature(
            self,
            _value_type: HirType | None,
        ) -> CallableStorageAbi | None:
            """Return the recursive clean callable ABI for a type."""

            raise NotImplementedError

        def _array_static_size_value(self, _array_type: HirArrayType) -> int:
            """Return the static array element count."""

            raise NotImplementedError

        def _is_list_iterator_type(self, _value_type: HirType | None) -> bool:
            """Report whether a type is a list iterator."""

            raise NotImplementedError

        def _is_dict_iterator_type(self, _value_type: HirType | None) -> bool:
            """Report whether a type is a dict iterator."""

            raise NotImplementedError

        def _is_set_iterator_type(self, _value_type: HirType | None) -> bool:
            """Report whether a type is a set iterator."""

            raise NotImplementedError

        def _is_hash_iterator_type(self, _value_type: HirType | None) -> bool:
            """Report whether a type is a hash-container iterator."""

            raise NotImplementedError

        def _is_dict_view_iterator_type(self, _value_type: HirType | None) -> bool:
            """Report whether a type is a dict-view iterator."""

            raise NotImplementedError

        def _is_dict_view_type(self, _value_type: HirType | None) -> bool:
            """Report whether a type is a borrowed dict view."""

            raise NotImplementedError

        def _alloc_for_name(self, _name: str) -> MirVar | None:
            """Look up storage by cleanup name."""

            raise NotImplementedError

        def _alloc_for_cleanup_name(
            self,
            _name: str,
            _expected_type: HirType | None,
        ) -> MirVar | None:
            """Look up cleanup storage by name and type."""

            raise NotImplementedError

        def _cleanup_alloc_matches_type(
            self,
            _allocation: MirVar | None,
            _expected_type: HirType | None,
        ) -> bool:
            """Report whether storage matches the static cleanup type."""

            raise NotImplementedError

        def _register_owned_container(
            self,
            _name: str,
            _value_type: HirType,
            *,
            initialized: bool = True,
        ) -> None:
            """Register an owned container."""

            raise NotImplementedError

        def _register_owned_array(
            self,
            _name: str,
            _value_type: HirType,
            *,
            initialized: bool = True,
        ) -> None:
            """Register an owned array."""

            raise NotImplementedError

        def _register_owned_variant(
            self,
            _name: str,
            _value_type: HirType,
            *,
            initialized: bool = True,
        ) -> None:
            """Register an owned variant."""

            raise NotImplementedError

        def _register_owned_tuple(
            self,
            _name: str,
            _value_type: HirType,
            *,
            initialized: bool = True,
        ) -> None:
            """Register an owned tuple."""

            raise NotImplementedError

        def _register_owned_callable(
            self,
            _name: str,
            _value_type: HirType,
            *,
            initialized: bool = True,
        ) -> None:
            """Register an owned callable."""

            raise NotImplementedError

        def _register_owned_iterator(
            self,
            _name: str,
            _value_type: HirType,
            *,
            initialized: bool = True,
        ) -> None:
            """Register an owned iterator."""

            raise NotImplementedError

        def _register_owned_dict_view(
            self,
            _name: str,
            _value_type: HirType,
            *,
            initialized: bool = True,
        ) -> None:
            """Register borrowed dict view storage."""

            raise NotImplementedError

        def _register_uninitialized_owned_local(
            self,
            _name: str,
            _value_type: HirType | None,
        ) -> None:
            """Register uninitialized cleanup metadata for a merge local pre-allocated across branches."""

            raise NotImplementedError

        def _register_owned_type_object_result(
            self,
            _name: str,
            _value_type: HirType,
        ) -> None:
            """Register a type-object owned result."""

            raise NotImplementedError

        def _is_type_object_owned_result_type(
            self,
            _value_type: HirType | None,
        ) -> bool:
            """Report whether a type is a type-object owned result."""

            raise NotImplementedError

        def _variant_has_class_value_member(self, _value_type: HirType) -> bool:
            """Report whether a variant contains a class value."""

            raise NotImplementedError

        def _variant_needs_cleanup(self, _value_type: HirType | None) -> bool:
            """Report whether a variant requires cleanup."""

            raise NotImplementedError

        def _type_needs_cleanup(self, _value_type: HirType | None) -> bool:
            """Report whether an HIR type owns resources requiring release."""

            raise NotImplementedError

        def _tuple_needs_cleanup(self, _value_type: HirType | None) -> bool:
            """Return whether the tuple requires cleanup."""

            raise NotImplementedError

        def _tuple_member_needs_cleanup(self, _value_type: HirType | None) -> bool:
            """Return whether the tuple member requires cleanup."""

            raise NotImplementedError

        def _discard_class_cleanup_for_var(self, _variable: MirVar) -> None:
            """Remove the class cleanup associated with the MIR variable."""

            raise NotImplementedError

        def _discard_class_cleanup_for_name(self, _variable_name: str) -> None:
            """Remove the class cleanup associated with the name."""

            raise NotImplementedError

        def _emit_cleanup_range(self, _start: int, _end: int) -> None:
            """Emit cleanups in reverse order for the specified range."""

            raise NotImplementedError

        def _emit_pending_destructors(self) -> None:
            """Emit all pending cleanups for the current function."""

            raise NotImplementedError

        def _enter_scope(self) -> None:
            """Record the cleanup start marker for a new scope."""

            raise NotImplementedError

        def _leave_scope(self) -> None:
            """Emit and pop cleanups for the current scope."""

            raise NotImplementedError

        def _loop_info(
            self,
            _merge_label: str,
            _continue_label: str,
        ) -> CleanupLoopInfo:
            """Create a loop cleanup context."""

            raise NotImplementedError

        def _emit_control_flow_cleanup(
            self,
            _loop_info: CleanupLoopInfo,
        ) -> None:
            """Emit cleanups for a break/continue path."""

            raise NotImplementedError

        def _emit_temp_cleanup_entries(
            self,
            _entries: Sequence[CleanupEntry],
            *,
            active_unwind: bool = False,
        ) -> None:
            """Clean up compiler temporaries in the given entries in reverse order."""

            raise NotImplementedError

        def _emit_single_temp_cleanup(
            self,
            _temp_name: str,
        ) -> None:
            """Clean up and remove a single compiler temporary."""

            raise NotImplementedError

        def _cleanup_range_has_effect(self, _start: int, _end: int) -> bool:
            """Return whether a cleanup range has observable effects."""

            raise NotImplementedError

        def _emit_cleanup_entry(self, _entry: CleanupEntry) -> None:
            """Emit a single cleanup entry."""

            raise NotImplementedError

        def _cleanup_entry_has_effect(self, _entry: CleanupEntry) -> bool:
            """Return whether a single cleanup entry has observable effects."""

            raise NotImplementedError

        def _cleanup_owner_moved(
            self,
            _kind: CleanupKind,
            _allocation: MirVar | None,
        ) -> bool:
            """Return whether the cleanup owner has been transferred."""

            raise NotImplementedError

        def _emit_class_destructor(
            self,
            _variable_name: str,
            _class_name: str | None,
        ) -> None:
            """Emit destruction for class storage."""

            raise NotImplementedError

        def _emit_class_destructor_for_addr(
            self,
            _address: MirVar,
            _class_name: str | None,
        ) -> None:
            """Emit class destruction at the specified address."""

            raise NotImplementedError

        def _class_has_cleanup_effect(
            self,
            _class_name: str,
            _visiting: set[str] | None = None,
        ) -> bool:
            """Return whether class destruction or field cleanup has any effect."""

            raise NotImplementedError

        def _emit_container_free(
            self,
            _variable_name: str,
            _kind: CleanupContainerKind,
            _container_type: HirType,
        ) -> None:
            """Emit an owned container free."""

            raise NotImplementedError

        def _emit_callable_free(
            self,
            _variable_name: str,
            _callable_type: HirFuncType,
        ) -> None:
            """Emit a callable environment free."""

            raise NotImplementedError

        def _emit_iterator_free(
            self,
            _variable_name: str,
            _iterator_type: HirType,
        ) -> None:
            """Emit an iterator free."""

            raise NotImplementedError

        def _emit_dict_view_free(
            self,
            _variable_name: str,
            _view_type: HirType,
        ) -> None:
            """Emit a dict view free."""

            raise NotImplementedError

        def _emit_variant_destructor(
            self,
            _variable_name: str,
            _variant_type: HirType | None,
        ) -> None:
            """Emit a variant destructor."""

            raise NotImplementedError

        def _emit_variant_destructor_for_addr(
            self,
            _address: MirVar,
            _variant_type: HirType | None,
        ) -> None:
            """Emit a variant destructor at the specified address."""

            raise NotImplementedError

        def _emit_array_destructor(
            self,
            _variable_name: str,
            _array_type: HirArrayType,
        ) -> None:
            """Emit an array destructor."""

            raise NotImplementedError

        def _emit_tuple_destructor(
            self,
            _variable_name: str,
            _tuple_type: HirTupleType,
        ) -> None:
            """Emit a tuple destructor."""

            raise NotImplementedError

        def _emit_type_object_owned_result_free(
            self,
            _variable_name: str,
        ) -> None:
            """Release a type-object owned result."""

            raise NotImplementedError

        def _register_initialized_class_cleanup(
            self, variable_name: str, class_name: str, *, initialized: bool = True
        ) -> None: ...
        def _guard_class_cleanup_for_name(
            self,
            _variable_name: str,
        ) -> MirVar | None:
            """Create an initialization guard for class cleanup."""

            raise NotImplementedError

        def _emit_registered_cleanup_before_store(
            self,
            _variable_name: str,
        ) -> MirVar | None:
            """Run registered cleanup before overwriting storage."""

            raise NotImplementedError

        def _mark_cleanup_owner_reinitialized(
            self,
            _variable_name: str,
            *,
            push_dynamic_slot: bool = True,
        ) -> None:
            """Reset ownership transfer for reinitialized storage."""

            raise NotImplementedError

        def _store_class_cleanup_initialized_flag(
            self,
            _flag: MirVar | None,
            _value: bool,
        ) -> None:
            """Store the class cleanup initialization guard."""

            raise NotImplementedError

        def _emit_guarded_class_destructor(
            self,
            _variable_name: str,
            _class_name: str | None,
            _initialized_flag: MirVar,
        ) -> None:
            """Emit the class destructor only when the guard is true."""

            raise NotImplementedError

        @property
        def _dynamic_cleanup_stack(self) -> MirVar | None:
            raise NotImplementedError

        @_dynamic_cleanup_stack.setter
        def _dynamic_cleanup_stack(self, _value: MirVar | None) -> None:
            raise NotImplementedError

        @property
        def _dynamic_slot_vars(self) -> dict[str, MirVar]:
            raise NotImplementedError

        @property
        def _dynamic_scope_marks(self) -> list[MirVar]:
            raise NotImplementedError

        @property
        def _dynamic_region_marks(self) -> dict[str, MirVar]:
            raise NotImplementedError

        @property
        def _dynamic_temp_region_depth(self) -> int:
            raise NotImplementedError

        @_dynamic_temp_region_depth.setter
        def _dynamic_temp_region_depth(self, _value: int) -> None:
            raise NotImplementedError

        @property
        def _subscript_assigned_names(self) -> frozenset[str]:
            raise NotImplementedError

        @property
        def _array_elem_guard_state(self) -> dict[str, tuple[MirVar, MirVar]]:
            raise NotImplementedError

        @property
        def _field_assigned_names(self) -> frozenset[str]:
            raise NotImplementedError

        @property
        def _has_ref_deref_assignment(self) -> bool:
            raise NotImplementedError

        @property
        def _class_field_guard_state(self) -> dict[str, tuple[MirVar, MirVar, str]]:
            raise NotImplementedError

        @property
        def _ref_owner_state(self) -> dict[str, tuple[MirVar, MirVar, MirVar]]:
            raise NotImplementedError

        @property
        def _ref_expr_owners(self) -> dict[str, tuple[int, MirVar, MirVar]]:
            raise NotImplementedError

        @property
        def _loop_stack(self) -> list[CleanupLoopInfo]:
            raise NotImplementedError

        def _constructor_cleanup_has_initialized_fields(self) -> bool:
            raise NotImplementedError

        def _init_dynamic_cleanup_stack(self) -> None:
            raise NotImplementedError

        def _dynamic_temp_allocation_region(self) -> AbstractContextManager[None]:
            raise NotImplementedError

        def _dynamic_slot_var_for_alloc(self, _alloc: MirVar) -> MirVar:
            raise NotImplementedError

        def _emit_dynamic_cleanup_mark(self) -> MirVar:
            raise NotImplementedError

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
        ) -> MirVar | None:
            raise NotImplementedError

        def _emit_dynamic_cleanup_deactivate_for_alloc(self, _alloc: MirVar) -> None:
            raise NotImplementedError

        def _emit_dynamic_cleanup_destroy_slot(
            self,
            _slot_var: MirVar,
            *,
            active_unwind: bool = False,
        ) -> None:
            raise NotImplementedError

        def _emit_dynamic_cleanup_drain(
            self,
            *,
            mark: MirVar | None,
            active_unwind: bool,
        ) -> None:
            raise NotImplementedError

        def _build_heap_temp_ctor_rollback_landing(self, _temp_ptr: MirVar) -> str:
            raise NotImplementedError

else:

    class CleanupLoweringContext:
        """Provide an empty runtime base class without affecting the lowerer MRO."""
