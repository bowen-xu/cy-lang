"""Control-flow ambiguity checks for name resolution."""

from __future__ import annotations

from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAssociatedTypeDecl,
    HirAttr,
    HirBinOp,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirExprStmt,
    HirExpression,
    HirFor,
    HirFunction,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirPrimitiveType,
    HirProtocol,
    HirProtocolMethod,
    HirRaise,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirStatement,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirType,
    HirTypeExpr,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefExpr,
    HirWhile,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr

from ._flow_name_resolution_scope_markers import _FlowNameResolutionScopeMarkers
from ._flow_name_resolution_static_conditions import _FlowNameResolutionStaticConditions
from ._flow_name_resolution_static_types import _FlowNameResolutionStaticTypes
from ._flow_name_resolution_branch_ambiguity import _FlowNameResolutionBranchAmbiguity
from ._flow_name_resolution_read_write_collection import _FlowNameResolutionReadWriteCollection

__all__: list[str] = ["FlowNameResolutionMixin"]


class FlowNameResolutionMixin(
    _FlowNameResolutionScopeMarkers,
    _FlowNameResolutionStaticConditions,
    _FlowNameResolutionStaticTypes,
    _FlowNameResolutionBranchAmbiguity,
    _FlowNameResolutionReadWriteCollection,
):
    """组合作用域标记、静态判断、分支歧义与读写收集能力。"""
