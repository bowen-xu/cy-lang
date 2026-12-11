"""MIR lowering helpers for assignments and destructuring."""

from __future__ import annotations

from abc import ABC

from cyc.mir.assignment_destructure_and_refs import (
    AssignmentDestructureAndReferenceMixin,
)
from cyc.mir.assignment_lowering_orchestration import AssignmentOrchestrationMixin
from cyc.mir.assignment_overwrite_cleanup import AssignmentOverwriteCleanupMixin
from cyc.mir.assignment_target_storage import AssignmentTargetStorageMixin

__all__: list[str] = ["AssignmentLoweringMixin"]


class AssignmentLoweringMixin(
    AssignmentOrchestrationMixin,
    AssignmentTargetStorageMixin,
    AssignmentOverwriteCleanupMixin,
    AssignmentDestructureAndReferenceMixin,
    ABC,
):
    """Compose assignment state, target storage, overwrite destruction, and destructuring lowering."""
