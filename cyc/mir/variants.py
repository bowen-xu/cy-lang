"""MIR lowering helpers for variant-specific operations."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirCall,
    HirDictType,
    HirFuncType,
    HirFunction,
    HirClass,
    HirListType,
    HirLiteral,
    HirNameRef,
    HirPrimitiveType,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirTypeObjectType,
    HirUnresolvedType,
    PrimitiveKind,
)

from cyc.hir.decorators import decorators_mark_staticmethod

from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type

from cyc.mir.exception_context import ExceptionAbiContextMixin

from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

from ._variant_lowering_type_object_constructor_01 import _VariantLoweringTypeObjectConstructor01
from ._variant_lowering_type_object_constructor_02 import _VariantLoweringTypeObjectConstructor02
from ._variant_lowering_variant_constructor_01 import _VariantLoweringVariantConstructor01
from ._variant_lowering_variant_method_01 import _VariantLoweringVariantMethod01
from ._variant_lowering_static_method_01 import _VariantLoweringStaticMethod01
from ._variant_lowering_static_method_02 import _VariantLoweringStaticMethod02
from ._variant_lowering_member_dispatch_01 import _VariantLoweringMemberDispatch01

__all__: list[str] = ["VariantLoweringMixin"]


class VariantLoweringMixin(
    _VariantLoweringTypeObjectConstructor01,
    _VariantLoweringTypeObjectConstructor02,
    _VariantLoweringVariantConstructor01,
    _VariantLoweringVariantMethod01,
    _VariantLoweringStaticMethod01,
    _VariantLoweringStaticMethod02,
    _VariantLoweringMemberDispatch01,
    ExceptionAbiContextMixin,
):
    """组合 type-object、variant constructor、method 与 member dispatch。"""
