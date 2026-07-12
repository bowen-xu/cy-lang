"""Shared type resolution and assignability checks for HIR analysis."""

from __future__ import annotations

import copy
import itertools

from cyc.hir.class_layout import direct_nominal_base_names
from cyc.hir.decorators import decorators_mark_staticmethod
from cyc.hir.nodes import (
    HirArrayType,
    HirAssociatedTypeRef,
    HirClass,
    HirConstType,
    HirConstrainedProtocolType,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirGenericClassType,
    HirIListType,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeAlias,
    HirTypeObjectType,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVarDecl,
    HirVariantType,
    HirVrefType,
    PrimitiveKind,
)
from cyc.hir.semantic_analysis.call_resolution import lookup_method_overloads
from cyc.hir.semantic_analysis.const_eval import ConstEvalError, eval_const_expr
from cyc.hir.type_normalization import normalize_union_type, normalize_variant_type

from ._type_check_support_type_resolution import _TypeCheckSupportTypeResolution
from ._type_check_support_assignability import _TypeCheckSupportAssignability
from ._type_check_support_interface_runtime_abi import _TypeCheckSupportInterfaceRuntimeAbi
from ._type_check_support_callable_specialization import _TypeCheckSupportCallableSpecialization
from ._type_check_support_runtime_shape_checks import _TypeCheckSupportRuntimeShapeChecks

__all__: list[str] = ["TypeCheckSupportMixin"]


class TypeCheckSupportMixin(
    _TypeCheckSupportTypeResolution,
    _TypeCheckSupportAssignability,
    _TypeCheckSupportInterfaceRuntimeAbi,
    _TypeCheckSupportCallableSpecialization,
    _TypeCheckSupportRuntimeShapeChecks,
):
    """组合类型解析、可赋值性、callable ABI 与运行时形状检查。"""

    _type_error_cls = TypeError
