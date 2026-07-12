"""Scoped cleanup lowering for RAII values and owned containers."""

from __future__ import annotations

from cyc.hir.nodes import HirArrayType, HirDictType, HirFuncType, HirListType, HirSetType, HirTupleType, HirUnionType, HirUnresolvedType, HirVariantType
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.ir import MirInstr, MirOperand, Opcode

from ._cleanup_lowering_scope_stack import _CleanupLoweringScopeStack
from ._cleanup_lowering_class_destructors import _CleanupLoweringClassDestructors
from ._cleanup_lowering_owned_value_destructors import _CleanupLoweringOwnedValueDestructors
from ._cleanup_lowering_ownership_registration import _CleanupLoweringOwnershipRegistration
from ._cleanup_lowering_guarded_class_cleanup import _CleanupLoweringGuardedClassCleanup

__all__: list[str] = ["CleanupLoweringMixin"]


class CleanupLoweringMixin(
    _CleanupLoweringScopeStack,
    _CleanupLoweringClassDestructors,
    _CleanupLoweringOwnedValueDestructors,
    _CleanupLoweringOwnershipRegistration,
    _CleanupLoweringGuardedClassCleanup,
):
    """组合 scope cleanup、析构、所有权注册与 guarded cleanup。"""
