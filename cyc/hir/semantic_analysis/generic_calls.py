"""Generic call inference and monomorphization helpers."""

from __future__ import annotations

import copy

from dataclasses import fields, is_dataclass

from cyc.hir.nodes import (
    HirArrayType,
    HirArrayConsExpr,
    HirAssign,
    HirAttr,
    HirBinOp,
    HirCall,
    HirConstType,
    HirCrefLoadExpr,
    HirCrefExpr,
    HirCrefType,
    HirDictType,
    HirDictLiteral,
    HirClass,
    HirExprStmt,
    HirFor,
    HirFunction,
    HirGenericClassType,
    HirGenericClassConsExpr,
    HirGenericClassTypeObjectExpr,
    HirIListType,
    HirIf,
    HirListType,
    HirListLiteral,
    HirLiteral,
    HirMatch,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirPrimitiveType,
    HirRaise,
    HirReturn,
    HirRefExpr,
    HirRefType,
    HirSetType,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirKwStarArg,
    HirSubscript,
    HirTernary,
    HirTupleType,
    HirTupleLiteral,
    HirTry,
    HirType,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnionType,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirUrefType,
    HirVarDecl,
    HirVariantType,
    HirVariantConsExpr,
    HirVrefExpr,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
)

from ._generic_call_inference_parameter_specialization_01 import _GenericCallInferenceParameterSpecialization01
from ._generic_call_inference_variadic_rewrite_01 import _GenericCallInferenceVariadicRewrite01
from ._generic_call_inference_variadic_rewrite_02 import _GenericCallInferenceVariadicRewrite02
from ._generic_call_inference_variadic_rewrite_03 import _GenericCallInferenceVariadicRewrite03
from ._generic_call_inference_variadic_rewrite_04 import _GenericCallInferenceVariadicRewrite04
from ._generic_call_inference_generic_substitution_01 import _GenericCallInferenceGenericSubstitution01
from ._generic_call_inference_generic_substitution_02 import _GenericCallInferenceGenericSubstitution02

__all__: list[str] = ["GenericCallInferenceMixin"]


class GenericCallInferenceMixin(
    _GenericCallInferenceParameterSpecialization01,
    _GenericCallInferenceVariadicRewrite01,
    _GenericCallInferenceVariadicRewrite02,
    _GenericCallInferenceVariadicRewrite03,
    _GenericCallInferenceVariadicRewrite04,
    _GenericCallInferenceGenericSubstitution01,
    _GenericCallInferenceGenericSubstitution02,
):
    """组合参数特化、variadic 重写与泛型类型替换职责。"""
