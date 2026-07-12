"""Call-expression inference helpers."""

import copy

from cyc.exceptions import BUILTIN_EXCEPTIONS

from cyc.hir.class_layout import class_linearization, is_interface_only_class

from cyc.hir.decorators import decorators_mark_const_method, decorators_mark_staticmethod

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirAssign,
    HirAssociatedTypeDecl,
    HirAssociatedTypeRef,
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
    HirDictType,
    HirExprStmt,
    HirExpression,
    HirFor,
    HirFuncType,
    HirFunction,
    HirGenericClassConsExpr,
    HirGenericClassType,
    HirGenericClassTypeObjectExpr,
    HirGlobal,
    HirHasattr,
    HirIf,
    HirIsinstance,
    HirKwStarArg,
    HirListLiteral,
    HirLiteral,
    HirMatch,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirNonlocal,
    HirPass,
    HirPrimitiveType,
    HirProtocol,
    HirRaise,
    HirRefExpr,
    HirRefType,
    HirReturn,
    HirScope,
    HirSetLiteral,
    HirSlice,
    HirStarArg,
    HirSubscript,
    HirTernary,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeExpr,
    HirTypeObjectType,
    HirUnaryOp,
    HirUnresolvedType,
    HirUnsafeCastExpr,
    HirVarDecl,
    HirVariantConsExpr,
    HirVariantType,
    HirVrefType,
    HirWhile,
    PrimitiveKind,
)

from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads, resolve_call_overload

BUILTIN_CALL_NAMES = {"range", "len", "enumerate", "iter", "alloc", "dealloc"}

from ._call_expression_inference_dispatch_01 import _CallExpressionInferenceDispatch01
from ._call_expression_inference_dispatch_02 import _CallExpressionInferenceDispatch02
from ._call_expression_inference_method_resolution_01 import _CallExpressionInferenceMethodResolution01
from ._call_expression_inference_method_resolution_02 import _CallExpressionInferenceMethodResolution02
from ._call_expression_inference_constructor_resolution_01 import _CallExpressionInferenceConstructorResolution01
from ._call_expression_inference_constructor_resolution_02 import _CallExpressionInferenceConstructorResolution02
from ._call_expression_inference_generic_class_resolution_01 import _CallExpressionInferenceGenericClassResolution01
from ._call_expression_inference_destructor_boundary_01 import _CallExpressionInferenceDestructorBoundary01
from ._call_expression_inference_destructor_boundary_02 import _CallExpressionInferenceDestructorBoundary02
from ._call_expression_inference_destructor_boundary_03 import _CallExpressionInferenceDestructorBoundary03
from ._call_expression_inference_destructor_boundary_04 import _CallExpressionInferenceDestructorBoundary04
from ._call_expression_inference_destructor_boundary_05 import _CallExpressionInferenceDestructorBoundary05
from ._call_expression_inference_destructor_boundary_06 import _CallExpressionInferenceDestructorBoundary06

__all__: list[str] = ["BUILTIN_CALL_NAMES", "CallExpressionInferenceMixin"]


class CallExpressionInferenceMixin(
    _CallExpressionInferenceDispatch01,
    _CallExpressionInferenceDispatch02,
    _CallExpressionInferenceMethodResolution01,
    _CallExpressionInferenceMethodResolution02,
    _CallExpressionInferenceConstructorResolution01,
    _CallExpressionInferenceConstructorResolution02,
    _CallExpressionInferenceGenericClassResolution01,
    _CallExpressionInferenceDestructorBoundary01,
    _CallExpressionInferenceDestructorBoundary02,
    _CallExpressionInferenceDestructorBoundary03,
    _CallExpressionInferenceDestructorBoundary04,
    _CallExpressionInferenceDestructorBoundary05,
    _CallExpressionInferenceDestructorBoundary06,
):
    """组合调用分派、方法、构造、泛型与析构边界推导职责。"""
