"""Concrete adapter from Cy HIR nodes into the independent TypeFlow model."""

from __future__ import annotations

IMPORT_ERROR: ImportError | None

try:
    from cyc.exceptions import BUILTIN_EXCEPTIONS
    from cyc.hir import nodes as cy
except ImportError as exc:  # pragma: no cover - exercised only outside Cy repo.
    cy = None
    BUILTIN_EXCEPTIONS = frozenset()
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None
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
        raise RuntimeError("cyc.hir.nodes is not importable") from IMPORT_ERROR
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


def primitive_name(kind: object) -> str:
    """将 Cy primitive kind 转换为 TypeFlow 类型名称。"""

    if kind is cy.PrimitiveKind.NONETYPE or kind is cy.PrimitiveKind.VOID:
        return "NoneType"
    return kind.name.lower()


from .cy_hir_adapter_part_01 import CyHIRAdapterPart01
from .cy_hir_adapter_part_02 import CyHIRAdapterPart02
from .cy_hir_adapter_part_03 import CyHIRAdapterPart03
from .cy_hir_adapter_part_04 import CyHIRAdapterPart04
from .cy_hir_adapter_part_05 import CyHIRAdapterPart05
from .cy_hir_adapter_part_06 import CyHIRAdapterPart06
from .cy_hir_adapter_part_07 import CyHIRAdapterPart07
from .cy_hir_adapter_part_08 import CyHIRAdapterPart08
from .cy_hir_adapter_part_09 import CyHIRAdapterPart09
from .cy_hir_adapter_part_10 import CyHIRAdapterPart10


class CyHIRAdapter(
    CyHIRAdapterPart01,
    CyHIRAdapterPart02,
    CyHIRAdapterPart03,
    CyHIRAdapterPart04,
    CyHIRAdapterPart05,
    CyHIRAdapterPart06,
    CyHIRAdapterPart07,
    CyHIRAdapterPart08,
    CyHIRAdapterPart09,
    CyHIRAdapterPart10,
):
    """通过有界职责分片组合原有 CyHIRAdapter 行为。"""


__all__: list[str] = [
    "IMPORT_ERROR",
    "CyHIRAdapter",
    "cy_hir_node_coverage",
    "primitive_name",
]
