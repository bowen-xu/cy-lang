"""Concrete adapter from Cy HIR nodes into the independent TypeFlow model."""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from typeflow.adapters.hir import UnsupportedHIRNode
from typeflow.classes import ClassDef, FieldDef, InterfaceDef
from typeflow.functions import EffectSet, FunctionDef, FunctionParam, ModuleDef
from typeflow.model import (
    ArrayLiteral,
    Assign,
    AssignmentTarget,
    BinOp,
    BoolLiteral,
    Break,
    Call,
    ConditionalExpr,
    Continue,
    Del,
    Deref,
    DictLiteral,
    ExceptHandler,
    Expr,
    ExprStmt,
    FieldAccess,
    FieldAssign,
    For,
    GlobalDecl,
    HasAttr,
    If,
    IndexAccess,
    IndexAssign,
    Invoke,
    IsInstance,
    KwStarArg,
    ListLiteral,
    Literal,
    LocalFunctionExpr,
    Match,
    MatchCase,
    MatchPattern,
    MethodCall,
    Name,
    NewObject,
    NonlocalDecl,
    Pass,
    PlacementArray,
    PlacementNew,
    Raise,
    RefAssign,
    RefOf,
    Return,
    SetLiteral,
    SliceExpr,
    StarArg,
    Stmt,
    Try,
    TupleAssign,
    TupleLiteral,
    TypeLiteral,
    TypeOf,
    UnaryOp,
    UnsafeCast,
    VarDecl,
    VariantCons,
    While,
)
from typeflow.types import TypeKey, TypeKind, parse_type

try:
    from cyc.exceptions import BUILTIN_EXCEPTIONS
    from cyc.hir import nodes as cy
except ImportError as exc:  # pragma: no cover - exercised only outside Cy repo.
    cy = None
    BUILTIN_EXCEPTIONS = frozenset()
    _IMPORT_ERROR = exc
else:
    _IMPORT_ERROR = None
CY_HIR_DIRECT_STATEMENT_NODES = frozenset(
    {
        "HirAssign",
        "HirBreak",
        "HirContinue",
        "HirDel",
        "HirExprStmt",
        "HirFor",
        "HirGlobal",
        "HirIf",
        "HirMatch",
        "HirNonlocal",
        "HirPass",
        "HirRaise",
        "HirReturn",
        "HirTry",
        "HirTypeAlias",
        "HirVarDecl",
        "HirWhile",
    }
)
CY_HIR_DIRECT_EXPRESSION_NODES = frozenset(
    {
        "HirArrayConsExpr",
        "HirAttr",
        "HirBinOp",
        "HirCall",
        "HirCrefExpr",
        "HirCrefLoadExpr",
        "HirDictLiteral",
        "HirGenericClassConsExpr",
        "HirGenericClassTypeObjectExpr",
        "HirHasattr",
        "HirIsinstance",
        "HirListLiteral",
        "HirLiteral",
        "HirNameRef",
        "HirNewExpr",
        "HirRefExpr",
        "HirSetLiteral",
        "HirSlice",
        "HirSubscript",
        "HirTernary",
        "HirTupleLiteral",
        "HirTypeExpr",
        "HirUnaryOp",
        "HirUnsafeCastExpr",
        "HirVariantConsExpr",
        "HirVarDecl",
        "HirVrefExpr",
    }
)
CY_HIR_DIRECT_TYPE_NODES = frozenset(
    {
        "HirArrayType",
        "HirAssociatedTypeRef",
        "HirConstrainedProtocolType",
        "HirConstType",
        "HirCrefType",
        "HirDictType",
        "HirFuncType",
        "HirGenericClassType",
        "HirIListType",
        "HirListType",
        "HirPrimitiveType",
        "HirRefType",
        "HirSetType",
        "HirTupleType",
        "HirTypeObjectType",
        "HirUnionType",
        "HirUnresolvedType",
        "HirUrefType",
        "HirVariantType",
        "HirVrefType",
    }
)
CY_HIR_MODULE_SURFACE_NODES = frozenset(
    {
        "HirAssociatedTypeDecl",
        "HirClass",
        "HirFunction",
        "HirGenericParam",
        "HirImport",
        "HirMatchCase",
        "HirModule",
        "HirParam",
        "HirProtocol",
        "HirProtocolMethod",
        "HirResolvedImport",
    }
)
CY_HIR_CALL_ARGUMENT_NODES = frozenset(
    {
        "HirKwStarArg",
        "HirStarArg",
    }
)
CY_HIR_METADATA_NODES = frozenset(
    {
        "HirDecorator",
        "HirDictViewTypeMetadata",
        "HirExpression",
        "HirIteratorTypeMetadata",
        "HirNode",
        "HirScope",
        "HirStatement",
        "HirType",
    }
)
def cy_hir_node_coverage() -> dict[str, tuple[str, ...]]:
    """Return the adapter's declared coverage over concrete Cy HIR node classes."""
    if cy is None:
        raise RuntimeError("cyc.hir.nodes is not importable") from _IMPORT_ERROR
    all_nodes = frozenset(
        name
        for name, value in vars(cy).items()
        if name.startswith("Hir") and isinstance(value, type)
    )
    covered = (
        CY_HIR_DIRECT_STATEMENT_NODES
        | CY_HIR_DIRECT_EXPRESSION_NODES
        | CY_HIR_DIRECT_TYPE_NODES
        | CY_HIR_CALL_ARGUMENT_NODES
        | CY_HIR_MODULE_SURFACE_NODES
        | CY_HIR_METADATA_NODES
    )
    return {
        "all": tuple(sorted(all_nodes)),
        "direct_statement": tuple(sorted(CY_HIR_DIRECT_STATEMENT_NODES)),
        "direct_expression": tuple(sorted(CY_HIR_DIRECT_EXPRESSION_NODES)),
        "direct_type": tuple(sorted(CY_HIR_DIRECT_TYPE_NODES)),
        "call_argument": tuple(sorted(CY_HIR_CALL_ARGUMENT_NODES)),
        "module_surface": tuple(sorted(CY_HIR_MODULE_SURFACE_NODES)),
        "metadata": tuple(sorted(CY_HIR_METADATA_NODES)),
        "unclassified": tuple(sorted(all_nodes - covered)),
        "stale": tuple(sorted(covered - all_nodes)),
    }

def _primitive_name(kind: object) -> str:
    if kind is cy.PrimitiveKind.NONETYPE or kind is cy.PrimitiveKind.VOID:
        return "NoneType"
    return kind.name.lower()

from ._cy_hir_adapter_part_01 import _CyHIRAdapterPart01
from ._cy_hir_adapter_part_02 import _CyHIRAdapterPart02
from ._cy_hir_adapter_part_03 import _CyHIRAdapterPart03
from ._cy_hir_adapter_part_04 import _CyHIRAdapterPart04
from ._cy_hir_adapter_part_05 import _CyHIRAdapterPart05
from ._cy_hir_adapter_part_06 import _CyHIRAdapterPart06
from ._cy_hir_adapter_part_07 import _CyHIRAdapterPart07
from ._cy_hir_adapter_part_08 import _CyHIRAdapterPart08
from ._cy_hir_adapter_part_09 import _CyHIRAdapterPart09
from ._cy_hir_adapter_part_10 import _CyHIRAdapterPart10


class CyHIRAdapter(
    _CyHIRAdapterPart01,
    _CyHIRAdapterPart02,
    _CyHIRAdapterPart03,
    _CyHIRAdapterPart04,
    _CyHIRAdapterPart05,
    _CyHIRAdapterPart06,
    _CyHIRAdapterPart07,
    _CyHIRAdapterPart08,
    _CyHIRAdapterPart09,
    _CyHIRAdapterPart10,
):
    """通过有界职责分片组合原有 CyHIRAdapter 行为。"""
