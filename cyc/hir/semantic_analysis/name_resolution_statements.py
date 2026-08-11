"""Statement-level name resolution helpers."""

import copy

from cyc.features.exceptions import exception_record_value_type
from cyc.hir.nodes import (
    HirAssign,
    HirBinOp,
    HirBreak,
    HirCall,
    HirClass,
    HirContinue,
    HirDel,
    HirDictLiteral,
    HirDictType,
    HirExprStmt,
    HirExpression,
    HirFor,
    HirFunction,
    HirGenericClassType,
    HirGlobal,
    HirIf,
    HirListLiteral,
    HirListType,
    HirLiteral,
    HirMatch,
    HirMatchCase,
    HirNameRef,
    HirNonlocal,
    HirPrimitiveType,
    HirRaise,
    HirRefType,
    HirReturn,
    HirScope,
    HirSetLiteral,
    HirSetType,
    HirStatement,
    HirSubscript,
    HirTernary,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirVarDecl,
    HirVariantType,
    HirWhile,
    PrimitiveKind,
)

from ._statement_name_resolution_dispatch_and_flow_01 import _StatementNameResolutionDispatchAndFlow01
from ._statement_name_resolution_variant_union_01 import _StatementNameResolutionVariantUnion01
from ._statement_name_resolution_variant_union_02 import _StatementNameResolutionVariantUnion02
from ._statement_name_resolution_type_object_and_alias_01 import _StatementNameResolutionTypeObjectAndAlias01
from ._statement_name_resolution_match_and_join_01 import _StatementNameResolutionMatchAndJoin01
from ._statement_name_resolution_loop_try_and_scope_01 import _StatementNameResolutionLoopTryAndScope01

__all__: list[str] = ["StatementNameResolutionMixin"]


class StatementNameResolutionMixin(
    _StatementNameResolutionDispatchAndFlow01,
    _StatementNameResolutionVariantUnion01,
    _StatementNameResolutionVariantUnion02,
    _StatementNameResolutionTypeObjectAndAlias01,
    _StatementNameResolutionMatchAndJoin01,
    _StatementNameResolutionLoopTryAndScope01,
):
    """组合 statement dispatch、union join、match、try 与 scope 绑定职责。"""
