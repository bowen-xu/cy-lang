"""MIR lowering for HIR expressions."""

from __future__ import annotations

from typing import Any

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirHasattr,
    HirIsinstance,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirProtocol,
    HirRefType,
    HirSetType,
    HirSlice,
    HirSubscript,
    HirTernary,
    HirTupleType,
    HirType,
    HirTypeExpr,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnresolvedType,
    HirVarDecl,
    PrimitiveKind,
)
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import project_callable_storage_fields_for_abi
from cyc.mir.exception_abi import except_binding_object_slots
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode


INLINE_PRIMITIVE_OPERATOR_KINDS = frozenset({
    PrimitiveKind.INT8,
    PrimitiveKind.INT16,
    PrimitiveKind.INT32,
    PrimitiveKind.INT64,
    PrimitiveKind.UINT8,
    PrimitiveKind.UINT16,
    PrimitiveKind.UINT32,
    PrimitiveKind.UINT64,
    PrimitiveKind.FLOAT32,
    PrimitiveKind.FLOAT64,
    PrimitiveKind.BOOL,
})

from ._expression_lowering_dispatch_and_values import _ExpressionLoweringDispatchAndValues
from ._expression_lowering_binary_and_operator_calls import _ExpressionLoweringBinaryAndOperatorCalls
from ._expression_lowering_unary_and_attributes import _ExpressionLoweringUnaryAndAttributes
from ._expression_lowering_ternary_and_subscript import _ExpressionLoweringTernaryAndSubscript

__all__: list[str] = ["ExpressionLoweringMixin"]


class ExpressionLoweringMixin(
    _ExpressionLoweringDispatchAndValues,
    _ExpressionLoweringBinaryAndOperatorCalls,
    _ExpressionLoweringUnaryAndAttributes,
    _ExpressionLoweringTernaryAndSubscript,
):
    """组合表达式分派、运算符、属性与条件表达式 lowering。"""
