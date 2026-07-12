"""MIR lowering helpers for assignments and destructuring."""

from __future__ import annotations

from cyc.hir.match_narrowing import match_expr_key
from cyc.hir.nodes import (
    HirArrayType,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirPrimitiveType,
    HirSetType,
    HirSlice,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

from ._assignment_lowering_assignment_and_constructor_state import _AssignmentLoweringAssignmentAndConstructorState
from ._assignment_lowering_target_storage import _AssignmentLoweringTargetStorage
from ._assignment_lowering_destructor_before_store import _AssignmentLoweringDestructorBeforeStore
from ._assignment_lowering_destructure_and_refs import _AssignmentLoweringDestructureAndRefs

__all__: list[str] = ["AssignmentLoweringMixin"]


class AssignmentLoweringMixin(
    _AssignmentLoweringAssignmentAndConstructorState,
    _AssignmentLoweringTargetStorage,
    _AssignmentLoweringDestructorBeforeStore,
    _AssignmentLoweringDestructureAndRefs,
):
    """组合赋值状态、目标存储、覆盖析构与解构 lowering。"""
