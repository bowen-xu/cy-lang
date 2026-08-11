"""MIR lowering helpers for assignments and destructuring."""

from __future__ import annotations

from ._assignment_lowering_assignment_and_constructor_state import (
    AssignmentAndConstructorStateLoweringMixin,
)
from ._assignment_lowering_destructor_before_store import (
    AssignmentDestructorBeforeStoreLoweringMixin,
)
from ._assignment_lowering_destructure_and_refs import (
    AssignmentDestructureAndReferenceLoweringMixin,
)
from ._assignment_lowering_target_storage import AssignmentTargetStorageLoweringMixin

__all__: list[str] = ["AssignmentLoweringMixin"]


class AssignmentLoweringMixin(
    AssignmentAndConstructorStateLoweringMixin,
    AssignmentTargetStorageLoweringMixin,
    AssignmentDestructorBeforeStoreLoweringMixin,
    AssignmentDestructureAndReferenceLoweringMixin,
):
    """组合赋值状态、目标存储、覆盖析构与解构 lowering。"""
