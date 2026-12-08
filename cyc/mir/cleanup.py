"""组合 MIR scoped cleanup 的公开 facade。"""

from __future__ import annotations

from cyc.mir.cleanup_class_destructors import (
    CleanupClassDestructorLoweringMixin,
)
from cyc.mir.cleanup_guarded_class import CleanupGuardedClassLoweringMixin
from cyc.mir.cleanup_owned_value_destructors import (
    CleanupOwnedValueDestructorLoweringMixin,
)
from cyc.mir.cleanup_ownership_registration import (
    CleanupOwnershipRegistrationLoweringMixin,
)
from cyc.mir.cleanup_scope_stack import CleanupScopeStackLoweringMixin
from cyc.mir.dynamic_cleanup_lowering import DynamicCleanupLoweringMixin

__all__: list[str] = ["CleanupLoweringMixin"]


class CleanupLoweringMixin(
    DynamicCleanupLoweringMixin,
    CleanupScopeStackLoweringMixin,
    CleanupClassDestructorLoweringMixin,
    CleanupOwnedValueDestructorLoweringMixin,
    CleanupOwnershipRegistrationLoweringMixin,
    CleanupGuardedClassLoweringMixin,
):
    """组合 cleanup stack、析构、所有权登记与 class guard lowering。"""
