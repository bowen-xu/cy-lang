"""Own the runtime state for raise and zero-cost cleanup lowering."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, cast

from cyc.hir.nodes import HirClass, HirType, HirVarDecl
from cyc.mir.cleanup_contract import (
    CleanupEntry,
    CleanupLoopInfo,
    CleanupRangeContext,
)
from cyc.mir.cleanup_entry_index import CleanupEntryIndex, CleanupEntryList
from cyc.mir.cleanup_landing_pads import CleanupLandingPad
from cyc.mir.cleanup_state import MirCleanupLoweringState
from cyc.mir.constructor_cleanup_state import ConstructorCleanupContext
from cyc.mir.eh import (
    MirCatchCleanupLayout,
    MirCatchLandingSequence,
    MirEHRegion,
)
from cyc.mir.exception_abi import ExceptionBindingSlotsRegistry
from cyc.mir.exception_lowering_contract import (
    ExceptionLoweringStateSlots,
    ExceptionTryTransferFrame,
)
from cyc.mir.function_contract import (
    MirCallableStorageState,
    MirFunctionContextState,
    MirLoopState,
)
from cyc.mir.ir import MirBasicBlock, MirVar
from cyc.mir.lower_contract import FinallyFrame

__all__: list[str] = [
    "ExceptionLoweringStateMixin",
    "FinallyProtectedScopeHost",
    "FinallyRegionControlHost",
    "MirExceptionLoweringState",
    "NestedFunctionBoundaryHost",
    "NestedFunctionLoweringBoundarySnapshot",
    "PendingFinallyBody",
    "ReturnStagingCleanupHost",
]


@dataclass(slots=True)
class PendingFinallyBody:
    """Record where a ``finally`` body that is lowered for a pending exception runs.

    Attributes:
        region: Region whose landing pad ends that exception, or ``None`` when the body runs
            in no region of its own.
        loop_count: Number of loops around the ``try`` statement. A loop the body has of its
            own came onto the loop stack after that many.
    """

    region: MirEHRegion | None
    loop_count: int


@dataclass(slots=True)
class MirExceptionLoweringState:
    """Own explicit exception lowering state for unified delegation via the session facade."""

    exception_binding_slots: ExceptionBindingSlotsRegistry = field(
        default_factory=ExceptionBindingSlotsRegistry
    )
    exc_state: ExceptionLoweringStateSlots | None = None
    try_stack: list[ExceptionTryTransferFrame] = field(default_factory=list)
    except_exception_type_stack: list[MirCatchLandingSequence] = field(
        default_factory=list
    )
    except_exception_payload_class_stack: list[str | None] = field(
        default_factory=list
    )
    except_exception_decl_stack: list[HirVarDecl | None] = field(default_factory=list)
    except_binding_resolved_types: dict[int, HirType] = field(default_factory=dict)
    except_record_view_alias_stack: list[set[str]] = field(default_factory=list)
    finally_pending_exception_stack: list[ExceptionLoweringStateSlots | None] = field(
        default_factory=list
    )
    zero_cost_finally_pending_exception_stack: list[MirCatchLandingSequence | None] = (
        field(default_factory=list)
    )
    # Where each body of that stack is lowered, in the same order.
    zero_cost_finally_body_stack: list[PendingFinallyBody] = field(default_factory=list)
    # The exception the statement being lowered ended by leaving its ``finally`` body.
    zero_cost_finally_ended_exception: MirCatchLandingSequence | None = None
    # For each handler whose body is being lowered, how many loops were around it when
    # its body started. A ``break`` or ``continue`` leaves the handlers that started
    # inside the loop it leaves; the handlers around that loop stay caught.
    zero_cost_catch_loop_counts: list[int] = field(default_factory=list)
    finally_stack: list[FinallyFrame] = field(default_factory=list)
    constructor_initialized_fields_stack: list[set[str]] = field(default_factory=list)
    constructor_cleanup_context_stack: list[ConstructorCleanupContext] = field(
        default_factory=list
    )
    zero_cost_catch_sequence_stack: list[MirCatchLandingSequence] = field(
        default_factory=list
    )
    zero_cost_catch_cleanup_stack: list[MirCatchCleanupLayout] = field(
        default_factory=list
    )
    zero_cost_try_transferred_class_cleanup_stack: list[set[str]] = field(
        default_factory=list
    )
    zero_cost_finally_protected_scope_depths: list[tuple[MirEHRegion, int]] = field(
        default_factory=list
    )
    suppress_zero_cost_catch_body_consumption: bool = False
    zero_cost_builtin_throw_helpers: dict[
        tuple[str, tuple[str, str | None]],
        str,
    ] = field(default_factory=dict)

    def fork_for_nested_function(self) -> MirExceptionLoweringState:
        """Create an isolated per-function exception state sharing module-wide tables.

        Built-in cold throw helpers are emitted once per module into ``_nested_functions``
        and keyed by ``zero_cost_builtin_throw_helpers``, so nested functions share that
        registry while starting with clean per-function catch, finally, constructor, and
        binding-slot state.
        """

        return MirExceptionLoweringState(
            except_binding_resolved_types=dict(self.except_binding_resolved_types),
            zero_cost_builtin_throw_helpers=self.zero_cost_builtin_throw_helpers,
        )


class NestedFunctionBoundaryHost(Protocol):
    """Narrow session contract for isolating per-function control and EH stacks."""

    def isolated_nested_function_boundary(self) -> AbstractContextManager[None]:
        """Return a context manager isolating outer per-function lowering stacks."""
        ...


class FinallyProtectedScopeHost(Protocol):
    """Narrow session contract for tracking finally protected-block scope depths."""

    def push_finally_protected_scope_depth(
        self, region: MirEHRegion, scope_depth: int
    ) -> None:
        """Record the direct lexical scope depth of a protected finally block."""
        ...

    def pop_finally_protected_scope_depth(self, region: MirEHRegion) -> None:
        """Pop and validate the protected finally block's lexical scope depth."""
        ...

    def active_finally_protected_scope_depth(self, region: MirEHRegion) -> int | None:
        """Return the direct lexical scope depth of an active protected finally region."""
        ...


class FinallyRegionControlHost(Protocol):
    """Narrow session contract for suspending exited finally unwind regions."""

    def suspend_finally_eh_region(
        self, region: MirEHRegion
    ) -> AbstractContextManager[None]:
        """Temporarily remove an exited finally unwind region from active stacks."""
        ...


class ReturnStagingCleanupHost(Protocol):
    """Narrow cleanup registration contract for staging owned return values across finally."""

    def reusable_return_cleanup_landing_pads(self) -> list[CleanupLandingPad]:
        """Return reusable call exception cleanup pads for the active function."""
        ...

    def return_type_needs_cleanup(self, value_type: HirType | None) -> bool:
        """Report whether a value of ``value_type`` owns runtime resources."""
        ...

    def return_tuple_needs_cleanup(self, value_type: HirType | None) -> bool:
        """Report whether a tuple type carries elements requiring cleanup."""
        ...

    def return_variant_needs_cleanup(self, value_type: HirType | None) -> bool:
        """Report whether a variant type carries members requiring cleanup."""
        ...

    def register_return_staging_temp_slot(
        self, name: str, value_type: HirType | None
    ) -> None:
        """Register an initialized temporary storage slot for scope cleanup."""
        ...


@dataclass(frozen=True, slots=True)
class NestedFunctionLoweringBoundarySnapshot:
    """Captured per-function exception, cleanup-scope, loop, and callable-context state."""

    exception_state: MirExceptionLoweringState
    scope_stack: list[int]
    active_range_context: CleanupRangeContext | None
    emitting_zero_cost_landing: bool
    propagating_exception_cleanup: bool
    field_cleanup_unwind_label: str | None
    loop_stack: list[CleanupLoopInfo]
    for_depth: int
    for_target_decl_stack: list[dict[str, HirVarDecl]] | None
    expected_clean_callable_type_stack: list[HirType | None]
    expected_clean_container_type_stack: list[HirType]
    force_legacy_callable_value_stack: list[bool]


class ExceptionLoweringStateMixin:
    """Centrally own exception control-flow state for a single lowerer lifecycle."""

    if TYPE_CHECKING:

        @property
        def _cleanup_state(self) -> MirCleanupLoweringState: ...

        @_cleanup_state.setter
        def _cleanup_state(self, value: MirCleanupLoweringState) -> None:
            _ = value

        @property
        def _loop_state(self) -> MirLoopState: ...

        @property
        def _callable_storage_state(self) -> MirCallableStorageState: ...

        @property
        def _for_target_decl_stack(self) -> list[dict[str, HirVarDecl]] | None: ...

        @_for_target_decl_stack.setter
        def _for_target_decl_stack(
            self, value: list[dict[str, HirVarDecl]] | None
        ) -> None:
            _ = value

        def _type_needs_cleanup(self, _value_type: HirType | None) -> bool: ...

        def _tuple_needs_cleanup(self, _value_type: HirType | None) -> bool: ...

        def _variant_needs_cleanup(self, _value_type: HirType | None) -> bool: ...

        def _register_owned_temp_slot(
            self, _name: str, _value_type: HirType | None
        ) -> None: ...

        @property
        def _function_context(self) -> MirFunctionContextState: ...

        @_function_context.setter
        def _function_context(self, value: MirFunctionContextState) -> None:
            _ = value

        @property
        def _current_block(self) -> MirBasicBlock: ...

        @_current_block.setter
        def _current_block(self, value: MirBasicBlock) -> None:
            _ = value

        @property
        def _zero_cost_eh_region_stack(self) -> list[MirEHRegion]: ...

        @_zero_cost_eh_region_stack.setter
        def _zero_cost_eh_region_stack(self, value: list[MirEHRegion]) -> None:
            _ = value

        @property
        def _exception_state(self) -> MirExceptionLoweringState: ...

        @_exception_state.setter
        def _exception_state(self, value: MirExceptionLoweringState) -> None:
            _ = value

    @property
    def _var_map(self) -> dict[str, MirVar]:
        """Return the active variable map for standalone exception lowering probes."""

        return self._function_context.variables

    @_var_map.setter
    def _var_map(self, value: dict[str, MirVar]) -> None:
        self._function_context.variables = value

    @property
    def _cleanup_vars(self) -> list[CleanupEntry]:
        """Return the shared cleanup ownership list for the current function."""

        return self._cleanup_state.entries

    @_cleanup_vars.setter
    def _cleanup_vars(self, value: list[CleanupEntry]) -> None:
        self._cleanup_state.entries = value

    @property
    def _class_field_guard_state(self) -> dict[str, tuple[MirVar, MirVar, str]]:
        """Return per-allocation field-guard descriptors owned by cleanup state."""

        return self._cleanup_state.class_field_guard_state

    @_class_field_guard_state.setter
    def _class_field_guard_state(
        self, value: dict[str, tuple[MirVar, MirVar, str]]
    ) -> None:
        self._cleanup_state.class_field_guard_state = value

    @property
    def _reusable_cleanup_landing_pads(self) -> list[CleanupLandingPad]:
        """Return recorded landing pads available for reuse in the active function."""

        return self._cleanup_state.reusable_landing_pads

    @_reusable_cleanup_landing_pads.setter
    def _reusable_cleanup_landing_pads(self, value: list[CleanupLandingPad]) -> None:
        self._cleanup_state.reusable_landing_pads = value

    @property
    def _cached_cleanup_entry_index(self) -> CleanupEntryIndex | None:
        """Return the cached cleanup entry index, if already constructed."""

        return self._cleanup_state.cleanup_entry_index

    def _set_cached_cleanup_entry_index(self, value: CleanupEntryIndex | None) -> None:
        self._cleanup_state.cleanup_entry_index = value

    @property
    def _scope_stack(self) -> list[int]:
        """Return the shared cleanup scope stack for the current function."""

        return self._cleanup_state.scope_stack

    @_scope_stack.setter
    def _scope_stack(self, value: list[int]) -> None:
        self._cleanup_state.scope_stack = value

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
    def _except_exception_payload_class_stack(
        self, value: list[str | None]
    ) -> None:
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
    def _active_cleanup_range_context(
        self, value: CleanupRangeContext | None
    ) -> None:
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

    _classes: dict[str, HirClass]

    def __init__(self) -> None:
        # Composition root installs context before delegating MRO; standalone EH probes also require a minimal context.
        self._function_context = MirFunctionContextState.create()
        self._cleanup_state = MirCleanupLoweringState.create()
        self._classes = {}
        self._current_block = cast(MirBasicBlock, cast(object, None))
        self._cleanup_vars = CleanupEntryList()
        self._scope_stack = []
        self._zero_cost_eh_region_stack = []
        self._reset_exception_lowering_state()

    def _init_exception_lowering_state(self) -> None:
        """Initialize exception state for a single lowerer lifecycle."""

        self._reset_exception_lowering_state()

    def activate_mir_block(self, block: MirBasicBlock) -> None:
        """Switch subsequent exception lowering output to the specified basic block."""

        self._current_block = block

    def replace_cleanup_entries(self, entries: list[CleanupEntry]) -> None:
        """Atomically replace the cleanup ownership list of the current function.

        A list made elsewhere is copied into one that counts the changes the cleanup entry
        index needs to see (``CleanupEntryList``).
        """

        self._cleanup_vars = (
            entries if isinstance(entries, CleanupEntryList) else CleanupEntryList(entries)
        )

    def replace_zero_cost_catch_cleanup_stack(
        self,
        replacement: list[MirCatchCleanupLayout],
    ) -> list[MirCatchCleanupLayout]:
        """Replace the active catch cleanup stack and return the previous stack."""

        previous = self._zero_cost_catch_cleanup_stack
        self._zero_cost_catch_cleanup_stack = replacement
        return previous

    def set_catch_body_consumption_suppressed(self, suppressed: bool) -> None:
        """Set the temporary suppression state for catch body consumption."""

        self._suppress_zero_cost_catch_body_consumption = suppressed

    def set_zero_cost_cleanup_landing(self, active: bool) -> bool:
        """Toggle the cleanup landing state and return the previous value."""

        previous = self._emitting_zero_cost_cleanup_landing
        self._emitting_zero_cost_cleanup_landing = active
        return previous

    def set_field_cleanup_unwind_label(self, value: str | None) -> None:
        """Set the exception propagation target for nested field cleanup."""

        self._field_cleanup_unwind_label = value

    def set_propagating_exception_cleanup(self, active: bool) -> bool:
        """Toggle the cleanup state indicating an exception is already propagating and return the previous state."""

        previous = self._propagating_exception_cleanup
        self._propagating_exception_cleanup = active
        return previous

    def _reset_exception_lowering_state(self) -> None:
        self._exception_state = MirExceptionLoweringState()
        self._zero_cost_eh_region_stack = []
        self._scope_stack = []

    def push_finally_protected_scope_depth(
        self, region: MirEHRegion, scope_depth: int
    ) -> None:
        """Record the direct lexical scope depth of a protected finally block."""

        self._exception_state.zero_cost_finally_protected_scope_depths.append(
            (region, scope_depth)
        )

    def pop_finally_protected_scope_depth(self, region: MirEHRegion) -> None:
        """Pop and validate the protected finally block's lexical scope depth."""

        depths = self._exception_state.zero_cost_finally_protected_scope_depths
        if not depths or depths[-1][0] is not region:
            raise RuntimeError(
                "zero-cost finally protected scope depth stack was unbalanced"
            )
        _ = depths.pop()

    def active_finally_protected_scope_depth(self, region: MirEHRegion) -> int | None:
        """Return the direct lexical scope depth of an active protected finally region."""

        for candidate, depth in reversed(
            self._exception_state.zero_cost_finally_protected_scope_depths
        ):
            if candidate is region:
                return depth
        return None

    @contextmanager
    def suspend_finally_eh_region(self, region: MirEHRegion) -> Generator[None]:
        """Temporarily remove an exited finally unwind region from active stacks."""

        saved_regions = list(self._zero_cost_eh_region_stack)
        saved_depths = list(
            self._exception_state.zero_cost_finally_protected_scope_depths
        )
        self._zero_cost_eh_region_stack[:] = [
            candidate for candidate in saved_regions if candidate is not region
        ]
        self._exception_state.zero_cost_finally_protected_scope_depths[:] = [
            entry for entry in saved_depths if entry[0] is not region
        ]
        try:
            yield
        finally:
            self._zero_cost_eh_region_stack[:] = saved_regions
            self._exception_state.zero_cost_finally_protected_scope_depths[:] = (
                saved_depths
            )

    def reusable_return_cleanup_landing_pads(self) -> list[CleanupLandingPad]:
        """Return reusable call exception cleanup pads for the active function."""

        return self._reusable_cleanup_landing_pads

    def return_type_needs_cleanup(self, value_type: HirType | None) -> bool:
        """Report whether a value of ``value_type`` owns runtime resources."""

        return self._type_needs_cleanup(value_type)

    def return_tuple_needs_cleanup(self, value_type: HirType | None) -> bool:
        """Report whether a tuple type carries elements requiring cleanup."""

        return self._tuple_needs_cleanup(value_type)

    def return_variant_needs_cleanup(self, value_type: HirType | None) -> bool:
        """Report whether a variant type carries members requiring cleanup."""

        return self._variant_needs_cleanup(value_type)

    def register_return_staging_temp_slot(
        self, name: str, value_type: HirType | None
    ) -> None:
        """Register an initialized temporary storage slot for scope cleanup."""

        self._register_owned_temp_slot(name, value_type)

    @contextmanager
    def isolated_nested_function_boundary(self) -> Generator[None]:
        """Isolate per-function exception, scope, and loop stacks across nested lowering."""

        cleanup = self._cleanup_state
        loop = self._loop_state
        callable_storage = self._callable_storage_state
        saved = NestedFunctionLoweringBoundarySnapshot(
            exception_state=self._exception_state,
            scope_stack=list(cleanup.scope_stack),
            active_range_context=cleanup.active_range_context,
            emitting_zero_cost_landing=cleanup.emitting_zero_cost_landing,
            propagating_exception_cleanup=cleanup.propagating_exception_cleanup,
            field_cleanup_unwind_label=cleanup.field_cleanup_unwind_label,
            loop_stack=list(loop.loop_stack),
            for_depth=loop.for_depth,
            for_target_decl_stack=(
                list(self._for_target_decl_stack)
                if self._for_target_decl_stack is not None
                else None
            ),
            expected_clean_callable_type_stack=list(
                callable_storage.expected_clean_callable_type_stack
            ),
            expected_clean_container_type_stack=list(
                callable_storage.expected_clean_container_type_stack
            ),
            force_legacy_callable_value_stack=list(
                callable_storage.force_legacy_callable_value_stack
            ),
        )
        self._exception_state = saved.exception_state.fork_for_nested_function()
        cleanup.scope_stack = []
        cleanup.active_range_context = None
        cleanup.emitting_zero_cost_landing = False
        cleanup.propagating_exception_cleanup = False
        cleanup.field_cleanup_unwind_label = None
        loop.loop_stack = []
        loop.for_depth = 0
        self._for_target_decl_stack = None
        callable_storage.expected_clean_callable_type_stack = []
        callable_storage.expected_clean_container_type_stack = []
        callable_storage.force_legacy_callable_value_stack = []
        try:
            yield
        finally:
            self._exception_state = saved.exception_state
            cleanup.scope_stack = saved.scope_stack
            cleanup.active_range_context = saved.active_range_context
            cleanup.emitting_zero_cost_landing = saved.emitting_zero_cost_landing
            cleanup.propagating_exception_cleanup = saved.propagating_exception_cleanup
            cleanup.field_cleanup_unwind_label = saved.field_cleanup_unwind_label
            loop.loop_stack = saved.loop_stack
            loop.for_depth = saved.for_depth
            self._for_target_decl_stack = saved.for_target_decl_stack
            callable_storage.expected_clean_callable_type_stack = (
                saved.expected_clean_callable_type_stack
            )
            callable_storage.expected_clean_container_type_stack = (
                saved.expected_clean_container_type_stack
            )
            callable_storage.force_legacy_callable_value_stack = (
                saved.force_legacy_callable_value_stack
            )

    def _active_except_binding_resolved_type(
        self,
        declaration: HirVarDecl,
    ) -> HirType | None:
        """Return MIR-owned type facts for catch bindings without writing back to HIR."""

        return self._except_binding_resolved_types.get(
            id(declaration), declaration.resolved_type
        )
