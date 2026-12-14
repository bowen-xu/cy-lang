"""Shared Cy HIR runtime context and node coverage declarations.

The adapter implementation fragments depend on this small context module rather
than importing the public adapter facade.  Keeping the optional Cy import and
coverage vocabulary here prevents fragment-to-facade import cycles.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol, cast


class _PrimitiveKindLike(Protocol):
    name: str


_builtin_exceptions: frozenset[str]
_import_error: ImportError | None

try:
    from cyc import exceptions as _cy_exceptions
    from cyc.hir import nodes as cy
except ImportError as exc:  # pragma: no cover - exercised only outside Cy repo.
    cy = None
    _builtin_exceptions = frozenset()
    _import_error = exc
else:
    _builtin_exceptions = _cy_exceptions.BUILTIN_EXCEPTIONS
    _import_error = None

BUILTIN_EXCEPTIONS: frozenset[str] = _builtin_exceptions
IMPORT_ERROR: ImportError | None = _import_error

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
        "HirPtrType",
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
    {"HirCallSourceEntry", "HirKwStarArg", "HirStarArg"}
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
    """Return declared coverage over concrete Cy HIR node classes."""

    if cy is None:
        raise RuntimeError("cyc.hir.nodes is not importable") from IMPORT_ERROR
    module_values = cast(Mapping[str, object], vars(cy))
    all_nodes = frozenset(
        name
        for name, value in module_values.items()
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
    """Convert a Cy primitive kind into a TypeFlow type name."""

    if cy is None:
        raise RuntimeError("cyc.hir.nodes is not importable") from IMPORT_ERROR
    if kind is cy.PrimitiveKind.NONETYPE or kind is cy.PrimitiveKind.VOID:
        return "NoneType"
    return cast(_PrimitiveKindLike, kind).name.lower()


__all__: list[str] = [
    "BUILTIN_EXCEPTIONS",
    "CY_HIR_CALL_ARGUMENT_NODES",
    "CY_HIR_DIRECT_EXPRESSION_NODES",
    "CY_HIR_DIRECT_STATEMENT_NODES",
    "CY_HIR_DIRECT_TYPE_NODES",
    "CY_HIR_METADATA_NODES",
    "CY_HIR_MODULE_SURFACE_NODES",
    "IMPORT_ERROR",
    "cy",
    "cy_hir_node_coverage",
    "primitive_name",
]
