"""Explicit state container for the MIR cleanup lifecycle."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from cyc.mir.cleanup_contract import CleanupEntry, CleanupRangeContext
from cyc.mir.cleanup_entry_index import CleanupEntryList
from cyc.mir.cleanup_landing_pads import CleanupLandingPad
from cyc.mir.ir import MirVar

if TYPE_CHECKING:
    from cyc.mir.cleanup_entry_index import CleanupEntryIndex

__all__: list[str] = ["MirCleanupLoweringState"]


@dataclass(slots=True)
class MirCleanupLoweringState:
    """Centralizes cleanup ownership and scope lifecycle state for the current function.

    Cleanup entries and the scope stack are shared by exception, assignment,
    container, and control-flow lowering, but do not belong to the function
    context itself. Modeling them separately ensures all feature fragments read
    and write through the same cleanup owner, while the function context retains
    only the current HIR/MIR execution position.
    """

    entries: list[CleanupEntry] = field(default_factory=CleanupEntryList)
    scope_stack: list[int] = field(default_factory=list)
    active_range_context: CleanupRangeContext | None = None
    emitting_zero_cost_landing: bool = False
    propagating_exception_cleanup: bool = False
    field_cleanup_unwind_label: str | None = None
    dynamic_cleanup_stack: MirVar | None = None
    dynamic_slot_vars: dict[str, MirVar] = field(default_factory=dict)
    dynamic_scope_marks: list[MirVar] = field(default_factory=list)
    dynamic_region_marks: dict[str, MirVar] = field(default_factory=dict)
    dynamic_temp_region_depth: int = 0
    subscript_assigned_names: frozenset[str] = field(default_factory=frozenset)
    array_elem_guard_state: dict[str, tuple[MirVar, MirVar]] = field(
        default_factory=dict
    )
    field_assigned_names: frozenset[str] = field(default_factory=frozenset)
    has_ref_deref_assignment: bool = False
    class_field_guard_state: dict[str, tuple[MirVar, MirVar, str]] = field(
        default_factory=dict
    )
    ref_owner_state: dict[str, tuple[MirVar, MirVar, MirVar]] = field(
        default_factory=dict
    )
    ref_expr_owners: dict[str, tuple[int, MirVar, MirVar]] = field(
        default_factory=dict
    )
    # Landing pads that destroy the class values owned at call sites of the function being
    # lowered and may serve its later call sites. Another function starts a new list.
    reusable_landing_pads: list[CleanupLandingPad] = field(default_factory=list)
    # Made by the lowerer at its first use; one index follows every function.
    cleanup_entry_index: CleanupEntryIndex | None = None

    @classmethod
    def create(cls) -> MirCleanupLoweringState:
        """Create an empty cleanup lowering state."""

        return cls()
